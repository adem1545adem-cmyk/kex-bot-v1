"""Statik site barındırma + kendi adres/alan adı yönlendirme.

Adresler:
  1) SITE_BASE_DOMAIN tanımlıysa  -> https://<ad>.<SITE_BASE_DOMAIN>   (joker DNS: *.alanadi.com -> Railway)
  2) PUBLIC_URL tanımlıysa        -> https://<public>/s/<ad>/          (alan adı gerektirmez)
  3) Kullanıcının kendi alan adı  -> admin onayı sonrası, Host başlığına göre yönlendirilir

DÜRÜST NOT: Bot yeni bir ".com" TESCİLİ yapamaz (kayıt şirketi gerekir). Burada yaptığı:
admin'in sahip olduğu alan adının alt alan adlarını dağıtmak ve kullanıcıların kendi alan
adlarını bağlamak. Railway tarafında özel alan adı/joker alan adını admin eklemelidir.
"""
import mimetypes
import re
import shutil
import threading
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import approvals, db, guard, procs
from . import config as C
from .core import log
from .ui import E, h, send

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,28})[a-z0-9]$")
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
_hits: dict = defaultdict(int)
_hits_lock = threading.Lock()
_rate: dict = defaultdict(list)


def site_dir(slug: str) -> Path:
    return C.SITES_DIR / slug


def site_url(slug: str) -> str:
    if C.SITE_BASE_DOMAIN:
        return f"https://{slug}.{C.SITE_BASE_DOMAIN}"
    if C.PUBLIC_URL:
        return f"{C.PUBLIC_URL}/s/{slug}/"
    return f"(PUBLIC_URL / SITE_BASE_DOMAIN ayarlı değil) /s/{slug}/"


def limits(uid: int) -> dict:
    u = db.get_user(uid)
    plan = db.effective_plan(u) if u else "free"
    if uid == C.OWNER_ID:
        return {"count": 50, "mb": 300}
    return {"count": int(db.get(f"sites_{plan}")), "mb": int(db.get(f"sitemb_{plan}"))}


def user_sites(uid: int) -> list:
    return db.q("SELECT * FROM sites WHERE owner_id=? ORDER BY id", (uid,))


def validate_slug(slug: str):
    s = (slug or "").strip().lower()
    if not SLUG_RE.match(s):
        return None, "slug_invalid"
    if s in C.RESERVED_SLUGS:
        return None, "slug_reserved"
    if db.q("SELECT 1 AS x FROM sites WHERE slug=?", (s,), one=True):
        return None, "slug_taken"
    return s, None


def create_site(uid: int, slug: str) -> tuple:
    if len(user_sites(uid)) >= limits(uid)["count"]:
        return None, "site_limit"
    s, err = validate_slug(slug)
    if err:
        return None, err
    now = db.ts()
    sid = db.x("INSERT INTO sites(owner_id,slug,status,created_at,updated_at) VALUES(?,?,?,?,?)", (uid, s, "empty", now, now))
    site_dir(s).mkdir(parents=True, exist_ok=True)
    return sid, s


def publish_upload(site: dict, src: Path) -> tuple:
    """Yüklenen .zip/.html'i siteye koyar. (ok, anahtar, ekstra)"""
    uid = site["owner_id"]
    lim = limits(uid)
    tmp = C.TEMP_DIR / f"site_{site['id']}_{int(time.time())}"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        if src.suffix.lower() == ".zip":
            try:
                procs.safe_extract(src, tmp, max_files=1500, max_mb=lim["mb"], allowed_ext=C.SITE_EXT)
            except ValueError as e:
                code = str(e)
                if code.startswith("bad_ext"):
                    return False, "site_bad_ext", code.split(":", 1)[1]
                return False, "site_bad_zip", code
        elif src.suffix.lower() in (".html", ".htm"):
            shutil.copy(src, tmp / "index.html")
        else:
            return False, "site_bad_file", ""
        if not (tmp / "index.html").is_file():
            htmls = list(tmp.glob("*.html"))
            if len(htmls) == 1:
                htmls[0].rename(tmp / "index.html")
            else:
                return False, "site_no_index", ""
        size = sum(f.stat().st_size for f in tmp.rglob("*") if f.is_file())
        if size > lim["mb"] * 1048576:
            return False, "site_too_big", str(lim["mb"])
        sc = guard.scan_dir(tmp, [], site=True)
        if sc.verdict == "block":
            n, blocked = guard.register_rejection(uid, "site", sc.summary())
            return False, "site_blocked", f"{n}|{int(blocked)}"
        need_ok = sc.verdict == "review" or (db.get("approve_sites") and uid != C.OWNER_ID)
        stage = C.TEMP_DIR / f"site_stage_{site['id']}"
        shutil.rmtree(stage, ignore_errors=True)
        shutil.move(str(tmp), str(stage))
        if need_ok:
            db.x("UPDATE sites SET status='pending', size_bytes=?, updated_at=? WHERE id=?", (size, db.ts(), site["id"]))
            approvals.create("site", uid, str(site["id"]), {"name": site["slug"], "scan": sc.summary()})
            return True, "site_pending", ""
        _activate(site["id"], size)
        return True, "site_live", ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _activate(sid: int, size: int = None):
    s = db.q("SELECT * FROM sites WHERE id=?", (sid,), one=True)
    stage = C.TEMP_DIR / f"site_stage_{sid}"
    if not s or not stage.exists():
        return False
    dest = site_dir(s["slug"])
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(str(stage), str(dest))
    db.x("UPDATE sites SET status='live', size_bytes=COALESCE(?,size_bytes), updated_at=? WHERE id=?", (size, db.ts(), sid))
    return True


def delete_site(site: dict):
    shutil.rmtree(site_dir(site["slug"]), ignore_errors=True)
    shutil.rmtree(C.TEMP_DIR / f"site_stage_{site['id']}", ignore_errors=True)
    db.x("DELETE FROM domains WHERE site_id=?", (site["id"],))
    db.x("DELETE FROM sites WHERE id=?", (site["id"],))


# ── onay kancaları ───────────────────────────────────────────────────────────
def _ok_site(row, pl):
    from .i18n import t
    sid = int(row["ref"])
    if _activate(sid):
        s = db.q("SELECT * FROM sites WHERE id=?", (sid,), one=True)
        send(row["user_id"], f"{E('ok')} " + t(row["user_id"], "site_approved", url=h(site_url(s["slug"]))))
        return "Site yayına alındı."
    return "Aşama dosyası bulunamadı (süresi dolmuş olabilir)."


def _no_site(row, pl):
    from .i18n import t
    sid = int(row["ref"])
    shutil.rmtree(C.TEMP_DIR / f"site_stage_{sid}", ignore_errors=True)
    db.x("UPDATE sites SET status='empty' WHERE id=? AND status='pending'", (sid,))
    send(row["user_id"], f"{E('no')} " + t(row["user_id"], "site_rejected"))


def _site_file(row):
    stage = C.TEMP_DIR / f"site_stage_{row['ref']}"
    if not stage.exists():
        return None
    return procs.zip_dir(stage, C.TEMP_DIR / f"site_review_{row['ref']}.zip")


def _ok_domain(row, pl):
    from .i18n import t
    d = pl.get("domain")
    db.x("UPDATE domains SET status='active' WHERE domain=?", (d,))
    target = C.CNAME_TARGET or (urlparse(C.PUBLIC_URL).hostname if C.PUBLIC_URL else "<railway-domain>")
    send(row["user_id"], f"{E('ok')} " + t(row["user_id"], "domain_approved", domain=h(d), target=h(target)))
    return f"Alan adı onaylandı. Railway > Settings > Domains kısmına '{d}' ekle."


def _no_domain(row, pl):
    from .i18n import t
    db.x("DELETE FROM domains WHERE domain=?", (pl.get("domain"),))
    send(row["user_id"], f"{E('no')} " + t(row["user_id"], "domain_rejected", domain=h(pl.get("domain", ""))))


approvals.ON_OK["site"], approvals.ON_NO["site"], approvals.FILE_OF["site"] = _ok_site, _no_site, _site_file
approvals.ON_OK["domain"], approvals.ON_NO["domain"] = _ok_domain, _no_domain


def request_domain(uid: int, site: dict, domain: str) -> tuple:
    d = (domain or "").strip().lower().lstrip(".")
    d = re.sub(r"^https?://", "", d).split("/")[0]
    if not DOMAIN_RE.match(d):
        return False, "domain_invalid"
    if C.SITE_BASE_DOMAIN and (d == C.SITE_BASE_DOMAIN or d.endswith("." + C.SITE_BASE_DOMAIN)):
        return False, "domain_reserved"
    if db.q("SELECT 1 AS x FROM domains WHERE domain=?", (d,), one=True):
        return False, "domain_taken"
    db.x("INSERT INTO domains(domain,site_id,owner_id,created_at) VALUES(?,?,?,?)", (d, site["id"], uid, db.ts()))
    approvals.create("domain", uid, str(site["id"]), {"domain": d, "name": site["slug"]})
    return True, d


# ── web sunucusu ─────────────────────────────────────────────────────────────
def flush_hits():
    with _hits_lock:
        items = list(_hits.items())
        _hits.clear()
    for sid, n in items:
        db.x("UPDATE sites SET hits=hits+?, last_hit=? WHERE id=?", (n, db.ts(), sid))


def _resolve_site(host: str, path: str):
    """(site_row, relatif_yol) ya da (None, None)"""
    host = (host or "").split(":")[0].lower()
    if host:
        d = db.q("SELECT * FROM domains WHERE domain=? AND status='active'", (host,), one=True)
        if d:
            s = db.q("SELECT * FROM sites WHERE id=?", (d["site_id"],), one=True)
            return s, path
        if C.SITE_BASE_DOMAIN and host.endswith("." + C.SITE_BASE_DOMAIN):
            slug = host[: -(len(C.SITE_BASE_DOMAIN) + 1)]
            if "." not in slug:
                return db.q("SELECT * FROM sites WHERE slug=?", (slug,), one=True), path
    m = re.match(r"^/s/([a-z0-9-]+)(/.*)?$", path)
    if m:
        return db.q("SELECT * FROM sites WHERE slug=?", (m.group(1),), one=True), (m.group(2) or "/")
    return None, None


_PAGE = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
         "<title>{t}</title><body style='font-family:system-ui;background:#0f1115;color:#e8e8e8;display:grid;"
         "place-items:center;min-height:100vh;margin:0'><div style='text-align:center'><h1>{t}</h1><p>{m}</p>"
         "<small style='opacity:.5'>KEX SİSTEM</small></div></body>")


class Handler(BaseHTTPRequestHandler):
    server_version = "KEX"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body: bytes, ctype="text/html; charset=utf-8", extra=None, head=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _msg(self, code, title, msg, head=False):
        self._send(code, _PAGE.format(t=title, m=msg).encode(), head=head)

    def _serve(self, head=False):
        ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
        now = time.time()
        r = [x for x in _rate[ip] if now - x < 10]
        r.append(now)
        _rate[ip] = r
        if len(_rate) > 5000:
            _rate.clear()
        if len(r) > 120:
            return self._msg(429, "429", "Too many requests", head)
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path == "/health":
            return self._send(200, b"ok", "text/plain", head=head)
        site, rel = _resolve_site(self.headers.get("Host", ""), path)
        if not site:
            return self._msg(404, "KEX SİSTEM", "Bu adreste bir site yok.", head)
        if site["status"] != "live" or not db.has_feature(site["owner_id"], "sites") or db.is_banned(site["owner_id"]):
            return self._msg(503, "Site kapalı", "Bu site şu anda yayında değil.", head)
        root = site_dir(site["slug"]).resolve()
        rel = rel.lstrip("/")
        target = (root / rel).resolve()
        if target != root and root not in target.parents:
            return self._msg(403, "403", "Forbidden", head)
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            nf = root / "404.html"
            if nf.is_file():
                return self._send(404, nf.read_bytes(), head=head)
            return self._msg(404, "404", "Sayfa bulunamadı.", head)
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with _hits_lock:
            _hits[site["id"]] += 1
        size = target.stat().st_size
        if size > 40 * 1024 * 1024:
            return self._msg(413, "413", "Dosya çok büyük", head)
        self._send(200, target.read_bytes(), ctype, {"Cache-Control": "public, max-age=120"}, head)

    def do_GET(self):
        try:
            self._serve()
        except Exception as e:
            log.warning("web hatası: %s", e)

    def do_HEAD(self):
        try:
            self._serve(head=True)
        except Exception:
            pass


def start_server():
    def run():
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", C.PORT), Handler)
            srv.daemon_threads = True
            log.info("🌐 Web sunucusu :%s", C.PORT)
            srv.serve_forever()
        except Exception as e:
            log.error("Web sunucusu başlatılamadı: %s", e)
    threading.Thread(target=run, name="kex-web", daemon=True).start()
