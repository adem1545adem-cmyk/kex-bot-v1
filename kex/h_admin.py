"""Admin paneli (yalnızca OWNER_ID). Metinler Türkçe sabittir."""
import threading
import time

from . import approvals, backup, compute, db, guard, procs, sites
from . import config as C
from .core import bot, log
from .i18n import set_label, t
from .router import ask, route
from .ui import (SLOTS, E, P, answer, btn, chat_of, h, head, human_size, kb, nav, render, send, send_doc)

BACK = "adm:home"
GROUPS = {
    "prot": ("🛡 Koruma", ["maintenance", "scan_enabled", "flood_limit", "flood_window", "flood_mute", "strike_limit", "strike_block_hours"]),
    "appr": ("✅ Onay sistemi", ["require_approval", "approve_free_uploads", "approve_sites"]),
    "wd": ("⏱ İnaktivite", ["wd_enabled", "wd_idle_hours", "wd_reply_hours", "wd_delete_hours", "wd_cpu_ms", "wd_exempt_premium"]),
    "lim": ("📏 Plan limitleri", [f"{k}_{p}" for p in C.PLANS for k in ("cap", "mem")] + ["autorestart_max"]),
    "cmp": ("⚡ Compute & Site limitleri", ["compute_workers"] + [f"{k}_{p}" for p in C.PLANS for k in ("jobt", "jobm", "sites", "sitemb")]),
    "sys": ("🧰 Sistem", ["backup_hours", "report_hour", "pay_info"]),
    "wm": ("💧 Filigran", ["watermark_enabled", "watermark_text", "watermark_link"]),
}


def _hd(*parts):
    return head(C.OWNER_ID, *parts)


def _val(key):
    v = db.get(key)
    typ = C.SETTINGS[key][1]
    if typ == "bool":
        return "✅ AÇIK" if v else "❌ KAPALI"
    if typ == "str":
        return (v[:30] + "…") if len(str(v)) > 30 else (v or "-")
    return str(v)


# ══════════════════════════════════════════════════════════════════════════════
# Ana panel
# ══════════════════════════════════════════════════════════════════════════════
@route("adm", admin=True)
def cb_adm(call, u, act="home", a="", b="", c=""):
    fn = _PAGES.get(act)
    if not fn:
        return answer(call)
    fn(call, u, a, b, c)


def p_home(call, u, *_):
    answer(call)
    n = approvals.count_pending()
    tk = db.q("SELECT COUNT(*) AS c FROM tickets WHERE status='open'", one=True)["c"]
    txt = _hd(f"{E('admin')} Admin Paneli") + backup.stats_text()
    rows = [
        [btn(f"✅ Onaylar ({n})", "adm:appr"), btn("👥 Kullanıcılar", "adm:users:0")],
        [btn("🎛 Özellikler", "adm:feat"), btn("🤖 Botlar", "adm:bots:0")],
        [btn("🌐 Siteler", "adm:sites"), btn("⚡ Compute", "adm:jobs")],
        [btn("🛡 Koruma", "adm:sg:prot"), btn("⏱ İnaktivite", "adm:sg:wd")],
        [btn("✅ Onay ayarları", "adm:sg:appr"), btn("📏 Limitler", "adm:sg:lim")],
        [btn("⚡ Compute/Site ayar", "adm:sg:cmp"), btn("🧰 Sistem", "adm:sg:sys")],
        [btn("📣 Zorunlu Kanal", "adm:chan"), btn("🎨 Emoji", "adm:emoji:0")],
        [btn("📢 Duyuru", "adm:bc"), btn(f"🎟 Destek ({tk})", "tk:list")],
        [btn("📊 Sağlık", "adm:health"), btn("💾 Yedek al", "adm:bk")],
        [btn("💧 Filigran", "adm:sg:wm"), btn("📜 Kayıtlar", "adm:logs")],
        nav(C.OWNER_ID, None),
    ]
    render(call, txt, kb(*rows))


# ══════════════════════════════════════════════════════════════════════════════
# Onaylar
# ══════════════════════════════════════════════════════════════════════════════
def p_appr(call, u, *_):
    answer(call)
    rows_p = approvals.pending()
    txt = _hd(f"{E('admin')} Panel", "✅ Onaylar") + (f"Bekleyen: <b>{len(rows_p)}</b>" if rows_p else "Bekleyen onay yok. 🎉")
    rows = []
    for r in rows_p[:10]:
        uu = db.get_user(r["user_id"]) or {}
        rows.append([btn(f"#{r['id']} {approvals.KIND_ICON.get(r['kind'], '')} {r['kind']} • @{uu.get('username') or r['user_id']}", f"ap:show:{r['id']}")])
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, txt, kb(*rows))


@route("ap", admin=True)
def cb_ap(call, u, act="show", aid="0"):
    aid = int(aid)
    row = db.q("SELECT * FROM approvals WHERE id=?", (aid,), one=True)
    if not row:
        return answer(call, "Kayıt yok", True)
    if act == "show":
        answer(call)
        return render(call, approvals.describe(row) + f"\n📌 Durum: {row['status']}",
                      approvals.admin_keyboard(row) if row["status"] == "pending" else kb(nav(C.OWNER_ID, "adm:appr")))
    if act == "file":
        fn = approvals.FILE_OF.get(row["kind"])
        z = fn(row) if fn else None
        if not z:
            return answer(call, "Dosya bulunamadı", True)
        answer(call, "📥")
        send_doc(call.message.chat.id, z, f"📥 Onay #{aid} — inceleme dosyası")
        try:
            z.unlink()
        except Exception:
            pass
        return
    ok, msg = approvals.decide(aid, act == "ok", u["user_id"])
    answer(call, "✅" if ok else "⚠️")
    render(call, approvals.describe(row) + f"\n\n{'✅' if act == 'ok' and ok else '❌' if ok else '⚠️'} {h(msg)}",
           kb([btn("✅ Onaylar", "adm:appr")], nav(C.OWNER_ID, BACK)))


# ══════════════════════════════════════════════════════════════════════════════
# Kullanıcılar
# ══════════════════════════════════════════════════════════════════════════════
def p_users(call, u, page="0", *_):
    answer(call)
    page = int(page or 0)
    total = db.q("SELECT COUNT(*) AS c FROM users", one=True)["c"]
    rows_u = db.q("SELECT * FROM users ORDER BY last_seen DESC LIMIT 8 OFFSET ?", (page * 8,))
    rows = [[btn(f"{C.PLAN_ICON[db.effective_plan(x)]} {x['username'] and '@' + x['username'] or x['user_id']}"
                 f"{' 🚫' if db.is_banned(x['user_id']) else ''} • {db.fmt_ago(x['last_seen'])}", f"adm:u:{x['user_id']}")] for x in rows_u]
    navr = []
    if page > 0:
        navr.append(btn("◀️", f"adm:users:{page - 1}"))
    if (page + 1) * 8 < total:
        navr.append(btn("▶️", f"adm:users:{page + 1}"))
    rows.append(navr)
    rows.append([btn("🔎 ID / @kullanıcı ara", "adm:usearch")])
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, _hd(f"{E('admin')} Panel", "👥 Kullanıcılar") + f"Toplam: <b>{total}</b>", kb(*rows))


def p_usearch(call, u, *_):
    answer(call)
    ask(C.OWNER_ID, chat_of(call), "🔎 Kullanıcı ID'si veya @kullanıcıadı yaz:", _usearch_got, back="adm:users:0")


def _usearch_got(m, u):
    x = db.find_user(m.text or "")
    if not x:
        return send(m.chat.id, "❌ Bulunamadı.", kb([btn("👥 Kullanıcılar", "adm:users:0")]))
    _user_card(m, x["user_id"])


def _user_card(ev, uid, note=""):
    x = db.get_user(uid)
    if not x:
        return render(ev, "Kullanıcı yok.", kb(nav(C.OWNER_ID, "adm:users:0")))
    plan = db.effective_plan(x)
    banned = db.is_banned(uid)
    n_p = db.q("SELECT COUNT(*) AS c FROM projects WHERE owner_id=?", (uid,), one=True)["c"]
    ov = db.q("SELECT feature,value FROM feature_override WHERE user_id=?", (uid,))
    cap = db.capacity(x)
    txt = (_hd(f"{E('admin')} Panel", "👤 Kullanıcı") + (f"{note}\n\n" if note else "") +
           f"🆔 <code>{uid}</code> @{h(x.get('username') or '-')} {h(x.get('first_name') or '')}\n"
           f"{C.PLAN_ICON[plan]} Plan: <b>{plan}</b> • ⏳ {db.fmt_ts(x['plan_expires']) if x.get('plan_expires') and plan != 'free' else '∞'}\n"
           f"🤖 Bot: {n_p}/{cap if cap < 900 else '∞'}" + (" (özel)" if x.get("capacity_override") is not None else "") + "\n"
           f"🌐 Dil: {x.get('lang') or '-'} • ToS: {'✅' if x['tos_ok'] else '❌'} • Onay: {'✅' if x['approved'] else '⏳'}\n"
           f"⚠️ Strike(24s): {db.recent_strikes(uid)} • 🔇 {('sessiz ' + db.fmt_dur(x['muted_until'] - db.ts())) if x['muted_until'] > db.ts() else '-'} • "
           f"📤 {('yükleme kapalı ' + db.fmt_dur(x['upload_block_until'] - db.ts())) if x['upload_block_until'] > db.ts() else 'açık'}\n"
           f"🕒 Son görülme: {db.fmt_ago(x['last_seen'])}\n"
           f"🎛 Özel özellik: {', '.join(('✅' if o['value'] else '❌') + o['feature'] for o in ov) or '-'}"
           + ("\n🚫 <b>BANLI</b>" if banned else ""))
    rows = [
        [btn("💎 Plan", f"adm:plan:{uid}"), btn("🎛 Özellikler", f"adm:fuser:{uid}")],
        [btn("📦 Kapasite", f"adm:cap:{uid}"), btn("✉️ Mesaj", f"adm:msg:{uid}")],
        [btn("✅ Ban kaldır" if banned else "🚫 Banla", f"adm:unban:{uid}" if banned else f"adm:ban:{uid}"),
         btn("🧹 Strike/kilit sıfırla", f"adm:clr:{uid}")],
        [btn("🤖 Botları", f"adm:ubots:{uid}"), btn("🔇 Sessize al 1sa", f"adm:mute:{uid}")],
    ]
    if not x["approved"]:
        rows.insert(0, [btn("✅ Hesabı onayla", f"adm:uappr:{uid}")])
    rows.append(nav(C.OWNER_ID, "adm:users:0"))
    render(ev, txt, kb(*rows))


def p_u(call, u, uid="0", *_):
    answer(call)
    _user_card(call, int(uid))


def p_uappr(call, u, uid="0", *_):
    db.user_update(int(uid), approved=1)
    db.x("UPDATE approvals SET status='approved', decided_by=?, decided_at=? WHERE kind='user' AND user_id=? AND status='pending'",
         (u["user_id"], db.ts(), int(uid)))
    send(int(uid), f"{E('ok')} " + t(int(uid), "approved_msg"))
    db.log_admin(u["user_id"], "user_approve", uid)
    answer(call, "✅")
    _user_card(call, int(uid))


def p_plan(call, u, uid="0", *_):
    answer(call)
    rows = [[btn(f"{C.PLAN_ICON[p]} {p}", f"adm:pset:{uid}:{p}") for p in C.PLANS], nav(C.OWNER_ID, f"adm:u:{uid}")]
    render(call, _hd(f"{E('admin')} Panel", "💎 Plan seç") + f"<code>{uid}</code> için plan:", kb(*rows))


def p_pset(call, u, uid="0", plan="free", *_):
    answer(call)
    if plan == "free":
        db.set_plan(int(uid), "free")
        db.log_admin(u["user_id"], "plan", f"{uid} free")
        return _user_card(call, int(uid), "✅ Free plana alındı.")
    rows = [[btn("7 gün", f"adm:pdur:{uid}:{plan}:7"), btn("30 gün", f"adm:pdur:{uid}:{plan}:30"), btn("90 gün", f"adm:pdur:{uid}:{plan}:90")],
            [btn("1 yıl", f"adm:pdur:{uid}:{plan}:365"), btn("♾ Süresiz", f"adm:pdur:{uid}:{plan}:inf")],
            [btn("✏️ Özel süre", f"adm:pdur:{uid}:{plan}:c")], nav(C.OWNER_ID, f"adm:plan:{uid}")]
    render(call, _hd(f"{E('admin')} Panel", "⏳ Süre") + f"<code>{uid}</code> → <b>{plan}</b>", kb(*rows))


def p_pdur(call, u, uid="0", plan="premium", code="30"):
    answer(call)
    if code == "c":
        return ask(C.OWNER_ID, chat_of(call), "Süre yaz (örn: <code>10 gün</code>, <code>2 ay</code>, <code>6 saat</code>, <code>süresiz</code>):",
                   _pdur_got, int(uid), plan, back=f"adm:u:{uid}")
    secs = None if code == "inf" else int(code) * 86400
    _apply_plan(call, u, int(uid), plan, secs)


def _pdur_got(m, u, uid, plan):
    try:
        secs = db.parse_duration(m.text)
    except ValueError:
        return send(m.chat.id, "❌ Anlaşılamadı. Örn: <code>10 gün</code>")
    _apply_plan(m, u, uid, plan, secs)


def _apply_plan(ev, u, uid, plan, secs):
    db.set_plan(uid, plan, secs)
    db.log_admin(u["user_id"], "plan", f"{uid} {plan} {secs}")
    send(uid, f"{E('plan')} " + t(uid, "plan_changed", plan=t(uid, "plan_" + plan)))
    _user_card(ev, uid, f"✅ {plan} • {db.fmt_dur(secs) if secs else 'süresiz'}")


def p_cap(call, u, uid="0", *_):
    answer(call)
    ask(C.OWNER_ID, chat_of(call), "Bot kapasitesi (sayı) yaz. Plana dönmek için <code>-</code>:", _cap_got, int(uid), back=f"adm:u:{uid}")


def _cap_got(m, u, uid):
    tx = (m.text or "").strip()
    if tx == "-":
        db.user_update(uid, capacity_override=None)
    elif tx.isdigit() and 0 <= int(tx) <= 500:
        db.user_update(uid, capacity_override=int(tx))
    else:
        return send(m.chat.id, "❌ Geçersiz sayı.")
    _user_card(m, uid, "✅ Kapasite güncellendi.")


def p_msg(call, u, uid="0", *_):
    answer(call)
    ask(C.OWNER_ID, chat_of(call), "Kullanıcıya gönderilecek mesajı yaz:", _msg_got, int(uid), back=f"adm:u:{uid}")


def _msg_got(m, u, uid):
    r = send(uid, f"{E('mail')} <b>{C.BRAND}</b>\n\n{h(m.text or '')}")
    _user_card(m, uid, "✅ Gönderildi." if r else "⚠️ Gönderilemedi (kullanıcı botu engellemiş olabilir).")


def p_ban(call, u, uid="0", *_):
    answer(call)
    if int(uid) == C.OWNER_ID:
        return answer(call, "Owner banlanamaz.", True)
    ask(C.OWNER_ID, chat_of(call), "🚫 Ban sebebi yaz:", _ban_got, int(uid), back=f"adm:u:{uid}")


def _ban_got(m, u, uid):
    reason = (m.text or "-")[:200]
    if not db.is_banned(uid):
        db.x("INSERT INTO bans(user_id,reason,by_id,created_at) VALUES(?,?,?,?)", (uid, reason, u["user_id"], db.ts()))
    stopped = 0
    for p in procs.owner_projects(uid):
        if p["status"] == "running":
            procs.stop(p)
            stopped += 1
    db.log_admin(u["user_id"], "ban", f"{uid} {reason}")
    send(uid, f"{E('no')} <b>{h(t(uid, 'banned_title'))}</b>\n{h(reason)}\n\n{t(uid, 'banned_appeal')}")
    _user_card(m, uid, f"🚫 Banlandı. Durdurulan bot: {stopped}")


def p_unban(call, u, uid="0", *_):
    db.x("DELETE FROM bans WHERE user_id=?", (int(uid),))
    db.log_admin(u["user_id"], "unban", uid)
    send(int(uid), f"{E('ok')} " + t(int(uid), "unbanned"))
    answer(call, "✅")
    _user_card(call, int(uid), "✅ Ban kaldırıldı.")


def p_clr(call, u, uid="0", *_):
    db.x("DELETE FROM strikes WHERE user_id=?", (int(uid),))
    db.user_update(int(uid), muted_until=0, upload_block_until=0)
    answer(call, "🧹")
    _user_card(call, int(uid), "🧹 Strike, sessiz ve yükleme kilidi temizlendi.")


def p_mute(call, u, uid="0", *_):
    db.user_update(int(uid), muted_until=db.ts() + 3600)
    answer(call, "🔇")
    _user_card(call, int(uid), "🔇 1 saat sessize alındı.")


def p_ubots(call, u, uid="0", *_):
    answer(call)
    ps = procs.owner_projects(int(uid))
    rows = [[btn(f"{P({'running': 'green', 'pending': 'hourglass'}.get(p['status'], 'red'))} {p['name'][:24]}", f"pr:open:{p['id']}")] for p in ps]
    rows.append(nav(C.OWNER_ID, f"adm:u:{uid}"))
    render(call, _hd(f"{E('admin')} Panel", "🤖 Kullanıcı botları") + (f"<code>{uid}</code>" if ps else "Bot yok."), kb(*rows))


# ══════════════════════════════════════════════════════════════════════════════
# Özellik bayrakları
# ══════════════════════════════════════════════════════════════════════════════
def p_feat(call, u, *_):
    answer(call)
    txt = _hd(f"{E('admin')} Panel", "🎛 Özellikler") + ("Genel anahtar: özelliği TÜM kullanıcılar için kapatır/açar.\n"
                                                     "Plan varsayılanı: hangi planda açık olacağını belirler.\n"
                                                     "Kullanıcıya özel ayar (kullanıcı kartı › Özellikler) her şeyin üstündedir.")
    rows = []
    for f in C.FEATURES:
        off = db.raw_get(f"feat_global_off_{f}") == "1"
        rows.append([btn(f"{C.FEATURE_ICON[f]} {t(C.OWNER_ID, 'feat_' + f)}: {'🚧 GLOBAL KAPALI' if off else '✅ açık'}", f"adm:fg:{f}")])
    rows.append([btn(f"{C.PLAN_ICON[p]} {p} varsayılanları", f"adm:fp:{p}") for p in C.PLANS])
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, txt, kb(*rows))


def p_fg(call, u, feat="", *_):
    if feat in C.FEATURES:
        if db.raw_get(f"feat_global_off_{feat}") == "1":
            db.raw_del(f"feat_global_off_{feat}")
        else:
            db.raw_put(f"feat_global_off_{feat}", "1")
        db.log_admin(u["user_id"], "feat_global", feat)
    p_feat(call, u)


def _plan_default(plan, feat) -> bool:
    o = db.raw_get(f"feat_plan_{plan}_{feat}")
    return (o == "1") if o is not None else plan in C.FEATURES[feat]


def p_fp(call, u, plan="free", *_):
    answer(call)
    rows = [[btn(f"{'✅' if _plan_default(plan, f) else '🔒'} {C.FEATURE_ICON[f]} {t(C.OWNER_ID, 'feat_' + f)}", f"adm:fpt:{plan}:{f}")] for f in C.FEATURES]
    rows.append(nav(C.OWNER_ID, "adm:feat"))
    render(call, _hd(f"{E('admin')} Panel", "🎛 Özellikler", f"{C.PLAN_ICON[plan]} {plan}") + "Dokun: açık ↔ kapalı", kb(*rows))


def p_fpt(call, u, plan="free", feat="", *_):
    if feat in C.FEATURES:
        db.raw_put(f"feat_plan_{plan}_{feat}", "0" if _plan_default(plan, feat) else "1")
        db.log_admin(u["user_id"], "feat_plan", f"{plan} {feat}")
    p_fp(call, u, plan)


def p_fuser(call, u, uid="0", *_):
    answer(call)
    x = db.get_user(int(uid))
    rows = []
    for f in C.FEATURES:
        on, src = db.feature_state(x, f)
        ov = db.override_of(int(uid), f)
        tag = {None: "varsayılan", True: "ZORLA AÇIK", False: "ZORLA KAPALI"}[ov]
        rows.append([btn(f"{'✅' if on else '🔒'} {C.FEATURE_ICON[f]} {t(C.OWNER_ID, 'feat_' + f)} — {tag}", f"adm:fu:{uid}:{f}")])
    rows.append(nav(C.OWNER_ID, f"adm:u:{uid}"))
    render(call, _hd(f"{E('admin')} Panel", f"🎛 <code>{uid}</code>") + "Dokun: varsayılan → açık → kapalı → varsayılan", kb(*rows))


def p_fu(call, u, uid="0", feat="", *_):
    if feat in C.FEATURES:
        cur = db.override_of(int(uid), feat)
        db.set_override(int(uid), feat, {None: True, True: False, False: None}[cur])
        db.log_admin(u["user_id"], "feat_user", f"{uid} {feat} {cur}->next")
    p_fuser(call, u, uid)


# ══════════════════════════════════════════════════════════════════════════════
# Botlar / siteler / işler
# ══════════════════════════════════════════════════════════════════════════════
def p_bots(call, u, page="0", *_):
    answer(call)
    page = int(page or 0)
    total = db.q("SELECT COUNT(*) AS c FROM projects", one=True)["c"]
    ps = db.q("SELECT * FROM projects ORDER BY (status='running') DESC, created_at DESC LIMIT 8 OFFSET ?", (page * 8,))
    rows = []
    for p in ps:
        ou = db.get_user(p["owner_id"]) or {}
        ic = {"running": "green", "pending": "hourglass"}.get(p["status"], "red")
        rows.append([btn(f"{P(ic)} {p['name'][:16]} • {ou.get('username') and '@' + ou['username'] or p['owner_id']}", f"pr:open:{p['id']}")])
    navr = []
    if page > 0:
        navr.append(btn("◀️", f"adm:bots:{page - 1}"))
    if (page + 1) * 8 < total:
        navr.append(btn("▶️", f"adm:bots:{page + 1}"))
    rows.append(navr)
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, _hd(f"{E('admin')} Panel", "🤖 Tüm botlar") + f"Toplam {total}", kb(*rows))


def p_sites(call, u, *_):
    answer(call)
    ss = db.q("SELECT * FROM sites ORDER BY id DESC LIMIT 12")
    rows = [[btn(f"{ {'live': '🟢', 'suspended': '⛔', 'pending': '🕓'}.get(s['status'], '⬜') } {s['slug']} • 👁{s['hits']}", f"adm:site:{s['id']}")] for s in ss]
    ds = db.q("SELECT * FROM domains ORDER BY created_at DESC LIMIT 5")
    txt = _hd(f"{E('admin')} Panel", "🌐 Siteler") + (f"Base domain: <code>{h(C.SITE_BASE_DOMAIN or '-')}</code>\nPublic URL: <code>{h(C.PUBLIC_URL or '-')}</code>")
    for d in ds:
        txt += f"\n🌍 {h(d['domain'])} — {d['status']}"
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, txt, kb(*rows))


def p_site(call, u, sid="0", act="", *_):
    s = db.q("SELECT * FROM sites WHERE id=?", (int(sid),), one=True)
    if not s:
        return answer(call, "Yok", True)
    if act == "sus":
        db.x("UPDATE sites SET status=? WHERE id=?", ("live" if s["status"] == "suspended" else "suspended", s["id"]))
        db.log_admin(u["user_id"], "site_toggle", s["slug"])
        s = db.q("SELECT * FROM sites WHERE id=?", (s["id"],), one=True)
    elif act == "del":
        sites.delete_site(s)
        answer(call, "🗑")
        return p_sites(call, u)
    answer(call)
    ow = db.get_user(s["owner_id"]) or {}
    render(call, _hd(f"{E('admin')} Panel", "🌐 Site") + f"<b>{h(s['slug'])}</b> • {s['status']}\n👤 <code>{s['owner_id']}</code> @{h(ow.get('username') or '-')}\n"
           f"🔗 {h(sites.site_url(s['slug']))}\n💾 {human_size(s['size_bytes'])} • 👁 {s['hits']}",
           kb([btn("⛔ Askıya al / ▶️ aç", f"adm:site:{s['id']}:sus"), btn("🗑 Sil", f"adm:site:{s['id']}:del")], nav(C.OWNER_ID, "adm:sites")))


def compute_icon(status: str) -> str:
    return {"queued": "⏳", "running": "🟢", "pending_approval": "🕓"}.get(status, "▫️")


def p_jobs(call, u, *_):
    answer(call)
    qs = compute.queue_stats()
    js = db.q("SELECT * FROM jobs WHERE status IN ('queued','running','pending_approval') ORDER BY created_at LIMIT 10")
    rows = [[btn(f"{compute_icon(j['status'])} {j['name'][:16]} • {j['owner_id']}", f"gpu:job:{j['id']}")] for j in js]
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, _hd(f"{E('admin')} Panel", "⚡ Compute") + backup.system_summary() + f"\n\nKuyruk: {qs}", kb(*rows))


# ══════════════════════════════════════════════════════════════════════════════
# Ayarlar (genel düzenleyici)
# ══════════════════════════════════════════════════════════════════════════════
def p_sg(call, u, grp="prot", *_):
    answer(call)
    title, keys = GROUPS[grp]
    rows = [[btn(f"{set_label(C.OWNER_ID, k)}: {_val(k)}", f"adm:sv:{k}:{grp}")] for k in keys]
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, _hd(f"{E('admin')} Panel", title) + "Dokun: değiştir", kb(*rows))


def p_sv(call, u, key="", grp="prot", *_):
    if key not in C.SETTINGS:
        return answer(call)
    typ = C.SETTINGS[key][1]
    if typ == "bool":
        v = db.toggle(key)
        db.log_admin(u["user_id"], "setting", f"{key}={v}")
        answer(call, "✅")
        return p_sg(call, u, grp)
    answer(call)
    ask(C.OWNER_ID, chat_of(call), f"<b>{h(set_label(C.OWNER_ID, key))}</b>\nŞu an: <code>{h(_val(key))}</code>\nYeni değeri yaz" +
        (" (sayı):" if typ == "int" else " (metin, silmek için <code>-</code>):"), _sv_got, key, grp, back=f"adm:sg:{grp}")


def _sv_got(m, u, key, grp):
    typ = C.SETTINGS[key][1]
    tx = (m.text or "").strip()
    if typ == "int":
        if not tx.lstrip("-").isdigit() or not (0 <= int(tx) <= 10_000_000):
            return send(m.chat.id, "❌ Geçersiz sayı.")
        db.put(key, int(tx))
    else:
        db.put(key, "" if tx == "-" else tx[:600])
    db.log_admin(u["user_id"], "setting", f"{key}={tx[:40]}")
    send(m.chat.id, f"✅ {h(set_label(C.OWNER_ID, key))} güncellendi.", kb([btn("⬅️ Ayarlar", f"adm:sg:{grp}")], nav(C.OWNER_ID, BACK)))


# ══════════════════════════════════════════════════════════════════════════════
# Zorunlu kanal
# ══════════════════════════════════════════════════════════════════════════════
def p_chan(call, u, *_):
    answer(call)
    cid = guard.channel_id()
    stt = "—"
    if cid:
        try:
            me = bot.get_me()
            m = bot.get_chat_member(cid, me.id)
            stt = "✅ bot yönetici" if m.status in ("administrator", "creator") else f"⚠️ bot rolü: {m.status} (yönetici olmalı)"
        except Exception as e:
            stt = f"❌ erişilemiyor: {h(str(getattr(e, 'description', e))[:80])}"
    txt = (_hd(f"{E('admin')} Panel", "📣 Zorunlu Kanal") +
           f"🔗 Link: {h(guard.channel_link() or '-')}\n🆔 ID: <code>{h(cid or 'tanımsız')}</code>\n🔎 Doğrulama: {stt}\n\n"
           "ℹ️ Özel kanalda üyelik kontrolü için botu kanalda <b>yönetici</b> yap, sonra aşağıdan kanaldan bir gönderiyi bota ilet.\n"
           "ID yokken kullanıcılar kilitlenmez (onay butonuyla geçer) ve sana uyarı gelir.")
    rows = [[btn(f"Zorunlu kanal: {_val('channel_enforce')}", "adm:chtg:channel_enforce"),
             btn(f"Doğrulanamazsa geç: {_val('channel_fail_open')}", "adm:chtg:channel_fail_open")],
            [btn("📨 Gönderi ilet → ID al", "adm:chfwd"), btn("🔗 Linki değiştir", "adm:chlink")],
            [btn("🧹 ID'yi sıfırla", "adm:chclr")], nav(C.OWNER_ID, BACK)]
    render(call, txt, kb(*rows))


def p_chtg(call, u, key="", *_):
    if key in ("channel_enforce", "channel_fail_open"):
        db.toggle(key)
    p_chan(call, u)


def p_chfwd(call, u, *_):
    answer(call)
    ask(C.OWNER_ID, chat_of(call), "📨 Zorunlu kanaldan bir gönderiyi bana <b>ilet</b> (forward):", _chfwd_got, accept="any", back="adm:chan")


def _chfwd_got(m, u):
    chat = None
    fo = getattr(m, "forward_origin", None)
    if fo is not None:
        chat = getattr(fo, "chat", None)
    chat = chat or getattr(m, "forward_from_chat", None)
    if not chat:
        return send(m.chat.id, "❌ İletilmiş kanal gönderisi bulunamadı. Gönderiyi gizli gönderici olmadan ilet.", kb([btn("↩️ Tekrar", "adm:chfwd")]))
    db.raw_put("req_channel_id", chat.id)
    guard._ch_cache.clear()
    send(m.chat.id, f"✅ Kanal ID kaydedildi: <code>{chat.id}</code> ({h(getattr(chat, 'title', ''))})", kb([btn("📣 Kontrol et", "adm:chan")]))


def p_chlink(call, u, *_):
    answer(call)
    ask(C.OWNER_ID, chat_of(call), "Yeni kanal davet linkini yaz (https://t.me/...):", _chlink_got, back="adm:chan")


def _chlink_got(m, u):
    tx = (m.text or "").strip()
    if not tx.startswith("https://t.me/"):
        return send(m.chat.id, "❌ Link https://t.me/ ile başlamalı.")
    db.raw_put("req_channel_link", tx)
    send(m.chat.id, "✅ Kaydedildi.", kb([btn("📣 Kanal", "adm:chan")]))


def p_chclr(call, u, *_):
    db.raw_del("req_channel_id")
    guard._ch_cache.clear()
    answer(call, "🧹")
    p_chan(call, u)


# ══════════════════════════════════════════════════════════════════════════════
# Emoji
# ══════════════════════════════════════════════════════════════════════════════
def p_emoji(call, u, page="0", *_):
    answer(call)
    page = int(page or 0)
    slots = list(SLOTS)
    per = 10
    chunk = slots[page * per:(page + 1) * per]
    bound = sum(1 for s in slots if db.raw_get(f"emoji_{s}"))
    txt = (_hd(f"{E('admin')} Panel", "🎨 Emoji") + f"Premium emoji: {_val('premium_emoji')} • Buton ikonu (deneysel): {_val('icon_buttons')}\n"
           f"Bağlı slot: <b>{bound}/{len(slots)}</b>\n\n"
           "Bir slota dokun, sonra <b>premium emoji(ler)</b> gönder. Birden fazla gönderirsen sırayla sonraki slotlara bağlanır.\n"
           "Telegram botun özel emoji kullanmasına izin vermezse mesajlar otomatik normal emojiyle gider.")
    rows = [[btn(f"{SLOTS[s]} {s} {'✅' if db.raw_get('emoji_' + s) else ''}", f"adm:em:{s}")] for s in chunk]
    navr = []
    if page > 0:
        navr.append(btn("◀️", f"adm:emoji:{page - 1}"))
    if (page + 1) * per < len(slots):
        navr.append(btn("▶️", f"adm:emoji:{page + 1}"))
    rows.append(navr)
    rows.append([btn("Premium emoji aç/kapat", "adm:emtg:premium_emoji"), btn("Buton ikonu aç/kapat", "adm:emtg:icon_buttons")])
    rows.append([btn("🧹 Hepsini sıfırla", "adm:emr")])
    rows.append(nav(C.OWNER_ID, BACK))
    render(call, txt, kb(*rows))


def p_emtg(call, u, key="", *_):
    if key in ("premium_emoji", "icon_buttons"):
        db.toggle(key)
    p_emoji(call, u)


def p_emr(call, u, *_):
    for s in SLOTS:
        db.raw_del(f"emoji_{s}")
    answer(call, "🧹")
    p_emoji(call, u)


def p_em(call, u, slot="", *_):
    answer(call)
    if slot not in SLOTS:
        return
    ask(C.OWNER_ID, chat_of(call), f"{SLOTS[slot]} <b>{slot}</b> için premium emoji gönder (birden fazla olabilir):", _em_got, slot, back="adm:emoji:0")


def _em_got(m, u, slot):
    ids = [e.custom_emoji_id for e in (m.entities or []) if getattr(e, "type", "") == "custom_emoji"]
    if not ids:
        return send(m.chat.id, "❌ Mesajda premium emoji yok. Premium bir emoji gönder.", kb([btn("↩️ Tekrar", f"adm:em:{slot}")]))
    slots = list(SLOTS)
    i = slots.index(slot)
    bound = []
    for k, cid in enumerate(ids):
        if i + k < len(slots):
            db.raw_put(f"emoji_{slots[i + k]}", cid)
            bound.append(slots[i + k])
    db.log_admin(u["user_id"], "emoji", ",".join(bound))
    send(m.chat.id, f"✅ Bağlandı: {', '.join(bound)}", kb([btn("🎨 Emoji", "adm:emoji:0")]))


# ══════════════════════════════════════════════════════════════════════════════
# Duyuru
# ══════════════════════════════════════════════════════════════════════════════
_BC: dict = {}


def p_bc(call, u, *_):
    answer(call)
    ask(C.OWNER_ID, chat_of(call), "📢 Tüm kullanıcılara gidecek duyuru metnini yaz (HTML yok, düz metin):", _bc_got, back=BACK)


def _bc_got(m, u):
    _BC["text"] = m.text or ""
    n = db.q("SELECT COUNT(*) AS c FROM users WHERE user_id NOT IN (SELECT user_id FROM bans)", one=True)["c"]
    send(m.chat.id, f"<b>Önizleme</b> ({n} kişiye):\n\n{h(_BC['text'])}", kb([btn("✅ Gönder", "adm:bcok"), btn("❌ İptal", BACK)]))


def p_bcok(call, u, *_):
    text = _BC.pop("text", None)
    if not text:
        return answer(call, "Metin yok", True)
    answer(call, "📤")
    chat = call.message.chat.id

    def run():
        ok = fail = 0
        for x in db.q("SELECT user_id FROM users WHERE user_id NOT IN (SELECT user_id FROM bans)"):
            if send(x["user_id"], f"{E('mail')} <b>{C.BRAND}</b>\n\n{h(text)}"):
                ok += 1
            else:
                fail += 1
            time.sleep(0.06)
        db.log_admin(C.OWNER_ID, "broadcast", f"ok={ok} fail={fail}")
        send(chat, f"📢 Duyuru bitti: ✅ {ok} • ❌ {fail}")
    threading.Thread(target=run, daemon=True).start()
    render(call, "📤 Duyuru gönderiliyor…", kb(nav(C.OWNER_ID, BACK)))


# ══════════════════════════════════════════════════════════════════════════════
# Sağlık / yedek / kayıtlar
# ══════════════════════════════════════════════════════════════════════════════
def p_health(call, u, *_):
    answer(call)
    render(call, _hd(f"{E('admin')} Panel", "📊 Sağlık") + backup.system_summary() + "\n\n" + backup.stats_text(),
           kb([btn("🔄 Yenile", "adm:health")], nav(C.OWNER_ID, BACK)))


def p_bk(call, u, *_):
    answer(call, "💾 Yedek alınıyor…")
    threading.Thread(target=lambda: backup.core_backup(force=True), daemon=True).start()


def p_logs(call, u, *_):
    answer(call)
    al = db.q("SELECT * FROM admin_log ORDER BY id DESC LIMIT 8")
    ev = db.q("SELECT * FROM events ORDER BY id DESC LIMIT 10")
    txt = _hd(f"{E('admin')} Panel", "📜 Kayıtlar") + "<b>Admin</b>\n" + "\n".join(
        f"{db.fmt_ts(a['ts'])} {h(a['action'])} {h(a['detail'] or '')[:40]}" for a in al) + "\n\n<b>Olaylar</b>\n" + "\n".join(
        f"{db.fmt_ago(e['ts'])} {h(e['kind'])} {h(e['msg'] or '')[:30]}" for e in ev)
    render(call, txt, kb(nav(C.OWNER_ID, BACK)))


# ══════════════════════════════════════════════════════════════════════════════
# Destek talepleri
# ══════════════════════════════════════════════════════════════════════════════
@route("tk", admin=True)
def cb_tk(call, u, act="list", tid="0"):
    tid = int(tid)
    if act == "list":
        answer(call)
        ts_ = db.q("SELECT * FROM tickets WHERE status='open' ORDER BY id DESC LIMIT 10")
        rows = [[btn(f"#{x['id']} {x['kind']} • {x['user_id']}", f"tk:show:{x['id']}")] for x in ts_]
        rows.append(nav(C.OWNER_ID, BACK))
        return render(call, _hd(f"{E('admin')} Panel", "🎟 Destek") + ("Açık talep yok." if not ts_ else f"{len(ts_)} açık talep"), kb(*rows))
    row = db.q("SELECT * FROM tickets WHERE id=?", (tid,), one=True)
    if not row:
        return answer(call, "Yok", True)
    if act == "show":
        answer(call)
        return render(call, f"🎟 <b>#{tid} — {h(row['kind'])}</b>\n👤 <code>{row['user_id']}</code>\n\n{h(row['text'])}",
                      kb([btn("↩️ Yanıtla", f"tk:reply:{tid}"), btn("✅ Kapat", f"tk:close:{tid}")], nav(C.OWNER_ID, "tk:list")))
    if act == "close":
        db.x("UPDATE tickets SET status='closed' WHERE id=?", (tid,))
        answer(call, "✅")
        return cb_tk(call, u, "list")
    if act == "reply":
        answer(call)
        return ask(C.OWNER_ID, chat_of(call), f"#{tid} için yanıtını yaz:", _tk_reply, tid, back="tk:list")


def _tk_reply(m, u, tid):
    row = db.q("SELECT * FROM tickets WHERE id=?", (tid,), one=True)
    if not row:
        return
    send(row["user_id"], f"{E('support')} <b>#{tid}</b>\n\n{h(m.text or '')}")
    db.x("UPDATE tickets SET status='closed' WHERE id=?", (tid,))
    send(m.chat.id, "✅ Yanıt gönderildi, talep kapatıldı.", kb([btn("🎟 Destek", "tk:list")]))


_PAGES = {
    "home": p_home, "appr": p_appr, "users": p_users, "usearch": p_usearch, "u": p_u, "uappr": p_uappr,
    "plan": p_plan, "pset": p_pset, "pdur": p_pdur, "cap": p_cap, "msg": p_msg, "ban": p_ban, "unban": p_unban,
    "clr": p_clr, "mute": p_mute, "ubots": p_ubots, "feat": p_feat, "fg": p_fg, "fp": p_fp, "fpt": p_fpt,
    "fuser": p_fuser, "fu": p_fu, "bots": p_bots, "sites": p_sites, "site": p_site, "jobs": p_jobs,
    "sg": p_sg, "sv": p_sv, "chan": p_chan, "chtg": p_chtg, "chfwd": p_chfwd, "chlink": p_chlink, "chclr": p_chclr,
    "emoji": p_emoji, "emtg": p_emtg, "emr": p_emr, "em": p_em, "bc": p_bc, "bcok": p_bcok, "health": p_health,
    "bk": p_bk, "logs": p_logs,
}


from .router import command  # noqa: E402


@command("admin", "panel", admin=True)
def cmd_admin(m, u, *a):
    p_home(m, u)
