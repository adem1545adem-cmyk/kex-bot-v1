"""Compute / "GPU" iş motoru.

Kullanıcı bir Python betiği (veya main.py içeren zip) gönderir; iş kuyruğa girer, sunucunun
kaynaklarıyla (CPU, varsa NVIDIA GPU) limitli ve süre sınırlı çalıştırılır; çıktı klasörü
(`output/`) ve log kullanıcıya geri gönderilir.

DÜRÜST NOT: Railway standart planlarında GPU YOKTUR. Sunucuda `nvidia-smi` varsa (GPU'lu bir
VDS/sunucuya taşırsan) otomatik algılanır ve işler CUDA'yı görür; yoksa işler CPU'da koşar.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil

from . import approvals, db, guard, procs
from . import config as C
from .core import log
from .ui import E, P, btn, h, kb, send, send_doc

_cv = threading.Condition()
_claim_lock = threading.Lock()
_started = [False]
_cancel: set = set()

MAX_QUEUED_PER_USER = 5


# ── bilgi ────────────────────────────────────────────────────────────────────
def gpu_info():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total,memory.used,utilization.gpu,driver_version",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6)
        if r.returncode != 0 or not r.stdout.strip():
            return None
        out = []
        for line in r.stdout.strip().splitlines():
            n, mt, mu, ut, dv = [x.strip() for x in line.split(",")]
            out.append({"name": n, "mem_total": int(float(mt)), "mem_used": int(float(mu)),
                        "util": int(float(ut)), "driver": dv})
        return out
    except Exception:
        return None


def limits_for(uid: int) -> dict:
    u = db.get_user(uid)
    plan = db.effective_plan(u) if u else "free"
    if uid == C.OWNER_ID:
        return {"timeout": 6 * 3600, "mem": 8192, "parallel": 2, "plan": plan}
    return {"timeout": int(db.get(f"jobt_{plan}")), "mem": int(db.get(f"jobm_{plan}")),
            "parallel": 2 if plan == "premium" else 1, "plan": plan}


def user_jobs(uid: int, limit: int = 8) -> list:
    return db.q("SELECT * FROM jobs WHERE owner_id=? ORDER BY created_at DESC LIMIT ?", (uid, limit))


def queue_stats() -> dict:
    r = db.q("SELECT status, COUNT(*) AS c FROM jobs WHERE status IN ('queued','running','pending_approval') GROUP BY status")
    return {x["status"]: x["c"] for x in r}


# ── iş oluşturma ─────────────────────────────────────────────────────────────
def create_job(uid: int, chat_id: int, name: str, src: Path = None, code_text: str = None) -> tuple:
    """(ok, durum_anahtarı, ekstra) -- durum: queued|review|blocked|too_many|bad_zip|no_main|bad_file"""
    active = db.q("SELECT COUNT(*) AS c FROM jobs WHERE owner_id=? AND status IN ('queued','running','pending_approval')",
                  (uid,), one=True)["c"]
    if active >= MAX_QUEUED_PER_USER:
        return False, "too_many", ""
    jid = procs.new_id()
    jd = C.JOBS_DIR / jid
    code = jd / "code"
    code.mkdir(parents=True, exist_ok=True)
    (jd / "output").mkdir(exist_ok=True)
    try:
        if code_text is not None:
            (code / "main.py").write_text(code_text, encoding="utf-8")
        elif src is not None and src.suffix.lower() == ".zip":
            try:
                procs.safe_extract(src, code, max_files=500, max_mb=60)
            except ValueError as e:
                shutil.rmtree(jd, ignore_errors=True)
                return False, "bad_zip", str(e)
            except Exception:
                shutil.rmtree(jd, ignore_errors=True)
                return False, "bad_zip", "zip"
        elif src is not None and src.suffix.lower() == ".py":
            shutil.copy(src, code / "main.py")
        else:
            shutil.rmtree(jd, ignore_errors=True)
            return False, "bad_file", ""
        main, ptype = procs.detect_main(code)
        if main is None or ptype != "py":
            shutil.rmtree(jd, ignore_errors=True)
            return False, "no_main", ""
        sc = guard.scan_dir(code, [name])
        verdict = sc.verdict
        if verdict == "block":
            shutil.rmtree(jd, ignore_errors=True)
            n, blocked = guard.register_rejection(uid, "job", sc.summary())
            db.log_event("job_blocked", sc.summary(), str(uid))
            return False, "blocked", f"{n}|{int(blocked)}|{sc.summary()}"
        lim = limits_for(uid)
        status = "queued"
        if verdict == "review":
            status = "pending_approval"
        db.x("INSERT INTO jobs(id,owner_id,name,status,path,timeout,mem_mb,created_at,chat_id) VALUES(?,?,?,?,?,?,?,?,?)",
             (jid, uid, name[:40], status, str(jd), lim["timeout"], lim["mem"], db.ts(), chat_id))
        if status == "pending_approval":
            approvals.create("job", uid, jid, {"name": name, "scan": sc.summary()})
            return True, "review", jid
        kick()
        return True, "queued", jid
    except Exception:
        shutil.rmtree(jd, ignore_errors=True)
        raise


def cancel_job(jid: str, uid: int) -> bool:
    j = db.q("SELECT * FROM jobs WHERE id=?", (jid,), one=True)
    if not j or (j["owner_id"] != uid and uid != C.OWNER_ID):
        return False
    if j["status"] in ("queued", "pending_approval"):
        db.x("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=?", (db.ts(), jid))
        return True
    if j["status"] == "running":
        _cancel.add(jid)
        return True
    return False


def _ok_job(row, pl):
    jid = row["ref"]
    db.x("UPDATE jobs SET status='queued' WHERE id=? AND status='pending_approval'", (jid,))
    kick()
    send(row["user_id"], f"{E('ok')} " + __import__("kex.i18n", fromlist=["t"]).t(row["user_id"], "job_approved"))
    return "İş kuyruğa alındı."


def _no_job(row, pl):
    jid = row["ref"]
    db.x("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=?", (db.ts(), jid))
    shutil.rmtree(C.JOBS_DIR / jid, ignore_errors=True)
    send(row["user_id"], f"{E('no')} " + __import__("kex.i18n", fromlist=["t"]).t(row["user_id"], "job_rejected"))


def _job_file(row):
    j = db.q("SELECT * FROM jobs WHERE id=?", (row["ref"],), one=True)
    if not j:
        return None
    z = C.TEMP_DIR / f"job_{j['id']}.zip"
    return procs.zip_dir(C.JOBS_DIR / j["id"] / "code", z)


approvals.ON_OK["job"] = _ok_job
approvals.ON_NO["job"] = _no_job
approvals.FILE_OF["job"] = _job_file


# ── işçiler ──────────────────────────────────────────────────────────────────
def kick():
    with _cv:
        _cv.notify_all()


def _claim():
    with _claim_lock:
        if db.q("SELECT COUNT(*) AS c FROM jobs WHERE status='running'", one=True)["c"] >= db.get("compute_workers"):
            return None
        for j in db.q("SELECT * FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 20"):
            lim = limits_for(j["owner_id"])
            run = db.q("SELECT COUNT(*) AS c FROM jobs WHERE owner_id=? AND status='running'", (j["owner_id"],), one=True)["c"]
            if run < lim["parallel"]:
                db.x("UPDATE jobs SET status='running', started_at=? WHERE id=?", (db.ts(), j["id"]))
                return db.q("SELECT * FROM jobs WHERE id=?", (j["id"],), one=True)
        return None


def _worker():
    while True:
        try:
            j = _claim()
            if not j:
                with _cv:
                    _cv.wait(8)
                continue
            _run(j)
        except Exception as e:
            log.error("compute işçi hatası: %s", e, exc_info=True)
            time.sleep(3)


def _install_missing(code: Path, logf) -> None:
    """Sadece PYPI_MAP/allowlist'teki paketleri kur. analyze_imports ile otomatik kurulum YOK."""
    target = code / ".deps"
    req = procs.requirements_file(code)
    names = [] if req else procs.analyze_imports(code, only_missing=True)
    if not req and not names:
        return
    logf.write(f"[kex] bağımlılıklar kuruluyor: {', '.join(names) or 'requirements.txt'}\n")
    logf.flush()
    target.mkdir(exist_ok=True)
    try:
        # requirements.txt varsa doğrula
        if req:
            lines = req.read_text(errors="ignore").splitlines()
            safe_lines = procs._validate_requirements(lines)
            if not safe_lines:
                logf.write("[kex] requirements.txt: şüpheli satır, atlandı\n")
                return
            safe_req = code / ".requirements_safe.txt"
            safe_req.write_text("\n".join(safe_lines), encoding="utf-8")
            r = procs._pip(["--target", str(target), "-r", str(safe_req)], timeout=900)
            safe_req.unlink(missing_ok=True)
        else:
            r = procs._pip(["--target", str(target)] + names, timeout=900)
        if r.returncode != 0:
            logf.write("[kex] pip uyarısı: " + r.stderr[-400:] + "\n")
    except Exception as e:
        logf.write(f"[kex] pip hatası: {e}\n")
    logf.flush()


def _run(j: dict):
    from .i18n import t
    uid, jid = j["owner_id"], j["id"]
    jd = C.JOBS_DIR / jid
    code, out = jd / "code", jd / "output"
    logp = jd / "stdout.log"
    status, exit_code = "done", None
    t0 = time.time()
    try:
        main, _ = procs.detect_main(code)
        with open(logp, "a", encoding="utf-8") as lf:
            _install_missing(code, lf)
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(code), "LANG": "C.UTF-8",
                   "PYTHONUNBUFFERED": "1", "KEX_OUTPUT_DIR": str(out), "TZ": "UTC"}
            if (code / ".deps").is_dir():
                env["PYTHONPATH"] = str(code / ".deps")
            for k in ("CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES", "LD_LIBRARY_PATH"):
                if os.environ.get(k):
                    env[k] = os.environ[k]

            # ── İzolasyon: root ise uid belirle ──────────────────────────────
            popen_kwargs = {
                "cwd": str(code), "stdout": lf, "stderr": subprocess.STDOUT,
                "stdin": subprocess.DEVNULL, "env": env, "start_new_session": True,
            }
            if procs._IS_ROOT:
                job_uid = procs._project_uid(jid)
                try:
                    os.chown(code, job_uid, job_uid)
                    for root, dirs, files in os.walk(code):
                        for dn in dirs:
                            os.chown(os.path.join(root, dn), job_uid, job_uid)
                        for fn in files:
                            os.chown(os.path.join(root, fn), job_uid, job_uid)
                    os.chmod(code, 0o700)
                except Exception:
                    pass
                popen_kwargs.update({"user": job_uid, "group": job_uid, "extra_groups": [], "umask": 0o077})
            popen_kwargs["preexec_fn"] = procs._rlimit_preexec()

            pr = subprocess.Popen([sys.executable, "-u", str(code / main)], **popen_kwargs)
            db.x("UPDATE jobs SET pid=? WHERE id=?", (pr.pid, jid))
            try:
                psutil.Process(pr.pid).rlimit(psutil.RLIMIT_CPU, (j["timeout"] + 30, j["timeout"] + 30))
                psutil.Process(pr.pid).rlimit(psutil.RLIMIT_FSIZE, (1 << 30, 1 << 30))
            except Exception:
                pass
            while pr.poll() is None:
                time.sleep(1)
                el = time.time() - t0
                if jid in _cancel:
                    _cancel.discard(jid)
                    procs._kill_tree(pr.pid)
                    status = "cancelled"
                    break
                if el > j["timeout"]:
                    procs._kill_tree(pr.pid)
                    status = "timeout"
                    break
                try:
                    root = psutil.Process(pr.pid)
                    rss = sum(p.memory_info().rss for p in [root] + root.children(recursive=True)) / 1048576
                    if rss > j["mem_mb"]:
                        procs._kill_tree(pr.pid)
                        status = "oom"
                        break
                except Exception:
                    pass
            exit_code = pr.poll()
            if status == "done" and exit_code not in (0, None):
                status = "failed"
    except Exception as e:
        status = "failed"
        log.error("iş hatası %s: %s", jid, e, exc_info=True)
        try:
            with open(logp, "a") as lf:
                lf.write(f"[kex] iç hata: {e}\n")
        except Exception:
            pass
    db.x("UPDATE jobs SET status=?, exit_code=?, finished_at=? WHERE id=?", (status, exit_code, db.ts(), jid))
    db.log_event("job_" + status, f"{time.time() - t0:.0f}s", jid)
    _deliver(j, status, time.time() - t0, logp, out)
    _cleanup(uid)


def _deliver(j, status, elapsed, logp: Path, out: Path):
    from .i18n import t
    uid, chat = j["owner_id"], j.get("chat_id") or j["owner_id"]
    tail = ""
    try:
        data = logp.read_bytes()[-1800:].decode("utf-8", errors="ignore")
        tail = data[-1200:]
    except Exception:
        pass
    icon = {"done": "ok", "failed": "no", "timeout": "clock", "oom": "warn", "cancelled": "stop"}.get(status, "info")
    send(chat, f"{E(icon)} " + t(uid, "job_result", name=h(j["name"]), status=t(uid, "jst_" + status),
                                  sec=int(elapsed)) + (f"\n<code>{h(tail)}</code>" if tail else ""))
    files = [f for f in out.rglob("*") if f.is_file()]
    try:
        if files:
            z = C.TEMP_DIR / f"out_{j['id']}.zip"
            procs.zip_dir(out, z)
            if z.stat().st_size < 49 * 1024 * 1024:
                send_doc(chat, z, f"📦 {h(j['name'])} — output")
            else:
                send(chat, t(uid, "job_out_big"))
            z.unlink(missing_ok=True)
        if status in ("failed", "timeout", "oom") and logp.exists() and logp.stat().st_size < 20 * 1024 * 1024:
            send_doc(chat, logp, "📜 stdout.log")
    except Exception as e:
        log.warning("iş çıktısı gönderilemedi: %s", e)


def _cleanup(uid: int):
    old = db.q("SELECT id,path FROM jobs WHERE owner_id=? AND status IN ('done','failed','timeout','oom','cancelled') "
               "ORDER BY created_at DESC LIMIT -1 OFFSET 5", (uid,))
    for j in old:
        shutil.rmtree(C.JOBS_DIR / j["id"], ignore_errors=True)
        db.x("DELETE FROM jobs WHERE id=?", (j["id"],))


def start_background():
    if _started[0]:
        return
    _started[0] = True
    # açılışta takılı kalmış işleri düzelt
    db.x("UPDATE jobs SET status='failed', finished_at=? WHERE status='running'", (db.ts(),))
    for i in range(4):
        threading.Thread(target=_worker, name=f"kex-compute-{i}", daemon=True).start()
