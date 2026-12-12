"""Bot / proje yönetimi arayüzü."""
import re
import shutil
import time
from pathlib import Path

from . import approvals, db, guard, procs, watchdog
from . import config as C
from .core import bot, log
from .i18n import t
from .router import DEFAULT_DOC, ask, route
from .ui import (E, P, answer, btn, bar, chat_of, h, head, human_size, kb, nav, render, send, send_doc, ubtn)

ST_ICON = {"running": "green", "stopped": "red", "pending": "hourglass"}


def _get(call, u, pid):
    """Proje satırı + yetki. Yetkisiz/yoksa uyarı verip None döner."""
    p = db.q("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not p:
        answer(call, t(u["user_id"], "proj_gone"), True)
        return None
    if p["owner_id"] != u["user_id"] and u["user_id"] != C.OWNER_ID:
        answer(call, t(u["user_id"], "not_yours"), True)
        return None
    return p


def _status_key(p: dict) -> str:
    if p["status"] == "pending":
        return "st_pending"
    if p["status"] == "running":
        return "st_running" if p["wd_state"] == "ok" else "st_warned"
    return "st_idle_stopped" if p["wd_state"] == "idle_stopped" else "st_stopped"


# ══════════════════════════════════════════════════════════════════════════════
# Liste / detay
# ══════════════════════════════════════════════════════════════════════════════
@route("pr")
def cb_pr(call, u, act="list", a1="", a2=""):
    uid = u["user_id"]
    if act == "list":
        return _list(call, u, int(a1 or 0))
    p = _get(call, u, a1)
    if p is None:
        return
    fn = {"open": _open, "start": _start, "stop": _stop, "restart": _restart, "logs": _logs, "dllog": _dllog,
          "del": _del_ask, "delok": _del_ok, "bk": _backup, "ar": _toggle_ar, "upd": _update_ask,
          "env": _env, "envadd": _env_add, "envdel": _env_del, "wdx": _toggle_wdx, "keep": _keep}.get(act)
    if fn:
        fn(call, u, p, a2)
    else:
        answer(call)


def _list(call, u, page):
    uid = u["user_id"]
    answer(call)
    rows_all = procs.owner_projects(uid)
    total = len(rows_all)
    page = max(0, min(page, max(0, (total - 1) // C.PAGE_SIZE)))
    chunk = rows_all[page * C.PAGE_SIZE:(page + 1) * C.PAGE_SIZE]
    cap = db.capacity(u)
    txt = head(uid, f"{E('bot')} {h(t(uid, 'my_bots'))}") + f"{total}/{cap if cap < 900 else '∞'}"
    rows = []
    for p in chunk:
        rows.append([btn(f"{P(ST_ICON.get(p['status'], 'red'))} {p['name'][:24]} • {p['ptype']}", f"pr:open:{p['id']}")])
    if not rows:
        txt += "\n\n" + t(uid, "no_bots")
    navr = []
    if page > 0:
        navr.append(btn("◀️", f"pr:list:{page - 1}"))
    if (page + 1) * C.PAGE_SIZE < total:
        navr.append(btn("▶️", f"pr:list:{page + 1}"))
    rows.append(navr)
    rows.append([btn(f"{P('upload')} {t(uid, 'upload_bot')}", "up:info")])
    rows.append(nav(uid))
    render(call, txt, kb(*rows))


def detail_text(uid: int, p: dict) -> str:
    live = p["status"] == "running"
    us = procs.usage(p) if live else {"rss": 0, "cpu": 0}
    lim = watchdog.mem_limit_mb(p["owner_id"])
    lines = [f"{E(ST_ICON.get(p['status'], 'red'))} <b>{h(p['name'])}</b> • <code>{p['ptype']}</code> • <code>{p['id']}</code>",
             f"📡 {t(uid, _status_key(p))}" + (f" • @{h(p['bot_username'])}" if p.get("bot_username") else "")]
    if live:
        lines.append(f"⏱ {t(uid, 'uptime')}: {db.fmt_dur(db.ts() - (p['started_at'] or db.ts()))}")
        lines.append(f"🧠 RAM {bar(us['rss'] / lim * 100, 8)} {us['rss']:.0f}/{lim} MB")
        lines.append(f"{E('clock')} {t(uid, 'last_activity')}: {db.fmt_ago(p['last_activity'])}")
    if p["wd_state"] == "warned":
        lines.append(f"{E('warn')} {t(uid, 'wd_pending_short')}")
    if p["wd_state"] == "idle_stopped":
        left = max(0, p["wd_stopped_at"] + db.get("wd_delete_hours") * 3600 - db.ts())
        lines.append(f"{E('warn')} {t(uid, 'wd_delete_in', d=db.fmt_dur(left))}")
    lines.append(f"📦 {t(uid, 'deps')}: {t(uid, 'deps_' + p['deps_state'])}")
    if db.has_feature(p["owner_id"], "autorestart"):
        lines.append(f"♻️ {t(uid, 'autorestart')}: {'✅' if p['auto_restart'] else '❌'}")
    return "\n".join(lines)


def detail_kb(uid: int, p: dict):
    pid = p["id"]
    rows = []
    if p["status"] == "pending":
        rows.append([btn(f"{P('trash')} {t(uid, 'delete')}", f"pr:del:{pid}")])
        rows.append(nav(uid, "pr:list:0"))
        return kb(*rows)
    if p["status"] == "running":
        rows.append([btn(f"{P('stop')} {t(uid, 'stop')}", f"pr:stop:{pid}"), btn(f"{P('restart')} {t(uid, 'restart')}", f"pr:restart:{pid}")])
    else:
        rows.append([btn(f"{P('run')} {t(uid, 'start')}", f"pr:start:{pid}")])
    rows.append([btn(f"{P('logs')} {t(uid, 'logs')}", f"pr:logs:{pid}"),
                 btn(f"{P('files')} {t(uid, 'files')}", f"fm:open:{pid}")])
    rows.append([btn(f"🔄 {t(uid, 'update_code')}", f"pr:upd:{pid}"), btn(f"{P('backup')} {t(uid, 'backup')}", f"pr:bk:{pid}")])
    r3 = [btn(f"{P('env')} {t(uid, 'envvars')}", f"pr:env:{pid}")]
    if db.has_feature(p["owner_id"], "autorestart"):
        r3.append(btn(f"♻️ {t(uid, 'autorestart')}", f"pr:ar:{pid}"))
    rows.append(r3)
    if uid == C.OWNER_ID:
        rows.append([btn(f"{P('shield')} {t(uid, 'wd_exempt')}: {'✅' if p['wd_exempt'] else '❌'}", f"pr:wdx:{pid}")])
    rows.append([btn(f"{P('trash')} {t(uid, 'delete')}", f"pr:del:{pid}")])
    rows.append(nav(uid, "pr:list:0"))
    return kb(*rows)


def _open(call, u, p, _=""):
    answer(call)
    uid = u["user_id"]
    if p["owner_id"] == uid:
        watchdog.touch_activity(p["id"])        # sahibi paneli açtıysa "kullanım" sayılır
        p = db.q("SELECT * FROM projects WHERE id=?", (p["id"],), one=True)
    render(call, head(uid, f"{E('bot')} {h(t(uid, 'my_bots'))}", h(p["name"][:20])) + detail_text(uid, p), detail_kb(uid, p))


def _refresh(call, u, pid, note=""):
    p = db.q("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not p:
        return render(call, t(u["user_id"], "proj_gone"), kb(nav(u["user_id"], "pr:list:0")))
    uid = u["user_id"]
    render(call, head(uid, f"{E('bot')} {h(t(uid, 'my_bots'))}", h(p["name"][:20])) + (note + "\n\n" if note else "") + detail_text(uid, p),
           detail_kb(uid, p))


def _start_msg(uid, ok, msg) -> str:
    if ok:
        return f"{E('ok')} {t(uid, 'started')}"
    key = msg.split(":", 1)[0]
    if key == "crash":
        return f"{E('no')} {t(uid, 'crash_on_start')}\n<code>{h(msg.split(':', 1)[1][-350:])}</code>"
    return f"{E('no')} {t(uid, 'startfail_' + key) if key in ('already_running', 'main_missing', 'deps_installing', 'node_missing') else h(msg)}"


def _start(call, u, p, _=""):
    uid = u["user_id"]
    if p["status"] == "pending":
        return answer(call, t(uid, "still_pending"), True)
    answer(call, t(uid, "starting"))
    ok, msg = procs.start(p)
    if ok and p["owner_id"] == uid:
        watchdog.touch_activity(p["id"])
    _refresh(call, u, p["id"], _start_msg(uid, ok, msg))


def _stop(call, u, p, _=""):
    answer(call)
    procs.stop(p)
    _refresh(call, u, p["id"], f"{E('stop')} {t(u['user_id'], 'stopped')}")


def _restart(call, u, p, _=""):
    uid = u["user_id"]
    answer(call, t(uid, "starting"))
    procs.stop(p)
    fresh = db.q("SELECT * FROM projects WHERE id=?", (p["id"],), one=True)
    ok, msg = procs.start(fresh)
    _refresh(call, u, p["id"], _start_msg(uid, ok, msg))


def _logs(call, u, p, _=""):
    uid = u["user_id"]
    answer(call)
    tail = procs.tail_log(procs.pdir(p)) or t(uid, "no_logs")
    render(call, head(uid, f"{E('bot')} {h(p['name'][:18])}", f"{E('logs')} {h(t(uid, 'logs'))}") + f"<pre>{h(tail[-3300:])}</pre>",
           kb([btn(f"{P('restart')} {t(uid, 'refresh')}", f"pr:logs:{p['id']}"), btn(f"⬇️ {t(uid, 'download')}", f"pr:dllog:{p['id']}")],
              nav(uid, f"pr:open:{p['id']}")))


def _dllog(call, u, p, _=""):
    answer(call)
    f = procs.pdir(p) / "output.log"
    if f.is_file() and f.stat().st_size < 49 * 1024 * 1024:
        send_doc(call.message.chat.id, f, f"📜 {h(p['name'])}")
    else:
        answer(call, t(u["user_id"], "no_logs"), True)


def _del_ask(call, u, p, _=""):
    uid = u["user_id"]
    answer(call)
    render(call, head(uid, f"{E('bot')} {h(p['name'][:18])}") + f"{E('warn')} {t(uid, 'delete_confirm', name=h(p['name']))}",
           kb([btn(f"{P('trash')} {t(uid, 'yes_delete')}", f"pr:delok:{p['id']}"), btn(f"{P('no')} {t(uid, 'cancel')}", f"pr:open:{p['id']}")]))


def _del_ok(call, u, p, _=""):
    answer(call, "🗑")
    procs.delete_project(p)
    db.log_admin(u["user_id"], "project_delete", f"{p['name']} owner={p['owner_id']}") if u["user_id"] == C.OWNER_ID else None
    render(call, head(u["user_id"]) + f"{E('ok')} {t(u['user_id'], 'deleted')}", kb(nav(u["user_id"], "pr:list:0")))


def _backup(call, u, p, _=""):
    uid = u["user_id"]
    if not db.has_feature(p["owner_id"], "backups"):
        return answer(call, t(uid, "feature_locked"), True)
    answer(call, "💾")
    try:
        z = procs.backup_project(p)
        if z.stat().st_size >= 49 * 1024 * 1024:
            return answer(call, t(uid, "backup_too_big"), True)
        send_doc(call.message.chat.id, z, f"💾 {h(p['name'])} • {db.fmt_ts(db.ts())}")
    except Exception as e:
        log.error("yedek hatası: %s", e, exc_info=True)
        answer(call, t(uid, "error_generic"), True)


def _toggle_ar(call, u, p, _=""):
    if not db.has_feature(p["owner_id"], "autorestart"):
        return answer(call, t(u["user_id"], "feature_locked"), True)
    db.x("UPDATE projects SET auto_restart=? WHERE id=?", (0 if p["auto_restart"] else 1, p["id"]))
    answer(call)
    _refresh(call, u, p["id"])


def _toggle_wdx(call, u, p, _=""):
    if u["user_id"] != C.OWNER_ID:
        return answer(call)
    db.x("UPDATE projects SET wd_exempt=? WHERE id=?", (0 if p["wd_exempt"] else 1, p["id"]))
    answer(call)
    _refresh(call, u, p["id"])


def _keep(call, u, p, _=""):
    answer(call, "✅")
    watchdog.touch_activity(p["id"])
    _refresh(call, u, p["id"])


# ══════════════════════════════════════════════════════════════════════════════
# İnaktivite uyarısı butonları
# ══════════════════════════════════════════════════════════════════════════════
@route("wd")
def cb_wd(call, u, act="keep", pid=""):
    p = _get(call, u, pid)
    if p is None:
        return
    uid = u["user_id"]
    if act == "keep":
        watchdog.touch_activity(pid)
        answer(call, "✅")
        render(call, f"{E('ok')} " + t(uid, "wd_kept", name=h(p["name"])), kb([btn(f"{P('bot')} {h(p['name'][:20])}", f"pr:open:{pid}")]))
    else:
        procs.stop(p)
        db.x("UPDATE projects SET wd_state='ok', wd_warned_at=NULL WHERE id=?", (pid,))
        answer(call)
        render(call, f"{E('stop')} " + t(uid, "stopped"), kb([btn(f"{P('bot')} {h(p['name'][:20])}", f"pr:open:{pid}")]))


# ══════════════════════════════════════════════════════════════════════════════
# Ortam değişkenleri
# ══════════════════════════════════════════════════════════════════════════════
def _env(call, u, p, note=""):
    uid = u["user_id"]
    if not db.has_feature(p["owner_id"], "envvars"):
        return answer(call, t(uid, "feature_locked"), True)
    answer(call)
    rows_env = db.q("SELECT key FROM project_env WHERE project_id=? ORDER BY key", (p["id"],))
    txt = head(uid, f"{E('bot')} {h(p['name'][:18])}", f"{E('env')} {h(t(uid, 'envvars'))}") + t(uid, "env_help")
    rows = []
    for i, r in enumerate(rows_env):
        txt += f"\n• <code>{h(r['key'])}</code> = ••••"
        rows.append([btn(f"🗑 {r['key'][:28]}", f"pr:envdel:{p['id']}:{i}")])
    rows.insert(0, [btn(f"➕ {t(uid, 'env_add')}", f"pr:envadd:{p['id']}")])
    rows.append(nav(uid, f"pr:open:{p['id']}"))
    render(call, txt, kb(*rows))


_ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")
# Yasak kalıplar: LD_*, PYTHON*, NODE_*, BASH_ENV, GCONV_PATH ile başlayanlar
_ENV_BLOCK_PREFIXES = ("LD_", "PYTHON", "NODE_", "BASH_ENV", "GCONV_PATH")


def _is_env_blocked(key: str) -> bool:
    """Env variable engellenmeli mi?"""
    k = key.upper()
    return any(k.startswith(p) for p in _ENV_BLOCK_PREFIXES)


def _env_add(call, u, p, _=""):
    answer(call)
    ask(u["user_id"], chat_of(call), t(u["user_id"], "env_ask"), _env_save, p["id"], back=f"pr:env:{p['id']}")


def _env_save(m, u, pid):
    uid = u["user_id"]
    p = db.q("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not p or (p["owner_id"] != uid and uid != C.OWNER_ID):
        return
    text = (m.text or "").strip()
    try:
        bot.delete_message(m.chat.id, m.message_id)     # sırrı sohbetten sil
    except Exception:
        pass
    if "=" not in text:
        return send(uid, t(uid, "env_bad"))
    k, v = text.split("=", 1)
    k, v = k.strip(), v.strip()
    if not _ENV_KEY.match(k) or _is_env_blocked(k) or not v or len(v) > 1000:
        return send(uid, t(uid, "env_bad"))
    n = db.q("SELECT COUNT(*) AS c FROM project_env WHERE project_id=?", (pid,), one=True)["c"]
    if n >= 30:
        return send(uid, t(uid, "env_limit"))
    db.x("INSERT INTO project_env(project_id,key,value) VALUES(?,?,?) ON CONFLICT(project_id,key) DO UPDATE SET value=excluded.value",
         (pid, k, v))
    send(uid, f"{E('ok')} " + t(uid, "env_saved", k=h(k)), kb([btn(f"{P('env')} {t(uid, 'envvars')}", f"pr:env:{pid}")]))


def _env_del(call, u, p, idx):
    rows_env = db.q("SELECT key FROM project_env WHERE project_id=? ORDER BY key", (p["id"],))
    try:
        db.x("DELETE FROM project_env WHERE project_id=? AND key=?", (p["id"], rows_env[int(idx)]["key"]))
    except Exception:
        pass
    _env(call, u, p)


# ══════════════════════════════════════════════════════════════════════════════
# Yükleme
# ══════════════════════════════════════════════════════════════════════════════
@route("up")
def cb_upload_info(call, u, act="info"):
    uid = u["user_id"]
    answer(call)
    cap = db.capacity(u)
    used = db.q("SELECT COUNT(*) AS c FROM projects WHERE owner_id=?", (uid,), one=True)["c"]
    render(call, head(uid, f"{E('upload')} {h(t(uid, 'upload_bot'))}") +
           t(uid, "upload_help", used=used, cap=cap if cap < 900 else "∞", mb=C.MAX_UPLOAD_MB),
           kb(nav(uid)))


def _notify_admin_flag(u, name, scan, verdict, path: Path = None):
    cap = (f"🚩 <b>İçerik {'ENGELLENDİ' if verdict == 'block' else 'İNCELEME'}</b>\n👤 <code>{u['user_id']}</code> "
           f"@{h(u.get('username') or '-')}\n📝 {h(name)}\n🔎 {h(scan)}")
    if path and path.exists():
        send_doc(C.OWNER_ID, path, cap)
    else:
        send(C.OWNER_ID, cap)


def _handle_doc(m, u):
    """Menüde olmadan gelen dosya: yeni proje yükleme."""
    process_upload(m, u)


DEFAULT_DOC[0] = _handle_doc


def process_upload(m, u, replace_id: str = None):
    uid = u["user_id"]
    chat = m.chat.id
    doc = m.document
    if not doc:
        return send(chat, t(uid, "expect_file"))
    if not db.has_feature(uid, "hosting"):
        return send(chat, f"{E('lock')} " + t(uid, "feature_locked"))
    left = guard.upload_blocked(uid)
    if left:
        return send(chat, f"{E('warn')} " + t(uid, "upload_blocked", d=db.fmt_dur(left)))
    name = doc.file_name or "upload"
    ext = Path(name).suffix.lower()
    if ext not in C.UPLOAD_EXT:
        return send(chat, f"{E('no')} " + t(uid, "upload_bad_ext"))
    if (doc.file_size or 0) > C.MAX_UPLOAD_MB * 1024 * 1024:
        return send(chat, f"{E('no')} " + t(uid, "upload_too_big", mb=C.MAX_UPLOAD_MB))
    if not replace_id:
        used = db.q("SELECT COUNT(*) AS c FROM projects WHERE owner_id=?", (uid,), one=True)["c"]
        if used >= db.capacity(u):
            return send(chat, f"{E('lock')} " + t(uid, "capacity_full"), kb([btn(f"{P('plan')} {t(uid, 'plan_features')}", "plan:home")]))
    st = send(chat, f"{E('hourglass')} " + t(uid, "uploading"))
    tmp_dir = C.TEMP_DIR / f"up_{uid}_{int(time.time())}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        info = bot.get_file(doc.file_id)
        data = bot.download_file(info.file_path)
        src = tmp_dir / re.sub(r"[^\w.\-]", "_", name)
        src.write_bytes(data)
        pid = replace_id or procs.new_id()
        stage = tmp_dir / "stage"
        stage.mkdir()
        if ext == ".zip":
            try:
                procs.safe_extract(src, stage)
            except ValueError as e:
                return send(chat, f"{E('no')} " + t(uid, "zip_bad", why=h(str(e))))
            except Exception:
                return send(chat, f"{E('no')} " + t(uid, "zip_bad", why="zip"))
        else:
            shutil.copy(src, stage / src.name)
        main, ptype = procs.detect_main(stage)
        if not main:
            return send(chat, f"{E('no')} " + t(uid, "no_main"))
        sc = guard.scan_dir(stage, [name])
        verdict = sc.verdict
        tokens = procs.find_tokens(stage)
        if C.BOT_TOKEN and C.BOT_TOKEN in tokens:
            return send(chat, f"{E('no')} " + t(uid, "token_is_platform"))
        if verdict == "block":
            n, blocked = guard.register_rejection(uid, "upload", sc.summary())
            db.log_event("upload_blocked", sc.summary(), str(uid))
            _notify_admin_flag(u, name, sc.summary(), "block", src)
            return send(chat, f"{E('no')} " + t(uid, "upload_blocked_content", n=n, lim=db.get("strike_limit"))
                        + (f"\n{E('warn')} " + t(uid, "upload_suspended", h=db.get("strike_block_hours")) if blocked else ""))
        if replace_id:
            if verdict == "review":
                _notify_admin_flag(u, name, sc.summary(), "review", src)
                return send(chat, f"{E('warn')} " + t(uid, "update_flagged"))
            return _apply_update(m, u, replace_id, stage, main, ptype)
        ident = procs.bot_identity(tokens) if tokens else None
        need_review = verdict == "review" or (db.get("approve_free_uploads") and db.effective_plan(u) == "free" and uid != C.OWNER_ID)
        dest = C.PROJECTS_DIR / pid
        shutil.move(str(stage), str(dest))
        pname = re.sub(r"[^\w.\- ]", "_", Path(name).stem)[:30] or "bot"
        db.x("INSERT INTO projects(id,owner_id,name,ptype,main_file,path,status,bot_username,last_activity,deps_state,created_at) "
             "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
             (pid, uid, pname, ptype, main, str(dest), "pending" if need_review else "stopped", ident, db.ts(),
              "none", db.ts()))
        db.log_event("upload", f"{pname} {ptype} scan={verdict}", pid)
        if need_review:
            approvals.create("project", uid, pid, {"name": pname, "scan": sc.summary() if verdict == "review" else "manual-approval"})
            if verdict == "review":
                _notify_admin_flag(u, name, sc.summary(), "review", None)
            return send(chat, f"{E('hourglass')} " + t(uid, "upload_pending"), kb([btn(f"{P('bot')} {t(uid, 'my_bots')}", "pr:list:0")]))
        _begin_install(pid, uid, chat, pname, ident)
    except Exception as e:
        log.error("yükleme hatası: %s", e, exc_info=True)
        send(chat, f"{E('no')} " + t(uid, "error_generic"))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if st is not None:
            try:
                bot.delete_message(chat, st.message_id)
            except Exception:
                pass


def _begin_install(pid, uid, chat, pname, ident):
    send(chat, f"{E('ok')} " + t(uid, "upload_ok", name=h(pname), ident=(f"@{h(ident)}" if ident else "-")) + "\n" +
         f"{E('hourglass')} " + t(uid, "deps_installing_now"))

    def done(ok, summary):
        send(chat, f"{E('ok') if ok else E('warn')} " + t(uid, "deps_done" if ok else "deps_failed", s=h(summary[:200])),
             kb([btn(f"{P('run')} {t(uid, 'start')}", f"pr:start:{pid}"), btn(f"{P('bot')} {t(uid, 'my_bots')}", f"pr:open:{pid}")]))
    procs.install_deps(pid, on_done=done)


def _apply_update(m, u, pid, stage: Path, main, ptype):
    """Güncelleme: onaya düşsün, projeyi pending yap ve durdur."""
    uid, chat = u["user_id"], m.chat.id
    p = db.q("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not p:
        return send(chat, t(uid, "proj_gone"))
    
    # Mevcut dosyaları stage'e taşı (geri alma için)
    d = procs.pdir(p)
    backup_dir = C.TEMP_DIR / f"backup_{pid}_{int(time.time())}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    keep = {".deps", "node_modules", "output.log"}
    for e in list(d.iterdir()):
        if e.name in keep:
            continue
        shutil.move(str(e), str(backup_dir / e.name))
    
    # Yeni dosyaları yerleştir
    for e in stage.iterdir():
        shutil.move(str(e), str(d / e.name))
    
    # Projeyi pending yap ve durdur
    was_running = p["status"] == "running"
    if was_running:
        procs.stop(p)
    db.x("UPDATE projects SET status='pending', main_file=?, ptype=? WHERE id=?", (main, ptype, pid))
    
    # Onay talebi oluştur
    sc = guard.scan_dir(stage, [p["name"]])
    approvals.create("project", uid, pid, {"name": p["name"], "scan": sc.summary(), "update": True})
    
    send(chat, f"{E('hourglass')} " + t(uid, "upload_pending") + " (güncelleme onaya gönderildi)")


def _update_ask(call, u, p, _=""):
    """Güncelleme: pending ise reddet."""
    answer(call)
    if p["status"] == "pending":
        return answer(call, t(u["user_id"], "still_pending"), True)
    ask(u["user_id"], chat_of(call), t(u["user_id"], "update_ask"), _update_got, p["id"], accept="file", back=f"pr:open:{p['id']}")


def _update_got(m, u, pid):
    process_upload(m, u, replace_id=pid)


# ── onay kancaları ───────────────────────────────────────────────────────────
def _proj_ok(row, pl):
    pid = row["ref"]
    p = db.q("SELECT * FROM projects WHERE id=?", (pid,), one=True)
    if not p:
        return "Proje bulunamadı."
    db.x("UPDATE projects SET status='stopped' WHERE id=?", (pid,))
    uid = p["owner_id"]
    send(uid, f"{E('ok')} " + t(uid, "project_approved", name=h(p["name"])) + "\n" + f"{E('hourglass')} " + t(uid, "deps_installing_now"))

    def done(ok, summary):
        send(uid, f"{E('ok') if ok else E('warn')} " + t(uid, "deps_done" if ok else "deps_failed", s=h(summary[:200])),
             kb([btn(f"{P('run')} {t(uid, 'start')}", f"pr:start:{pid}")]))
    procs.install_deps(pid, on_done=done)
    return "Proje onaylandı, kurulum başladı."


def _proj_no(row, pl):
    p = db.q("SELECT * FROM projects WHERE id=?", (row["ref"],), one=True)
    if p:
        procs.delete_project(p)
    send(row["user_id"], f"{E('no')} " + t(row["user_id"], "project_rejected"))


def _proj_file(row):
    p = db.q("SELECT * FROM projects WHERE id=?", (row["ref"],), one=True)
    return procs.zip_dir(procs.pdir(p), C.TEMP_DIR / f"review_{p['id']}.zip") if p else None


approvals.ON_OK["project"], approvals.ON_NO["project"], approvals.FILE_OF["project"] = _proj_ok, _proj_no, _proj_file


# ══════════════════════════════════════════════════════════════════════════════
# Dosya yöneticisi (hafif)
# ══════════════════════════════════════════════════════════════════════════════
FM: dict = {}
_HIDDEN = {".deps", "node_modules", "__pycache__", ".git", "venv"}


def _fm_root(s) -> Path:
    return procs.pdir({"id": s["pid"]})


def _fm_safe(s, rel: str):
    root = _fm_root(s).resolve()
    tgt = (root / rel).resolve()
    if tgt != root and root not in tgt.parents:
        return None
    return tgt


def _fm_list(s) -> list:
    d = _fm_safe(s, s["cwd"])
    if not d or not d.is_dir():
        return []
    items = [e for e in d.iterdir() if e.name not in _HIDDEN]
    items.sort(key=lambda e: (not e.is_dir(), e.name.lower()))
    return items[:40]


def _fm_render(call, u, note=""):
    uid = u["user_id"]
    s = FM.get(uid)
    if not s:
        return render(call, t(uid, "session_expired"), kb(nav(uid)))
    p = db.q("SELECT * FROM projects WHERE id=?", (s["pid"],), one=True)
    items = _fm_list(s)
    s["items"] = [e.name for e in items]
    txt = head(uid, f"{E('bot')} {h(p['name'][:14])}", f"{E('files')} /{h(s['cwd'])}") + (note + "\n" if note else "")
    rows = []
    for i, e in enumerate(items):
        lab = ("📂 " if e.is_dir() else "📄 ") + e.name[:26] + ("" if e.is_dir() else f"  ({human_size(e.stat().st_size)})")
        rows.append([btn(lab, f"fm:cd:{i}" if e.is_dir() else f"fm:file:{i}")])
    if not items:
        txt += t(uid, "fm_empty")
    ctl = []
    if s["cwd"]:
        ctl.append(btn(f"⬆️ {t(uid, 'fm_up')}", "fm:up"))
    ctl.append(btn(f"{P('upload')} {t(uid, 'fm_put')}", "fm:put"))
    rows.append(ctl)
    rows.append(nav(uid, f"pr:open:{s['pid']}"))
    render(call, txt, kb(*rows))


@route("fm")
def cb_fm(call, u, act="open", arg=""):
    uid = u["user_id"]
    if act == "open":
        p = _get(call, u, arg)
        if p is None:
            return
        if not db.has_feature(p["owner_id"], "files"):
            return answer(call, t(uid, "feature_locked"), True)
        FM[uid] = {"pid": p["id"], "cwd": "", "items": []}
        answer(call)
        return _fm_render(call, u)
    s = FM.get(uid)
    if not s:
        answer(call, t(uid, "session_expired"), True)
        return
    p = db.q("SELECT * FROM projects WHERE id=?", (s["pid"],), one=True)
    if not p or (p["owner_id"] != uid and uid != C.OWNER_ID):
        return answer(call)
    answer(call)
    if act == "up":
        s["cwd"] = str(Path(s["cwd"]).parent) if Path(s["cwd"]).parent != Path(".") else ""
        return _fm_render(call, u)
    if act == "back":
        return _fm_render(call, u)
    if act == "put":
        if p["status"] == "pending":
            return answer(call, t(uid, "still_pending"), True)
        return ask(uid, chat_of(call), t(uid, "fm_put_ask"), _fm_put, accept="file", back="fm:back")
    try:
        name = s["items"][int(arg)]
    except Exception:
        return _fm_render(call, u)
    rel = str(Path(s["cwd"]) / name) if s["cwd"] else name
    tgt = _fm_safe(s, rel)
    if not tgt or not tgt.exists():
        return _fm_render(call, u)
    if act == "cd":
        s["cwd"] = rel
        return _fm_render(call, u)
    if act == "file":
        s["sel"] = rel
        size = tgt.stat().st_size
        txt = head(uid, f"{E('files')} {h(name[:24])}") + f"📄 <code>{h(rel)}</code>\n💾 {human_size(size)}"
        rows = [[btn(f"👁 {t(uid, 'fm_view')}", f"fm:view:{arg}"), btn(f"⬇️ {t(uid, 'download')}", f"fm:dl:{arg}")],
                [btn(f"{P('trash')} {t(uid, 'delete')}", f"fm:rm:{arg}")], nav(uid, "fm:back")]
        return render(call, txt, kb(*rows))
    if act == "view":
        if tgt.suffix.lower() not in C.TEXT_EXT or tgt.stat().st_size > 200_000:
            return answer(call, t(uid, "fm_no_preview"), True)
        body = tgt.read_text(encoding="utf-8", errors="ignore")[:3000]
        return render(call, head(uid, f"{E('files')} {h(name[:24])}") + f"<pre>{h(body)}</pre>",
                      kb([btn(f"⬇️ {t(uid, 'download')}", f"fm:dl:{arg}")], nav(uid, f"fm:file:{arg}")))
    if act == "dl":
        if tgt.stat().st_size < 49 * 1024 * 1024:
            send_doc(call.message.chat.id, tgt, h(rel))
        return
    if act == "rm":
        if p["status"] == "pending":
            return answer(call, t(uid, "still_pending"), True)
        return render(call, head(uid, f"{E('files')} {h(name[:24])}") + f"{E('warn')} {t(uid, 'delete_confirm', name=h(rel))}",
                      kb([btn(f"{P('trash')} {t(uid, 'yes_delete')}", f"fm:rmok:{arg}"), btn(f"{P('no')} {t(uid, 'cancel')}", "fm:back")]))
    if act == "rmok":
        if tgt.name == p["main_file"] and not s["cwd"]:
            return answer(call, t(uid, "fm_main_protected"), True)
        shutil.rmtree(tgt, ignore_errors=True) if tgt.is_dir() else tgt.unlink(missing_ok=True)
        return _fm_render(call, u, f"{E('ok')} {t(uid, 'deleted')}")


def _fm_put(m, u):
    """Dosya yükleme: .py/.js/.sh ise onaya düşsün."""
    uid = u["user_id"]
    s = FM.get(uid)
    doc = m.document
    if not s or not doc:
        return send(uid, t(uid, "session_expired"))
    if (doc.file_size or 0) > C.MAX_UPLOAD_MB * 1024 * 1024:
        return send(uid, t(uid, "upload_too_big", mb=C.MAX_UPLOAD_MB))
    name = re.sub(r"[^\w.\-]", "_", doc.file_name or "file")
    tgt = _fm_safe(s, str(Path(s["cwd"]) / name))
    if not tgt:
        return send(uid, t(uid, "error_generic"))
    
    sc = guard.Scan()
    data = bot.download_file(bot.get_file(doc.file_id).file_path)
    text = data.decode("utf-8", errors="ignore")
    
    # .py/.js/.sh dosyaları: tara ve onaya düşür
    if tgt.suffix.lower() in (".py", ".js", ".sh"):
        guard.scan_text(text, name, sc)
        if sc.verdict == "block":
            guard.register_rejection(uid, "fm_put", sc.summary())
            return send(uid, f"{E('no')} " + t(uid, "upload_blocked_content", n=db.recent_strikes(uid), lim=db.get("strike_limit")))
        if sc.verdict == "review":
            # Onaya düşür: dosyayı geçici klasöre koy, onay beklet
            pending_dir = C.TEMP_DIR / f"fm_pending_{uid}_{int(time.time())}"
            pending_dir.mkdir(parents=True, exist_ok=True)
            pending_file = pending_dir / name
            pending_file.write_bytes(data)
            # Onay talebi oluştur
            approvals.create("file", uid, str(pending_file), {"name": name, "scan": sc.summary(), "target": str(tgt)})
            return send(uid, f"{E('hourglass')} " + t(uid, "upload_pending") + " (dosya onaya gönderildi)")
    
    # Temiz dosya: doğrudan yaz
    tgt.parent.mkdir(parents=True, exist_ok=True)
    tgt.write_bytes(data)
    send(uid, f"{E('ok')} " + t(uid, "fm_saved", name=h(name)), kb([btn(f"{P('files')} {t(uid, 'files')}", "fm:back")]))
