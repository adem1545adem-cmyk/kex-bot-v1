"""Proje süreçleri: güvenli zip açma, bağımlılık kurulumu, başlat/durdur, log, yedek."""
import ast
import importlib.util
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path

import psutil
import requests

from . import config as C
from . import db
from .core import log

# ── İzolasyon: root ise her projeyi kendi uid'siyle çalıştır ──────────────────
_IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


def _project_uid(pid: str) -> int:
    """Proje ID'sinden deterministik uid üret (20000-60000 arası)."""
    return 20000 + (int(pid, 16) % 40000)


def _chown_project(pid: str, uid: int):
    """Proje klasörünü ve içeriğini belirli uid/gid'e sahiplendir."""
    if not _IS_ROOT:
        return
    d = C.PROJECTS_DIR / pid
    if not d.exists():
        return
    try:
        os.chown(d, uid, uid)
        for root, dirs, files in os.walk(d):
            for dn in dirs:
                os.chown(os.path.join(root, dn), uid, uid)
            for fn in files:
                os.chown(os.path.join(root, fn), uid, uid)
    except Exception as e:
        log.warning("chown hatası %s: %s", pid, e)


def _chmod_project(pid: str, uid: int):
    """Proje klasörünü 700 yap."""
    if not _IS_ROOT:
        return
    d = C.PROJECTS_DIR / pid
    if d.exists():
        try:
            os.chmod(d, 0o700)
        except Exception:
            pass


def _rlimit_preexec():
    """preexec_fn: süreç başlatmadan önce resource limitleri ayarla."""
    def _set_limits():
        resource.setrlimit(resource.RLIMIT_NPROC, (128, 128))
        resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 1024))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 30, 1 << 30))  # 1GB
    return _set_limits

running: dict = {}                 # proje_id -> Popen
_install_lock = threading.Semaphore(2)   # aynı anda en fazla 2 kurulum (RAM koruması)

PY_MAINS = ["main.py", "bot.py", "app.py", "run.py", "start.py", "index.py", "__main__.py"]
JS_MAINS = ["index.js", "bot.js", "main.js", "app.js", "server.js"]

PYPI_MAP = {
    "telebot": "pyTelegramBotAPI", "telegram": "python-telegram-bot", "PIL": "Pillow", "cv2": "opencv-python-headless",
    "yaml": "PyYAML", "bs4": "beautifulsoup4", "dotenv": "python-dotenv", "sklearn": "scikit-learn",
    "Crypto": "pycryptodome", "discord": "discord.py", "dateutil": "python-dateutil", "serial": "pyserial",
    "jwt": "PyJWT", "magic": "python-magic", "OpenSSL": "pyOpenSSL", "git": "GitPython", "fitz": "PyMuPDF",
    "docx": "python-docx", "pptx": "python-pptx", "skimage": "scikit-image", "attr": "attrs", "socks": "PySocks",
    "telethon": "Telethon", "pyrogram": "Pyrogram", "tgcrypto": "TgCrypto", "aiogram": "aiogram",
    "flask_cors": "flask-cors", "googletrans": "googletrans==4.0.0rc1", "youtube_dl": "youtube-dl",
    "yt_dlp": "yt-dlp", "speech_recognition": "SpeechRecognition", "win32api": None, "tkinter": None,
}
_STD = set(getattr(sys, "stdlib_module_names", set())) | {"__future__"}


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def pdir(p: dict) -> Path:
    # Mutlak yol yerine kimlikten türet: DATA_DIR değişse/geri yüklense de bozulmaz.
    return C.PROJECTS_DIR / p["id"]


# ══════════════════════════════════════════════════════════════════════════════
# Zip / ana dosya
# ══════════════════════════════════════════════════════════════════════════════
def safe_extract(zip_path: Path, dest: Path, max_files: int = None, max_mb: int = None,
                 allowed_ext: set = None) -> int:
    """Güvenli açma. Hata: ValueError(kod). Döner: toplam bayt.
    
    Zararlı dosya türlerini reddeder: .deps, node_modules, .cache, *.pth, 
    sitecustomize.py, usercustomize.py, *.so, *.pyc, *.pyd
    """
    max_files = max_files or C.MAX_ZIP_FILES
    cap = (max_mb or C.MAX_ZIP_TOTAL_MB) * 1024 * 1024
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    written = 0
    
    # Reddedilecek klasör/dosya kalıpları
    _REJECT_DIRS = {".deps", "node_modules", ".cache", "__pycache__", "venv", ".venv"}
    _REJECT_EXTS = {".pth", ".so", ".pyc", ".pyd", ".pyo"}
    _REJECT_FILES = {"sitecustomize.py", "usercustomize.py"}
    
    with zipfile.ZipFile(zip_path) as z:
        infos = z.infolist()
        if len(infos) > max_files:
            raise ValueError("too_many_files")
        if sum(i.file_size for i in infos) > cap:
            raise ValueError("too_big")
        for i in infos:
            name = i.filename.replace("\\", "/")
            if name.startswith("/") or ".." in name.split("/") or re.match(r"^[A-Za-z]:", name):
                raise ValueError("unsafe_path")
            if (i.external_attr >> 16) & 0o170000 == 0o120000:      # symlink
                continue
            if name.startswith("__MACOSX/") or name.endswith(".DS_Store"):
                continue
            
            # Zararlı klasörleri reddet
            parts = name.split("/")
            if any(p in _REJECT_DIRS for p in parts):
                continue  # bu dosyayı atla, hata verme
            
            # Zararlı uzantıları reddet
            ext = Path(name).suffix.lower()
            if ext in _REJECT_EXTS:
                raise ValueError(f"bad_ext:{ext}")
            
            # Zararlı dosyaları reddet
            basename = Path(name).name
            if basename in _REJECT_FILES:
                raise ValueError(f"bad_file:{basename}")
            
            target = (dest / name).resolve()
            if target != root and root not in target.parents:
                raise ValueError("unsafe_path")
            if i.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if allowed_ext is not None and target.suffix.lower() not in allowed_ext:
                raise ValueError("bad_ext:" + target.suffix.lower())
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(target, "wb") as out:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > cap:
                        raise ValueError("too_big")
                    out.write(chunk)
    # tek kök klasör varsa içeriği yukarı al
    entries = [e for e in dest.iterdir()]
    if len(entries) == 1 and entries[0].is_dir():
        inner = entries[0]
        for e in list(inner.iterdir()):
            shutil.move(str(e), str(dest / e.name))
        inner.rmdir()
    return written


def detect_main(d: Path):
    """(ana_dosya, tür) ya da (None, None)"""
    for n in PY_MAINS:
        if (d / n).is_file():
            return n, "py"
    pj = d / "package.json"
    if pj.is_file():
        try:
            data = json.loads(pj.read_text(encoding="utf-8", errors="ignore"))
            m = data.get("main")
            if m and (d / m).is_file():
                return m, "js"
        except Exception:
            pass
    for n in JS_MAINS:
        if (d / n).is_file():
            return n, "js"
    pys = [f for f in d.glob("*.py")]
    if len(pys) == 1:
        return pys[0].name, "py"
    for f in pys:
        try:
            if "__main__" in f.read_text(encoding="utf-8", errors="ignore"):
                return f.name, "py"
        except Exception:
            pass
    return None, None


# ══════════════════════════════════════════════════════════════════════════════
# Bağımlılıklar
# ══════════════════════════════════════════════════════════════════════════════
def analyze_imports(d: Path, only_missing: bool = False) -> list:
    local = {f.stem for f in d.rglob("*.py")} | {x.name for x in d.iterdir() if x.is_dir()}
    found = set()
    n = 0
    for f in d.rglob("*.py"):
        if ".deps" in f.parts or n > 300:
            continue
        n += 1
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    found.add(a.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module.split(".")[0])
    out = []
    for mod in sorted(found):
        if mod in _STD or mod in local or mod.startswith("_"):
            continue
        if only_missing:
            try:
                if importlib.util.find_spec(mod) is not None:
                    continue
            except Exception:
                pass
        pypi = PYPI_MAP.get(mod, mod)
        if pypi:
            out.append(pypi)
    return out


def requirements_file(d: Path):
    for n in ("requirements.txt", "requirement.txt", "requirements.in"):
        if (d / n).is_file():
            return d / n
    return None


def _pip(args: list, timeout: int = 900):
    """Minimal env ile pip install. Sadece binary wheel, script yok."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
           "LANG": "C.UTF-8"}
    cmd = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
           "--no-input", "--no-warn-script-location", "--only-binary=:all:"] + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def _validate_requirements(lines: list) -> list:
    """requirements.txt satırlarını doğrula. Şüpheli satırları reddet."""
    safe = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Şüpheli kalıplar: "-", "@", "://", "git+", "file:"
        if any(x in line for x in ["@", "://", "git+", "file:", "-e ", "-r ", "-c "]):
            continue
        # "-" ile başlayan option'ları atla
        if line.startswith("-"):
            continue
        safe.append(line)
    return safe


def _npm_install(d: Path, timeout: int = 900):
    """Minimal env ile npm install. Script'leri ignore et."""
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(d),
           "LANG": "C.UTF-8", "NODE_ENV": "production"}
    cmd = ["npm", "install", "--omit=dev", "--no-audit", "--no-fund", "--ignore-scripts"]
    return subprocess.run(cmd, cwd=str(d), capture_output=True, text=True, timeout=timeout, env=env)


def install_deps(pid: str, on_done=None):
    """Arka planda bağımlılık kurar. on_done(ok:bool, ozet:str)"""
    def work():
        with _install_lock:
            p = db.q("SELECT * FROM projects WHERE id=?", (pid,), one=True)
            if not p:
                return
            d = pdir(p)
            db.x("UPDATE projects SET deps_state='installing' WHERE id=?", (pid,))
            ok, summary = True, ""
            try:
                if p["ptype"] == "js":
                    if (d / "package.json").is_file() and shutil.which("npm"):
                        r = _npm_install(d)
                        ok = r.returncode == 0
                        summary = "npm install" if ok else r.stderr[-300:]
                else:
                    target = d / ".deps"
                    req = requirements_file(d)
                    names = [] if req else analyze_imports(d)
                    if req or names:
                        target.mkdir(exist_ok=True)
                        # requirements.txt varsa doğrula
                        if req:
                            lines = req.read_text(errors="ignore").splitlines()
                            safe_lines = _validate_requirements(lines)
                            if not safe_lines:
                                ok, summary = False, "requirements.txt: şüpheli satır"
                            else:
                                # Geçici güvenli dosya oluştur
                                safe_req = d / ".requirements_safe.txt"
                                safe_req.write_text("\n".join(safe_lines), encoding="utf-8")
                                args = ["--target", str(target), "-r", str(safe_req)]
                                r = _pip(args)
                                safe_req.unlink(missing_ok=True)
                                if r.returncode != 0:
                                    failed = []
                                    for it in safe_lines:
                                        rr = _pip(["--target", str(target), it], 600)
                                        if rr.returncode != 0:
                                            failed.append(re.split(r"[=<>~! ]", it)[0])
                                    ok = not failed
                                    summary = ("kurulamayan: " + ", ".join(failed[:6])) if failed else "ok"
                                else:
                                    summary = ", ".join(safe_lines[:8])
                        else:
                            args = ["--target", str(target)] + names
                            r = _pip(args)
                            if r.returncode != 0:
                                failed = []
                                for it in names:
                                    rr = _pip(["--target", str(target), it], 600)
                                    if rr.returncode != 0:
                                        failed.append(it)
                                ok = not failed
                                summary = ("kurulamayan: " + ", ".join(failed[:6])) if failed else "ok"
                            else:
                                summary = ", ".join(names[:8])
            except subprocess.TimeoutExpired:
                ok, summary = False, "timeout"
            except Exception as e:
                ok, summary = False, str(e)[:200]
            db.x("UPDATE projects SET deps_state=? WHERE id=?", ("ready" if ok else "failed", pid))
            log.info("deps %s ok=%s %s", pid, ok, summary)
            if on_done:
                try:
                    on_done(ok, summary)
                except Exception as e:
                    log.warning("on_done hata: %s", e)
    threading.Thread(target=work, name=f"deps-{pid}", daemon=True).start()


# ══════════════════════════════════════════════════════════════════════════════
# Bot kimliği (token -> @kullanıcıadı). Token ASLA saklanmaz.
# ══════════════════════════════════════════════════════════════════════════════
_TOKEN_RE = re.compile(r"(?<![\w-])(\d{6,10}:[A-Za-z0-9_-]{34,40})(?![\w-])")


def find_tokens(d: Path) -> list:
    out = []
    for f in d.rglob("*"):
        if len(out) >= 3:
            break
        if not f.is_file() or f.suffix.lower() not in (".py", ".js", ".env", ".json", ".txt", ".ini", ".cfg", ".yml", ".yaml"):
            continue
        try:
            if f.stat().st_size > 1_000_000 or ".deps" in f.parts or "node_modules" in f.parts:
                continue
            for m in _TOKEN_RE.findall(f.read_text(encoding="utf-8", errors="ignore")):
                if m not in out:
                    out.append(m)
        except Exception:
            continue
    return out


def bot_identity(tokens: list):
    for tk in tokens[:3]:
        try:
            r = requests.get(f"https://api.telegram.org/bot{tk}/getMe", timeout=8).json()
            if r.get("ok"):
                return r["result"].get("username")
        except Exception:
            continue
    return None


# ══════════════════════════════════════════════════════════════════════════════
# Başlat / durdur
# ══════════════════════════════════════════════════════════════════════════════
def build_env(p: dict) -> dict:
    d = pdir(p)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(d), "LANG": "C.UTF-8",
           "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    if (d / ".deps").is_dir():
        env["PYTHONPATH"] = str(d / ".deps")
    if (d / "node_modules").is_dir():
        env["NODE_PATH"] = str(d / "node_modules")
    # Filigran environment variable'ları (botlar okuyabilir)
    if db.get("watermark_enabled"):
        env["KEX_WATERMARK"] = "1"
        env["KEX_WATERMARK_TEXT"] = db.get("watermark_text") or ""
        env["KEX_WATERMARK_LINK"] = db.get("watermark_link") or ""
    for r in db.q("SELECT key,value FROM project_env WHERE project_id=?", (p["id"],)):
        env[r["key"]] = r["value"]
    return env


def tail_log(d: Path, n: int = None) -> str:
    n = n or C.LOG_TAIL_LINES
    f = d / "output.log"
    if not f.is_file():
        return ""
    try:
        with open(f, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 65536))
            data = fh.read().decode("utf-8", errors="ignore")
        return "\n".join(data.splitlines()[-n:])
    except Exception:
        return ""


def _trim_log(f: Path):
    try:
        if f.is_file() and f.stat().st_size > 5 * 1024 * 1024:
            data = f.read_bytes()[-1024 * 1024:]
            f.write_bytes(b"...(log kisaltildi)...\n" + data)
    except Exception:
        pass


def is_alive(p: dict) -> bool:
    pr = running.get(p["id"])
    if pr is not None:
        return pr.poll() is None
    pid = p.get("pid")
    if not pid or not psutil.pid_exists(pid):
        return False
    try:
        proc = psutil.Process(pid)
        if proc.status() == psutil.STATUS_ZOMBIE:
            return False
        return str(pdir(p)) in " ".join(proc.cmdline())
    except Exception:
        return False


def start(p: dict):
    """(ok, mesaj)"""
    if is_alive(p):
        return False, "already_running"
    d = pdir(p)
    main = d / p["main_file"]
    if not main.is_file():
        return False, "main_missing"
    if p["deps_state"] == "installing":
        return False, "deps_installing"
    if p["ptype"] == "py":
        cmd = [sys.executable, str(main)]
    else:
        node = shutil.which("node")
        if not node:
            return False, "node_missing"
        cmd = [node, str(main)]
    logf = d / "output.log"
    _trim_log(logf)

    # ── İzolasyon: root ise uid belirle ──────────────────────────────────────
    popen_kwargs = {
        "cwd": str(d), "stdout": lf, "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL, "env": build_env(p), "start_new_session": True,
    }
    if _IS_ROOT:
        uid = _project_uid(p["id"])
        _chown_project(p["id"], uid)
        _chmod_project(p["id"], uid)
        popen_kwargs.update({"user": uid, "group": uid, "extra_groups": [], "umask": 0o077})
    popen_kwargs["preexec_fn"] = _rlimit_preexec()

    try:
        with open(logf, "a", encoding="utf-8") as lf:
            lf.write(f"\n===== START {db.fmt_ts(db.ts())} =====\n")
            lf.flush()
            pr = subprocess.Popen(cmd, **popen_kwargs)
        running[p["id"]] = pr
        time.sleep(1.5)
        if pr.poll() is not None:
            running.pop(p["id"], None)
            db.x("UPDATE projects SET status='stopped', pid=NULL WHERE id=?", (p["id"],))
            db.log_event("crash_on_start", f"code={pr.returncode}", p["id"])
            return False, "crash:" + tail_log(d, 8)[-400:]
        size = logf.stat().st_size if logf.exists() else 0
        db.x("UPDATE projects SET status='running', pid=?, started_at=?, last_activity=?, wd_state='ok', "
             "wd_warned_at=NULL, wd_stopped_at=NULL, log_seen=?, cpu_seen=0, mem_strikes=0 WHERE id=?",
             (pr.pid, db.ts(), db.ts(), size, p["id"]))
        db.log_event("start", f"pid={pr.pid}", p["id"])
        return True, f"pid={pr.pid}"
    except Exception as e:
        log.error("start hatası %s: %s", p["id"], e, exc_info=True)
        return False, f"error:{e}"


def _kill_tree(pid: int):
    try:
        root = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = root.children(recursive=True) + [root]
    for pr in procs:
        try:
            pr.terminate()
        except Exception:
            pass
    _, alive = psutil.wait_procs(procs, timeout=5)
    for pr in alive:
        try:
            pr.kill()
        except Exception:
            pass


def stop(p: dict, new_status: str = "stopped") -> bool:
    pid = None
    pr = running.pop(p["id"], None)
    if pr is not None:
        pid = pr.pid
    elif p.get("pid") and is_alive(p):
        pid = p["pid"]
    if pid:
        _kill_tree(pid)
        if pr is not None:
            try:
                pr.wait(timeout=2)
            except Exception:
                pass
    db.x("UPDATE projects SET status=?, pid=NULL WHERE id=?", (new_status, p["id"]))
    db.log_event("stop", f"pid={pid}", p["id"])
    return pid is not None


def usage(p: dict) -> dict:
    """CPU% (anlık) ve RSS MB -- alt süreçler dahil"""
    pid = p.get("pid")
    out = {"cpu": 0.0, "rss": 0.0, "cpu_time": 0.0}
    if not pid or not is_alive(p):
        return out
    try:
        root = psutil.Process(pid)
        for pr in [root] + root.children(recursive=True):
            try:
                out["rss"] += pr.memory_info().rss / 1048576
                ct = pr.cpu_times()
                out["cpu_time"] += ct.user + ct.system
                out["cpu"] += pr.cpu_percent(interval=None)
            except Exception:
                continue
    except Exception:
        pass
    return out


# ══════════════════════════════════════════════════════════════════════════════
# Yedek / silme
# ══════════════════════════════════════════════════════════════════════════════
_SKIP_DIRS = {".deps", "node_modules", "__pycache__", "venv", ".venv", ".git"}


def zip_dir(src: Path, dest: Path, skip_files=("output.log",)) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in src.rglob("*"):
            if not f.is_file() or any(part in _SKIP_DIRS for part in f.relative_to(src).parts):
                continue
            if f.name in skip_files:
                continue
            z.write(f, str(f.relative_to(src)))
    return dest


def backup_project(p: dict) -> Path:
    name = re.sub(r"[^\w.-]", "_", p["name"])[:30]
    dest = C.BACKUPS_DIR / f"{name}_{p['id']}_{time.strftime('%Y%m%d_%H%M%S')}.zip"
    zip_dir(pdir(p), dest)
    # eski yedekleri temizle (proje başına son 3)
    olds = sorted(C.BACKUPS_DIR.glob(f"*_{p['id']}_*.zip"))
    for o in olds[:-3]:
        try:
            o.unlink()
        except Exception:
            pass
    return dest


def delete_project(p: dict):
    stop(p)
    shutil.rmtree(pdir(p), ignore_errors=True)
    db.x("DELETE FROM project_env WHERE project_id=?", (p["id"],))
    db.x("DELETE FROM projects WHERE id=?", (p["id"],))
    db.log_event("delete", p["name"], p["id"])


def owner_projects(uid: int) -> list:
    return db.q("SELECT * FROM projects WHERE owner_id=? ORDER BY created_at DESC", (uid,))
