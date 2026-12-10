"""Arka plan gözetmeni (60 sn'de bir).

İnaktivite akışı (admin panelinden süreleri değiştirilebilir):
  çalışıyor ──(idle_hours kimse kullanmadı)──▶ UYARI (sahibine buton)
  UYARI ──(reply_hours cevap yok)──▶ DURDURULDU
  DURDURULDU ──(delete_hours aktif edilmedi)──▶ SİLİNİR + dosya yedeği admin'e gider

"Kullanım" tespiti (sezgisel): son 5 dk'da botun log çıktısı büyüdü veya CPU harcadı; ayrıca
sahibi paneli/botu açtıysa, "kullanıyorum" butonuna bastıysa aktif sayılır.
"""
import threading
import time

from . import config as C
from . import db, procs
from .core import log
from .i18n import t
from .ui import E, P, btn, h, kb, send, send_doc

_last_sample: dict = {}
_over_mem: dict = {}
_started = [False]
SAMPLE_EVERY = 300


def mem_limit_mb(owner_id: int) -> int:
    u = db.get_user(owner_id)
    if not u or owner_id == C.OWNER_ID:
        return 4096
    return int(db.get(f"mem_{db.effective_plan(u)}"))


def _exempt(p: dict) -> bool:
    if p["wd_exempt"] or p["owner_id"] == C.OWNER_ID:
        return True
    u = db.get_user(p["owner_id"])
    return bool(u and db.get("wd_exempt_premium") and db.effective_plan(u) == "premium")


def touch_activity(pid: str):
    db.x("UPDATE projects SET last_activity=?, wd_state='ok', wd_warned_at=NULL WHERE id=?", (db.ts(), pid))


# ── çökme yönetimi ───────────────────────────────────────────────────────────
def _handle_crash(p: dict):
    uid = p["owner_id"]
    db.x("UPDATE projects SET status='stopped', pid=NULL WHERE id=?", (p["id"],))
    procs.running.pop(p["id"], None)
    tail = procs.tail_log(procs.pdir(p), 6)[-350:]
    db.log_event("crash", tail[:200], p["id"])
    now = db.ts()
    window, count = p["restart_window"], p["restarts_hour"]
    if now - window > 3600:
        window, count = now, 0
    allowed = (p["auto_restart"] and db.has_feature(uid, "autorestart")
               and count < db.get("autorestart_max") and p["wd_state"] != "idle_stopped")
    if not allowed:
        send(uid, f"{E('red')} " + t(uid, "crash_stopped", name=h(p["name"])) + f"\n<code>{h(tail)}</code>",
             kb([btn(f"{P('run')} {t(uid, 'start')}", f"pr:start:{p['id']}"), btn(f"{P('logs')} {t(uid, 'logs')}", f"pr:logs:{p['id']}")]))
        return
    db.x("UPDATE projects SET restart_window=?, restarts_hour=? WHERE id=?", (window, count + 1, p["id"]))
    time.sleep(min(2 ** count, 30))
    fresh = db.q("SELECT * FROM projects WHERE id=?", (p["id"],), one=True)
    if not fresh:
        return
    ok, msg = procs.start(fresh)
    if ok:
        send(uid, f"{E('restart')} " + t(uid, "crash_restarted", name=h(p["name"]), n=count + 1, m=db.get("autorestart_max")))
    else:
        send(uid, f"{E('red')} " + t(uid, "crash_stopped", name=h(p["name"])) + f"\n<code>{h(msg[-300:])}</code>")


# ── inaktivite ───────────────────────────────────────────────────────────────
def _inactivity(p: dict, now: int):
    if not db.get("wd_enabled") or _exempt(p):
        return
    uid = p["owner_id"]
    idle = db.get("wd_idle_hours") * 3600
    reply = db.get("wd_reply_hours") * 3600
    if p["status"] == "running":
        if p["wd_state"] == "ok" and now - p["last_activity"] >= idle:
            db.x("UPDATE projects SET wd_state='warned', wd_warned_at=? WHERE id=?", (now, p["id"]))
            send(uid, f"{E('clock')} " + t(uid, "wd_warn", name=h(p["name"]), h=db.get("wd_idle_hours"),
                                         r=db.get("wd_reply_hours")),
                 kb([btn(f"{P('ok')} {t(uid, 'wd_keep')}", f"wd:keep:{p['id']}"),
                     btn(f"{P('stop')} {t(uid, 'stop')}", f"wd:stop:{p['id']}")]))
            db.log_event("wd_warn", "", p["id"])
        elif p["wd_state"] == "warned" and p["wd_warned_at"] and now - p["wd_warned_at"] >= reply:
            procs.stop(p)
            db.x("UPDATE projects SET wd_state='idle_stopped', wd_stopped_at=? WHERE id=?", (now, p["id"]))
            send(uid, f"{E('stop')} " + t(uid, "wd_stopped", name=h(p["name"]), d=db.get("wd_delete_hours")),
                 kb([btn(f"{P('run')} {t(uid, 'start')}", f"pr:start:{p['id']}")]))
            db.log_event("wd_stop", "", p["id"])
    elif p["wd_state"] == "idle_stopped" and p["wd_stopped_at"]:
        if now - p["wd_stopped_at"] >= db.get("wd_delete_hours") * 3600:
            _delete_idle(p)


def _delete_idle(p: dict):
    uid = p["owner_id"]
    try:
        z = procs.backup_project(p)
        size = z.stat().st_size
        u = db.get_user(uid) or {}
        cap = (f"🗑 <b>Otomatik silindi (inaktivite)</b>\n🤖 {h(p['name'])} (<code>{p['id']}</code>)\n"
               f"👤 <code>{uid}</code> @{h(u.get('username') or '-')}\n📅 {db.fmt_ts(db.ts())}")
        if size < 49 * 1024 * 1024:
            send_doc(C.OWNER_ID, z, cap)
        else:
            send(C.OWNER_ID, cap + f"\n⚠️ Yedek {size // 1048576} MB, Telegram sınırını aştı; sunucuda: <code>{h(z.name)}</code>")
    except Exception as e:
        log.error("idle yedek hatası: %s", e, exc_info=True)
        send(C.OWNER_ID, f"⚠️ {h(p['name'])} silinirken yedek alınamadı: {h(e)}")
    procs.delete_project(p)
    send(uid, f"{E('trash')} " + t(uid, "wd_deleted", name=h(p["name"])))
    db.log_event("wd_delete", p["name"], p["id"])


# ── ana tick ─────────────────────────────────────────────────────────────────
def tick():
    now = db.ts()
    for p in db.q("SELECT * FROM projects WHERE status IN ('running','stopped')"):
        try:
            if p["status"] == "running":
                if not procs.is_alive(p):
                    threading.Thread(target=_handle_crash, args=(p,), daemon=True).start()
                    continue
                us = procs.usage(p)
                lim = mem_limit_mb(p["owner_id"])
                if us["rss"] > lim:
                    _over_mem[p["id"]] = _over_mem.get(p["id"], 0) + 1
                    if _over_mem[p["id"]] >= 2:
                        _over_mem.pop(p["id"], None)
                        procs.stop(p)
                        db.log_event("mem_kill", f"{us['rss']:.0f}/{lim}MB", p["id"])
                        send(p["owner_id"], f"{E('warn')} " + t(p["owner_id"], "mem_killed", name=h(p["name"]),
                                                               used=int(us["rss"]), lim=lim))
                        continue
                else:
                    _over_mem.pop(p["id"], None)
                if now - _last_sample.get(p["id"], 0) >= SAMPLE_EVERY:
                    first = p["id"] not in _last_sample
                    _last_sample[p["id"]] = now
                    logf = procs.pdir(p) / "output.log"
                    size = logf.stat().st_size if logf.exists() else 0
                    cpu_d = us["cpu_time"] - p["cpu_seen"]
                    grew = size - p["log_seen"] > 0
                    if not first and (cpu_d * 1000 >= db.get("wd_cpu_ms") or grew):
                        db.x("UPDATE projects SET last_activity=? WHERE id=?", (now, p["id"]))
                    db.x("UPDATE projects SET cpu_seen=?, log_seen=? WHERE id=?", (us["cpu_time"], size, p["id"]))
            _inactivity(p, now)
        except Exception as e:
            log.error("watchdog proje hatası %s: %s", p.get("id"), e, exc_info=True)


def expire_plans():
    now = db.ts()
    for u in db.q("SELECT * FROM users WHERE plan!='free' AND plan_expires IS NOT NULL AND plan_expires<?", (now,)):
        db.user_update(u["user_id"], plan="free", plan_expires=None)
        db.log_event("plan_expired", u["plan"], str(u["user_id"]))
        send(u["user_id"], f"{E('warn')} " + t(u["user_id"], "plan_expired"))


def _marker_due(key: str, every_s: int) -> bool:
    last = int(db.raw_get(key, "0") or 0)
    if db.ts() - last >= every_s:
        db.raw_put(key, db.ts())
        return True
    return False


def loop():
    from . import backup, sites  # geç içe aktarma
    time.sleep(8)
    while True:
        try:
            tick()
            expire_plans()
            if _marker_due("m:backup", max(1, db.get("backup_hours")) * 3600):
                backup.core_backup()
            hr = (time.gmtime(db.ts() + C.TZ_OFFSET_HOURS * 3600)).tm_hour
            if hr == db.get("report_hour") and _marker_due("m:report", 20 * 3600):
                backup.daily_report()
            sites.flush_hits()
        except Exception as e:
            log.error("watchdog döngü hatası: %s", e, exc_info=True)
        time.sleep(60)


def reconcile_on_boot():
    """Konteyner yeniden başlarsa: çalışıyor görünen botları kontrol et, auto_restart olanları aç."""
    def work():
        time.sleep(5)
        for p in db.q("SELECT * FROM projects WHERE status='running'"):
            if procs.is_alive(p):
                continue
            db.x("UPDATE projects SET status='stopped', pid=NULL WHERE id=?", (p["id"],))
            d = procs.pdir(p)
            if not d.exists():
                continue
            if p["ptype"] == "py" and not (d / ".deps").exists() and p["deps_state"] != "none":
                ev = threading.Event()
                procs.install_deps(p["id"], on_done=lambda ok, s: ev.set())
                ev.wait(timeout=900)
            fresh = db.q("SELECT * FROM projects WHERE id=?", (p["id"],), one=True)
            ok, msg = procs.start(fresh)
            db.log_event("boot_restart", f"{ok} {msg[:80]}", p["id"])
            time.sleep(2)
    threading.Thread(target=work, name="kex-reconcile", daemon=True).start()


def start_background():
    if _started[0]:
        return
    _started[0] = True
    threading.Thread(target=loop, name="kex-watchdog", daemon=True).start()
    reconcile_on_boot()
