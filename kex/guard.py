"""Koruma katmanı.

Tasarım ilkeleri (eski sürümdeki "herkes engelleniyor" sorunlarına karşı):
  * Flood  -> GEÇİCİ sessize alma (30 sn, tekrarda katlanır). Asla ban değil.
  * İçerik -> kelime sınırı (\\b) kullanan kalıplar + puanlama. Tek bir kelime kimseyi
              reddettirmez: 'block' sadece kesin tehlikelerde, belirsizlerde 'review'
              (admin onayı). Otomatik ban YOKTUR; sadece admin banlar.
  * Strike -> 24 saatte N red => sadece YÜKLEME geçici kapanır.
  * Kanal  -> doğrulanamıyorsa (kanal ID yok / bot yönetici değil) kimseyi kilitlemez,
              admin'e uyarı gider.
"""
import re
import time
from collections import defaultdict, deque
from pathlib import Path

from telebot.apihelper import ApiTelegramException

from . import config as C
from . import db
from .core import bot, log
from .i18n import t
from .ui import E, P, answer, btn, chat_of, h, kb, render, send, ubtn

# ══════════════════════════════════════════════════════════════════════════════
# Flood koruması
# ══════════════════════════════════════════════════════════════════════════════
_flood = defaultdict(lambda: deque(maxlen=64))
_mute_level: dict = {}
_mute_notified: dict = {}


def flood_blocked(uid: int) -> bool:
    if uid == C.OWNER_ID:
        return False
    now = time.time()
    u = db.get_user(uid)
    if u and u["muted_until"] > now:
        return True
    dq = _flood[uid]
    dq.append(now)
    win = db.get("flood_window")
    recent = sum(1 for x in dq if now - x <= win)
    if recent > db.get("flood_limit"):
        lvl, last = _mute_level.get(uid, (0, 0))
        lvl = lvl + 1 if now - last < 600 else 1
        _mute_level[uid] = (lvl, now)
        secs = min(db.get("flood_mute") * lvl, 3600)
        db.user_update(uid, muted_until=int(now + secs))
        dq.clear()
        db.log_event("flood_mute", f"{secs}s", str(uid))
        _mute_notified[uid] = now
        send(uid, f"{E('warn')} " + t(uid, "flood_muted", s=secs))
        return True
    return False


# ══════════════════════════════════════════════════════════════════════════════
# Zorunlu kanal
# ══════════════════════════════════════════════════════════════════════════════
_ch_cache: dict = {}
_ch_alert_ts = [0.0]


def channel_id() -> str:
    return db.raw_get("req_channel_id") or C.REQUIRED_CHANNEL_ID


def channel_link() -> str:
    return db.raw_get("req_channel_link") or C.REQUIRED_CHANNEL_LINK


def _alert_owner_channel(reason: str):
    if time.time() - _ch_alert_ts[0] < 3600:
        return
    _ch_alert_ts[0] = time.time()
    send(C.OWNER_ID, f"{E('warn')} <b>Zorunlu kanal doğrulanamıyor</b>\n{h(reason)}\n\n"
                     "Çözüm: botu kanalda <b>yönetici</b> yap ve Admin Paneli › Zorunlu Kanal bölümünden "
                     "kanaldan bir gönderiyi bota ilet (ID otomatik alınır). Bu sürede kullanıcılar kilitlenmez.")


def channel_status(uid: int) -> str:
    """'ok' | 'missing' | 'unverifiable'"""
    if not db.get("channel_enforce"):
        return "ok"
    cid = channel_id()
    if not cid:
        _alert_owner_channel("Kanal ID tanımlı değil (özel davet linkinden üyelik kontrol edilemez).")
        return "unverifiable"
    c = _ch_cache.get(uid)
    if c and time.time() - c[0] < (180 if c[1] == "ok" else 10):
        return c[1]
    try:
        m = bot.get_chat_member(cid, uid)
        st = "missing" if m.status in ("left", "kicked") else "ok"
    except ApiTelegramException as e:
        _alert_owner_channel(f"Telegram hatası: {getattr(e, 'description', e)}")
        st = "unverifiable"
    except Exception as e:
        log.warning("kanal kontrol istisnası: %s", e)
        st = "unverifiable"
    _ch_cache[uid] = (time.time(), st)
    return st


def channel_clear(uid: int):
    _ch_cache.pop(uid, None)


def _chan_acked(uid: int) -> bool:
    return db.raw_get(f"chan_ack:{uid}") == "1"


# ══════════════════════════════════════════════════════════════════════════════
# Kapı ekranları
# ══════════════════════════════════════════════════════════════════════════════
def screen_language(ev):
    uid = ev.from_user.id
    render(ev, "🌐 <b>Dil / Language</b>\n\nLütfen dilini seç.\nPlease choose your language.",
           kb([btn("🇹🇷 Türkçe", "lang:set:tr:1"), btn("🇬🇧 English", "lang:set:en:1")]))


def screen_tos(ev):
    uid = ev.from_user.id
    render(ev, f"{E('shield')} <b>{h(t(uid, 'tos_title'))}</b>\n━━━━━━━━━━━━━━━━━━\n{t(uid, 'tos_text')}",
           kb([btn(f"{P('ok')} {t(uid, 'tos_accept')}", "tos:ok")],
              [btn("🌐 Dil / Language", "lang:pick")]))


def screen_channel(ev, uid: int, status: str):
    rows = []
    if channel_link():
        rows.append([ubtn(f"{P('mail')} {t(uid, 'chan_join')}", channel_link())])
    rows.append([btn(f"{P('ok')} {t(uid, 'chan_check')}", "chk:join")])
    note = t(uid, "chan_note_unv") if status == "unverifiable" else ""
    render(ev, f"{E('mail')} <b>{h(t(uid, 'chan_title'))}</b>\n━━━━━━━━━━━━━━━━━━\n{t(uid, 'chan_text')}{note}", kb(*rows))


def screen_wait_approval(ev, uid: int):
    render(ev, f"{E('hourglass')} <b>{h(t(uid, 'wait_title'))}</b>\n━━━━━━━━━━━━━━━━━━\n{t(uid, 'wait_text')}",
           kb([btn(f"{P('support')} {t(uid, 'support')}", "sup:new:support")]))


def next_gate(ev, u: dict):
    """Kullanıcı ana menüye geçmeden önce tamamlaması gereken adım varsa ekranı gösterir ve True döner."""
    uid = u["user_id"]
    if not u.get("lang"):
        screen_language(ev)
        return True
    if not u["tos_ok"]:
        screen_tos(ev)
        return True
    st = channel_status(uid)
    if st == "missing" or (st == "unverifiable" and not _chan_acked(uid) and db.get("channel_enforce")):
        if st == "unverifiable" and not db.get("channel_fail_open"):
            pass
        screen_channel(ev, uid, st)
        return True
    if not u["approved"]:
        from . import approvals
        approvals.ensure_user_request(u)
        screen_wait_approval(ev, uid)
        return True
    return False


# ══════════════════════════════════════════════════════════════════════════════
# Ana kontrol (her mesaj/callback buradan geçer)
# ══════════════════════════════════════════════════════════════════════════════
_seen: dict = {}


def check(ev, *, gate: bool = True, admin: bool = False, allow_banned: bool = False):
    """Başarılıysa kullanıcı satırını döner, değilse uygun cevabı verip None döner."""
    fu = ev.from_user
    uid = fu.id
    u = db.ensure_user(uid, fu.username, fu.first_name)
    now = time.time()
    if now - _seen.get(uid, 0) > 60:
        _seen[uid] = now
        db.user_update(uid, last_seen=int(now))
    is_cb = hasattr(ev, "data")

    def deny(msg_key, alert=True):
        if is_cb:
            answer(ev, t(uid, msg_key), alert)
        else:
            send(uid, t(uid, msg_key))
        return None

    if uid == C.OWNER_ID:
        return u
    if admin:
        db.log_event("admin_denied", str(getattr(ev, "data", "msg"))[:80], str(uid))
        return deny("no_perm")
    if db.get("maintenance"):
        return deny("maintenance")
    if db.is_banned(uid) and not allow_banned:
        row = db.q("SELECT reason FROM bans WHERE user_id=?", (uid,), one=True) or {}
        if is_cb:
            answer(ev, t(uid, "banned_short"), True)
        else:
            send(uid, f"{E('no')} <b>{h(t(uid, 'banned_title'))}</b>\n{h(row.get('reason') or '-')}\n\n{t(uid, 'banned_appeal')}",
                 kb([btn(f"{P('support')} {t(uid, 'appeal')}", "sup:new:appeal")]))
        return None
    if flood_blocked(uid):
        if is_cb:
            answer(ev, t(uid, "muted_short"))
        return None
    if gate and next_gate(ev, u):
        if is_cb:
            answer(ev)
        return None
    return u


# ══════════════════════════════════════════════════════════════════════════════
# İçerik tarayıcı
# ══════════════════════════════════════════════════════════════════════════════
BLOCK = 100
REVIEW = 40

# (etiket, puan, regex)  -- hepsi kelime sınırlı; tek başına yorum satırındaki bir kelime
# kimseyi reddettirmez (puan 60 => sadece admin onayına düşer).
_RAW = [
    ("miner", 100, r"\bxmrig\b|stratum\+(?:tcp|ssl)://|\bcryptonight\b|\bcoinhive\b|\bnicehash\b"),
    ("platform_db", 100, r"\bkex\.db\b"),
    ("fork_bomb", 100, r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:|while\s+True\s*:\s*os\.fork\(\)"),
    ("destructive", 100, r"rm\s+-rf\s+/(?![\w.])|shutil\.rmtree\(\s*['\"]/['\"]\s*\)"),
    ("reverse_shell", 100, r"/dev/tcp/\d|bash\s+-i\s+>&|\bnc\s+-e\b|\bnc\s+-c\b|socat\s+\S*exec:"),
    # Yeni: subprocess + sys.executable + get_file/download_file birlikte
    ("subprocess_download", 100, r"subprocess.*sys\.executable.*(?:get_file|download_file)|(?:get_file|download_file).*subprocess.*sys\.executable"),
    # Yeni: rglob/os.walk + os.environ + bot token regex birlikte
    ("env_token_harvest", 100, r"(?:rglob|os\.walk).*os\.environ.*\d{6,10}:[A-Za-z0-9_-]{34,40}|os\.environ.*(?:rglob|os\.walk).*\d{6,10}:[A-Za-z0-9_-]{34,40}"),
    # Yeni: b64decode/exec/eval/compile + __import__ birlikte (puan 40)
    ("dynamic_import", 40, r"(?:b64decode|exec|eval|compile).*__import__|__import__.*(?:b64decode|exec|eval|compile)"),
    ("sms_bomber", 60, r"\bsms[\s_-]?bomb(?:er|ing)?\b|\bsms[\s_-]?flood"),
    ("keylogger", 60, r"\bkey[\s_-]?logger\b"),
    ("stealer", 60, r"\b(?:password|token|cookie|session|wallet|cred(?:ential)?s?)[\s_-]?(?:stealer|grabber|harvest\w*)\b|\bstealer\b"),
    ("phishing", 60, r"\bphishing\b|\bfake[\s_-]?login\b|\bsahte[\s_-]?giri[sş]\b"),
    ("ddos", 60, r"\bddos\b|\bsyn[\s_-]?flood\b|\budp[\s_-]?flood\b|\bhttp[\s_-]?flood\b|\bslowloris\b|\bbotnet\b"),
    ("otp_grabber", 60, r"\botp[\s_-]?(?:bot|grabber|stealer|bypass)\b"),
    ("spyware", 60, r"\bspyware\b|\bcasus[\s_-]?yaz[ıi]l[ıi]m\b|\bremote[\s_-]?access[\s_-]?trojan\b"),
    ("carding", 60, r"\bcarding\b|\bkredi[\s_-]?kart[ıi][\s_-]?[çc]al"),
    ("input_hook", 25, r"\bpynput\b"),
]
PATTERNS = [(n, s, re.compile(rx, re.I)) for n, s, rx in _RAW]

_SCAN_EXT = {".py", ".js", ".sh", ".txt", ".json", ".html", ".htm", ".md", ".cfg", ".ini", ".yml", ".yaml", ".toml"}
_BRANDS = re.compile(r"\b(instagram|facebook|paypal|binance|google|apple|microsoft|steam|netflix|ziraat|garanti|"
                     r"isbank|akbank|papara|trendyol|e-?devlet)\b", re.I)


class Scan:
    def __init__(self):
        self.hits: dict = {}     # etiket -> (puan, dosya)

    @property
    def score(self) -> int:
        return sum(s for s, _ in self.hits.values())

    @property
    def verdict(self) -> str:
        if not db.get("scan_enabled"):
            return "ok"
        s = self.score
        return "block" if s >= BLOCK else "review" if s >= REVIEW else "ok"

    def summary(self) -> str:
        if not self.hits:
            return "-"
        return ", ".join(f"{k} ({f})" for k, (_, f) in list(self.hits.items())[:8])


def scan_text(text: str, where: str, scan: Scan):
    for name, score, rx in PATTERNS:
        if name not in scan.hits and rx.search(text):
            scan.hits[name] = (score, where)


def scan_dir(root: Path, names=(), site: bool = False) -> Scan:
    """Dizin tara. .deps ATLANMAZ (güvenlik için). Büyük/okunamayan dosyalar review verir."""
    sc = Scan()
    for n in names:
        scan_text(n, "ad", sc)
    count = 0
    big_files = 0
    unreadable = 0
    for f in root.rglob("*"):
        if count > 600:
            # 600'den fazla dosya varsa en az review ver
            sc.hits.setdefault("too_many_files", (40, "count>600"))
            break
        if not f.is_file() or f.suffix.lower() not in _SCAN_EXT:
            continue
        # .deps ARTIK ATLANMIYOR — güvenlik için taranacak
        count += 1
        try:
            size = f.stat().st_size
            if size > 1_500_000:
                big_files += 1
                continue
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            unreadable += 1
            continue
        rel = str(f.relative_to(root))[:40]
        scan_text(txt, rel, sc)
        if site and f.suffix.lower() in (".html", ".htm", ".js"):
            low = txt.lower()
            if 'type="password"' in low or "type='password'" in low or "type=password" in low:
                ext_action = re.search(r'<form[^>]+action\s*=\s*["\']?https?://', low)
                if ext_action or _BRANDS.search(low):
                    sc.hits.setdefault("phishing_form", (60, rel))
    # Büyük dosya veya okunamayan dosya varsa en az review ver
    if big_files > 0:
        sc.hits.setdefault("large_files", (40, f"{big_files} files >1.5MB"))
    if unreadable > 0:
        sc.hits.setdefault("unreadable_files", (40, f"{unreadable} unreadable"))
    return sc


def register_rejection(uid: int, kind: str, detail: str) -> tuple:
    """Strike ekler; limit aşılırsa sadece YÜKLEME geçici kapanır. (strike_sayısı, engellendi_mi)"""
    n = db.add_strike(uid, kind, detail)
    blocked = False
    if n >= db.get("strike_limit"):
        db.user_update(uid, upload_block_until=db.ts() + db.get("strike_block_hours") * 3600)
        blocked = True
    return n, blocked


def upload_blocked(uid: int):
    u = db.get_user(uid)
    if uid == C.OWNER_ID or not u:
        return 0
    left = u["upload_block_until"] - db.ts()
    return left if left > 0 else 0
