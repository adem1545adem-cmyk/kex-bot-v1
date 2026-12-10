"""Merkezi yönlendirme.

  @route("proj")              -> callback_data "proj:<arg>:<arg>"  => fn(call, user, *args)
  @command("start", "menu")   -> "/start"                          => fn(msg, user, *args)
  ask(uid, chat, "soru", fn)  -> kullanıcının sonraki mesajını fn(msg, user, *args)'a yönlendirir

Koruma (ban/flood/kanal/onay/bakım) HER yönlendirmede guard.check ile uygulanır; böylece
tek tek handler'larda unutulma riski olmaz.
"""
import time

from . import config as C
from . import db, guard
from .core import bot, log
from .i18n import t
from .ui import P, answer, btn, kb, send

ROUTES: dict = {}
COMMANDS: dict = {}
PENDING: dict = {}
DEFAULT_DOC = [None]       # fn(msg, user) -- bekleyen girdi yokken gelen dosyalar
DEFAULT_TEXT = [None]      # fn(msg, user)  -- bekleyen girdi yokken gelen düz metin


def route(prefix: str, admin: bool = False, gate: bool = True, allow_banned: bool = False):
    def deco(fn):
        ROUTES[prefix] = (fn, admin, gate, allow_banned)
        return fn
    return deco


def command(*names, admin: bool = False, gate: bool = True, allow_banned: bool = False):
    def deco(fn):
        for n in names:
            COMMANDS[n] = (fn, admin, gate, allow_banned)
        return fn
    return deco


def ask(uid: int, chat_id: int, prompt: str, fn, *args, accept: str = "text",
        back: str = "menu:home", allow_banned: bool = False, markup=None):
    """accept: 'text' | 'file' | 'any'"""
    PENDING[uid] = {"fn": fn, "args": args, "exp": time.time() + 900, "accept": accept,
                    "allow_banned": allow_banned}
    m = markup or kb([btn(f"{P('no')} {t(uid, 'cancel')}", "x:cancel:" + back.replace(":", "|"))])
    send(chat_id, prompt, m)


def clear_pending(uid: int):
    PENDING.pop(uid, None)


@route("x", gate=False, allow_banned=True)
def _cancel(call, u, what="", back="menu|home"):
    clear_pending(u["user_id"])
    answer(call, t(u["user_id"], "cancelled"))
    data = back.replace("|", ":")
    call.data = data
    dispatch_cb(call)


# ── dispatcher ───────────────────────────────────────────────────────────────
def dispatch_cb(call):
    data = call.data or ""
    prefix, _, rest = data.partition(":")
    r = ROUTES.get(prefix)
    if not r:
        answer(call)
        return
    fn, admin, gate, allow_banned = r
    u = guard.check(call, gate=gate, admin=admin, allow_banned=allow_banned)
    if u is None:
        return
    args = rest.split(":") if rest else []
    try:
        fn(call, u, *args)
    except Exception as e:
        log.error("callback hatası %s: %s", data, e, exc_info=True)
        answer(call, t(u["user_id"], "error_generic"), True)


@bot.callback_query_handler(func=lambda c: True)
def _on_callback(call):
    dispatch_cb(call)


@bot.message_handler(content_types=["text", "document", "photo", "video", "audio", "voice", "sticker"])
def _on_message(m):
    if getattr(m.chat, "type", "private") != "private":
        return
    text = (m.text or "").strip()
    uid = m.from_user.id

    if text.startswith("/"):
        parts = text.split()
        cmd = parts[0][1:].split("@")[0].lower()
        c = COMMANDS.get(cmd) or COMMANDS.get("start")     # bilinmeyen komut -> ana menü
        return _run_cmd(c, m, parts[1:] if cmd in COMMANDS else [])

    p = PENDING.get(uid)
    if p and p["exp"] < time.time():
        PENDING.pop(uid, None)
        p = None
    if p:
        kind = "file" if m.content_type == "document" else "text"
        if p["accept"] == "any" or p["accept"] == kind:
            u = guard.check(m, gate=True, allow_banned=p["allow_banned"])
            if u is None:
                return
            PENDING.pop(uid, None)
            try:
                p["fn"](m, u, *p["args"])
            except Exception as e:
                log.error("bekleyen girdi hatası: %s", e, exc_info=True)
                send(uid, t(uid, "error_generic"))
            return
        else:
            u = db.get_user(uid)
            send(uid, t(uid, "expect_" + p["accept"]))
            return

    if m.content_type == "document" and DEFAULT_DOC[0]:
        u = guard.check(m)
        if u:
            try:
                DEFAULT_DOC[0](m, u)
            except Exception as e:
                log.error("dosya hatası: %s", e, exc_info=True)
                send(uid, t(uid, "error_generic"))
        return
    u = guard.check(m)
    if u and DEFAULT_TEXT[0]:
        DEFAULT_TEXT[0](m, u)


def _run_cmd(c, m, args):
    fn, admin, gate, allow_banned = c
    u = guard.check(m, gate=gate, admin=admin, allow_banned=allow_banned)
    if u is None:
        return
    try:
        fn(m, u, *args)
    except Exception as e:
        log.error("komut hatası: %s", e, exc_info=True)
        send(m.from_user.id, t(m.from_user.id, "error_generic"))
