"""
KEX SİSTEM V1 -- yapılandırma.
Hassas değerler (BOT_TOKEN gibi) ASLA koda yazılmaz; Railway > Variables kısmından girilir.
"""
import os
from pathlib import Path

VERSION = "1.0.0"
BRAND = "KEX SİSTEM"
DEVELOPER_TAG = os.getenv("DEVELOPER_TAG", "@BY_SADRAZAM")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)).strip())
    except Exception:
        return default


# ── Kimlik bilgileri (Railway Variables) ─────────────────────────────────────
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = _int("OWNER_ID", 0)  # 0 = tanımsız; yoksa bot başlatılmaz

# ── Zorunlu kanal ────────────────────────────────────────────────────────────
# Özel kanalda (t.me/+xxxx) üyelik kontrolü için botun kanalda YÖNETİCİ olması ve
# kanalın sayısal ID'sinin (-100...) bilinmesi gerekir. ID'yi iki şekilde verebilirsin:
#   1) Railway Variables: REQUIRED_CHANNEL_ID=-100xxxxxxxxxx
#   2) Admin Paneli > Zorunlu Kanal > kanaldan bir gönderiyi bota ilet
REQUIRED_CHANNEL_LINK = os.getenv("REQUIRED_CHANNEL_LINK", "https://t.me/+CCJ6lpyYEgkxYmRk")
REQUIRED_CHANNEL_ID = os.getenv("REQUIRED_CHANNEL_ID", "").strip()

# ── Öneri (menüdeki "Öneriler" bölümü) ──────────────────────────────────────
SUGGESTIONS = [
    ("SQL_VEYAT", "https://github.com/ammar517/SQL_VEYAT"),
]

# ── Web / site sistemi ───────────────────────────────────────────────────────
PORT = _int("PORT", 8080)                       # Railway otomatik verir
PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip().rstrip("/")   # örn: https://kex.up.railway.app
SITE_BASE_DOMAIN = os.getenv("SITE_BASE_DOMAIN", "").strip().lower().lstrip(".")  # örn: kexsistem.com
CNAME_TARGET = os.getenv("CNAME_TARGET", "").strip()           # özel alan adları için hedef

# ── Yollar ───────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent


def _pick_data_dir() -> Path:
    env = os.getenv("KEX_DATA_DIR", "").strip()
    if env:
        return Path(env)
    vol = Path("/data")                      # Railway Volume'u buraya bağla
    if vol.exists() and os.access(vol, os.W_OK):
        return vol
    return BASE_DIR / "data"


DATA_DIR = _pick_data_dir()
LOGS_DIR = DATA_DIR / "logs"
PROJECTS_DIR = DATA_DIR / "projects"
SITES_DIR = DATA_DIR / "sites"
JOBS_DIR = DATA_DIR / "jobs"
TEMP_DIR = DATA_DIR / "temp"
BACKUPS_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "kex.db"
for _d in (DATA_DIR, LOGS_DIR, PROJECTS_DIR, SITES_DIR, JOBS_DIR, TEMP_DIR, BACKUPS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ── Zaman ────────────────────────────────────────────────────────────────────
TZ_OFFSET_HOURS = _int("TZ_OFFSET_HOURS", 3)    # Türkiye

# ── Planlar ──────────────────────────────────────────────────────────────────
PLANS = ["free", "statu", "premium"]
DEFAULT_PLAN = "free"
PLAN_ICON = {"free": "🆓", "statu": "⭐", "premium": "💎"}

# ── Özellikler (admin panelinden plan bazında ve kullanıcı bazında açılıp kapanır)
# FEATURES[anahtar] = varsayılan olarak AÇIK olduğu planlar
FEATURES = {
    "hosting":     {"free", "statu", "premium"},
    "files":       {"free", "statu", "premium"},
    "backups":     {"free", "statu", "premium"},
    "autorestart": {"statu", "premium"},
    "envvars":     {"statu", "premium"},
    "gpu":         {"premium"},          # Compute / GPU-benzeri iş motoru
    "sites":       {"premium"},          # Site barındırma
    "domains":     {"premium"},          # Kendi .com adresi
}
FEATURE_ICON = {
    "hosting": "🤖", "files": "📁", "backups": "💾", "autorestart": "♻️",
    "envvars": "🔐", "gpu": "⚡", "sites": "🌐", "domains": "🔗",
}

# ── Ayar tanımları: anahtar -> (varsayılan, tür) ─────────────────────────────
# Hepsi Admin Paneli > Genel Ayarlar'dan değiştirilebilir.
SETTINGS = {
    # arayüz
    "premium_emoji": (1, "bool"),
    "icon_buttons": (0, "bool"),          # deneysel: buton ikonu için premium emoji
    # onay sistemi
    "require_approval": (1, "bool"),      # yeni kullanıcılar admin onayı beklesin
    "approve_free_uploads": (1, "bool"),  # ücretsiz planın tüm yüklemeleri onaya düşsün
    "approve_sites": (1, "bool"),         # siteler yayına girmeden önce onay
    # zorunlu kanal
    "channel_enforce": (1, "bool"),
    "channel_fail_open": (1, "bool"),     # doğrulanamazsa engelleme (admin'e haber verilir)
    # koruma
    "maintenance": (0, "bool"),
    "flood_limit": (12, "int"),           # pencere içinde izin verilen işlem
    "flood_window": (10, "int"),          # saniye
    "flood_mute": (30, "int"),            # saniye (her tekrarda katlanır) -- BAN DEĞİL
    "strike_limit": (3, "int"),           # 24 saatte bu kadar red => yükleme engeli
    "strike_block_hours": (24, "int"),
    "scan_enabled": (1, "bool"),
    # inaktivite
    "wd_enabled": (1, "bool"),
    "wd_idle_hours": (12, "int"),         # kimse kullanmazsa uyar
    "wd_reply_hours": (6, "int"),         # uyarıya cevap gelmezse durdur
    "wd_delete_hours": (24, "int"),       # durdurulduktan sonra aktif edilmezse sil
    "wd_cpu_ms": (300, "int"),            # 5 dk'da bu kadar CPU ms => "aktif" say
    "wd_exempt_premium": (0, "bool"),
    # süreç
    "autorestart_max": (5, "int"),        # saatte en fazla otomatik yeniden başlatma
    # compute
    "compute_workers": (2, "int"),
    # yedek / rapor
    "backup_hours": (6, "int"),
    "report_hour": (9, "int"),
    # ödeme bilgisi (Premium isteği ekranında gösterilir)
    "pay_info": ("", "str"),
    # filigran (her bota eklenen reklam)
    "watermark_enabled": (1, "bool"),      # filigran aktif mi
    "watermark_text": ("VDS BY: @Dewerpool_adminbot", "str"),  # filigran metni
    "watermark_link": ("", "str"),         # filigran linki (opsiyonel)
}
for _p, _cap, _mem, _jt, _jm, _sc, _sm in (
    ("free", 1, 256, 300, 512, 1, 20),
    ("statu", 3, 512, 900, 1024, 2, 50),
    ("premium", 5, 1024, 3600, 2048, 5, 100),
):
    SETTINGS[f"cap_{_p}"] = (_cap, "int")      # aynı anda barındırılabilen bot
    SETTINGS[f"mem_{_p}"] = (_mem, "int")      # bot başına RAM sınırı (MB)
    SETTINGS[f"jobt_{_p}"] = (_jt, "int")      # compute işi süre sınırı (sn)
    SETTINGS[f"jobm_{_p}"] = (_jm, "int")      # compute işi RAM sınırı (MB)
    SETTINGS[f"sites_{_p}"] = (_sc, "int")     # site sayısı
    SETTINGS[f"sitemb_{_p}"] = (_sm, "int")    # site boyutu (MB)

# ── Limitler ─────────────────────────────────────────────────────────────────
MAX_UPLOAD_MB = 19              # Bot API indirme sınırı ~20 MB
MAX_ZIP_TOTAL_MB = 80
MAX_ZIP_FILES = 800
LOG_TAIL_LINES = 40
PAGE_SIZE = 6
UPLOAD_EXT = {".py", ".zip", ".js"}
TEXT_EXT = {".py", ".js", ".txt", ".json", ".md", ".cfg", ".ini", ".env", ".yaml", ".yml",
            ".html", ".css", ".csv", ".log", ".xml", ".sql", ".toml"}
SITE_EXT = {".html", ".htm", ".css", ".js", ".json", ".txt", ".xml", ".ico", ".png", ".jpg",
            ".jpeg", ".gif", ".webp", ".svg", ".woff", ".woff2", ".ttf", ".otf", ".mp4",
            ".webm", ".mp3", ".wav", ".pdf", ".map", ".webmanifest", ".md"}
RESERVED_SLUGS = {"www", "admin", "api", "s", "health", "kex", "static", "mail", "ftp", "root",
                  "panel", "dashboard", "login", "app", "web", "support", "help"}
