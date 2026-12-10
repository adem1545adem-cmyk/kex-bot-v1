"""Birleşik onay sistemi.

Türler: user (yeni kullanıcı), project (şüpheli/onaylı yükleme), site (yayın), domain (alan adı),
job (compute işi), premium (plan isteği).
Her tür için ON_OK / ON_NO kancaları ilgili modüllerce kaydedilir.
"""
import json

from . import config as C
from . import db
from .core import bot, log
from .ui import E, P, btn, h, kb, send

ON_OK: dict = {}      # kind -> fn(row, payload) -> str|None
ON_NO: dict = {}      # kind -> fn(row, payload) -> None
FILE_OF: dict = {}    # kind -> fn(row) -> Path|None   (admin incelemesi için dosya)

KIND_ICON = {"user": "👤", "project": "🤖", "site": "🌐", "domain": "🔗", "job": "⚡", "premium": "💎"}


def create(kind: str, uid: int, ref: str = "", payload=None, note: str = "") -> int:
    pl = json.dumps(payload or {}, ensure_ascii=False)
    aid = db.x("INSERT INTO approvals(kind,user_id,ref,payload,created_at) VALUES(?,?,?,?,?)",
               (kind, uid, ref, pl, db.ts()))
    notify_admin(aid, note)
    return aid


def ensure_user_request(u: dict):
    row = db.q("SELECT id FROM approvals WHERE kind='user' AND user_id=? AND status='pending'", (u["user_id"],), one=True)
    if not row:
        create("user", u["user_id"], str(u["user_id"]))


def describe(row: dict, note: str = "") -> str:
    u = db.get_user(row["user_id"]) or {}
    who = f"<code>{row['user_id']}</code> @{h(u.get('username') or '-')}"
    pl = {}
    try:
        pl = json.loads(row.get("payload") or "{}")
    except Exception:
        pass
    extra = ""
    if pl.get("scan"):
        extra += f"\n🔎 {h(pl['scan'])}"
    if pl.get("name"):
        extra += f"\n📝 {h(pl['name'])}"
    if pl.get("domain"):
        extra += f"\n🔗 {h(pl['domain'])}"
    if pl.get("months") is not None:
        extra += f"\n⏳ {h(pl.get('months'))}"
    if note:
        extra += f"\nℹ️ {h(note)}"
    return (f"{KIND_ICON.get(row['kind'], '❓')} <b>ONAY #{row['id']} — {h(row['kind']).upper()}</b>\n"
            f"👤 {who}\n🕒 {db.fmt_ts(row['created_at'])}{extra}")


def admin_keyboard(row: dict):
    aid = row["id"]
    rows = [[btn(f"{P('ok')} Onayla", f"ap:ok:{aid}"), btn(f"{P('no')} Reddet", f"ap:no:{aid}")]]
    if row["kind"] in FILE_OF:
        rows.append([btn("📥 Dosyayı incele", f"ap:file:{aid}")])
    return kb(*rows)


def notify_admin(aid: int, note: str = ""):
    row = db.q("SELECT * FROM approvals WHERE id=?", (aid,), one=True)
    if row:
        send(C.OWNER_ID, describe(row, note), admin_keyboard(row))


def decide(aid: int, ok: bool, admin_id: int) -> tuple:
    row = db.q("SELECT * FROM approvals WHERE id=?", (aid,), one=True)
    if not row:
        return False, "Kayıt bulunamadı."
    if row["status"] != "pending":
        return False, f"Zaten {row['status']}."
    pl = {}
    try:
        pl = json.loads(row.get("payload") or "{}")
    except Exception:
        pass
    db.x("UPDATE approvals SET status=?, decided_by=?, decided_at=? WHERE id=?",
         ("approved" if ok else "rejected", admin_id, db.ts(), aid))
    db.log_admin(admin_id, "approval_ok" if ok else "approval_no", f"#{aid} {row['kind']} u={row['user_id']}")
    fn = (ON_OK if ok else ON_NO).get(row["kind"])
    msg = None
    if fn:
        try:
            msg = fn(row, pl)
        except Exception as e:
            log.error("onay kancası hatası (%s): %s", row["kind"], e, exc_info=True)
            msg = f"Hata: {e}"
    return True, msg or ("Onaylandı." if ok else "Reddedildi.")


def pending(kind: str = None) -> list:
    if kind:
        return db.q("SELECT * FROM approvals WHERE status='pending' AND kind=? ORDER BY id", (kind,))
    return db.q("SELECT * FROM approvals WHERE status='pending' ORDER BY id")


def count_pending() -> int:
    return db.q("SELECT COUNT(*) AS c FROM approvals WHERE status='pending'", one=True)["c"]


def _user_ok(row, pl):
    db.user_update(row["user_id"], approved=1)
    from .i18n import t
    send(row["user_id"], f"{E('ok')} " + t(row["user_id"], "approved_msg"),
         kb([btn(f"{P('home')} {t(row['user_id'], 'home')}", "menu:home")]))
    return "Kullanıcı onaylandı."


def _user_no(row, pl):
    from .i18n import t
    send(row["user_id"], f"{E('no')} " + t(row["user_id"], "rejected_msg"))


ON_OK["user"] = _user_ok
ON_NO["user"] = _user_no
