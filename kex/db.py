"""SQLite katmanı: her çağrıda ayrı bağlantı (thread-safe), WAL modu."""
import re
import sqlite3
import threading
import time
from contextlib import contextmanager

from . import config as C

_wlock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
    lang TEXT, plan TEXT NOT NULL DEFAULT 'free', plan_expires INTEGER,
    capacity_override INTEGER, tos_ok INTEGER NOT NULL DEFAULT 0,
    approved INTEGER NOT NULL DEFAULT 1, muted_until INTEGER NOT NULL DEFAULT 0,
    upload_block_until INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL,
    last_seen INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS feature_override (
    user_id INTEGER NOT NULL, feature TEXT NOT NULL, value INTEGER NOT NULL,
    PRIMARY KEY (user_id, feature)
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, owner_id INTEGER NOT NULL, name TEXT NOT NULL,
    ptype TEXT NOT NULL, main_file TEXT NOT NULL, path TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'stopped', pid INTEGER,
    auto_restart INTEGER NOT NULL DEFAULT 1, restarts_hour INTEGER NOT NULL DEFAULT 0,
    restart_window INTEGER NOT NULL DEFAULT 0, started_at INTEGER,
    bot_username TEXT, wd_state TEXT NOT NULL DEFAULT 'ok', wd_warned_at INTEGER,
    wd_stopped_at INTEGER, wd_exempt INTEGER NOT NULL DEFAULT 0,
    last_activity INTEGER NOT NULL DEFAULT 0, log_seen INTEGER NOT NULL DEFAULT 0,
    cpu_seen REAL NOT NULL DEFAULT 0, deps_state TEXT NOT NULL DEFAULT 'none',
    mem_strikes INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS project_env (
    project_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (project_id, key)
);
CREATE TABLE IF NOT EXISTS bans (
    user_id INTEGER PRIMARY KEY, reason TEXT, by_id INTEGER, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS strikes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, kind TEXT,
    detail TEXT, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, user_id INTEGER NOT NULL,
    ref TEXT, payload TEXT, status TEXT NOT NULL DEFAULT 'pending',
    decided_by INTEGER, decided_at INTEGER, created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sites (
    id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER NOT NULL, slug TEXT NOT NULL UNIQUE,
    title TEXT, status TEXT NOT NULL DEFAULT 'empty', size_bytes INTEGER NOT NULL DEFAULT 0,
    hits INTEGER NOT NULL DEFAULT 0, last_hit INTEGER, created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS domains (
    domain TEXT PRIMARY KEY, site_id INTEGER NOT NULL, owner_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, owner_id INTEGER NOT NULL, name TEXT, status TEXT NOT NULL DEFAULT 'queued',
    path TEXT NOT NULL, exit_code INTEGER, timeout INTEGER, mem_mb INTEGER,
    created_at INTEGER NOT NULL, started_at INTEGER, finished_at INTEGER, pid INTEGER, chat_id INTEGER
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, kind TEXT NOT NULL,
    text TEXT, status TEXT NOT NULL DEFAULT 'open', created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, kind TEXT NOT NULL, ref TEXT, msg TEXT
);
CREATE TABLE IF NOT EXISTS admin_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, admin_id INTEGER, action TEXT, detail TEXT
);
CREATE INDEX IF NOT EXISTS ix_projects_owner ON projects(owner_id);
CREATE INDEX IF NOT EXISTS ix_approvals_status ON approvals(status);
CREATE INDEX IF NOT EXISTS ix_strikes_user ON strikes(user_id, created_at);
"""


def ts() -> int:
    return int(time.time())


@contextmanager
def _conn():
    con = sqlite3.connect(str(C.DB_PATH), timeout=30)
    con.row_factory = sqlite3.Row
    try:
        yield con
    finally:
        con.close()


def init():
    with _wlock, _conn() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)
        con.commit()


def q(sql: str, params=(), one: bool = False):
    with _conn() as con:
        cur = con.execute(sql, params)
        rows = cur.fetchall()
    if one:
        return dict(rows[0]) if rows else None
    return [dict(r) for r in rows]


def x(sql: str, params=()) -> int:
    with _wlock, _conn() as con:
        cur = con.execute(sql, params)
        con.commit()
        return cur.lastrowid or 0


# ── ayarlar ──────────────────────────────────────────────────────────────────
_settings_cache: dict = {}


def get(key: str):
    default, typ = C.SETTINGS.get(key, ("", "str"))
    if key in _settings_cache:
        raw = _settings_cache[key]
    else:
        row = q("SELECT value FROM settings WHERE key=?", (key,), one=True)
        raw = row["value"] if row else None
        _settings_cache[key] = raw
    if raw is None:
        return default
    try:
        if typ == "int":
            return int(raw)
        if typ == "bool":
            return 1 if str(raw) in ("1", "true", "True") else 0
    except Exception:
        return default
    return raw


def put(key: str, value):
    x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
      (key, str(value)))
    _settings_cache[key] = str(value)


def raw_get(key: str, default=None):
    row = q("SELECT value FROM settings WHERE key=?", (key,), one=True)
    return row["value"] if row else default


def raw_put(key: str, value):
    put_raw = str(value)
    x("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
      (key, put_raw))
    _settings_cache[key] = put_raw


def raw_del(key: str):
    x("DELETE FROM settings WHERE key=?", (key,))
    _settings_cache.pop(key, None)


def toggle(key: str) -> int:
    new = 0 if get(key) else 1
    put(key, new)
    return new


# ── kullanıcılar ─────────────────────────────────────────────────────────────
def get_user(uid: int):
    return q("SELECT * FROM users WHERE user_id=?", (uid,), one=True)


def ensure_user(uid: int, username=None, first_name=None) -> dict:
    u = get_user(uid)
    if u is None:
        approved = 1 if (uid == C.OWNER_ID or not get("require_approval")) else 0
        x("INSERT INTO users(user_id,username,first_name,plan,approved,created_at,last_seen) "
          "VALUES(?,?,?,?,?,?,?)",
          (uid, username, first_name, C.DEFAULT_PLAN, approved, ts(), ts()))
        if uid == C.OWNER_ID:
            x("UPDATE users SET plan='premium', tos_ok=1, approved=1 WHERE user_id=?", (uid,))
        return get_user(uid)
    if (username or None) != u.get("username") or (first_name or None) != u.get("first_name"):
        x("UPDATE users SET username=?, first_name=? WHERE user_id=?", (username, first_name, uid))
    return u


def user_update(uid: int, **fields):
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    x(f"UPDATE users SET {cols} WHERE user_id=?", (*fields.values(), uid))


def find_user(text: str):
    text = (text or "").strip().lstrip("@")
    if text.isdigit():
        return get_user(int(text))
    return q("SELECT * FROM users WHERE lower(username)=lower(?)", (text,), one=True)


def user_lang(uid: int) -> str:
    u = get_user(uid)
    return (u or {}).get("lang") or "tr"


def effective_plan(u: dict) -> str:
    if u["user_id"] == C.OWNER_ID:
        return "premium"
    exp = u.get("plan_expires")
    if u["plan"] != "free" and exp and exp < ts():
        return "free"
    return u["plan"]


def capacity(u: dict) -> int:
    if u["user_id"] == C.OWNER_ID:
        return 999
    if u.get("capacity_override") is not None:
        return int(u["capacity_override"])
    return int(get(f"cap_{effective_plan(u)}"))


def set_plan(uid: int, plan: str, secs=None):
    """secs=None -> süresiz. free'ye çekilirse süre temizlenir."""
    exp = None if (secs is None or plan == "free") else ts() + int(secs)
    user_update(uid, plan=plan, plan_expires=exp)
    log_event("plan_set", f"{plan} {secs}", str(uid))


# ── özellik bayrakları ───────────────────────────────────────────────────────
def feature_state(u: dict, feat: str):
    """('on'|'off', kaynak) -- kaynak: 'owner'|'global'|'user'|'plan'"""
    if u["user_id"] == C.OWNER_ID:
        return True, "owner"
    if raw_get(f"feat_global_off_{feat}") == "1":
        return False, "global"
    row = q("SELECT value FROM feature_override WHERE user_id=? AND feature=?", (u["user_id"], feat), one=True)
    if row is not None:
        return bool(row["value"]), "user"
    plan = effective_plan(u)
    o = raw_get(f"feat_plan_{plan}_{feat}")
    if o is not None:
        return o == "1", "plan"
    return plan in C.FEATURES.get(feat, set()), "plan"


def has_feature(uid: int, feat: str) -> bool:
    u = get_user(uid)
    if not u:
        return False
    return feature_state(u, feat)[0]


def set_override(uid: int, feat: str, value):
    if value is None:
        x("DELETE FROM feature_override WHERE user_id=? AND feature=?", (uid, feat))
    else:
        x("INSERT INTO feature_override(user_id,feature,value) VALUES(?,?,?) "
          "ON CONFLICT(user_id,feature) DO UPDATE SET value=excluded.value", (uid, feat, 1 if value else 0))


def override_of(uid: int, feat: str):
    row = q("SELECT value FROM feature_override WHERE user_id=? AND feature=?", (uid, feat), one=True)
    return None if row is None else bool(row["value"])


# ── olay / admin günlüğü ─────────────────────────────────────────────────────
def log_event(kind: str, msg: str = "", ref: str = None):
    try:
        x("INSERT INTO events(ts,kind,ref,msg) VALUES(?,?,?,?)", (ts(), kind, ref, (msg or "")[:500]))
    except Exception:
        pass


def log_admin(admin_id: int, action: str, detail: str = ""):
    try:
        x("INSERT INTO admin_log(ts,admin_id,action,detail) VALUES(?,?,?,?)",
          (ts(), admin_id, action, (detail or "")[:500]))
    except Exception:
        pass


# ── ban / strike ─────────────────────────────────────────────────────────────
def is_banned(uid: int) -> bool:
    return q("SELECT 1 AS x FROM bans WHERE user_id=?", (uid,), one=True) is not None


def add_strike(uid: int, kind: str, detail: str = "") -> int:
    x("INSERT INTO strikes(user_id,kind,detail,created_at) VALUES(?,?,?,?)", (uid, kind, detail[:300], ts()))
    return recent_strikes(uid)


def recent_strikes(uid: int, hours: int = 24) -> int:
    return q("SELECT COUNT(*) AS c FROM strikes WHERE user_id=? AND created_at>=?",
             (uid, ts() - hours * 3600), one=True)["c"]


# ── süre ayrıştırma (TR + EN) ────────────────────────────────────────────────
_UNITS = {
    "dk": 60, "dakika": 60, "min": 60, "minute": 60, "minutes": 60, "m": 60,
    "sa": 3600, "saat": 3600, "h": 3600, "hour": 3600, "hours": 3600,
    "gun": 86400, "gün": 86400, "g": 86400, "d": 86400, "day": 86400, "days": 86400,
    "hafta": 604800, "w": 604800, "week": 604800, "weeks": 604800,
    "ay": 2592000, "month": 2592000, "months": 2592000,
    "yil": 31536000, "yıl": 31536000, "y": 31536000, "year": 31536000, "years": 31536000,
}


def parse_duration(text: str):
    """'10 gün', '2 ay', '6h', 'sınırsız' -> saniye (None = süresiz). Hata: ValueError"""
    t = (text or "").strip().lower()
    if t in ("sinirsiz", "sınırsız", "suresiz", "süresiz", "unlimited", "forever", "0"):
        return None
    m = re.fullmatch(r"(\d+)\s*([a-zçğıöşü]+)", t)
    if not m or m.group(2) not in _UNITS:
        raise ValueError("duration")
    return int(m.group(1)) * _UNITS[m.group(2)]


def fmt_ts(t) -> str:
    if not t:
        return "-"
    return time.strftime("%d.%m.%Y %H:%M", time.gmtime(int(t) + C.TZ_OFFSET_HOURS * 3600))


def fmt_ago(t) -> str:
    if not t:
        return "-"
    d = max(0, ts() - int(t))
    if d < 90:
        return f"{d}s"
    if d < 5400:
        return f"{d // 60}dk"
    if d < 172800:
        return f"{d // 3600}sa"
    return f"{d // 86400}g"


def fmt_dur(sec: int) -> str:
    sec = int(sec)
    if sec < 60:
        return f"{sec}s"
    if sec < 3600:
        return f"{sec // 60}dk"
    if sec < 86400:
        return f"{sec // 3600}sa {sec % 3600 // 60}dk"
    return f"{sec // 86400}g {sec % 86400 // 3600}sa"
