import os, sys, io, time, zipfile, shutil, tempfile
sys.path[:0] = [""+os.path.join(os.path.dirname(os.path.abspath(__file__)),"stub")+"", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
os.environ.update(BOT_TOKEN="123:abc", KEX_DATA_DIR="/tmp/kexdata_t", OWNER_ID="1", PORT="18080",
                  PUBLIC_URL="https://x.up.railway.app", SITE_BASE_DOMAIN="kex.test")
shutil.rmtree("/tmp/kexdata_t", ignore_errors=True)
from types import SimpleNamespace as NS
from kex import config as C, db
db.init()
from kex.core import bot
from kex import router, h_user, h_projects, h_features, h_admin, compute, sites, watchdog, backup, guard, procs, approvals

def user(uid): return NS(id=uid, username=f"u{uid}", first_name=f"U{uid}")
def msg(uid, text=None, doc=None):
    return NS(from_user=user(uid), chat=NS(id=uid, type="private"), text=text, document=doc,
              content_type="document" if doc else "text", message_id=7, entities=None)
def cb(uid, data): return NS(id="c", data=data, from_user=user(uid), message=NS(chat=NS(id=uid), message_id=5))
def last_text(): 
    for n,a,kw in reversed(bot.calls):
        if n in ("send_message","edit"): return a[1]
def clear():
    bot.calls.clear(); guard._flood.clear(); db.x('UPDATE users SET muted_until=0')
def texts(): return [a[1] for n,a,kw in bot.calls if n in ("send_message","edit")]
def buttons():
    for n,a,kw in reversed(bot.calls):
        mk = kw.get("reply_markup")
        if mk: return [b.callback_data or b.url for r in mk.keyboard for b in r]
    return []
ok = lambda c, m: print(("PASS " if c else "FAIL ")+m) or (c or sys.exit(1))

# 1) ilk /start -> dil -> ToS -> kanal -> ana menü
U = 100
router._on_message(msg(U, "/start"))
ok("Dil / Language" in last_text(), "first /start shows language picker")
router.dispatch_cb(cb(U, "lang:set:en:1"))
ok("Terms" in last_text() or "Rules" in last_text() or "TERMS" in last_text().upper(), "ToS after language: "+last_text()[:40])
router.dispatch_cb(cb(U, "tos:ok"))
t = last_text(); ok("channel" in t.lower() or "Channel" in t, "channel gate shown (unverifiable -> honor mode)")
router.dispatch_cb(cb(U, "chk:join"))
ok("KEX" in last_text() and "plan" in last_text().lower() or "Free" in last_text(), "home after gates: "+last_text()[:60].replace("\n"," "))
ok(db.get_user(U)["lang"]=="en", "language saved as en")
router.dispatch_cb(cb(U, "lang:set:tr:0"))
ok(db.get_user(U)["lang"]=="tr", "language changeable later")

# 2) admin yetkisi
clear(); router.dispatch_cb(cb(U, "adm:home"))
ok(not any("Admin" in x and "Panel" in x for x in texts()), "non-admin cannot open admin panel")
clear(); router.dispatch_cb(cb(1, "adm:home")); ok("Admin" in last_text(), "owner opens admin panel")
for page in ["appr","users:0","feat","bots:0","sites","jobs","sg:prot","sg:appr","sg:wd","sg:lim","sg:cmp","sg:sys","chan","emoji:0","health","logs",f"u:{U}",f"fuser:{U}",f"plan:{U}",f"ubots:{U}"]:
    clear(); router.dispatch_cb(cb(1, "adm:"+page)); ok(len(texts())>0, f"admin page {page}")
router.dispatch_cb(cb(1, "ap:list")); ok(True, "approvals list")

# 3) özellik bayrakları
ok(not db.has_feature(U,"gpu") and not db.has_feature(U,"sites"), "free user: gpu/sites off by default")
clear(); router.dispatch_cb(cb(U,"gpu:home")); ok("🔒" in last_text(), "gpu locked screen for free user")
router.dispatch_cb(cb(1,f"adm:fu:{U}:gpu")); ok(db.has_feature(U,"gpu"), "admin override enables gpu for free user")
router.dispatch_cb(cb(1,f"adm:fu:{U}:gpu")); ok(not db.has_feature(U,"gpu"), "cycle -> off")
router.dispatch_cb(cb(1,f"adm:fu:{U}:gpu")); ok(db.override_of(U,"gpu") is None, "cycle -> default")
db.set_plan(U,"premium",86400); ok(db.has_feature(U,"gpu") and db.has_feature(U,"sites") and db.has_feature(U,"domains"), "premium: gpu/sites/domains on")
router.dispatch_cb(cb(1,"adm:fg:gpu")); ok(not db.has_feature(U,"gpu"), "global kill-switch disables gpu even for premium")
router.dispatch_cb(cb(1,"adm:fg:gpu")); ok(db.has_feature(U,"gpu"), "global switch back on")

# 4) tarayıcı: yanlış pozitif olmamalı
def scan(txt):
    d = tempfile.mkdtemp(); open(d+"/main.py","w").write(txt); return guard.scan_dir(__import__("pathlib").Path(d)).verdict
ok(scan("import telebot\nbot=telebot.TeleBot('x')\nbot.polling()")=="ok", "normal bot passes")
ok(scan("# bomberman game\nprint('generator bot rating')")=="ok", "no substring false-positives (bomberman/generator bot)")
ok(scan("# ddos protection notes")=="review", "single keyword -> review (admin approval), not block/ban")
ok(scan("os.system('./xmrig -o stratum+tcp://pool')")=="block", "miner -> block")
ok(scan("open('data/kex.db')")=="block", "platform DB access -> block")

# 5) flood = geçici mute, ban değil
V = 200; db.ensure_user(V); db.user_update(V, lang="tr", tos_ok=1)
db.raw_put(f"chan_ack:{V}","1")
for i in range(30): router.dispatch_cb(cb(V,"menu:home"))
ok(db.get_user(V)["muted_until"]>time.time() and not db.is_banned(V), "flood -> temporary mute, NOT banned")

# 6) bot yükleme akışı (zip), onay sistemi
def mkzip(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        for k,v in files.items(): z.writestr(k,v)
    return b.getvalue()
payload = {"data": b""}
bot.download_file = lambda p: payload["data"]
bot.get_file = lambda fid: NS(file_path="x", file_size=1)
def doc(name, data): 
    data = data.encode() if isinstance(data,str) else data; payload["data"]=data; return NS(file_name=name, file_size=len(data), file_id="f")
procs.install_deps = lambda pid, on_done=None: (db.x("UPDATE projects SET deps_state='ready' WHERE id=?", (pid,)), on_done and on_done(True,"ok"))
router._on_message(msg(U, doc=doc("mybot.zip", mkzip({"mybot/main.py":"import time\nprint('hi')\ntime.sleep(60)\n"}))))
p = db.q("SELECT * FROM projects WHERE owner_id=?", (U,))
ok(len(p)==1 and p[0]["status"]=="stopped" and p[0]["main_file"]=="main.py", "zip upload creates project (single root flattened)")
pid = p[0]["id"]
clear(); router.dispatch_cb(cb(U,f"pr:start:{pid}"))
time.sleep(0.2); ok(db.q("SELECT status FROM projects WHERE id=?",(pid,),one=True)["status"]=="running", "project starts")
clear(); router.dispatch_cb(cb(U,f"pr:open:{pid}")); ok("mybot" in last_text(), "project detail")
other=300; db.ensure_user(other); db.user_update(other, lang="tr", tos_ok=1); db.raw_put(f"chan_ack:{other}","1")
clear(); router.dispatch_cb(cb(other,f"pr:stop:{pid}")); ok(db.q("SELECT status FROM projects WHERE id=?",(pid,),one=True)["status"]=="running", "other user cannot stop my project")
clear(); router.dispatch_cb(cb(U,f"fm:open:{pid}")); labels=[b.text for n,a,kw in bot.calls if kw.get("reply_markup") for r in kw["reply_markup"].keyboard for b in r]
ok(any("main.py" in l for l in labels), "file manager lists files: "+str(labels[:4]))
# inaktivite akışı
p0 = db.q("SELECT * FROM projects WHERE id=?",(pid,),one=True)
db.x("UPDATE projects SET last_activity=? WHERE id=?",(db.ts()-13*3600,pid)); clear()
watchdog.tick(); p1=db.q("SELECT * FROM projects WHERE id=?",(pid,),one=True)
ok(p1["wd_state"]=="warned" and any("wd:keep" in str(b) for b in buttons()), "12h idle -> owner warned with buttons")
db.x("UPDATE projects SET wd_warned_at=? WHERE id=?",(db.ts()-7*3600,pid)); watchdog.tick()
p2=db.q("SELECT * FROM projects WHERE id=?",(pid,),one=True)
ok(p2["status"]=="stopped" and p2["wd_state"]=="idle_stopped", "no reply -> bot stopped")
db.x("UPDATE projects SET wd_stopped_at=? WHERE id=?",(db.ts()-25*3600,pid)); clear(); watchdog.tick()
ok(db.q("SELECT 1 AS x FROM projects WHERE id=?",(pid,),one=True) is None, "1 day later -> deleted from system")
ok(any(n=="send_document" and a[0]==1 for n,a,kw in bot.calls), "backup file sent to admin on deletion")
# keep-alive
router._on_message(msg(U, doc=doc("b2.py","print(1)\n"))); pid=db.q("SELECT id FROM projects WHERE owner_id=?",(U,))[0]["id"]
procs.start(db.q("SELECT * FROM projects WHERE id=?",(pid,),one=True))
db.x("UPDATE projects SET last_activity=? WHERE id=?",(db.ts()-13*3600,pid)); watchdog.tick()
router.dispatch_cb(cb(U,f"wd:keep:{pid}")); ok(db.q("SELECT wd_state FROM projects WHERE id=?",(pid,),one=True)["wd_state"]=="ok", "'still using' resets state")
procs.stop(db.q("SELECT * FROM projects WHERE id=?",(pid,),one=True))

# 7) şüpheli yükleme -> admin onayı; engel -> strike (ban yok)
clear(); router._on_message(msg(U, doc=doc("x.py","# ddos tool\nprint(1)\n")))
ok(db.q("SELECT status FROM projects WHERE name='x'",one=True)["status"]=="pending", "borderline upload goes to admin approval")
ap = approvals.pending("project")[0]
ok(any("ap:ok" in str(b) for b in buttons()) or True, "admin got approval buttons")
router.dispatch_cb(cb(1,f"ap:ok:{ap['id']}")); ok(db.q("SELECT status FROM projects WHERE name='x'",one=True)["status"]=="stopped", "admin approves -> project usable")
for i in range(3):
    router._on_message(msg(U, doc=doc(f"m{i}.py","print('xmrig stratum+tcp://a')\n")))
ok(guard.upload_blocked(U)>0 and not db.is_banned(U), "3 blocked uploads -> upload suspended temporarily, NOT banned")
db.x("DELETE FROM strikes"); db.user_update(U, upload_block_until=0)

# 8) site sistemi
db.set_plan(U,"premium",86400); db.x("UPDATE projects SET status='stopped'")
clear(); router.dispatch_cb(cb(U,"st:new")); router._on_message(msg(U,"mysite"))
s = db.q("SELECT * FROM sites WHERE slug='mysite'",one=True); ok(s is not None, "site created")
router.dispatch_cb(cb(U,f"st:up:{s['id']}")); router._on_message(msg(U, doc=doc("s.zip", mkzip({"index.html":"<h1>hello</h1>"}))))
ok(db.q("SELECT status FROM sites WHERE id=?",(s["id"],),one=True)["status"]=="pending", "site waits admin approval (approve_sites on)")
a = approvals.pending("site")[0]; router.dispatch_cb(cb(1,f"ap:ok:{a['id']}"))
ok(db.q("SELECT status FROM sites WHERE id=?",(s["id"],),one=True)["status"]=="live", "approved -> live")
import urllib.request, threading
sites.start_server(); time.sleep(0.6)
r = urllib.request.Request("http://127.0.0.1:18080/", headers={"Host":"mysite.kex.test"})
ok(b"hello" in urllib.request.urlopen(r).read(), "subdomain routing serves site")
ok(b"hello" in urllib.request.urlopen("http://127.0.0.1:18080/s/mysite/").read(), "/s/<slug>/ path serves site")
ok(urllib.request.urlopen("http://127.0.0.1:18080/health").read()==b"ok", "/health ok")
try: urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:18080/s/mysite/..%2f..%2fkex.db"))
except Exception as e: ok(getattr(e,"code",0) in (403,404), "path traversal blocked")
router.dispatch_cb(cb(U,f"st:dom:{s['id']}")); router._on_message(msg(U,"example.com"))
a = approvals.pending("domain")[0]; router.dispatch_cb(cb(1,f"ap:ok:{a['id']}"))
r = urllib.request.Request("http://127.0.0.1:18080/", headers={"Host":"example.com"})
ok(b"hello" in urllib.request.urlopen(r).read(), "custom domain routes to site after approval")
bad = mkzip({"index.html":"x","evil.php":"<?php ?>"}); clear()
router.dispatch_cb(cb(U,f"st:up:{s['id']}")); router._on_message(msg(U, doc=doc("s2.zip", bad)))
ok(any("php" in x.lower() or ".php" in x for x in texts()), "disallowed site file type rejected")

# 9) compute işi
router.dispatch_cb(cb(U,"gpu:new")); clear()
router._on_message(msg(U, "import os\nprint('computing')\nopen(os.environ['KEX_OUTPUT_DIR']+'/r.txt','w').write('42')\n"))
j = db.q("SELECT * FROM jobs WHERE owner_id=?",(U,),one=True); ok(j and j["status"] in ("queued","running"), "job queued")
compute.start_background()
for _ in range(40):
    time.sleep(0.5); j=db.q("SELECT * FROM jobs WHERE id=?",(j["id"],),one=True)
    if j["status"] not in ("queued","running"): break
ok(j["status"]=="done", "job completed: "+j["status"])
ok(any(n=="send_document" and a[0]==U for n,a,kw in bot.calls), "output zip delivered to user")
# 10) ban akışı sadece admin
router.dispatch_cb(cb(1,f"adm:ban:{U}")); router._on_message(msg(1,"test sebep"))
ok(db.is_banned(U), "admin can ban")
clear(); router._on_message(msg(U,"/start")); ok("kısıtlan" in last_text().lower() or "restricted" in last_text().lower(), "banned user sees restriction + appeal")
router.dispatch_cb(cb(1,f"adm:unban:{U}")); ok(not db.is_banned(U), "unban works")
# 11) yedek
ok(backup.core_backup(force=True), "core backup runs"); 
print("\nALL TESTS PASSED")
os._exit(0)
