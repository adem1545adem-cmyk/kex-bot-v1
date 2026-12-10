"""Kullanıcı arayüzü: Compute (GPU benzeri iş motoru) ve Siteler / alan adları."""
import re
import tempfile
from pathlib import Path

import psutil

from . import approvals, compute, db, guard, sites
from . import config as C
from .core import bot, log
from .i18n import t
from .router import ask, route
from .ui import E, P, answer, btn, chat_of, h, head, human_size, kb, nav, render, send, ubtn


def _locked(call, uid: int, feat: str, back_title: str):
    """Özellik kapalıysa kilit ekranı. True dönerse devam edilmemeli."""
    if db.has_feature(uid, feat):
        return False
    answer(call)
    state = db.feature_state(db.get_user(uid), feat)[1]
    why = t(uid, "locked_global") if state == "global" else t(uid, "locked_plan", feat=t(uid, "feat_" + feat))
    rows = []
    if state != "global":
        rows.append([btn(f"{P('plan')} {t(uid, 'premium_request')}", "plan:req")])
    rows.append(nav(uid))
    render(call, head(uid, back_title) + f"{E('lock')} {why}", kb(*rows))
    return True


# ══════════════════════════════════════════════════════════════════════════════
# COMPUTE
# ══════════════════════════════════════════════════════════════════════════════
def _gpu_block(uid: int) -> str:
    g = compute.gpu_info()
    cpu = psutil.cpu_percent(interval=0.2)
    vm = psutil.virtual_memory()
    lines = [f"🖥 CPU: {psutil.cpu_count()} • %{cpu:.0f}", f"🧠 RAM: {human_size(vm.available)} / {human_size(vm.total)}"]
    if g:
        for i, x in enumerate(g):
            lines.append(f"⚡ GPU{i}: {h(x['name'])} • {x['mem_used']}/{x['mem_total']} MB • %{x['util']}")
    else:
        lines.append(f"⚡ GPU: {t(uid, 'gpu_none')}")
    return "\n".join(lines)


JOB_ICON = {"queued": "⏳", "running": "🟢", "done": "✅", "failed": "❌", "timeout": "⏱", "oom": "🧠",
            "cancelled": "⛔", "pending_approval": "🕓"}


@route("gpu")
def cb_gpu(call, u, act="home", arg=""):
    uid = u["user_id"]
    title = f"{E('gpu')} {h(t(uid, 'compute'))}"
    if _locked(call, uid, "gpu", title):
        return
    if act == "home":
        answer(call)
        lim = compute.limits_for(uid)
        jobs = compute.user_jobs(uid, 5)
        txt = (head(uid, title) + _gpu_block(uid) +
               f"\n\n{E('clock')} {t(uid, 'job_limits', m=lim['timeout'] // 60, r=lim['mem'], p=lim['parallel'])}\n"
               f"{t(uid, 'compute_help')}")
        rows = [[btn(f"➕ {t(uid, 'job_new')}", "gpu:new"), btn(f"📋 {t(uid, 'job_list')}", "gpu:list")]]
        for j in jobs[:3]:
            rows.append([btn(f"{JOB_ICON.get(j['status'], '▫️')} {j['name'][:22]} • {t(uid, 'jst_' + j['status'])}", f"gpu:job:{j['id']}")])
        rows.append(nav(uid))
        return render(call, txt, kb(*rows))
    if act == "new":
        answer(call)
        return ask(uid, chat_of(call), f"{E('gpu')} " + t(uid, "job_ask"), _job_got, accept="any", back="gpu:home")
    if act == "list":
        answer(call)
        jobs = compute.user_jobs(uid, 12)
        rows = [[btn(f"{JOB_ICON.get(j['status'], '▫️')} {j['name'][:20]} • {db.fmt_ago(j['created_at'])}", f"gpu:job:{j['id']}")] for j in jobs]
        rows.append(nav(uid, "gpu:home"))
        return render(call, head(uid, title, h(t(uid, "job_list"))) + (t(uid, "no_jobs") if not jobs else ""), kb(*rows))
    j = db.q("SELECT * FROM jobs WHERE id=?", (arg,), one=True)
    if not j or (j["owner_id"] != uid and uid != C.OWNER_ID):
        return answer(call, t(uid, "proj_gone"), True)
    if act == "cancel":
        ok = compute.cancel_job(arg, uid)
        answer(call, "⛔" if ok else t(uid, "error_generic"))
        j = db.q("SELECT * FROM jobs WHERE id=?", (arg,), one=True)
    else:
        answer(call)
    run = ""
    if j["started_at"]:
        run = f"\n⏱ {db.fmt_dur((j['finished_at'] or db.ts()) - j['started_at'])}"
    txt = (head(uid, title, h(j["name"][:18])) + f"{JOB_ICON.get(j['status'], '')} <b>{t(uid, 'jst_' + j['status'])}</b>{run}\n"
           f"🆔 <code>{j['id']}</code> • {db.fmt_ts(j['created_at'])}\n⏱ ≤ {j['timeout'] // 60} dk • 🧠 ≤ {j['mem_mb']} MB")
    rows = []
    if j["status"] in ("queued", "running", "pending_approval"):
        rows.append([btn(f"⛔ {t(uid, 'cancel')}", f"gpu:cancel:{j['id']}"), btn(f"{P('restart')} {t(uid, 'refresh')}", f"gpu:job:{j['id']}")])
    rows.append(nav(uid, "gpu:list"))
    render(call, txt, kb(*rows))


def _job_got(m, u):
    uid, chat = u["user_id"], m.chat.id
    if not db.has_feature(uid, "gpu"):
        return send(chat, f"{E('lock')} " + t(uid, "feature_locked"))
    left = guard.upload_blocked(uid)
    if left:
        return send(chat, f"{E('warn')} " + t(uid, "upload_blocked", d=db.fmt_dur(left)))
    src, text, name = None, None, "job"
    if m.content_type == "document":
        doc = m.document
        if (doc.file_size or 0) > C.MAX_UPLOAD_MB * 1024 * 1024:
            return send(chat, t(uid, "upload_too_big", mb=C.MAX_UPLOAD_MB))
        ext = Path(doc.file_name or "").suffix.lower()
        if ext not in (".py", ".zip"):
            return send(chat, f"{E('no')} " + t(uid, "job_bad_file"))
        data = bot.download_file(bot.get_file(doc.file_id).file_path)
        tmp = Path(tempfile.mkdtemp(dir=str(C.TEMP_DIR))) / re.sub(r"[^\w.\-]", "_", doc.file_name)
        tmp.write_bytes(data)
        src, name = tmp, Path(doc.file_name).stem[:30]
    else:
        text = (m.text or "").strip()
        if len(text) < 5:
            return send(chat, t(uid, "expect_file"))
        if text.startswith("```"):
            text = re.sub(r"^```\w*\n?|```$", "", text).strip()
    try:
        ok, key, extra = compute.create_job(uid, chat, name, src, text)
    finally:
        if src:
            import shutil
            shutil.rmtree(src.parent, ignore_errors=True)
    kbk = kb([btn(f"{P('gpu')} {t(uid, 'compute')}", "gpu:home")])
    if ok and key == "queued":
        send(chat, f"{E('ok')} " + t(uid, "job_queued", id=extra), kbk)
    elif ok and key == "review":
        send(chat, f"{E('hourglass')} " + t(uid, "job_review"), kbk)
    elif key == "blocked":
        n, blocked, summ = (extra.split("|", 2) + ["", "", ""])[:3]
        send(chat, f"{E('no')} " + t(uid, "upload_blocked_content", n=n, lim=db.get("strike_limit"))
             + (f"\n{E('warn')} " + t(uid, "upload_suspended", h=db.get("strike_block_hours")) if blocked == "1" else ""))
        send(C.OWNER_ID, f"🚩 <b>Compute işi ENGELLENDİ</b>\n👤 <code>{uid}</code>\n🔎 {h(summ)}")
    else:
        send(chat, f"{E('no')} " + t(uid, "job_err_" + key if key in ("too_many", "bad_zip", "no_main", "bad_file") else "error_generic"))


# ══════════════════════════════════════════════════════════════════════════════
# SİTELER
# ══════════════════════════════════════════════════════════════════════════════
SITE_ST = {"empty": "⬜", "pending": "🕓", "live": "🟢", "suspended": "⛔"}


@route("st")
def cb_site(call, u, act="home", arg=""):
    uid = u["user_id"]
    title = f"{E('site')} {h(t(uid, 'my_sites'))}"
    if _locked(call, uid, "sites", title):
        return
    if act == "home":
        answer(call)
        lst = sites.user_sites(uid)
        lim = sites.limits(uid)
        txt = head(uid, title) + t(uid, "sites_help", n=len(lst), c=lim["count"], mb=lim["mb"])
        if not (C.SITE_BASE_DOMAIN or C.PUBLIC_URL):
            txt += f"\n\n{E('warn')} {t(uid, 'sites_no_url')}"
        rows = [[btn(f"{SITE_ST.get(s['status'], '▫️')} {s['slug']}", f"st:open:{s['id']}")] for s in lst]
        if len(lst) < lim["count"]:
            rows.insert(0, [btn(f"➕ {t(uid, 'site_new')}", "st:new")])
        rows.append(nav(uid))
        return render(call, txt, kb(*rows))
    if act == "new":
        answer(call)
        return ask(uid, chat_of(call), t(uid, "site_ask_slug"), _site_slug, back="st:home")
    s = db.q("SELECT * FROM sites WHERE id=?", (arg,), one=True) if arg.isdigit() else None
    if not s or (s["owner_id"] != uid and uid != C.OWNER_ID):
        return answer(call, t(uid, "proj_gone"), True)
    if act == "open":
        answer(call)
        return _site_detail(call, u, s)
    if act == "up":
        answer(call)
        return ask(uid, chat_of(call), t(uid, "site_ask_file"), _site_file, s["id"], accept="file", back=f"st:open:{s['id']}")
    if act == "dom":
        answer(call)
        if not db.has_feature(uid, "domains"):
            return render(call, head(uid, title) + f"{E('lock')} " + t(uid, "locked_plan", feat=t(uid, "feat_domains")),
                          kb([btn(f"{P('plan')} {t(uid, 'premium_request')}", "plan:req")], nav(uid, f"st:open:{s['id']}")))
        return ask(uid, chat_of(call), t(uid, "domain_ask"), _site_domain, s["id"], back=f"st:open:{s['id']}")
    if act == "del":
        answer(call)
        return render(call, head(uid, title) + f"{E('warn')} " + t(uid, "delete_confirm", name=h(s["slug"])),
                      kb([btn(f"{P('trash')} {t(uid, 'yes_delete')}", f"st:delok:{s['id']}"), btn(f"{P('no')} {t(uid, 'cancel')}", f"st:open:{s['id']}")]))
    if act == "delok":
        sites.delete_site(s)
        answer(call, "🗑")
        return render(call, head(uid, title) + f"{E('ok')} " + t(uid, "deleted"), kb(nav(uid, "st:home")))


def _site_detail(call, u, s):
    uid = u["user_id"]
    doms = db.q("SELECT * FROM domains WHERE site_id=?", (s["id"],))
    txt = (head(uid, f"{E('site')} {h(t(uid, 'my_sites'))}", h(s["slug"])) +
           f"{SITE_ST.get(s['status'], '')} <b>{t(uid, 'sst_' + s['status'])}</b>\n"
           f"🔗 <code>{h(sites.site_url(s['slug']))}</code>\n💾 {human_size(s['size_bytes'])} • 👁 {s['hits']}")
    for d in doms:
        txt += f"\n🌍 <code>{h(d['domain'])}</code> — {t(uid, 'dst_' + d['status'])}"
    rows = [[btn(f"📤 {t(uid, 'site_upload')}", f"st:up:{s['id']}")],
            [btn(f"{P('domain')} {t(uid, 'site_domain')}", f"st:dom:{s['id']}"), btn(f"{P('trash')} {t(uid, 'delete')}", f"st:del:{s['id']}")],
            nav(uid, "st:home")]
    render(call, txt, kb(*rows))


def _site_slug(m, u):
    uid = u["user_id"]
    sid, res = sites.create_site(uid, m.text or "")
    if sid is None:
        return send(uid, f"{E('no')} " + t(uid, res), kb([btn(f"{P('site')} {t(uid, 'my_sites')}", "st:home")]))
    send(uid, f"{E('ok')} " + t(uid, "site_created", url=h(sites.site_url(res))),
         kb([btn(f"📤 {t(uid, 'site_upload')}", f"st:up:{sid}"), btn(f"{P('site')} {t(uid, 'my_sites')}", "st:home")]))


def _site_file(m, u, sid):
    uid = u["user_id"]
    s = db.q("SELECT * FROM sites WHERE id=?", (sid,), one=True)
    if not s or (s["owner_id"] != uid and uid != C.OWNER_ID):
        return
    left = guard.upload_blocked(uid)
    if left:
        return send(uid, f"{E('warn')} " + t(uid, "upload_blocked", d=db.fmt_dur(left)))
    doc = m.document
    if (doc.file_size or 0) > C.MAX_UPLOAD_MB * 1024 * 1024:
        return send(uid, t(uid, "upload_too_big", mb=C.MAX_UPLOAD_MB))
    data = bot.download_file(bot.get_file(doc.file_id).file_path)
    tmpd = Path(tempfile.mkdtemp(dir=str(C.TEMP_DIR)))
    try:
        src = tmpd / re.sub(r"[^\w.\-]", "_", doc.file_name or "site.zip")
        src.write_bytes(data)
        ok, key, extra = sites.publish_upload(s, src)
    finally:
        import shutil
        shutil.rmtree(tmpd, ignore_errors=True)
    btns = kb([btn(f"{P('site')} {s['slug']}", f"st:open:{sid}")])
    if ok and key == "site_live":
        send(uid, f"{E('ok')} " + t(uid, key, url=h(sites.site_url(s["slug"]))), btns)
    elif ok:
        send(uid, f"{E('hourglass')} " + t(uid, key), btns)
    elif key == "site_blocked":
        n, blocked = (extra.split("|") + ["0", "0"])[:2]
        send(uid, f"{E('no')} " + t(uid, "upload_blocked_content", n=n, lim=db.get("strike_limit"))
             + (f"\n{E('warn')} " + t(uid, "upload_suspended", h=db.get("strike_block_hours")) if blocked == "1" else ""))
    else:
        send(uid, f"{E('no')} " + t(uid, key, x=h(extra)), btns)


def _site_domain(m, u, sid):
    uid = u["user_id"]
    s = db.q("SELECT * FROM sites WHERE id=?", (sid,), one=True)
    if not s or (s["owner_id"] != uid and uid != C.OWNER_ID) or not db.has_feature(uid, "domains"):
        return
    ok, res = sites.request_domain(uid, s, m.text or "")
    if not ok:
        return send(uid, f"{E('no')} " + t(uid, res))
    send(uid, f"{E('hourglass')} " + t(uid, "domain_requested", domain=h(res)), kb([btn(f"{P('site')} {s['slug']}", f"st:open:{sid}")]))
