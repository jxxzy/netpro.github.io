"""NetPro Messenger: authenticated HTTP, SQLite, real loopback FTP and WebRTC signalling."""
import base64, ftplib, hashlib, io, json, math, os, re, secrets, sqlite3, threading, time, tempfile
from pathlib import Path
from collections import defaultdict, deque
from .transport import TCPChat
from .drive_storage import DriveStorage, DriveError
from .features import install as install_features
from .groups import install as install_groups, commit_group
from .lms import install as install_lms
from .nvidia_ai import install as install_ai, configured as ai_configured, status as ai_status, probe as ai_probe
from .push_service import Push
from .backup import install as install_backup
from .group_calls import install as install_group_calls, expire as expire_group_calls
from .advanced import install as install_advanced, verify_totp_for_user
from functools import wraps
from flask import Flask, request, jsonify, g, send_file, send_from_directory, abort, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get("DATA_DIR",str(ROOT/"data")))
DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/"chat.sqlite3"
MAX=10*1024*1024
DEFAULT_QUOTA_MB=400
def storage_quota_bytes():
    raw=os.environ.get("NETPRO_STORAGE_QUOTA_MB",str(DEFAULT_QUOTA_MB))
    try:
        megabytes=int(raw)
    except (TypeError,ValueError):
        megabytes=DEFAULT_QUOTA_MB
    megabytes=max(64,min(megabytes,4096))
    return megabytes*1024*1024
QUOTA=storage_quota_bytes()
app=Flask(__name__,static_folder=None)
# AI media is sent as a base64 data URL, which adds roughly 33% overhead to
# the raw file. Keep the normal attachment limit at 10 MiB while allowing an
# 8 MiB AI image/audio/video request to reach the endpoint instead of being
# rejected by Flask before validation.
app.config["MAX_CONTENT_LENGTH"]=16*1024*1024
app.config["JSON_SORT_KEYS"]=False
SECURE=os.environ.get("COOKIE_SECURE","1")!="0"
SCHEMA="""
PRAGMA journal_mode=DELETE;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password TEXT NOT NULL, name TEXT NOT NULL, bio TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT '', status_at INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS contacts(owner INTEGER REFERENCES users(id),peer INTEGER REFERENCES users(id),PRIMARY KEY(owner,peer));
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT,sender INTEGER NOT NULL REFERENCES users(id),recipient INTEGER NOT NULL REFERENCES users(id),text TEXT NOT NULL DEFAULT '',kind TEXT NOT NULL DEFAULT 'text',filename TEXT NOT NULL DEFAULT '',mime TEXT NOT NULL DEFAULT '',digest TEXT NOT NULL DEFAULT '',data BLOB,reply INTEGER REFERENCES messages(id),once INTEGER NOT NULL DEFAULT 0,opened INTEGER NOT NULL DEFAULT 0,deleted INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS messages_pair ON messages(sender,recipient,id);
CREATE TABLE IF NOT EXISTS reactions(message INTEGER REFERENCES messages(id),user INTEGER REFERENCES users(id),emoji TEXT NOT NULL,PRIMARY KEY(message,user));
CREATE TABLE IF NOT EXISTS hidden(user INTEGER REFERENCES users(id),message INTEGER REFERENCES messages(id),PRIMARY KEY(user,message));
CREATE TABLE IF NOT EXISTS reads(user INTEGER REFERENCES users(id),peer INTEGER REFERENCES users(id),last_id INTEGER NOT NULL,PRIMARY KEY(user,peer));
CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY,caller INTEGER REFERENCES users(id),callee INTEGER REFERENCES users(id),kind TEXT NOT NULL,state TEXT NOT NULL,created INTEGER NOT NULL,updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS signals(id INTEGER PRIMARY KEY AUTOINCREMENT,call TEXT REFERENCES calls(id),sender INTEGER REFERENCES users(id),payload TEXT NOT NULL,created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS e2ee_keys(user INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,public_key TEXT NOT NULL,created INTEGER NOT NULL,updated INTEGER NOT NULL);
"""
def conn():
    c=sqlite3.connect(DB,timeout=15)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=15000")
    return c
# Additive migration: preserve existing accounts, sessions, messages and attachments.
with conn() as c:
    c.executescript(SCHEMA)
    c.execute("BEGIN IMMEDIATE")
    columns={x["name"] for x in c.execute("PRAGMA table_info(users)")}
    if "role" not in columns:
        c.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('user','admin','superadmin'))")
    if "suspended" not in columns:
        c.execute("ALTER TABLE users ADD COLUMN suspended INTEGER NOT NULL DEFAULT 0 CHECK(suspended IN (0,1))")
    c.execute("""CREATE TABLE IF NOT EXISTS moderation_audit(
        id INTEGER PRIMARY KEY AUTOINCREMENT, actor INTEGER NOT NULL REFERENCES users(id),
        target INTEGER NOT NULL REFERENCES users(id), action TEXT NOT NULL, detail TEXT NOT NULL,
        created INTEGER NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS audit_actor ON moderation_audit(actor,id)")
    c.execute("CREATE TABLE IF NOT EXISTS deployment_provisioning (key TEXT PRIMARY KEY, created INTEGER NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS system_settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated INTEGER NOT NULL,updated_by INTEGER REFERENCES users(id))")
    c.execute("INSERT OR IGNORE INTO system_settings VALUES('registration_enabled','1',?,NULL)",(int(time.time()),))
    c.execute("INSERT OR IGNORE INTO system_settings VALUES('session_days','7',?,NULL)",(int(time.time()),))
    c.commit()
DRIVE=DriveStorage(conn)
def db():
    if "db" not in g: g.db=conn()
    return g.db
@app.teardown_appcontext
def close(_):
    if "db" in g: g.db.close()
def now(): return int(time.time())
def token_hash(t): return hashlib.sha256(t.encode()).hexdigest()
def system_setting(key,default=None):
    row=db().execute("SELECT value FROM system_settings WHERE key=?",(key,)).fetchone()
    return row["value"] if row else default
def system_setting_int(key,default,minimum,maximum):
    try:return max(minimum,min(int(system_setting(key,default)),maximum))
    except (TypeError,ValueError):return default
def fail(msg,code=400,retry_after=None):
    payload={"error":msg}
    if retry_after is not None:payload["retry_after"]=int(retry_after)
    res=make_response(jsonify(payload),code)
    if retry_after is not None:res.headers["Retry-After"]=str(int(retry_after))
    return res
def body():
    x=request.get_json(silent=True)
    if not isinstance(x,dict): raise ValueError("JSON tidak valid")
    return x
def txt(x,n):
    if not isinstance(x,str) or len(x)>n: raise ValueError("Input tidak valid")
    return x.strip()
def integer(x):
    try:
        if type(x) is not int and (not isinstance(x,str) or not re.fullmatch(r"[0-9]{1,19}",x)):raise ValueError()
        i=int(x)
        if not 0<i<=9223372036854775807: raise ValueError()
        return i
    except (ValueError,TypeError): raise ValueError("ID tidak valid")
def public(row):
    avatar=db().execute("SELECT id FROM profile_media WHERE owner=? AND kind='avatar'",(row["id"],)).fetchone()
    return dict(avatar_version=avatar["id"] if avatar else None,id=row["id"],username=row["username"],name=row["name"],bio=row["bio"],status=row["status"] if row["status_at"]>now()-86400 else "",status_at=row["status_at"],online=not row["suspended"] and row["seen"]>now()-20)
def user(i):
    row=db().execute("SELECT * FROM users WHERE id=?",(i,)).fetchone()
    if not row: raise ValueError("Pengguna tidak ditemukan")
    return row
def self_info(row):
    return {**public(row),"role":row["role"],
            "setup_available":bool(os.environ.get("NETPRO_SETUP_TOKEN")) and not os.environ.get("NETPRO_OWNER_USERNAME") and not db().execute("SELECT 1 FROM users WHERE role='superadmin'").fetchone()}
def active_peer(i):
    row=user(i)
    if row["suspended"]: raise ValueError("Akun tujuan dinonaktifkan")
    if db().execute("SELECT 1 FROM blocks WHERE (blocker=? AND blocked=?) OR (blocker=? AND blocked=?)",(g.uid,i,i,g.uid)).fetchone():
        raise ValueError("Interaksi dengan akun ini diblokir")
    return row
def auth(fn):
    @wraps(fn)
    def wrap(*a,**kw):
        t=request.cookies.get("np_session","")
        if not t or len(t)>100: return fail("Login diperlukan",401)
        row=db().execute("SELECT s.user_id,u.role,u.suspended FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires>?",(token_hash(t),now())).fetchone()
        if not row: return fail("Sesi berakhir",401)
        if row["suspended"]: return fail("Akun dinonaktifkan",401)
        g.uid=row["user_id"];g.role=row["role"]
        db().execute("UPDATE users SET seen=? WHERE id=? AND seen<?",(now(),g.uid,now()-8))
        db().execute("UPDATE sessions SET last_seen=? WHERE token=?",(now(),token_hash(t)))
        db().commit()
        return fn(*a,**kw)
    return wrap
@app.errorhandler(ValueError)
def bad(e): return fail(str(e))
@app.errorhandler(413)
def large(_): return fail("File terlalu besar (maksimum 10 MiB)",413)
@app.errorhandler(404)
def missing(_): return fail("Tidak ditemukan",404)
@app.errorhandler(500)
def internal(_): return fail("Terjadi kesalahan server",500)
@app.before_request
def protect():
    if request.path.startswith("/api/") and request.method not in ("GET","HEAD","OPTIONS"):
        if request.headers.get("X-NetPro")!="1": return fail("Request tidak diizinkan",403)
        origin=request.headers.get("Origin")
        # Railway terminates HTTPS at its proxy; compare exact host, not a supplied forwarded host.
        if origin and origin not in ("https://"+request.host,"http://"+request.host):
            return fail("Origin tidak diizinkan",403)
@app.after_request
def headers(res):
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["Referrer-Policy"]="no-referrer"
    res.headers["X-Frame-Options"]="DENY"
    res.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    if request.path.startswith("/lms/"):
        res.headers["Content-Security-Policy"]="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; worker-src 'none'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if request.path.startswith("/api/") or request.path in ("/health","/ready","/client/styles/mobile-responsive.css"):
        res.headers["Cache-Control"]="no-store"
    elif request.path in ("/","/app.js","/style.css","/manifest.webmanifest"):
        res.headers["Cache-Control"]="no-store, max-age=0, must-revalidate"
    return res
RATES=defaultdict(deque)
RL=threading.Lock()
def rate(key,limit,window,consume=True):
    with RL:
        t=time.monotonic()
        if len(RATES)>10000:
            for k in list(RATES):
                if not RATES[k] or RATES[k][-1]<t-3600: RATES.pop(k,None)
            if len(RATES)>10000 and key not in RATES: return False
        q=RATES[key]
        while q and q[0]<t-window: q.popleft()
        if len(q)>=limit:return False
        if consume:q.append(t)
        return True
def login_response(i):
    t=secrets.token_urlsafe(32)
    device_id=request.cookies.get("np_device") or secrets.token_urlsafe(18)
    device_name=txt(request.headers.get("X-NetPro-Device","Web browser"),80)
    db().execute("DELETE FROM sessions WHERE expires<=?",(now(),))
    days=system_setting_int("session_days",7,1,30);ttl=days*86400
    db().execute("INSERT INTO sessions(token,user_id,expires,device_id,device_name,created,last_seen) VALUES(?,?,?,?,?,?,?)",(token_hash(t),i,now()+ttl,device_id,device_name,now(),now()));db().commit()
    r=make_response(jsonify(user=self_info(user(i))))
    r.set_cookie("np_session",t,max_age=ttl,secure=SECURE,httponly=True,samesite="Strict",path="/")
    r.set_cookie("np_device",device_id,max_age=31536000,secure=SECURE,httponly=True,samesite="Strict",path="/")
    return r
@app.get("/")
def home(): return send_file(ROOT/"index.html")
@app.get("/app.js")
def js(): return send_file(ROOT/"legacy"/"app.js",mimetype="text/javascript")
@app.get("/style.css")
def css(): return send_file(ROOT/"client"/"styles"/"messenger.css",mimetype="text/css")
@app.get("/client/<path:name>")
def client_asset(name):
    """Serve the modular Messenger client without exposing server-side files."""
    return send_from_directory(ROOT/"client", name, conditional=True)
def service_status():
    drive=DRIVE.status()
    tcp=bool(TCP.stats()["online"])
    ftp=bool(FTP.ready)
    static_turn=all(os.environ.get(k) for k in ("TURN_URL","TURN_USERNAME","TURN_PASSWORD"))
    runtime_turn_failure=turn_runtime_failure()
    turn=bool(static_turn or (turn_configured() and not runtime_turn_failure))
    turn_status="configured" if turn else ("credential_generation_failed" if runtime_turn_failure else "not_configured")
    ai_config=bool(ai_configured())
    ai_probe=ai_status()["probe"]
    core_blockers=[]
    if not tcp: core_blockers.append("tcp:offline")
    if not ftp: core_blockers.append("ftp:not_ready")
    if drive["mode"]=="drive_blocked":
        core_blockers.append("storage:"+str(drive["reason"] or "verification_failed"))
    acceptance_blockers=list(core_blockers)
    if drive["mode"]=="azure_files":
        pass
    elif drive["mode"]!="google_drive":
        acceptance_blockers.append("storage:not_google_drive")
    elif drive["reason"]!="verified" or drive["probe"].get("state")!="pass":
        acceptance_blockers.append("storage:roundtrip_unverified")
    if not turn:
        acceptance_blockers.append("turn:"+turn_status)
    if ai_config and ai_probe.get("state")!="pass":
        acceptance_blockers.append("nvidia_ai:probe_failed")
    return dict(
        ok=tcp and ftp,
        ready=tcp and ftp and drive["mode"]!="drive_blocked",
        acceptance_ready=not acceptance_blockers,
        degraded=bool(core_blockers),
        blockers=acceptance_blockers,
        storage=drive["mode"],
        drive_check=drive["reason"],
        storage_probe=drive["probe"],
        tcp=tcp,
        ftp=ftp,
        dashboards=True,
        groups=True,
        group_calls=True,
        lms=True,
        turn_configured=turn,
        turn_status=turn_status,
        nvidia_ai_configured=ai_config,
        nvidia_ai_probe=ai_probe,
        release=os.environ.get("RAILWAY_GIT_COMMIT_SHA","local"),
    )
@app.get("/health")
def health():
    with conn() as c: c.execute("SELECT 1").fetchone()
    return jsonify(**service_status())
@app.get("/ready")
def ready():
    with conn() as c: c.execute("SELECT 1").fetchone()
    status=service_status()
    return jsonify(**status),(200 if status["acceptance_ready"] else 503)
@app.post("/api/register")
def register():
    if system_setting("registration_enabled","1")!="1": return fail("Pendaftaran publik sedang ditutup",503)
    if not rate("register:"+str(request.remote_addr),10,3600): return fail("Batas pendaftaran tercapai",429)
    x=body();u=txt(x.get("username"),24).lower();n=txt(x.get("name"),60);p=x.get("password")
    if not re.fullmatch(r"[a-z0-9_]{3,24}",u) or not n or not isinstance(p,str) or not 8<=len(p)<=128:
        return fail("Username 3–24 huruf/angka/underscore, nama wajib, password 8–128 karakter")
    try:
        c=db().execute("INSERT INTO users(username,password,name,seen) VALUES(?,?,?,?)",(u,generate_password_hash(p),n,now()));db().commit()
    except sqlite3.IntegrityError: return fail("Username sudah digunakan",409)
    return login_response(c.lastrowid)
@app.post("/api/login")
def login():
    x=body();u=txt(x.get("username"),24).lower();p=x.get("password")
    if not rate("login:"+u+":"+str(request.remote_addr),12,300): return fail("Terlalu banyak percobaan",429)
    row=db().execute("SELECT * FROM users WHERE username=?",(u,)).fetchone()
    if not row or not isinstance(p,str) or len(p)>128 or not check_password_hash(row["password"],p): return fail("Username atau password salah",401)
    if row["suspended"]: return fail("Akun dinonaktifkan",403)
    second=db().execute("SELECT enabled FROM user_2fa WHERE uid=?",(row["id"],)).fetchone()
    if second and second["enabled"]:
        challenge=secrets.token_urlsafe(32)
        db().execute("INSERT INTO login_challenges VALUES(?,?,?)",(challenge,row["id"],now()+300));db().commit()
        response=make_response(jsonify(two_factor_required=True),202)
        response.set_cookie("np_2fa_challenge",challenge,max_age=300,secure=SECURE,httponly=True,samesite="Strict",path="/")
        return response
    return login_response(row["id"])

@app.post("/api/login/2fa")
def login_2fa():
    if not rate("login-2fa:"+str(request.remote_addr),30,300):return fail("Terlalu banyak percobaan verifikasi. Coba lagi nanti.",429)
    challenge=request.cookies.get("np_2fa_challenge","");code=txt(body().get("code",""),12)
    row=db().execute("SELECT c.user_id,u.username FROM login_challenges c JOIN users u ON u.id=c.user_id WHERE c.token=? AND c.expires>?",(challenge,now())).fetchone()
    if not row or not re.fullmatch(r"\d{6}",code):return fail("Kode 2FA tidak valid",401)
    if not verify_totp_for_user(row["user_id"],code):return fail("Kode 2FA tidak valid",401)
    db().execute("DELETE FROM login_challenges WHERE token=?",(challenge,));db().commit()
    response=login_response(row["user_id"]);response.delete_cookie("np_2fa_challenge",path="/");return response
@app.post("/api/logout")
@auth
def logout():
    db().execute("DELETE FROM push_subscriptions WHERE session=?",(token_hash(request.cookies["np_session"]),));db().execute("DELETE FROM sessions WHERE token=?",(token_hash(request.cookies["np_session"]),));db().commit()
    r=make_response(jsonify(ok=True));r.delete_cookie("np_session",path="/");return r
@app.get("/api/me")
@auth
def me(): return jsonify(user=self_info(user(g.uid)))
@app.post("/api/e2ee/identity")
@auth
def e2ee_identity():
    key=body().get("public_key")
    try:
        parsed=json.loads(key) if isinstance(key,str) else key
    except (TypeError,ValueError):
        parsed=None
    if not isinstance(parsed,dict) or parsed.get("kty")!="EC" or parsed.get("crv")!="P-256" or not all(isinstance(parsed.get(k),str) and re.fullmatch(r"[A-Za-z0-9_-]{40,100}",parsed[k]) for k in ("x","y")):
        return fail("Kunci E2EE tidak valid")
    canonical=json.dumps({"kty":"EC","crv":"P-256","x":parsed["x"],"y":parsed["y"]},separators=(",",":"),sort_keys=True)
    t=now();db().execute("INSERT INTO e2ee_keys(user,public_key,created,updated) VALUES(?,?,?,?) ON CONFLICT(user) DO UPDATE SET public_key=excluded.public_key,updated=excluded.updated",(g.uid,canonical,t,t));db().commit()
    return jsonify(ok=True)

@app.get("/api/e2ee/key/<int:uid>")
@auth
def e2ee_key(uid):
    active_peer(uid)
    row=db().execute("SELECT public_key,updated FROM e2ee_keys WHERE user=?",(uid,)).fetchone()
    if not row:return fail("Kunci E2EE kontak belum tersedia",404)
    return jsonify(user=uid,public_key=json.loads(row["public_key"]),updated=row["updated"])

@app.post("/api/profile")
@auth
def profile():
    x=body();name=txt(x.get("name"),60);bio=txt(x.get("bio",""),200)
    if not name: raise ValueError("Nama wajib")
    db().execute("UPDATE users SET name=?,bio=? WHERE id=?",(name,bio,g.uid));db().commit();return jsonify(user=self_info(user(g.uid)))
@app.post("/api/status")
@auth
def status():
    s=txt(body().get("status",""),500)
    db().execute("UPDATE users SET status=?,status_at=? WHERE id=?",(s,now(),g.uid));db().commit();return jsonify(ok=True)
@app.get("/api/search")
@auth
def search():
    if not rate("search:"+str(g.uid),60,60): return fail("Terlalu banyak pencarian",429)
    q=txt(request.args.get("q",""),24).lower()
    if len(q)<2 or not re.fullmatch(r"[a-z0-9_]+",q): return jsonify(users=[])
    rows=db().execute("SELECT * FROM users WHERE substr(username,1,?)=? AND id!=? AND suspended=0 ORDER BY username LIMIT 20",(len(q),q,g.uid)).fetchall()
    return jsonify(users=[public(x) for x in rows])
@app.get("/api/contacts")
@auth
def contacts():
    uid=g.uid
    rows=db().execute("""SELECT u.*,EXISTS(SELECT 1 FROM contacts c WHERE c.owner=? AND c.peer=u.id) saved,
      (SELECT COUNT(*) FROM messages m WHERE m.sender=u.id AND m.recipient=? AND m.deleted=0 AND m.id>COALESCE((SELECT last_id FROM reads WHERE user=? AND peer=u.id),0) AND NOT EXISTS(SELECT 1 FROM hidden h WHERE h.user=? AND h.message=m.id)) unread,
      m.created latest_at,CASE WHEN m.deleted=1 THEN 'Pesan dihapus' WHEN m.once=1 THEN 'Pesan sekali lihat' WHEN m.kind='file' THEN 'Lampiran: '||m.filename WHEN m.kind='contact' THEN 'Kontak dibagikan' WHEN m.kind='location' THEN 'Lokasi dibagikan' WHEN m.text LIKE 'NP-E2EE1:%' THEN 'Pesan terenkripsi' ELSE substr(m.text,1,120) END preview
      FROM users u LEFT JOIN messages m ON m.id=(SELECT MAX(x.id) FROM messages x WHERE ((x.sender=u.id AND x.recipient=?) OR (x.sender=? AND x.recipient=u.id)) AND NOT EXISTS(SELECT 1 FROM hidden h WHERE h.user=? AND h.message=x.id))
      WHERE u.id!=? AND (u.id IN(SELECT peer FROM contacts WHERE owner=?) OR m.id IS NOT NULL)
      ORDER BY COALESCE(m.created,0) DESC,COALESCE(m.id,0) DESC,u.name LIMIT 150""",(uid,uid,uid,uid,uid,uid,uid,uid,uid)).fetchall()
    return jsonify(contacts=[{**public(x),"saved":bool(x["saved"]),"unread":x["unread"],"preview":x["preview"],"latest_at":x["latest_at"]} for x in rows])

@app.post("/api/contact")
@auth
def contact():
    x=body();peer=integer(x.get("peer"));user(peer)
    if peer==g.uid: raise ValueError("Kontak sendiri tidak valid")
    if x.get("remove"): db().execute("DELETE FROM contacts WHERE owner=? AND peer=?",(g.uid,peer))
    else: db().execute("INSERT OR IGNORE INTO contacts VALUES(?,?)",(g.uid,peer))
    db().commit();return jsonify(ok=True)
def get_message(mid):
    row=db().execute("SELECT * FROM messages WHERE id=? AND (sender=? OR recipient=?)",(mid,g.uid,g.uid)).fetchone()
    if not row: raise ValueError("Pesan tidak tersedia")
    return row
def visible(row):
    return not db().execute("SELECT 1 FROM hidden WHERE user=? AND message=?",(g.uid,row["id"])).fetchone()

LOCATION_PREFIX="NP-LOCATION1:"
def normalize_location(value):
    if not isinstance(value,dict): raise ValueError("Lokasi tidak valid")
    typ=value.get("type","point")
    if typ not in ("point","live","live_update","live_stop"): raise ValueError("Jenis lokasi tidak valid")
    live_id=value.get("live_id","")
    if typ in ("live","live_update","live_stop") and (not isinstance(live_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{12,80}",live_id)):
        raise ValueError("ID lokasi live tidak valid")
    result={"type":typ}
    if typ!="live_stop":
        try: lat=float(value.get("lat"));lon=float(value.get("lon"))
        except (TypeError,ValueError): raise ValueError("Koordinat lokasi tidak valid")
        if not math.isfinite(lat) or not math.isfinite(lon) or not -90<=lat<=90 or not -180<=lon<=180: raise ValueError("Koordinat lokasi di luar batas")
        result.update(lat=round(lat,7),lon=round(lon,7))
        if value.get("accuracy") is not None:
            try: accuracy=float(value.get("accuracy"))
            except (TypeError,ValueError): raise ValueError("Akurasi lokasi tidak valid")
            if not math.isfinite(accuracy) or accuracy<0 or accuracy>100000: raise ValueError("Akurasi lokasi tidak valid")
            result["accuracy"]=round(accuracy,1)
    if typ in ("live","live_update","live_stop"):
        result["live_id"]=live_id
        if value.get("expires_at") is not None:
            try: expires=int(value.get("expires_at"))
            except (TypeError,ValueError): raise ValueError("Masa berlaku lokasi tidak valid")
            if expires<now() or expires>now()+86400: raise ValueError("Masa berlaku lokasi tidak valid")
            result["expires_at"]=expires
        if value.get("started_at") is not None:
            try: started=int(value.get("started_at"))
            except (TypeError,ValueError): raise ValueError("Waktu mulai lokasi tidak valid")
            if started<now()-86400 or started>now()+60: raise ValueError("Waktu mulai lokasi tidak valid")
            result["started_at"]=started
    return result

def decode_location(text):
    if not isinstance(text,str) or not text.startswith(LOCATION_PREFIX): return None
    try: return normalize_location(json.loads(text[len(LOCATION_PREFIX):]))
    except (TypeError,ValueError,json.JSONDecodeError): return None

def present(row):
    d={k:row[k] for k in ("id","sender","recipient","kind","filename","mime","digest","reply","once","opened","deleted","created")}
    d["text"]=row["text"] if not row["deleted"] and not row["once"] else ""
    if row["deleted"] or row["once"]: d.update(filename="",mime="",digest="")
    if row["kind"]=="location" and not row["deleted"] and not row["once"]:
        d["location"]=decode_location(row["text"]);d["text"]=""
    d["reactions"]=[dict(x) for x in db().execute("SELECT r.user,r.emoji,u.name FROM reactions r JOIN users u ON u.id=r.user WHERE r.message=?",(row["id"],))]
    if row["kind"]=="contact" and not row["deleted"] and not row["once"]:
        contact=db().execute("SELECT id,username,name FROM users WHERE id=? AND suspended=0",(row["text"],)).fetchone()
        d["contact"]=dict(contact) if contact else None
    if row["sender"]==g.uid:
        read=db().execute("SELECT last_id FROM reads WHERE user=? AND peer=?",(row["recipient"],g.uid)).fetchone()
        delivery=db().execute("SELECT last_id FROM deliveries WHERE user=? AND peer=?",(row["recipient"],g.uid)).fetchone()
        d["receipt"]="read" if read and read["last_id"]>=row["id"] else "delivered" if delivery and delivery["last_id"]>=row["id"] else "sent"
    return d
@app.get("/api/messages")
@auth
def messages():
    peer=integer(request.args.get("peer"));user(peer)
    before=request.args.get("before");cursor=integer(before) if before else 9223372036854775807
    q=txt(request.args.get("q",""),120)
    rows=db().execute("""SELECT id,sender,recipient,text,kind,filename,mime,digest,reply,once,opened,deleted,created,file_size FROM messages
     WHERE ((sender=? AND recipient=?) OR (sender=? AND recipient=?)) AND id<? AND NOT EXISTS(SELECT 1 FROM hidden h WHERE h.user=? AND h.message=messages.id)
     AND (?='' OR (once=0 AND deleted=0 AND (instr(lower(text),lower(?))>0 OR instr(lower(filename),lower(?))>0)))
     ORDER BY id DESC LIMIT 101""",(g.uid,peer,peer,g.uid,cursor,g.uid,q,q,q)).fetchall()
    typing=db().execute("SELECT 1 FROM typing WHERE user=? AND peer=? AND until>?",(peer,g.uid,now())).fetchone()
    return jsonify(messages=[{**present(x),"size":x["file_size"] if not x["once"] and not x["deleted"] else None} for x in reversed(rows[:100])],
        before=rows[99]["id"] if len(rows)>100 else None,typing=bool(typing))
@app.post("/api/read")
@auth
def read():
    x=body();peer=integer(x.get("peer"));mid=integer(x.get("id"));row=get_message(mid)
    if row["sender"]!=peer or row["recipient"]!=g.uid: return fail("Pesan bukan dari kontak ini",403)
    db().execute("INSERT INTO reads VALUES(?,?,?) ON CONFLICT(user,peer) DO UPDATE SET last_id=max(last_id,excluded.last_id)",(g.uid,peer,mid));db().commit();return jsonify(ok=True)
class FTPBridge:
    """Real FTP transport, passive loopback data socket per STOR/RETR; never publicly exposed."""
    ready=False
    def __init__(self):
        self.root=tempfile.TemporaryDirectory(prefix="netpro-ftp-")
        self.username="bridge";self.password=secrets.token_urlsafe(32)
        authorizer=DummyAuthorizer();authorizer.add_user(self.username,self.password,self.root.name,perm="elradfmwMT")
        handler=type("NetProFTPHandler",(FTPHandler,),{"authorizer":authorizer})
        self.server=FTPServer(("127.0.0.1",0),handler)
        self.port=self.server.socket.getsockname()[1]
        threading.Thread(target=self.server.serve_forever,kwargs={"timeout":0.1,"blocking":True,"handle_exit":False},daemon=True).start()
        self.lock=threading.Lock();self.events=deque(maxlen=100);self.ready=True
    def roundtrip(self,data):
        name=secrets.token_hex(24);out=io.BytesIO();start=time.monotonic();success=False;up=0;down=0
        def uploaded(block):
            nonlocal up
            up+=len(block)
        def downloaded(block):
            nonlocal down
            down+=len(block);out.write(block)
        with self.lock:
            try:
                with ftplib.FTP() as ftp:
                    ftp.connect("127.0.0.1",self.port,timeout=15)
                    ftp.login(self.username,self.password);ftp.set_pasv(True)
                    ftp.storbinary("STOR "+name,io.BytesIO(data),65536,uploaded)
                    ftp.retrbinary("RETR "+name,downloaded,65536)
                    ftp.delete(name)
                result=out.getvalue()
                if len(result)!=len(data) or hashlib.sha256(result).digest()!=hashlib.sha256(data).digest(): raise RuntimeError("FTP integrity mismatch")
                success=True;return result
            finally:
                (Path(self.root.name)/name).unlink(missing_ok=True)
                self.events.append({"at":now(),"stor_bytes":up,"retr_bytes":down,"size":len(data),"ok":success,"ms":round((time.monotonic()-start)*1000)})
FTP=FTPBridge()
def commit_tcp(m,data):
    # The receiver of the actual TCP frame owns the DB write and permission check.
    with conn() as c:
        c.execute("BEGIN IMMEDIATE")
        if m.get("group") is True:return commit_group(c,m,data,QUOTA,now)
        existing=c.execute("SELECT id,recipient FROM messages WHERE sender=? AND request_id=?",(m["sender"],m["request_id"])).fetchone()
        if existing:
            if existing["recipient"]!=m["recipient"]:return {"error":"Request ID konflik","status":409}
            return {"id":existing["id"]}
        if c.execute("SELECT COUNT(*) FROM users WHERE id IN (?,?) AND suspended=0",(m["sender"],m["recipient"])).fetchone()[0]!=2:
            return {"error":"Akun dinonaktifkan","status":403}
        if m["size"] is not None and c.execute("SELECT (SELECT COALESCE(SUM(file_size),0) FROM messages WHERE deleted=0)+(SELECT COALESCE(SUM(size),0) FROM profile_media)+(SELECT COALESCE(SUM(file_size),0) FROM group_messages WHERE deleted=0)").fetchone()[0]+m["size"]>QUOTA:
            return {"error":"Kuota file server tercapai","status":507}
        cur=c.execute("""INSERT INTO messages(sender,recipient,text,kind,filename,mime,digest,data,reply,once,created,drive_id,file_size,request_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(m["sender"],m["recipient"],m["text"],m["kind"],m["name"],m["mime"],m["digest"],data,m["reply"],m["once"],now(),m["drive_id"],m["size"],m["request_id"]))
        if m["drive_id"]:c.execute("DELETE FROM drive_cleanup WHERE id=?",(m["drive_id"],))
        return {"id":cur.lastrowid}
TCP=TCPChat(commit_tcp)

def attachment(m):
    if m["drive_id"]:return DRIVE.get(m["drive_id"],m["file_size"],m["digest"])
    return m["data"]

def safe_file(name):
    if not name or len(name.encode())>220 or re.search(r'[\x00-\x1f/\\<>:"|?*]',name) or name in (".",".."): raise ValueError("Nama file tidak valid")
    return name
@app.post("/api/messages")
@auth
def send():
    if not rate("send:"+str(g.uid),80,60): return fail("Terlalu banyak pesan",429)
    multipart=bool(request.files)
    x=request.form if multipart else body()
    peer=integer(x.get("peer"));active_peer(peer)
    if peer==g.uid: raise ValueError("Tidak dapat mengirim ke diri sendiri")
    request_id=x.get("request_id") or secrets.token_hex(16)
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):raise ValueError("Request ID tidak valid")
    previous=db().execute("SELECT id,recipient FROM messages WHERE sender=? AND request_id=?",(g.uid,request_id)).fetchone()
    if previous:
        if previous["recipient"]!=peer:return fail("Request ID konflik",409)
        return jsonify(message=present(get_message(previous["id"]))),200
    text=txt(x.get("text",""),8000);kind="text";name=mime=digest="";data=None
    once=x.get("once") in (True,"true","1",1)
    reply=integer(x.get("reply")) if x.get("reply") else None
    if reply:
        target=get_message(reply)
        if {target["sender"],target["recipient"]}!={g.uid,peer} or not visible(target) or target["deleted"]: raise ValueError("Reply tidak valid")
    if multipart:
        if not rate("file:"+str(g.uid),12,60): return fail("Batas upload tercapai",429)
        item=request.files.get("file")
        if not item: raise ValueError("File tidak ditemukan")
        name=safe_file(item.filename or "");raw=item.stream.read(MAX+1)
        if len(raw)>MAX: return fail("File maksimum 10 MiB",413)
        mime=item.mimetype or "application/octet-stream";kind="file"
        try: data=FTP.roundtrip(raw)
        except Exception: return fail("Transfer FTP gagal",502)
        digest=hashlib.sha256(data).hexdigest()
    elif x.get("location") is not None:
        if once: raise ValueError("Lokasi tidak dapat dikirim sebagai sekali lihat")
        location=normalize_location(x.get("location"))
        text=LOCATION_PREFIX+json.dumps(location,separators=(",",":"),ensure_ascii=False);kind="location"
    elif x.get("contact"):
        contact_id=integer(x["contact"]);user(contact_id)
        text=str(contact_id);kind="contact"
    elif x.get("sticker") is not None:
        sticker=txt(x.get("sticker"),80)
        if not sticker or not re.fullmatch(r"[\w\-\u2600-\u27ff\u1f300-\u1faff ]+",sticker):raise ValueError("Sticker tidak valid")
        text=sticker;kind="sticker"
    elif x.get("gif") is not None:
        gif=txt(x.get("gif"),1000)
        if not re.fullmatch(r"https://(?:media\.giphy\.com|i\.giphy\.com|media\.tenor\.com)/[A-Za-z0-9_./?=&%-]+",gif):raise ValueError("GIF tidak valid")
        text=gif;kind="gif"
    elif not text: raise ValueError("Pesan kosong")
    size=len(data) if data is not None else None;drive_id=None
    if data is not None and DRIVE.configured:
        try:
            drive_id=DRIVE.put(data)
            DRIVE.get(drive_id,size,digest)
        except DriveError:return fail("Google Drive belum siap; periksa OAuth dan izin folder",503)
        data=None
    metadata={"sender":g.uid,"recipient":peer,"text":text,"kind":kind,"name":name,"mime":mime,"digest":digest,"reply":reply,"once":int(once),"drive_id":drive_id,"size":size,"request_id":request_id}
    try:result=TCP.deliver(metadata,data)
    except Exception:
        existing=db().execute("SELECT id FROM messages WHERE sender=? AND request_id=?",(g.uid,request_id)).fetchone()
        if not existing:return fail("TCP chat tidak tersedia",502)
        result={"id":existing["id"]}
    if "id" not in result:return fail(result.get("error","TCP gagal"),result.get("status",502))
    PUSH.notify(peer,"message")
    return jsonify(message=present(get_message(result["id"]))),201
SAFE_MIME={"audio/mpeg","audio/ogg","audio/wav","audio/webm","audio/mp4","video/mp4","video/webm","video/ogg","image/jpeg","image/png","image/gif","image/webp"}
@app.get("/api/file/<int:mid>")
@auth
def file(mid):
    m=get_message(mid)
    if m["deleted"] or m["once"] or m["kind"]!="file" or not visible(m) or (m["data"] is None and not m["drive_id"]): return fail("File tidak tersedia",404)
    try: raw=FTP.roundtrip(attachment(m))
    except Exception: return fail("FTP gagal",502)
    if hashlib.sha256(raw).hexdigest()!=m["digest"]: return fail("Integritas file gagal",502)
    mime=m["mime"] if m["mime"] in SAFE_MIME else "application/octet-stream"
    return send_file(io.BytesIO(raw),mimetype=mime,as_attachment=(mime=="application/octet-stream" or request.args.get("download")=="1"),download_name=m["filename"],conditional=True)
@app.post("/api/open/<int:mid>")
@auth
def open_once(mid):
    # Remote IO happens before the short atomic claim; concurrent requests can
    # fetch the bytes internally but only the winner can receive the response.
    if not rate("open-once:"+str(g.uid),20,60):return fail("Batas membuka pesan",429)
    c=db();m=get_message(mid)
    def allowed(row):
        return row["recipient"]==g.uid and row["once"] and not row["opened"] and not row["deleted"] and visible(row)
    if not allowed(m):return fail("Pesan sekali lihat tidak tersedia",410)
    data=None
    if m["data"] is not None or m["drive_id"]:
        try:data=FTP.roundtrip(attachment(m))
        except Exception:return fail("FTP/Drive gagal",502)
        if hashlib.sha256(data).hexdigest()!=m["digest"]:return fail("Integritas file gagal",502)
    result={k:m[k] for k in ("kind","text","filename","mime","digest")}
    if data is not None:result["base64"]=base64.b64encode(data).decode()
    c.execute("BEGIN IMMEDIATE")
    try:
        latest=get_message(mid)
        if not allowed(latest) or user(g.uid)["suspended"] or latest["digest"]!=m["digest"] or latest["text"]!=m["text"]:
            c.rollback();return fail("Pesan sekali lihat tidak tersedia",410)
        c.execute("UPDATE messages SET opened=1,text='',data=NULL,drive_id=NULL,file_size=NULL,filename='',mime='',digest='' WHERE id=?",(mid,))
        c.commit();return jsonify(result)
    except: c.rollback();raise
@app.post("/api/delete/<int:mid>")
@auth
def delete(mid):
    m=get_message(mid)
    if body().get("everyone"):
        if m["sender"]!=g.uid: return fail("Hanya pengirim dapat menghapus untuk semua",403)
        db().execute("UPDATE messages SET deleted=1,text='',data=NULL,drive_id=NULL,file_size=NULL,filename='',mime='',digest='' WHERE id=?",(mid,))
        db().execute("DELETE FROM reactions WHERE message=?",(mid,))
    else: db().execute("INSERT OR IGNORE INTO hidden VALUES(?,?)",(g.uid,mid))
    db().commit();return jsonify(ok=True)
EMOJI={"👍","❤️","😂","😮","😢","🙏","🔥","🎉"}
@app.post("/api/reaction/<int:mid>")
@auth
def reaction(mid):
    m=get_message(mid);emoji=body().get("emoji","")
    if m["deleted"] or m["once"] or not visible(m): return fail("Pesan tidak tersedia",404)
    if emoji=="" : db().execute("DELETE FROM reactions WHERE message=? AND user=?",(mid,g.uid))
    elif isinstance(emoji,str) and emoji in EMOJI: db().execute("INSERT INTO reactions VALUES(?,?,?) ON CONFLICT(message,user) DO UPDATE SET emoji=excluded.emoji",(mid,g.uid,emoji))
    else: raise ValueError("Reaction tidak valid")
    db().commit();return jsonify(ok=True)
def turn_configured():
    return all(os.environ.get(k) for k in ("CLOUDFLARE_TURN_KEY_ID","CLOUDFLARE_TURN_API_TOKEN")) or all(os.environ.get(k) for k in ("TURN_URL","TURN_USERNAME","TURN_PASSWORD"))

_turn_cache={}
_turn_auth_failures={} # provider configuration fingerprint -> (retry time, HTTP status)
_turn_cache_lock=threading.Lock()

def turn_runtime_failure():
    key=os.environ.get("CLOUDFLARE_TURN_KEY_ID","").strip()
    token=os.environ.get("CLOUDFLARE_TURN_API_TOKEN","").strip()
    if not key or not token:
        return False
    config_key=(key,hashlib.sha256(token.encode()).hexdigest())
    with _turn_cache_lock:
        failure=_turn_auth_failures.get(config_key)
        return (
            isinstance(failure,tuple)
            and len(failure)>=1
            and failure[0]>time.monotonic()
        )

@app.get("/api/ice")
@auth
def ice():
    from urllib.request import Request, urlopen
    from urllib.error import HTTPError
    servers=[{"urls":"stun:stun.l.google.com:19302"}]
    key=os.environ.get("CLOUDFLARE_TURN_KEY_ID","").strip()
    token=os.environ.get("CLOUDFLARE_TURN_API_TOKEN","").strip()
    provider="stun"
    turn_error="not_configured"
    turn_detail=None
    config_key=(key,hashlib.sha256(token.encode()).hexdigest())
    cache_key=(g.uid,*config_key)
    with _turn_cache_lock:
        current=time.monotonic()
        for k,v in list(_turn_cache.items()):
            if v[0]<=current: _turn_cache.pop(k,None)
        cached=_turn_cache.get(cache_key)
        for k,v in list(_turn_auth_failures.items()):
            if v[0]<=current: _turn_auth_failures.pop(k,None)
        blocked=_turn_auth_failures.get(config_key)
    if cached:
        servers=cached[1]
        provider="cloudflare"
        turn_error=None
    elif blocked:
        # Auth rejection is configuration-wide, not specific to one caller.
        # Preserve cached valid credentials and static fallback; do not spend issuance quota.
        turn_error="credential_generation_failed"
        turn_detail="HTTP "+str(blocked[1])
    elif re.fullmatch(r"[a-fA-F0-9]{32}",key) and token:
        if not rate("turn-credential:"+str(g.uid),8,60):
            response=jsonify(iceServers=servers,turn=False,provider="stun",turn_error="credential_rate_limited")
            response.headers["Cache-Control"]="no-store"
            response.headers["Retry-After"]="60"
            return response,429
        try:
            req=Request("https://rtc.live.cloudflare.com/v1/turn/keys/"+key+"/credentials/generate-ice-servers",data=b'{"ttl":3600}',headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json","User-Agent":"NetProMessenger/1.0"},method="POST")
            with urlopen(req,timeout=15) as response:
                result=json.loads(response.read(65536))
            relay=[]
            items=result.get("iceServers")
            if items is None and isinstance(result.get("result"),dict):
                items=result["result"].get("iceServers")
            if isinstance(items,dict): items=[items]
            if not isinstance(items,list): raise ValueError("Invalid ICE response")
            for item in items:
                urls=item["urls"]
                if isinstance(urls,str): urls=[urls]
                urls=[u for u in urls if isinstance(u,str) and not re.search(r":53(?:\?|$)",u)]
                if not urls: continue
                entry={"urls":urls}
                if any(u.startswith(("turn:","turns:")) for u in urls):
                    if not all(isinstance(item.get(k),str) and item[k].strip() for k in ("username","credential")): continue
                    entry.update(username=item["username"],credential=item["credential"])
                    relay.append(entry)
                else: relay.append(entry)
            if not any("credential" in x for x in relay): raise ValueError("No TURN relay")
            servers=relay
            provider="cloudflare"
            turn_error=None
            app.logger.info("Cloudflare TURN credentials generated successfully")
            with _turn_cache_lock:
                if len(_turn_cache)>=512: _turn_cache.pop(next(iter(_turn_cache)),None)
                _turn_cache[cache_key]=(time.monotonic()+2700,servers)
                _turn_auth_failures.pop(config_key,None)
        except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
            turn_error="credential_generation_failed"
            status=getattr(exc,"code",None)
            if isinstance(exc,HTTPError):
                try:
                    payload=json.loads(exc.read(4096))
                    errors=payload.get("errors",[]) if isinstance(payload,dict) else []
                    codes=[str(e.get("code")) for e in errors if isinstance(e,dict) and isinstance(e.get("code"),int)]
                    app.logger.warning("Cloudflare TURN rejection: HTTP %s, error codes %s, cf-ray %s",status,",".join(codes),exc.headers.get("cf-ray","unavailable"))
                except (ValueError,OSError,AttributeError,TypeError):
                    app.logger.warning("Cloudflare TURN rejection: HTTP %s, non-JSON response",status)
            turn_detail=("HTTP "+str(status)) if isinstance(status,int) else type(exc).__name__
            if status in (401,403):
                with _turn_cache_lock:
                    if len(_turn_auth_failures)>=32: _turn_auth_failures.pop(next(iter(_turn_auth_failures)),None)
                    _turn_auth_failures[config_key]=(time.monotonic()+60,status)
            app.logger.warning("Cloudflare TURN credential generation failed: %s (HTTP status %s)",type(exc).__name__,getattr(exc,"code","n/a"))
    if provider=="stun" and all(os.environ.get(k) for k in ("TURN_URL","TURN_USERNAME","TURN_PASSWORD")):
        servers.append({"urls":os.environ["TURN_URL"],"username":os.environ["TURN_USERNAME"],"credential":os.environ["TURN_PASSWORD"]})
        provider="static"
        turn_error=None
    response=jsonify(iceServers=servers,turn=provider!="stun",provider=provider,turn_error=turn_error,turn_detail=turn_detail if g.role=="superadmin" else None)
    response.headers["Cache-Control"]="no-store"
    return response
def expire_calls():
    c=db();t=now()
    c.execute("""UPDATE calls SET end_reason=CASE WHEN state='ringing' THEN 'missed' ELSE 'timeout' END,state='ended',updated=?
      WHERE (state='ringing' AND created<?) OR (state='accepted' AND
      (accepted_at<? OR (accepted_at<? AND
      (COALESCE((SELECT seen FROM call_presence WHERE cid=calls.id AND uid=calls.caller),accepted_at)<?
      OR COALESCE((SELECT seen FROM call_presence WHERE cid=calls.id AND uid=calls.callee),accepted_at)<?))))""",(t,t-60,t-7200,t-180,t-180,t-180))
    c.execute("DELETE FROM signals WHERE created<? AND call IN(SELECT id FROM calls WHERE state='ended')",(t-86400,))
    c.execute("DELETE FROM call_presence WHERE cid IN(SELECT id FROM calls WHERE state='ended')")
    c.commit()
@app.post("/api/calls/<cid>/heartbeat")
@auth
def call_heartbeat(cid):
    if not rate("call-heartbeat:"+str(g.uid),30,60):return fail("Batas heartbeat",429)
    expire_calls();c=db();c.execute("BEGIN IMMEDIATE")
    row=callrow(cid)
    if row["state"]!="accepted":c.rollback();return fail("Panggilan tidak aktif",409)
    c.execute("INSERT INTO call_presence VALUES(?,?,?) ON CONFLICT(cid,uid) DO UPDATE SET seen=excluded.seen",(cid,g.uid,now()))
    c.commit();return jsonify(ok=True)
def callrow(cid):
    row=db().execute("SELECT * FROM calls WHERE id=? AND (caller=? OR callee=?)",(cid,g.uid,g.uid)).fetchone()
    if not row: raise ValueError("Panggilan tidak tersedia")
    return row
@app.get("/api/calls")
@auth
def calls():
    expire_calls()
    rows=db().execute("SELECT * FROM calls WHERE (caller=? OR callee=?) AND (state IN ('ringing','accepted') OR updated>?) ORDER BY created DESC LIMIT 20",(g.uid,g.uid,now()-120)).fetchall()
    return jsonify(calls=[dict(x) for x in rows])
@app.post("/api/calls")
@auth
def call():
    if not rate("call:"+str(g.uid),8,60): return fail("Terlalu banyak panggilan",429)
    x=body();peer=integer(x.get("peer"));active_peer(peer);kind=x.get("kind")
    if peer==g.uid or kind not in ("audio","video"): raise ValueError("Panggilan tidak valid")
    expire_calls()
    c=db();c.execute("BEGIN IMMEDIATE")
    expire_group_calls(c,now())
    if c.execute("SELECT 1 FROM group_call_members WHERE uid IN (?,?)",(g.uid,peer)).fetchone():c.rollback();return fail("Salah satu pengguna sedang menelepon grup",409)
    if user(g.uid)["suspended"] or user(peer)["suspended"]:
        c.rollback();return fail("Akun dinonaktifkan",403)
    if c.execute("SELECT 1 FROM calls WHERE state IN ('ringing','accepted') AND (caller IN (?,?) OR callee IN (?,?))",(g.uid,peer,g.uid,peer)).fetchone():
        c.rollback();return fail("Salah satu pengguna sedang menelepon",409)
    cid=secrets.token_hex(16);c.execute("INSERT INTO calls(id,caller,callee,kind,state,created,updated) VALUES(?,?,?,?,?,?,?)",(cid,g.uid,peer,kind,"ringing",now(),now()));c.commit();PUSH.notify(peer,"call");return jsonify(call=dict(callrow(cid)))
@app.post("/api/calls/<cid>")
@auth
def call_action(cid):
    expire_calls();c=db();c.execute("BEGIN IMMEDIATE")
    try:
        row=callrow(cid);action=body().get("action")
        if action=="accept" and row["callee"]==g.uid and row["state"]=="ringing": state="accepted"
        elif action=="end" and row["state"] in ("ringing","accepted"): state="ended"
        else: c.rollback();return fail("Perubahan status panggilan tidak valid",409)
        reason="" if state=="accepted" else ("declined" if row["state"]=="ringing" and row["callee"]==g.uid else "cancelled" if row["state"]=="ringing" else "ended")
        c.execute("UPDATE calls SET state=?,updated=?,end_reason=?,accepted_at=CASE WHEN ?='accepted' THEN ? ELSE accepted_at END WHERE id=?",(state,now(),reason,state,now(),cid));c.commit();return jsonify(call=dict(callrow(cid)))
    except: c.rollback();raise
@app.post("/api/signals/<cid>")
@auth
def signal(cid):
    if not rate("signal:"+str(g.uid),250,60):return fail("Batas sinyal",429)
    x=body();typ=x.get("type");payload=x.get("payload")
    if typ not in ("offer","answer","candidate") or not isinstance(payload,dict):raise ValueError("Sinyal tidak valid")
    if typ in ("offer","answer") and (payload.get("type")!=typ or not isinstance(payload.get("sdp"),str)):raise ValueError("SDP tidak valid")
    if typ=="candidate" and not isinstance(payload.get("candidate"),str):raise ValueError("ICE tidak valid")
    raw=json.dumps({"type":typ,"payload":payload})
    if len(raw)>60000:raise ValueError("Sinyal terlalu besar")
    expire_calls();c=db();c.execute("BEGIN IMMEDIATE")
    row=callrow(cid)
    if row["state"] not in ("ringing","accepted"):c.rollback();return fail("Panggilan telah berakhir",409)
    if (typ=="offer" and row["caller"]!=g.uid) or (typ=="answer" and (row["callee"]!=g.uid or row["state"]!="accepted")):
        c.rollback();return fail("Sinyal tidak diizinkan",403)
    if c.execute("SELECT 1 FROM signals WHERE call=? AND sender=? AND payload=? LIMIT 1",(cid,g.uid,raw)).fetchone():
        c.commit();return jsonify(ok=True,duplicate=True)
    if c.execute("SELECT COUNT(*) FROM signals WHERE call=? AND sender=?",(cid,g.uid)).fetchone()[0]>=1000:
        c.rollback();return fail("Batas sinyal panggilan",429)
    c.execute("INSERT INTO signals(call,sender,payload,created) VALUES(?,?,?,?)",(cid,g.uid,raw,now()));c.commit();return jsonify(ok=True)
@app.get("/api/signals/<cid>")
@auth
def signals(cid):
    callrow(cid);after=max(0,int(request.args.get("after","0")))
    rows=db().execute("SELECT id,payload FROM signals WHERE call=? AND sender!=? AND id>? ORDER BY id LIMIT 200",(cid,g.uid,after)).fetchall()
    return jsonify(signals=[{"id":x["id"],**json.loads(x["payload"])} for x in rows])

# Role management: users can never self-select an elevated role when registering.
# Initial owner claims a one-time deployment secret after authenticating.
def audit(actor,target,action,detail):
    db().execute("INSERT INTO moderation_audit(actor,target,action,detail,created) VALUES(?,?,?,?,?)",(actor,target,action,detail,now()))
@app.post("/api/setup-superadmin")
@auth
def setup_superadmin():
    if not rate("setup:"+str(g.uid),5,600): return fail("Batas percobaan setup tercapai",429)
    if os.environ.get("NETPRO_OWNER_USERNAME"): return fail("Aktivasi manual tidak tersedia untuk deployment ini",403)
    secret=os.environ.get("NETPRO_SETUP_TOKEN","")
    given=body().get("token")
    if len(secret)<32 or not isinstance(given,str) or len(given)>256 or not secrets.compare_digest(secret.encode(),given.encode()):
        return fail("Kode setup tidak valid",403)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        if c.execute("SELECT 1 FROM users WHERE role='superadmin'").fetchone():
            c.rollback();return fail("Superadmin sudah ditetapkan; kode tidak dapat digunakan lagi",409)
        if user(g.uid)["suspended"]:
            c.rollback();return fail("Akun dinonaktifkan",403)
        c.execute("UPDATE users SET role='superadmin' WHERE id=?",(g.uid,))
        audit(g.uid,g.uid,"bootstrap","Superadmin pertama")
        c.commit()
        return jsonify(user=self_info(user(g.uid)))
    except: c.rollback();raise

@app.get("/api/dashboard")
@auth
def dashboard():
    expire_calls();c=db();uid=g.uid
    def count(sql,args=()): return c.execute(sql,args).fetchone()[0]
    personal={
        "groups":count("SELECT COUNT(*) FROM group_members WHERE uid=?",(uid,)),
        "contacts":count("SELECT COUNT(*) FROM contacts WHERE owner=?",(uid,)),
        "sent":count("SELECT COUNT(*) FROM messages WHERE sender=? AND deleted=0",(uid,)),
        "received":count("SELECT COUNT(*) FROM messages WHERE recipient=? AND deleted=0 AND NOT EXISTS(SELECT 1 FROM hidden WHERE user=? AND message=messages.id)",(uid,uid)),
        "unread":count("""SELECT COUNT(*) FROM messages m WHERE recipient=? AND deleted=0
            AND id>COALESCE((SELECT last_id FROM reads WHERE user=? AND peer=m.sender),0)
            AND NOT EXISTS(SELECT 1 FROM hidden WHERE user=? AND message=m.id)""",(uid,uid,uid)),
        "files":count("SELECT COUNT(*) FROM messages WHERE (sender=? OR recipient=?) AND (data IS NOT NULL OR drive_id IS NOT NULL) AND deleted=0 AND NOT EXISTS(SELECT 1 FROM hidden WHERE user=? AND message=messages.id)",(uid,uid,uid)),
        "calls":count("SELECT COUNT(*) FROM calls WHERE caller=? OR callee=?",(uid,uid))
    }
    recent=c.execute("""SELECT c.id,c.kind,c.state,c.created,c.end_reason,c.accepted_at,c.updated,u.username,u.name
        FROM calls c JOIN users u ON u.id=CASE WHEN c.caller=? THEN c.callee ELSE c.caller END
        WHERE c.caller=? OR c.callee=? ORDER BY c.created DESC LIMIT 12""",(uid,uid,uid)).fetchall()
    result={"user":self_info(user(uid)),"personal":personal,"recent_calls":[dict(x) for x in recent]}
    if g.role in ("admin","superadmin"):
        result["moderation"]={
            "users":count("SELECT COUNT(*) FROM users"),
            "active":count("SELECT COUNT(*) FROM users WHERE suspended=0"),
            "online":count("SELECT COUNT(*) FROM users WHERE suspended=0 AND seen>?",(now()-20,)),
            "suspended":count("SELECT COUNT(*) FROM users WHERE suspended=1"),
            "admins":count("SELECT COUNT(*) FROM users WHERE role='admin'")
        }
    if g.role=="superadmin":
        result["system"]={"messages":count("SELECT COUNT(*) FROM messages WHERE deleted=0"),
            "files":count("SELECT COUNT(*) FROM messages WHERE data IS NOT NULL OR drive_id IS NOT NULL"),
            "storage_bytes":count("SELECT (SELECT COALESCE(SUM(file_size),0) FROM messages)+(SELECT COALESCE(SUM(size),0) FROM profile_media)+(SELECT COALESCE(SUM(file_size),0) FROM group_messages WHERE deleted=0)"),
            "quota_bytes":QUOTA,"ftp":FTP.ready,"tcp":TCP.stats()["online"],"drive":DRIVE.status(),
            "turn_configured":turn_configured(),
            "release":os.environ.get("RAILWAY_GIT_COMMIT_SHA","local")}
    return jsonify(result)

COMMON_ROLE_CAPABILITIES=(
    "dashboard_personal","register_login_logout","private_chat","group_chat",
    "text_messages","message_search_pagination","reply_reaction_emoji",
    "delete_own_messages","delete_everyone_own_messages","view_once",
    "delivered_read_receipts","typing_indicator","photo_audio_video_documents",
    "browser_recording","contacts","share_contact","profile","profile_photo",
    "status_updates","status_viewers","location_share","live_location",
    "voice_call","video_call","group_calls","call_history","push_notifications",
    "lms_read_progress","ucok_ai_text_image_audio_video","google_drive_storage",
    "private_text_e2ee","group_text_e2ee","settings","password_change",
    "linked_devices","two_factor_auth","block_report_privacy","edit_forward_pin",
    "archive_mute_chat","stickers_gifs","broadcasts","channels","bots"
)
ROLE_CAPABILITIES={
    "user":COMMON_ROLE_CAPABILITIES,
    "admin":COMMON_ROLE_CAPABILITIES+(
        "lms_publish","user_directory","user_suspend_activate","own_audit"
    ),
    "superadmin":COMMON_ROLE_CAPABILITIES+(
        "lms_publish","user_directory","user_suspend_activate","own_audit",
        "global_audit","audit_export","create_user","change_roles",
        "reset_password","revoke_sessions","edit_accounts","system_configuration",
        "storage_control","encrypted_backup","call_monitoring","group_management",
        "conversation_investigation","session_monitoring"
    )
}

@app.get("/api/role-capabilities")
@auth
def role_capabilities():
    return jsonify(role=g.role,capabilities=list(ROLE_CAPABILITIES[g.role]))

@app.get("/api/admin/users")
@auth
def admin_users():
    if g.role not in ("admin","superadmin"): return fail("Akses admin diperlukan",403)
    q=txt(request.args.get("q",""),60).lower()
    try: after=max(0,int(request.args.get("after","0")))
    except ValueError: raise ValueError("Cursor tidak valid")
    rows=db().execute("""SELECT id,username,name,role,suspended,seen FROM users
        WHERE id>? AND (instr(username,?)>0 OR instr(lower(name),?)>0)
        ORDER BY id LIMIT 51""",(after,q,q)).fetchall()
    return jsonify(users=[{"id":x["id"],"username":x["username"],"name":x["name"],
        "role":x["role"],"suspended":bool(x["suspended"]),
        "online":not x["suspended"] and x["seen"]>now()-20} for x in rows[:50]],
        next=rows[49]["id"] if len(rows)>50 else None)

@app.post("/api/admin/users")
@auth
def admin_create_user():
    if g.role!="superadmin": return fail("Hanya superadmin dapat membuat akun",403)
    if not rate("admin-create:"+str(g.uid),10,60): return fail("Batas pembuatan akun",429)
    x=body();u=txt(x.get("username",""),24).lower();n=txt(x.get("name",""),60);p=x.get("password")
    if not re.fullmatch(r"[a-z0-9_]{3,24}",u) or not n or not isinstance(p,str) or not 12<=len(p)<=128:
        return fail("Username 3–24 karakter, nama wajib, password 12–128 karakter",400)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        target=c.execute("INSERT INTO users(username,password,name,seen) VALUES(?,?,?,?)",(u,generate_password_hash(p),n,0)).lastrowid
        audit(g.uid,target,"create_user","Akun user dibuat");c.commit()
        return jsonify(ok=True,id=target),201
    except sqlite3.IntegrityError:
        c.rollback();return fail("Username sudah digunakan",409)
    except: c.rollback();raise

@app.post("/api/admin/users/<int:target>")
@auth
def admin_action(target):
    if g.role not in ("admin","superadmin"): return fail("Akses admin diperlukan",403)
    if not rate("moderate:"+str(g.uid),40,60): return fail("Batas tindakan moderasi",429)
    x=body();action=x.get("action")
    if target==g.uid: return fail("Tidak dapat mengubah akun sendiri",403)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        actor=user(g.uid);subject=user(target)
        if actor["suspended"] or actor["role"] not in ("admin","superadmin") or subject["role"]=="superadmin":
            c.rollback();return fail("Tindakan tidak diizinkan",403)
        if actor["role"]=="admin" and subject["role"]!="user":
            c.rollback();return fail("Admin hanya dapat memoderasi user",403)
        if action in ("grant_admin","revoke_admin"):
            if actor["role"]!="superadmin":
                c.rollback();return fail("Hanya superadmin dapat mengubah role",403)
            expected="user" if action=="grant_admin" else "admin"
            new="admin" if action=="grant_admin" else "user"
            if subject["role"]!=expected or subject["suspended"]:
                c.rollback();return fail("Role atau status akun tidak sesuai",409)
            c.execute("UPDATE users SET role=? WHERE id=?",(new,target))
            detail=expected+" → "+new
        elif action=="reset_password":
            if actor["role"]!="superadmin":
                c.rollback();return fail("Hanya superadmin dapat reset password",403)
            password=x.get("password")
            if not isinstance(password,str) or not 12<=len(password)<=128:
                c.rollback();return fail("Password baru 12–128 karakter",400)
            c.execute("UPDATE users SET password=? WHERE id=?",(generate_password_hash(password),target))
            c.execute("DELETE FROM sessions WHERE user_id=?",(target,))
            detail="Password direset dan seluruh sesi dicabut"
        elif action=="revoke_sessions":
            if actor["role"]!="superadmin":
                c.rollback();return fail("Hanya superadmin dapat mencabut sesi",403)
            count=c.execute("DELETE FROM sessions WHERE user_id=?",(target,)).rowcount
            detail="Sesi dicabut: "+str(count)
        elif action=="edit_name":
            if actor["role"]!="superadmin":
                c.rollback();return fail("Hanya superadmin dapat mengedit akun",403)
            name=txt(x.get("name",""),60).strip()
            if not name:
                c.rollback();return fail("Nama wajib diisi",400)
            c.execute("UPDATE users SET name=? WHERE id=?",(name,target))
            detail="Nama akun diperbarui"
        elif action=="edit_username":
            if actor["role"]!="superadmin":
                c.rollback();return fail("Hanya superadmin dapat mengedit akun",403)
            username=txt(x.get("username",""),24).strip().lower()
            if not re.fullmatch(r"[a-z0-9_]{3,24}",username):
                c.rollback();return fail("Username 3–24 karakter: huruf kecil, angka, garis bawah",400)
            if c.execute("SELECT 1 FROM users WHERE username=? AND id!=?",(username,target)).fetchone():
                c.rollback();return fail("Username sudah digunakan",409)
            c.execute("UPDATE users SET username=? WHERE id=?",(username,target))
            detail="Username akun diperbarui"
        elif action in ("suspend","activate"):
            flag=int(action=="suspend")
            if subject["suspended"]==flag:
                c.rollback();return fail("Status akun sudah sesuai",409)
            c.execute("UPDATE users SET suspended=? WHERE id=?",(flag,target))
            if flag:
                c.execute("DELETE FROM sessions WHERE user_id=?",(target,))
                c.execute("UPDATE calls SET state='ended',end_reason='suspended',updated=? WHERE (caller=? OR callee=?) AND state IN ('ringing','accepted')",(now(),target,target))
            detail="Akun dinonaktifkan" if flag else "Akun diaktifkan"
        else:
            c.rollback();return fail("Tindakan tidak dikenal",400)
        audit(g.uid,target,action,detail);c.commit()
        return jsonify(ok=True)
    except: c.rollback();raise

@app.get("/api/admin/groups")
@auth
def admin_groups():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    try: after=max(0,int(request.args.get("after","0")))
    except ValueError: return fail("Cursor tidak valid",400)
    rows=db().execute("""SELECT cg.id,cg.name,u.username owner,
        (SELECT COUNT(*) FROM group_members WHERE gid=cg.id) members
        FROM chat_groups cg JOIN users u ON u.id=cg.owner WHERE cg.id>? ORDER BY cg.id LIMIT 51""",(after,)).fetchall()
    return jsonify(groups=[dict(x) for x in rows[:50]],next=rows[49]["id"] if len(rows)>50 else None)

@app.get("/api/admin/groups/<int:gid>/members")
@auth
def admin_group_members(gid):
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    rows=db().execute("""SELECT u.id,u.username,u.name,gm.role FROM group_members gm
        JOIN users u ON u.id=gm.uid WHERE gm.gid=? ORDER BY u.id LIMIT 500""",(gid,)).fetchall()
    return jsonify(members=[dict(x) for x in rows])

@app.post("/api/admin/groups/<int:gid>/rename")
@auth
def admin_group_rename(gid):
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if not rate("admin-group:"+str(g.uid),30,60): return fail("Batas tindakan",429)
    name=txt(body().get("name",""),60).strip()
    if not name: return fail("Nama wajib diisi",400)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        row=c.execute("SELECT owner FROM chat_groups WHERE id=?",(gid,)).fetchone()
        if not row:
            c.rollback();return fail("Grup tidak tersedia",404)
        c.execute("UPDATE chat_groups SET name=? WHERE id=?",(name,gid))
        audit(g.uid,row["owner"],"rename_group","Nama grup #"+str(gid)+" diperbarui")
        c.commit();return jsonify(ok=True)
    except: c.rollback();raise

@app.get("/api/admin/group-calls")
@auth
def admin_group_calls():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    rows=db().execute("""SELECT gc.id,gc.gid,gc.kind,gc.created,u.username owner,
        (SELECT COUNT(*) FROM group_call_members m WHERE m.cid=gc.id AND m.seen>?) participants
        FROM group_calls gc JOIN users u ON u.id=gc.owner
        WHERE gc.ended IS NULL AND gc.created>? AND EXISTS(SELECT 1 FROM group_call_members m WHERE m.cid=gc.id AND m.seen>?)
        ORDER BY gc.created DESC LIMIT 100""",(now()-90,now()-7200,now()-90)).fetchall()
    return jsonify(calls=[dict(x) for x in rows])

@app.post("/api/admin/group-calls/<cid>/end")
@auth
def admin_end_group_call(cid):
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if not rate("admin-end-group:"+str(g.uid),20,60): return fail("Batas tindakan",429)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        row=c.execute("SELECT owner FROM group_calls WHERE id=? AND ended IS NULL",(cid,)).fetchone()
        if not row:
            c.rollback();return fail("Panggilan tidak aktif",409)
        c.execute("UPDATE group_calls SET ended=? WHERE id=?",(now(),cid))
        c.execute("DELETE FROM group_call_members WHERE cid=?",(cid,))
        c.execute("DELETE FROM group_call_signals WHERE cid=?",(cid,))
        audit(g.uid,row["owner"],"end_group_call","Panggilan grup dihentikan superadmin")
        c.commit();return jsonify(ok=True)
    except: c.rollback();raise

@app.get("/api/admin/calls")
@auth
def admin_calls():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    expire_calls()
    rows=db().execute("""SELECT c.id,c.kind,c.state,c.created,c.updated,a.username caller,b.username callee
        FROM calls c JOIN users a ON a.id=c.caller JOIN users b ON b.id=c.callee
        WHERE c.state IN ('ringing','accepted') ORDER BY c.updated DESC LIMIT 100""").fetchall()
    return jsonify(calls=[dict(x) for x in rows])

@app.post("/api/admin/calls/<call_id>/end")
@auth
def admin_end_call(call_id):
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if not rate("admin-end-call:"+str(g.uid),20,60): return fail("Batas tindakan",429)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        row=c.execute("SELECT caller FROM calls WHERE id=? AND state IN ('ringing','accepted')",(call_id,)).fetchone()
        if not row:
            c.rollback();return fail("Panggilan tidak aktif",409)
        c.execute("UPDATE calls SET state='ended',end_reason='cancelled',updated=? WHERE id=?",(now(),call_id))
        audit(g.uid,row["caller"],"end_call","Panggilan dihentikan superadmin")
        c.commit();return jsonify(ok=True)
    except: c.rollback();raise

@app.get("/api/admin/audit")
@auth
def admin_audit():
    if g.role not in ("admin","superadmin"): return fail("Akses admin diperlukan",403)
    sql="""SELECT a.id,a.action,a.detail,a.created,u.username actor,v.username target
        FROM moderation_audit a JOIN users u ON a.actor=u.id JOIN users v ON a.target=v.id"""
    if g.role=="admin":
        rows=db().execute(sql+" WHERE a.actor=? ORDER BY a.id DESC LIMIT 50",(g.uid,)).fetchall()
    else: rows=db().execute(sql+" ORDER BY a.id DESC LIMIT 50").fetchall()
    return jsonify(events=[dict(x) for x in rows])

@app.get("/api/admin/audit/export")
@auth
def admin_audit_export():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if not rate("admin-audit-export:"+str(g.uid),6,60): return fail("Batas ekspor audit",429)
    rows=db().execute("""SELECT a.id,u.username actor,v.username target,a.action,a.detail,a.created
        FROM moderation_audit a JOIN users u ON a.actor=u.id JOIN users v ON a.target=v.id
        ORDER BY a.id DESC LIMIT 5000""").fetchall()
    output=io.StringIO()
    output.write("id,actor,target,action,detail,created\n")
    import csv
    writer=csv.writer(output)
    for row in rows:writer.writerow([row["id"],row["actor"],row["target"],row["action"],row["detail"],row["created"]])
    response=make_response(output.getvalue())
    response.mimetype="text/csv"
    response.headers["Content-Disposition"]='attachment; filename="netpro-audit.csv"'
    return response

@app.get("/api/admin/config")
@auth
def admin_config():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    drive=DRIVE.status();ai=ai_status()
    return jsonify(
        release=os.environ.get("RAILWAY_GIT_COMMIT_SHA","local"),
        runtime={"cookie_secure":SECURE,"session_days":system_setting_int("session_days",7,1,30),"max_upload_bytes":MAX,
            "storage_quota_bytes":QUOTA,"max_group_members":50,"max_group_call_participants":4},
        settings={"registration_enabled":system_setting("registration_enabled","1")=="1",
            "session_days":system_setting_int("session_days",7,1,30)},
        policies={"direct_text_e2ee":True,"admin_private_content_access":False,
            "superadmin_investigation_read_only":True,"production_restore_in_place":False},
        services={"tcp":bool(TCP.stats()["online"]),"ftp":bool(FTP.ready),
            "drive_mode":drive["mode"],"drive_probe":drive["probe"]["state"],
            "turn":turn_configured(),"ai_configured":ai["configured"],
            "ai_ready":ai["ready"],"push":True})

@app.post("/api/admin/config")
@auth
def admin_config_update():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    x=body();updates={}
    if "registration_enabled" in x:
        if type(x["registration_enabled"]) is not bool:return fail("Status registrasi tidak valid",400)
        updates["registration_enabled"]="1" if x["registration_enabled"] else "0"
    if "session_days" in x:
        try:days=int(x["session_days"])
        except (TypeError,ValueError):return fail("Durasi sesi tidak valid",400)
        if not 1<=days<=30:return fail("Durasi sesi harus 1–30 hari",400)
        updates["session_days"]=str(days)
    if not updates:return fail("Tidak ada konfigurasi yang diubah",400)
    c=db();c.execute("BEGIN IMMEDIATE")
    try:
        for key,value in updates.items():c.execute("UPDATE system_settings SET value=?,updated=?,updated_by=? WHERE key=?",(value,now(),g.uid,key))
        audit(g.uid,g.uid,"config_update","; ".join(key+"="+value for key,value in updates.items()));c.commit()
        return jsonify(ok=True,settings={"registration_enabled":system_setting("registration_enabled","1")=="1","session_days":system_setting_int("session_days",7,1,30)})
    except: c.rollback();raise

@app.get("/api/admin/sessions")
@auth
def admin_sessions():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    rows=db().execute("""SELECT u.id,u.username,u.name,u.role,u.suspended,COUNT(s.token) sessions,
        MAX(s.expires) expires FROM users u LEFT JOIN sessions s ON s.user_id=u.id AND s.expires>?
        GROUP BY u.id ORDER BY u.id LIMIT 500""",(now(),)).fetchall()
    return jsonify(sessions=[dict(x) for x in rows])



def admin_message_payload(row):
    """Read-only investigation projection: never returns ciphertext, file bytes or download URLs."""
    d={"id":row["id"],"sender":row["sender"],"kind":row["kind"],"filename":row["filename"],"mime":row["mime"],"size":row["file_size"],"created":row["created"]}
    if "recipient" in row.keys(): d["recipient"]=row["recipient"]
    if "sender_name" in row.keys(): d.update(sender_name=row["sender_name"],sender_username=row["username"])
    if row["deleted"]:
        d.update(text="",redacted=True,reason="deleted",filename="",mime="",size=None)
    elif ("once" in row.keys() and row["once"]):
        d.update(text="",redacted=True,reason="view_once",filename="",mime="",size=None)
    elif row["kind"]=="file":
        d.update(text="",attachment_metadata=True,attachment_available=False)
    elif row["text"].startswith("NP-E2EE1:"):
        d.update(text="",encrypted=True,redacted=True,reason="e2ee")
    elif row["kind"]=="location":
        d.update(text="",location=decode_location(row["text"]))
    elif row["kind"]=="contact":
        d.update(text="Kontak dibagikan")
    else:
        d["text"]=row["text"]
    return d

@app.get("/api/admin/conversations")
@auth
def admin_conversations():
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if not rate("admin-conversations:"+str(g.uid),30,60): return fail("Batas investigasi tercapai",429)
    q=txt(request.args.get("q",""),60).lower()
    rows=db().execute("""WITH pairs AS (
        SELECT CASE WHEN sender<recipient THEN sender ELSE recipient END a,
               CASE WHEN sender<recipient THEN recipient ELSE sender END b,
               COUNT(*) message_count,MAX(created) latest
        FROM messages WHERE sender!=recipient GROUP BY a,b
    ) SELECT p.*,a.username a_username,a.name a_name,b.username b_username,b.name b_name
      FROM pairs p JOIN users a ON a.id=p.a JOIN users b ON b.id=p.b
      WHERE (?='' OR instr(lower(a.username),?)>0 OR instr(lower(a.name),?)>0 OR instr(lower(b.username),?)>0 OR instr(lower(b.name),?)>0)
      ORDER BY p.latest DESC LIMIT 100""",(q,q,q,q,q)).fetchall()
    return jsonify(conversations=[dict(x) for x in rows])

@app.get("/api/admin/conversations/<int:left>/<int:right>")
@auth
def admin_conversation_messages(left,right):
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if left==right: return fail("Percakapan tidak valid",400)
    if not rate("admin-conversation-open:"+str(g.uid),20,60): return fail("Batas pembukaan investigasi tercapai",429)
    a,b=sorted((left,right));first=user(a);second=user(b)
    audit(g.uid,b if a==g.uid else a,"conversation_read","Membuka percakapan read-only @"+first["username"]+" dengan @"+second["username"])
    db().commit()
    rows=db().execute("""SELECT id,sender,recipient,text,kind,filename,mime,file_size,once,deleted,created
        FROM messages WHERE (sender=? AND recipient=?) OR (sender=? AND recipient=? ) ORDER BY id DESC LIMIT 200""",(a,b,b,a)).fetchall()
    return jsonify(read_only=True,participants=[public(first),public(second)],messages=[admin_message_payload(x) for x in reversed(rows)])

@app.get("/api/admin/groups/<int:gid>/messages")
@auth
def admin_group_messages_read_only(gid):
    if g.role!="superadmin": return fail("Akses superadmin diperlukan",403)
    if not rate("admin-group-conversation-open:"+str(g.uid),20,60): return fail("Batas pembukaan investigasi tercapai",429)
    group=db().execute("SELECT * FROM chat_groups WHERE id=?",(gid,)).fetchone()
    if not group: return fail("Grup tidak ditemukan",404)
    audit(g.uid,group["owner"],"group_conversation_read","Membuka chat grup #"+str(gid)+" read-only")
    db().commit()
    rows=db().execute("""SELECT gm.id,gm.sender,gm.text,gm.kind,gm.filename,gm.mime,gm.file_size,0 once,gm.deleted,gm.created,u.name sender_name,u.username
        FROM group_messages gm JOIN users u ON u.id=gm.sender WHERE gm.gid=? ORDER BY gm.id DESC LIMIT 200""",(gid,)).fetchall()
    return jsonify(read_only=True,group=dict(group),messages=[admin_message_payload(x) for x in reversed(rows)])

def provision_accounts():
    """Create deployment-specified accounts once, atomically. Never overwrite existing users or regrant roles."""
    configs=[]
    for prefix,role in (("OWNER","superadmin"),("ADMIN","admin")):
        username=os.environ.get("NETPRO_"+prefix+"_USERNAME","").strip().lower()
        digest=os.environ.get("NETPRO_"+prefix+"_PASSWORD_HASH","")
        if not username and not digest:
            continue
        if not re.fullmatch(r"[a-z0-9_]{3,24}",username) or not re.fullmatch(r"scrypt:32768:8:1\$[A-Za-z0-9]{16,64}\$[0-9a-f]{128}",digest):
            raise RuntimeError("Invalid deployment account configuration")
        configs.append((username,digest,role))
    if not configs: return "not_configured"
    if len({x[0] for x in configs})!=len(configs): raise RuntimeError("Deployment usernames must differ")
    with conn() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM deployment_provisioning WHERE key='initial_accounts_v1'").fetchone():
            return "already_provisioned"
        owner=c.execute("SELECT id FROM users WHERE role='superadmin'").fetchone()
        for name,_,role in configs:
            if c.execute("SELECT 1 FROM users WHERE username=?",(name,)).fetchone():
                return "username_conflict"
            if role=="superadmin" and owner:
                return "another_owner_exists"
        if not owner and not any(role=="superadmin" for _,_,role in configs):
            return "owner_required"
        actor=owner["id"] if owner else None
        for name,digest,role in configs:
            cur=c.execute("INSERT INTO users(username,password,name,role) VALUES(?,?,?,?)",(name,digest,name.upper(),role))
            uid=cur.lastrowid
            if role=="superadmin": actor=uid
            c.execute("INSERT INTO moderation_audit(actor,target,action,detail,created) VALUES(?,?,?,?,?)",
                (actor,uid,"bootstrap","Deployment account: "+role,now()))
        c.execute("INSERT INTO deployment_provisioning VALUES('initial_accounts_v1',?)",(now(),))
        c.commit()
        return "created"

@app.post("/api/password")
@auth
def change_password():
    if not rate("password:"+str(g.uid),5,600): return fail("Batas percobaan tercapai",429)
    x=body();old=x.get("current");new=x.get("password")
    if not isinstance(old,str) or not isinstance(new,str) or len(old)>128 or not 12<=len(new)<=128:
        return fail("Password baru 12–128 karakter")
    row=user(g.uid)
    if not check_password_hash(row["password"],old): return fail("Password lama salah",403)
    new_hash=generate_password_hash(new)
    c=db();c.execute("BEGIN IMMEDIATE")
    if user(g.uid)["password"]!=row["password"] or user(g.uid)["suspended"]:
        c.rollback();return fail("Akun berubah, coba lagi",409)
    c.execute("UPDATE users SET password=? WHERE id=?",(new_hash,g.uid))
    c.execute("DELETE FROM sessions WHERE user_id=? AND token!=?",(g.uid,token_hash(request.cookies["np_session"])))
    c.commit()
    return jsonify(ok=True)


@app.get("/api/admin/network")
@auth
def network():
    if g.role!="superadmin":return fail("Akses superadmin diperlukan",403)
    c=db()
    return jsonify(tcp=TCP.stats(),ftp={"online":FTP.ready,"port":FTP.port,"events":list(FTP.events)},
        drive=DRIVE.status(),legacy_files=legacy_count(c),
        drive_files=sum(c.execute("SELECT COUNT(*) FROM "+table+" WHERE drive_id IS NOT NULL").fetchone()[0] for table in ("messages","group_messages","profile_media")),
        pending_cleanup=c.execute("SELECT COUNT(*) FROM drive_cleanup").fetchone()[0],
        inventory=[dict(x) for x in c.execute("SELECT id,mime,file_size,created,CASE WHEN drive_id IS NULL THEN 'local' ELSE 'drive' END storage FROM messages WHERE (data IS NOT NULL OR drive_id IS NOT NULL) AND deleted=0 ORDER BY id DESC LIMIT 50")])

@app.post("/api/admin/storage/verify")
@auth
def storage_verify():
    if g.role!="superadmin":return fail("Akses superadmin diperlukan",403)
    if not rate("storage-verify:"+str(g.uid),3,60):return fail("Batas verifikasi",429)
    try:DRIVE.validate_folder(force=True)
    except DriveError as e:return fail(str(e),503)
    return jsonify(drive=DRIVE.status())

@app.post("/api/admin/storage/migrate")
@auth
def storage_migrate():
    if g.role!="superadmin":return fail("Akses superadmin diperlukan",403)
    if body().get("confirm") is not True:return fail("Konfirmasi diperlukan")
    if not rate("storage-migrate:"+str(g.uid),5,60):return fail("Batas migrasi",429)
    if not MIGRATION_LOCK.acquire(False):return fail("Migrasi sedang berlangsung",409)
    try:
        migrated=migrate_attachment()
        audit(g.uid,g.uid,"storage_migrate","Attachments migrated: "+str(migrated))
        db().commit()
        remaining=legacy_count(db())
        return jsonify(migrated=migrated,remaining=remaining)
    except Exception:return fail("Migrasi dihentikan; sumber lokal dipertahankan",503)
    finally:MIGRATION_LOCK.release()

# Identifiers are fixed constants, never client input.
MIGRATION_TABLES=(("messages","file_size","deleted=0"),("group_messages","file_size","deleted=0"),("profile_media","size","1=1"))
def legacy_count(c):
    return sum(c.execute("SELECT COUNT(*) FROM "+table+" WHERE data IS NOT NULL AND drive_id IS NULL AND "+predicate).fetchone()[0] for table,_,predicate in MIGRATION_TABLES)
def migrate_attachment():
    # Copy -> actual Drive readback -> conditional commit; preserve bytes on failure.
    for table,sizecol,predicate in MIGRATION_TABLES:
        with conn() as c:
            m=c.execute("SELECT id,data,digest FROM "+table+" WHERE data IS NOT NULL AND drive_id IS NULL AND "+predicate+" ORDER BY id LIMIT 1").fetchone()
        if not m:continue
        raw=FTP.roundtrip(m["data"])
        if hashlib.sha256(raw).hexdigest()!=m["digest"]:raise DriveError("Integritas sumber gagal")
        fid=DRIVE.put(raw);DRIVE.get(fid,len(raw),m["digest"])
        with conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur=c.execute("UPDATE "+table+" SET drive_id=?,data=NULL,"+sizecol+"=? WHERE id=? AND drive_id IS NULL AND data IS NOT NULL AND digest=? AND "+predicate,(fid,len(raw),m["id"],m["digest"]))
            if cur.rowcount:c.execute("DELETE FROM drive_cleanup WHERE id=?",(fid,))
            return cur.rowcount
    return 0

MIGRATION_LOCK=threading.Lock()
def storage_startup():
    # Start only after the process has initialized and a private Drive is verified.
    for _ in range(5):
        DRIVE.verify_roundtrip(FTP)
        if DRIVE.probe["state"]=="pass":break
        time.sleep(60)
    if DRIVE.probe["state"]!="pass":return
    count=0
    with MIGRATION_LOCK:
        try:
            for _ in range(500):
                if not migrate_attachment():break
                count+=1
            with conn() as c:remaining=legacy_count(c)
            print("NETPRO legacy migration: migrated="+str(count)+" remaining="+str(remaining),flush=True)
        except Exception:
            print("NETPRO legacy migration: stopped safely; migrated="+str(count),flush=True)

@app.post("/api/admin/storage/self-test")
@auth
def storage_test():
    if g.role!="superadmin":return fail("Akses superadmin diperlukan",403)
    if not rate("storage-test:"+str(g.uid),2,300):return fail("Batas pengujian",429)
    DRIVE.verify_roundtrip(FTP)
    return jsonify(probe=DRIVE.probe)

install_features(app,db,auth,user,active_peer,fail,body,txt,integer,rate,now,FTP,DRIVE,MAX,QUOTA)
PUSH=Push(app,conn,db,auth,body,fail,token_hash,now,DATA,rate)
install_groups(app,db,auth,fail,body,txt,integer,rate,now,FTP,DRIVE,TCP,PUSH,safe_file,MAX,SAFE_MIME,EMOJI)
install_lms(app,conn,db,auth,fail,body,txt,integer,rate,now,user,public)
install_ai(app,auth,body,fail,rate,conn,now)
install_backup(app,auth,fail,body,rate,db,DB,now)
install_group_calls(app,conn,db,auth,body,fail,integer,rate,now,PUSH.notify)
install_advanced(app,db,auth,fail,body,txt,integer,rate,now,user,public,active_peer,PUSH,TCP)

from .migration_receive import install as install_migration_receive
install_migration_receive(app,DATA)

if __name__=="__main__":
    result=provision_accounts()
    print("Deployment account provisioning:",result,flush=True)
    if result not in ("not_configured","created","already_provisioned"):
        raise RuntimeError("Deployment account provisioning blocked: "+result)
    if DRIVE.configured:threading.Thread(target=storage_startup,daemon=True).start()
    if ai_configured():threading.Thread(target=ai_probe,daemon=True).start()
    from waitress import serve
    serve(app,host="0.0.0.0",port=int(os.environ.get("PORT","8080")),threads=8,max_request_body_size=MAX+1024*1024)

