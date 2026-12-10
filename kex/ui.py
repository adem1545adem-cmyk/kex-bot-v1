"""Arayüz yardımcıları.

Premium emoji sistemi
---------------------
Her görsel "slot" (home, bot, run...) için bir normal emoji vardır. Admin Paneli >
Emoji Ayarları'ndan slotlara premium (özel) emoji ID'si bağlanabilir: admin bota premium
emoji gönderir, bot ID'yi okur ve kaydeder. Mesajlarda <tg-emoji> olarak kullanılır.
Telegram botun özel emoji kullanmasına izin vermezse (ör. sahip Premium değil / Fragment
kullanıcı adı yok) mesaj OTOMATİK olarak normal emojiyle yeniden gönderilir -- hiçbir
ekran bozulmaz.
"""
import html
import inspect
import re
import time

import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException

from . import config as C
from . import db
from .core import bot, log
from .i18n import t

# slot -> normal emoji
SLOTS = {
    "home": "🏠", "back": "⬅️", "bot": "🤖", "run": "▶️", "stop": "⏹", "restart": "🔄",
    "logs": "📜", "files": "📁", "backup": "💾", "env": "🔐", "trash": "🗑", "warn": "⚠️",
    "ok": "✅", "no": "❌", "lock": "🔒", "gpu": "⚡", "site": "🌐", "domain": "🔗",
    "plan": "💎", "user": "👤", "admin": "🛠", "shield": "🛡", "bell": "🔔", "clock": "⏱",
    "chart": "📊", "gift": "🎁", "support": "🛟", "settings": "⚙️", "crown": "👑",
    "rocket": "🚀", "info": "ℹ️", "pin": "📌", "star": "⭐", "job": "🧮", "mail": "📢",
    "upload": "➕", "green": "🟢", "red": "🔴", "yellow": "🟡", "blue": "🔵", "hourglass": "⏳",
}
_CE_RE = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>', re.S)
_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")


def h(v) -> str:
    return html.escape(str(v if v is not None else ""), quote=False)


def E(slot: str) -> str:
    """Mesaj metni için emoji (premium varsa <tg-emoji>, yoksa normal)."""
    base = SLOTS.get(slot, "▫️")
    if db.get("premium_emoji"):
        cid = db.raw_get(f"emoji_{slot}")
        if cid and cid.isdigit():
            return f'<tg-emoji emoji-id="{cid}">{base}</tg-emoji>'
    return base


def P(slot: str) -> str:
    """Buton metni için düz emoji."""
    return SLOTS.get(slot, "▫️")


def strip_ce(text: str) -> str:
    return _CE_RE.sub(r"\1", text)


def strip_tags(text: str) -> str:
    return html.unescape(_TAG_RE.sub("", strip_ce(text)))


# ── butonlar ─────────────────────────────────────────────────────────────────
_ICON_OK = "icon_custom_emoji_id" in inspect.signature(types.InlineKeyboardButton.__init__).parameters


def btn(text: str, data: str, icon: str = None) -> types.InlineKeyboardButton:
    if len(data.encode()) > 64:
        log.warning("callback_data çok uzun: %s", data)
        data = data[:60]
    if icon and _ICON_OK and db.get("icon_buttons"):
        cid = db.raw_get(f"emoji_{icon}")
        if cid and cid.isdigit():
            try:
                return types.InlineKeyboardButton(text, callback_data=data, icon_custom_emoji_id=cid)
            except Exception:
                pass
    return types.InlineKeyboardButton(text, callback_data=data)


def ubtn(text: str, url: str) -> types.InlineKeyboardButton:
    return types.InlineKeyboardButton(text, url=url)


def kb(*rows) -> types.InlineKeyboardMarkup:
    """kb([btn,btn],[btn]) -> klavye. Boş satırlar atlanır."""
    m = types.InlineKeyboardMarkup()
    for r in rows:
        if r:
            m.row(*r)
    return m


def nav(uid, back: str = None, home: bool = True):
    row = []
    if back:
        row.append(btn(f"{P('back')} {t(uid, 'back')}", back))
    if home:
        row.append(btn(f"{P('home')} {t(uid, 'home')}", "menu:home"))
    return row


def head(uid, *parts) -> str:
    """Breadcrumb başlığı: 🏠 Ana Menü › 🤖 Botlarım › ..."""
    trail = " › ".join(parts) if parts else ""
    return f"{E('home')} <b>{h(t(uid, 'home'))}</b>" + (f" › {trail}" if trail else "") + "\n━━━━━━━━━━━━━━━━━━\n"


def clip(text: str, n: int = 4000) -> str:
    return text if len(text) <= n else text[: n - 20] + "\n…"


# ── güvenli gönderim ─────────────────────────────────────────────────────────
def _has_icons(markup) -> bool:
    try:
        return any(getattr(b, "icon_custom_emoji_id", None) for row in markup.keyboard for b in row)
    except Exception:
        return False


def _drop_icons(markup):
    try:
        for row in markup.keyboard:
            for b in row:
                if getattr(b, "icon_custom_emoji_id", None):
                    b.icon_custom_emoji_id = None
    except Exception:
        pass
    return markup


def _desc(e) -> str:
    return str(getattr(e, "description", "") or e).lower()


def _call(fn, text, markup, **kw):
    """Hata yönetimi: 429 bekle, özel emoji/ikon reddi -> normal emoji, HTML hatası -> düz metin."""
    text = clip(text)
    for attempt in range(4):
        try:
            return fn(text, markup, **kw)
        except ApiTelegramException as e:
            d = _desc(e)
            code = getattr(e, "error_code", 0)
            if "message is not modified" in d:
                return None
            if code == 429:
                wait = 2
                try:
                    wait = int(re.search(r"retry after (\d+)", d).group(1)) + 1
                except Exception:
                    pass
                time.sleep(min(wait, 15))
                continue
            if code == 400:
                if markup is not None and _has_icons(markup):
                    markup = _drop_icons(markup)
                    continue
                if "tg-emoji" in text:
                    text = strip_ce(text)
                    continue
                if "parse entities" in d or "can't parse" in d:
                    text = strip_tags(text)
                    kw = dict(kw, parse_mode=None)
                    continue
            raise
    return None


def send(chat_id, text, markup=None, **kw):
    def fn(tx, mk, **k):
        return bot.send_message(chat_id, tx, reply_markup=mk, **k)
    try:
        return _call(fn, text, markup, **kw)
    except ApiTelegramException as e:
        log.warning("send hata (%s): %s", chat_id, _desc(e)[:120])
    except Exception as e:  # ağ hatası vb.
        log.warning("send istisna (%s): %s", chat_id, e)
    return None


def edit(chat_id, message_id, text, markup=None):
    def fn(tx, mk, **k):
        return bot.edit_message_text(tx, chat_id, message_id, reply_markup=mk, **k)
    try:
        return _call(fn, text, markup)
    except ApiTelegramException as e:
        d = _desc(e)
        if "message to edit not found" in d or "there is no text" in d or "can't be edited" in d:
            return send(chat_id, text, markup)
        log.warning("edit hata: %s", d[:120])
    except Exception as e:
        log.warning("edit istisna: %s", e)
    return None


def render(ev, text, markup=None):
    """Callback ise mesajı düzenler, değilse yeni mesaj gönderir."""
    if hasattr(ev, "data") and getattr(ev, "message", None):
        return edit(ev.message.chat.id, ev.message.message_id, text, markup)
    chat = ev.chat.id if hasattr(ev, "chat") else ev.message.chat.id
    return send(chat, text, markup)


def answer(call, text=None, alert=False):
    try:
        bot.answer_callback_query(call.id, text, show_alert=alert)
    except Exception:
        pass


def chat_of(ev) -> int:
    if hasattr(ev, "data") and getattr(ev, "message", None):
        return ev.message.chat.id
    return ev.chat.id


def send_doc(chat_id, path, caption: str = ""):
    try:
        with open(path, "rb") as f:
            return bot.send_document(chat_id, f, caption=clip(caption, 1000))
    except ApiTelegramException as e:
        if getattr(e, "error_code", 0) == 400 and "parse" in _desc(e):
            with open(path, "rb") as f:
                return bot.send_document(chat_id, f, caption=strip_tags(caption)[:1000], parse_mode=None)
        log.warning("send_doc hata: %s", _desc(e)[:120])
    except Exception as e:
        log.warning("send_doc istisna: %s", e)
    return None


def bar(pct: float, n: int = 10) -> str:
    pct = max(0, min(100, pct))
    f = round(pct / 100 * n)
    return "█" * f + "░" * (n - f)


def human_size(b: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024 or u == "GB":
            return f"{b:.0f} {u}" if u == "B" else f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} GB"
