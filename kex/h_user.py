"""Kullanıcı tarafı: /start, ana menü, dil, ToS, kanal doğrulama, plan, öneriler, destek."""
from . import approvals, db, guard
from . import config as C
from .core import bot, log
from .i18n import t
from .router import ask, command, route
from .ui import E, P, answer, btn, h, head, kb, nav, render, send, ubtn, chat_of


# ══════════════════════════════════════════════════════════════════════════════
# Ana menü
# ══════════════════════════════════════════════════════════════════════════════
def _lock(uid: int, feat: str) -> str:
    return "" if db.has_feature(uid, feat) else "🔒 "


def home_text(u: dict) -> str:
    uid = u["user_id"]
    plan = db.effective_plan(u)
    projs = db.q("SELECT status FROM projects WHERE owner_id=?", (uid,))
    run = sum(1 for p in projs if p["status"] == "running")
    cap = db.capacity(u)
    exp = ""
    if plan != "free" and u.get("plan_expires") and uid != C.OWNER_ID:
        exp = f" • ⏳ {db.fmt_ts(u['plan_expires'])}"
    # Reklam/filigran metni
    ad = ""
    if db.get("watermark_enabled"):
        ad_text = db.get("watermark_text") or "⚡ KEX SİSTEM ile yapıldı"
        ad_link = db.get("watermark_link") or ""
        if ad_link:
            ad = f"\n\n💧 <a href=\"{h(ad_link)}\">{h(ad_text)}</a>"
        else:
            ad = f"\n\n💧 {h(ad_text)}"
    return (f"{E('rocket')} <b>{C.BRAND}</b> <code>v{C.VERSION}</code>\n━━━━━━━━━━━━━━━━━━\n"
            f"{E('user')} {h(u.get('first_name') or '')}  •  {C.PLAN_ICON[plan]} <b>{t(uid, 'plan_' + plan)}</b>{exp}\n"
            f"{E('bot')} {t(uid, 'my_bots')}: <b>{len(projs)}</b>/{cap if cap < 900 else '∞'} • {E('green')} {run}"
            f"{ad}\n\n{t(uid, 'pick_section')}")


def home_kb(u: dict):
    uid = u["user_id"]
    rows = [
        [btn(f"{P('bot')} {t(uid, 'my_bots')}", "pr:list:0"), btn(f"{P('upload')} {t(uid, 'upload_bot')}", "up:info")],
        [btn(f"{_lock(uid, 'gpu')}{P('gpu')} {t(uid, 'compute')}", "gpu:home"),
         btn(f"{_lock(uid, 'sites')}{P('site')} {t(uid, 'my_sites')}", "st:home")],
        [btn(f"{P('plan')} {t(uid, 'plan_features')}", "plan:home"), btn(f"{P('user')} {t(uid, 'account')}", "acc:home")],
        [btn(f"{P('gift')} {t(uid, 'suggestions')}", "sug:home"), btn(f"{P('support')} {t(uid, 'support')}", "sup:home")],
        [btn(f"{P('settings')} {t(uid, 'settings')}", "set:home"), btn(f"{P('info')} {t(uid, 'help')}", "help:home")],
    ]
    if uid == C.OWNER_ID:
        n = approvals.count_pending()
        rows.append([btn(f"{P('admin')} {t(uid, 'admin_panel')}" + (f" ({n})" if n else ""), "adm:home")])
    return kb(*rows)


def show_home(ev, u: dict):
    render(ev, home_text(u), home_kb(u))


def after_gate(ev, uid: int):
    """Bir kapı adımı bittikten sonra: sıradaki adımı göster, yoksa ana menü."""
    u = db.get_user(uid)
    if guard.next_gate(ev, u):
        return
    show_home(ev, u)


@command("start", "menu")
def cmd_start(m, u, *a):
    show_home(m, u)


@route("menu")
def cb_menu(call, u, what="home"):
    answer(call)
    show_home(call, u)


@command("id")
def cmd_id(m, u, *a):
    send(m.chat.id, f"🆔 <code>{u['user_id']}</code>")


@command("cancel", gate=False, allow_banned=True)
def cmd_cancel(m, u, *a):
    from .router import clear_pending
    clear_pending(u["user_id"])
    send(m.chat.id, t(u["user_id"], "cancelled"))


# ══════════════════════════════════════════════════════════════════════════════
# Dil / ToS / kanal
# ══════════════════════════════════════════════════════════════════════════════
@command("lang", gate=False, allow_banned=True)
def cmd_lang(m, u, *a):
    guard.screen_language(m)


@route("lang", gate=False, allow_banned=True)
def cb_lang(call, u, act="pick", code="tr", first="0"):
    uid = u["user_id"]
    if act == "pick":
        answer(call)
        guard.screen_language(call)
        return
    if code not in ("tr", "en"):
        return answer(call)
    db.user_update(uid, lang=code)
    answer(call, t(uid, "lang_saved"))
    if first == "1":
        after_gate(call, uid)
    else:
        show_settings(call, db.get_user(uid))


@route("tos", gate=False, allow_banned=True)
def cb_tos(call, u, act="ok"):
    db.user_update(u["user_id"], tos_ok=1)
    answer(call, "✅")
    after_gate(call, u["user_id"])


@route("chk", gate=False)
def cb_check_join(call, u, act="join"):
    uid = u["user_id"]
    guard.channel_clear(uid)
    st = guard.channel_status(uid)
    if st == "missing":
        return answer(call, t(uid, "chan_not_yet"), True)
    if st == "unverifiable":
        db.raw_put(f"chan_ack:{uid}", "1")
    answer(call, t(uid, "chan_ok"))
    after_gate(call, uid)


# ══════════════════════════════════════════════════════════════════════════════
# Hesap / plan
# ══════════════════════════════════════════════════════════════════════════════
def _features_block(u: dict) -> str:
    uid = u["user_id"]
    lines = []
    for f in C.FEATURES:
        on, src = db.feature_state(u, f)
        tag = {"user": " ✳️", "global": " 🚧"}.get(src, "")
        lines.append(f"{'✅' if on else '🔒'} {C.FEATURE_ICON[f]} {t(uid, 'feat_' + f)}{tag}")
    return "\n".join(lines)


@route("acc")
def cb_account(call, u, act="home"):
    uid = u["user_id"]
    answer(call)
    plan = db.effective_plan(u)
    projs = db.q("SELECT COUNT(*) AS c FROM projects WHERE owner_id=?", (uid,), one=True)["c"]
    sites = db.q("SELECT COUNT(*) AS c FROM sites WHERE owner_id=?", (uid,), one=True)["c"]
    jobs = db.q("SELECT COUNT(*) AS c FROM jobs WHERE owner_id=?", (uid,), one=True)["c"]
    cap = db.capacity(u)
    txt = (head(uid, f"{E('user')} {h(t(uid, 'account'))}") +
           f"🆔 <code>{uid}</code>\n{E('user')} @{h(u.get('username') or '-')}\n"
           f"{C.PLAN_ICON[plan]} {t(uid, 'plan')}: <b>{t(uid, 'plan_' + plan)}</b>\n"
           f"⏳ {t(uid, 'expires')}: {db.fmt_ts(u['plan_expires']) if u.get('plan_expires') and plan != 'free' else '∞'}\n"
           f"{E('bot')} {t(uid, 'my_bots')}: {projs}/{cap if cap < 900 else '∞'}\n"
           f"{E('site')} {t(uid, 'my_sites')}: {sites} • {E('gpu')} {t(uid, 'jobs')}: {jobs}\n"
           f"📅 {t(uid, 'joined')}: {db.fmt_ts(u['created_at'])}\n"
           f"{E('shield')} {t(uid, 'strikes_24h')}: {db.recent_strikes(uid)}")
    render(call, txt, kb(nav(uid)))


@route("plan")
def cb_plan(call, u, act="home", arg=""):
    uid = u["user_id"]
    plan = db.effective_plan(u)
    if act == "req":
        answer(call)
        pend = db.q("SELECT 1 AS x FROM approvals WHERE kind='premium' AND user_id=? AND status='pending'", (uid,), one=True)
        if pend:
            return answer(call, t(uid, "premium_already"), True)
        approvals.create("premium", uid, "premium", {"plan": "premium", "days": 30, "name": "Premium 30d"})
        render(call, head(uid, f"{E('plan')} {h(t(uid, 'plan_features'))}") + f"{E('ok')} {t(uid, 'premium_sent')}",
               kb(nav(uid, "plan:home")))
        return
    answer(call)
    info = db.get("pay_info")
    txt = (head(uid, f"{E('plan')} {h(t(uid, 'plan_features'))}") +
           f"{C.PLAN_ICON[plan]} <b>{t(uid, 'plan_' + plan)}</b>"
           + (f" • ⏳ {db.fmt_ts(u['plan_expires'])}" if u.get("plan_expires") and plan != "free" else "")
           + f"\n\n<b>{t(uid, 'features')}</b>\n{_features_block(u)}\n\n"
           f"<i>✳️ {t(uid, 'feat_legend_user')}  🚧 {t(uid, 'feat_legend_global')}</i>")
    if plan != "premium":
        txt += f"\n\n{E('plan')} {t(uid, 'premium_pitch')}" + (f"\n\n<b>{t(uid, 'pay_info')}</b>\n{h(info)}" if info else "")
    rows = []
    if plan != "premium":
        rows.append([btn(f"{P('plan')} {t(uid, 'premium_request')}", "plan:req")])
    rows.append(nav(uid))
    render(call, txt, kb(*rows))


def _premium_ok(row, pl):
    secs = int(pl.get("days", 30)) * 86400
    db.set_plan(row["user_id"], pl.get("plan", "premium"), secs)
    send(row["user_id"], f"{E('plan')} " + t(row["user_id"], "premium_granted", d=pl.get("days", 30)),
         kb([btn(f"{P('home')} {t(row['user_id'], 'home')}", "menu:home")]))
    return "Premium verildi."


def _premium_no(row, pl):
    send(row["user_id"], f"{E('no')} " + t(row["user_id"], "premium_denied"))


approvals.ON_OK["premium"], approvals.ON_NO["premium"] = _premium_ok, _premium_no


# ══════════════════════════════════════════════════════════════════════════════
# Öneriler / yardım / ayarlar
# ══════════════════════════════════════════════════════════════════════════════
@route("sug")
def cb_suggestions(call, u, act="home"):
    uid = u["user_id"]
    answer(call)
    rows = [[ubtn(f"⬇️ {name}", url)] for name, url in C.SUGGESTIONS]
    if guard.channel_link():
        rows.append([ubtn(f"{P('mail')} {t(uid, 'our_channel')}", guard.channel_link())])
    rows.append(nav(uid))
    render(call, head(uid, f"{E('gift')} {h(t(uid, 'suggestions'))}") + t(uid, "sug_text"), kb(*rows))


@route("help")
def cb_help(call, u, act="home"):
    uid = u["user_id"]
    answer(call)
    render(call, head(uid, f"{E('info')} {h(t(uid, 'help'))}") + t(uid, "help_text", dev=h(C.DEVELOPER_TAG)), kb(nav(uid)))


@command("help")
def cmd_help(m, u, *a):
    uid = u["user_id"]
    send(m.chat.id, head(uid, f"{E('info')} {h(t(uid, 'help'))}") + t(uid, "help_text", dev=h(C.DEVELOPER_TAG)),
         kb(nav(uid)))


def show_settings(ev, u):
    uid = u["user_id"]
    cur = "🇹🇷 Türkçe" if (u.get("lang") or "tr") == "tr" else "🇬🇧 English"
    render(ev, head(uid, f"{E('settings')} {h(t(uid, 'settings'))}") + f"🌐 {t(uid, 'language')}: <b>{cur}</b>",
           kb([btn("🇹🇷 Türkçe", "lang:set:tr:0"), btn("🇬🇧 English", "lang:set:en:0")], nav(uid)))


@route("set")
def cb_settings(call, u, act="home"):
    answer(call)
    show_settings(call, u)


# ══════════════════════════════════════════════════════════════════════════════
# Destek / itiraz
# ══════════════════════════════════════════════════════════════════════════════
@route("sup", allow_banned=True, gate=False)
def cb_support(call, u, act="home", kind="support"):
    uid = u["user_id"]
    answer(call)
    if act == "home":
        render(call, head(uid, f"{E('support')} {h(t(uid, 'support'))}") + t(uid, "support_text"),
               kb([btn(f"✉️ {t(uid, 'ticket_new')}", "sup:new:support"),
                   btn(f"{P('warn')} {t(uid, 'complaint')}", "sup:new:complaint")], nav(uid)))
        return
    ask(uid, chat_of(call), f"{E('support')} {t(uid, 'ticket_ask_' + kind)}", _save_ticket, kind, allow_banned=True)


@command("support", "destek", allow_banned=True)
def cmd_support(m, u, *a):
    ask(u["user_id"], m.chat.id, f"{E('support')} {t(u['user_id'], 'ticket_ask_support')}", _save_ticket, "support",
        allow_banned=True)


def _save_ticket(m, u, kind):
    uid = u["user_id"]
    text = (m.text or "").strip()
    if not text:
        return send(uid, t(uid, "expect_text"))
    tid = db.x("INSERT INTO tickets(user_id,kind,text,created_at) VALUES(?,?,?,?)", (uid, kind, text[:1500], db.ts()))
    send(uid, f"{E('ok')} " + t(uid, "ticket_saved", n=tid))
    send(C.OWNER_ID, f"🎟 <b>#{tid} — {h(kind).upper()}</b>\n👤 <code>{uid}</code> @{h(u.get('username') or '-')}\n\n{h(text)}",
         kb([btn("↩️ Yanıtla", f"tk:reply:{tid}"), btn("✅ Kapat", f"tk:close:{tid}")]))
