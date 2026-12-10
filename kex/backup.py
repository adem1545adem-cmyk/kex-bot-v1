"""Çekirdek yedek (Railway diski geçici olduğu için), geri yükleme ve raporlar.

Yedek: kex.db (+ sığıyorsa proje kaynakları ve siteler) zip'lenir, admin'e gönderilir ve
sabitlenir. Konteyner sıfırlanırsa açılışta sabitlenmiş yedek otomatik geri yüklenir.
En sağlam çözüm yine de Railway'de /data'ya bir Volume bağlamaktır (README).
"""
import os
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path

import psutil

from . import config as C
from . import db, procs
from .core import bot, log
from .ui import E, bar, h, human_size, send, send_doc

MAX_CORE_ZIP = 18 * 1024 * 1024         # Bot API indirme sınırı (20 MB) altında kal


def _snapshot_db(dest: Path):
    src = sqlite3.connect(str(C.DB_PATH))
    dst = sqlite3.connect(str(dest))
    with dst:
        src.backup(dst)
    dst.close()
    src.close()


def core_backup(force: bool = False) -> bool:
    if not C.DB_PATH.exists():
        return False
    last = int(db.raw_get("core_backup_ts", "0") or 0)
    newest = max([C.DB_PATH.stat().st_mtime] + [p.stat().st_mtime for p in C.DB_PATH.parent.glob("kex.db-wal")])
    if not force and newest <= last:
        return False
    stamp = time.strftime("%Y%m%d_%H%M%S")
    snap = C.TEMP_DIR / "kex_snapshot.db"
    out = C.TEMP_DIR / f"kex_core_{stamp}.zip"
    try:
        _snapshot_db(snap)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "kex.db")
            z.writestr("meta.txt", f"KEX V{C.VERSION} {stamp}\n")
        base = out.stat().st_size
        extra = []
        for root, prefix in ((C.PROJECTS_DIR, "projects"), (C.SITES_DIR, "sites")):
            for f in root.rglob("*"):
                if f.is_file() and not any(x in f.parts for x in (".deps", "node_modules", "__pycache__")) \
                        and f.name != "output.log":
                    extra.append((f, f"{prefix}/{f.relative_to(root)}"))
        total = sum(f.stat().st_size for f, _ in extra)
        included = False
        if total and base + total < MAX_CORE_ZIP * 1.5:
            with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
                for f, arc in extra:
                    z.write(f, arc)
            if out.stat().st_size > MAX_CORE_ZIP:      # sığmadı: sadece DB
                out.unlink()
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                    z.write(snap, "kex.db")
                    z.writestr("meta.txt", "db-only\n")
            else:
                included = True
        cap = (f"💾 <b>KEX çekirdek yedeği</b>\n📅 {db.fmt_ts(db.ts())}\n"
               f"📦 {human_size(out.stat().st_size)} — {'DB + proje/site dosyaları' if included else 'sadece veritabanı'}\n"
               "📌 Sabitlendi: konteyner sıfırlanırsa otomatik geri yüklenir.")
        msg = None
        with open(out, "rb") as f:
            msg = bot.send_document(C.OWNER_ID, f, caption=cap)
        try:
            bot.pin_chat_message(C.OWNER_ID, msg.message_id, disable_notification=True)
        except Exception:
            pass
        db.raw_put("core_backup_ts", db.ts())
        return True
    except Exception as e:
        log.error("çekirdek yedek hatası: %s", e, exc_info=True)
        return False
    finally:
        for f in (snap, out):
            try:
                f.unlink()
            except Exception:
                pass


def restore_if_needed():
    """DB yoksa (yeni/sıfırlanmış konteyner) admin sohbetindeki sabit yedeği geri yükler."""
    if C.DB_PATH.exists() and C.DB_PATH.stat().st_size > 4096:
        return False
    try:
        chat = bot.get_chat(C.OWNER_ID)
        pm = getattr(chat, "pinned_message", None)
        doc = getattr(pm, "document", None)
        if not doc or not (doc.file_name or "").startswith("kex_core_"):
            log.info("Geri yüklenecek sabit yedek bulunamadı (temiz başlangıç).")
            return False
        info = bot.get_file(doc.file_id)
        data = bot.download_file(info.file_path)
        z = C.TEMP_DIR / "restore.zip"
        z.write_bytes(data)
        procs.safe_extract(z, C.DATA_DIR, max_files=20000, max_mb=400)
        z.unlink(missing_ok=True)
        log.warning("✅ Sabit yedekten geri yüklendi: %s", doc.file_name)
        return True
    except Exception as e:
        log.error("Geri yükleme başarısız: %s", e)
        return False


# ── raporlar ─────────────────────────────────────────────────────────────────
def system_summary() -> str:
    cpu = psutil.cpu_percent(interval=0.3)
    vm = psutil.virtual_memory()
    try:
        du = shutil.disk_usage(str(C.DATA_DIR))
        disk = f"💽 Disk {bar(du.used / du.total * 100)} {du.used / du.total * 100:.0f}% ({human_size(du.free)} boş)"
    except Exception:
        disk = ""
    up = db.fmt_dur(time.time() - psutil.boot_time())
    from . import compute
    g = compute.gpu_info()
    gl = f"\n⚡ GPU: {h(g[0]['name'])} ({g[0]['mem_used']}/{g[0]['mem_total']} MB)" if g else "\n⚡ GPU: yok (CPU modu)"
    return (f"🖥 CPU {bar(cpu)} {cpu:.0f}% ({os.cpu_count()} çekirdek)\n"
            f"🧠 RAM {bar(vm.percent)} {vm.percent:.0f}% ({human_size(vm.available)} boş)\n{disk}\n⏱ {up}{gl}")


def stats_text() -> str:
    day = db.ts() - 86400
    u_all = db.q("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    u_new = db.q("SELECT COUNT(*) AS c FROM users WHERE created_at>=?", (day,), one=True)["c"]
    u_act = db.q("SELECT COUNT(*) AS c FROM users WHERE last_seen>=?", (day,), one=True)["c"]
    plans = {r["plan"]: r["c"] for r in db.q("SELECT plan, COUNT(*) AS c FROM users GROUP BY plan")}
    p_all = db.q("SELECT COUNT(*) AS c FROM projects", one=True)["c"]
    p_run = db.q("SELECT COUNT(*) AS c FROM projects WHERE status='running'", one=True)["c"]
    p_idle = db.q("SELECT COUNT(*) AS c FROM projects WHERE wd_state!='ok'", one=True)["c"]
    s_all = db.q("SELECT COUNT(*) AS c FROM sites", one=True)["c"]
    s_live = db.q("SELECT COUNT(*) AS c FROM sites WHERE status='live'", one=True)["c"]
    j_day = db.q("SELECT COUNT(*) AS c FROM jobs WHERE created_at>=?", (day,), one=True)["c"]
    bans = db.q("SELECT COUNT(*) AS c FROM bans", one=True)["c"]
    from . import approvals, compute
    qs = compute.queue_stats()
    return (f"👥 Kullanıcı: <b>{u_all}</b> (24s yeni {u_new}, aktif {u_act})\n"
            f"💎 Planlar: free {plans.get('free', 0)} • statü {plans.get('statu', 0)} • premium {plans.get('premium', 0)}\n"
            f"🤖 Bot: <b>{p_run}</b> çalışıyor / {p_all} toplam (inaktivite uyarılı/durmuş: {p_idle})\n"
            f"🌐 Site: {s_live} yayında / {s_all}\n"
            f"⚡ İş: 24s'te {j_day} • kuyruk {qs.get('queued', 0)} • çalışan {qs.get('running', 0)}\n"
            f"✅ Bekleyen onay: {approvals.count_pending()} • 🚫 Ban: {bans}")


def daily_report():
    send(C.OWNER_ID, f"{E('chart')} <b>Günlük rapor</b>\n━━━━━━━━━━━━━━━━━━\n{stats_text()}\n\n{system_summary()}")
