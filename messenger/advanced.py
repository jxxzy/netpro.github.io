"""Security, collaboration and messaging extensions for NetPro Messenger.

The module is intentionally additive: existing message/group tables are kept
and the routes only use authenticated server-side checks.  Group E2EE keys are
opaque envelopes; the server stores delivery envelopes but never receives the
group plaintext key in the clear.
"""
import base64, hashlib, hmac, os, re, secrets, sqlite3, time, urllib.parse
from flask import g, jsonify, make_response, request

_DB = None
_AUTH = None
_FAIL = None
_BODY = None
_TXT = None
_INTEGER = None
_RATE = None
_NOW = None
_USER = None
_PUBLIC = None
_ACTIVE = None
_PUSH = None
_TCP = None


def _totp(secret, counter=None):
    if counter is None:
        counter = int(time.time()) // 30
    raw_secret = base64.b32decode(secret + "=" * ((8 - len(secret) % 8) % 8), casefold=True)
    digest = hmac.new(raw_secret, int(counter).to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = (int.from_bytes(digest[offset:offset + 4], "big") & 0x7fffffff) % 1000000
    return f"{number:06d}"


def _verify_secret(secret, code):
    if not isinstance(code, str) or not re.fullmatch(r"\d{6}", code):
        return False
    counter = int(time.time()) // 30
    return any(hmac.compare_digest(_totp(secret, counter + delta), code) for delta in (-1, 0, 1))


def verify_totp_for_user(uid, code):
    if _DB is None:
        return False
    row = _DB().execute("SELECT secret,enabled FROM user_2fa WHERE uid=?", (uid,)).fetchone()
    return bool(row and row["enabled"] and _verify_secret(row["secret"], code))


def _add_column(c, table, column, declaration):
    if column not in {row["name"] for row in c.execute(f"PRAGMA table_info({table})")}:  # noqa: S608
        c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")  # noqa: S608


def _default_privacy(c, uid):
    c.execute("""INSERT OR IGNORE INTO privacy_settings
        (uid,discoverable,read_receipts,last_seen_visibility,group_add_policy,call_policy)
        VALUES(?,1,1,'contacts','contacts','contacts')""", (uid,))
    return c.execute("SELECT * FROM privacy_settings WHERE uid=?", (uid,)).fetchone()


def install(app, db, auth, fail, body, txt, integer, rate, now, user, public,
            active_peer, PUSH, TCP=None):
    global _DB, _AUTH, _FAIL, _BODY, _TXT, _INTEGER, _RATE, _NOW, _USER
    global _PUBLIC, _ACTIVE, _PUSH, _TCP
    _DB, _AUTH, _FAIL, _BODY, _TXT = db, auth, fail, body, txt
    _INTEGER, _RATE, _NOW, _USER = integer, rate, now, user
    _PUBLIC, _ACTIVE, _PUSH, _TCP = public, active_peer, PUSH, TCP

    migration_ctx = app.app_context()
    migration_ctx.push()
    try:
        c=db()
        for table, column, declaration in (
            ("sessions", "device_id", "TEXT"),
            ("sessions", "device_name", "TEXT NOT NULL DEFAULT ''"),
            ("sessions", "created", "INTEGER NOT NULL DEFAULT 0"),
            ("sessions", "last_seen", "INTEGER NOT NULL DEFAULT 0"),
            ("messages", "edited", "INTEGER NOT NULL DEFAULT 0"),
            ("messages", "edited_at", "INTEGER NOT NULL DEFAULT 0"),
            ("messages", "forwarded_from", "INTEGER"),
            ("group_messages", "edited", "INTEGER NOT NULL DEFAULT 0"),
            ("group_messages", "edited_at", "INTEGER NOT NULL DEFAULT 0"),
            ("group_messages", "forwarded_from", "INTEGER"),
        ):
            _add_column(c, table, column, declaration)
        c.execute("UPDATE sessions SET device_id='legacy-'||substr(token,1,16) WHERE device_id IS NULL OR device_id='' ")
        c.executescript("""
        CREATE TABLE IF NOT EXISTS user_2fa(
            uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            secret TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
            created INTEGER NOT NULL, updated INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS login_challenges(
            token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS blocks(
            blocker INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            blocked INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created INTEGER NOT NULL, PRIMARY KEY(blocker,blocked));
        CREATE TABLE IF NOT EXISTS user_reports(
            id INTEGER PRIMARY KEY AUTOINCREMENT, reporter INTEGER NOT NULL REFERENCES users(id),
            target INTEGER NOT NULL REFERENCES users(id), reason TEXT NOT NULL, detail TEXT NOT NULL,
            created INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'open');
        CREATE TABLE IF NOT EXISTS privacy_settings(
            uid INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            discoverable INTEGER NOT NULL DEFAULT 1, read_receipts INTEGER NOT NULL DEFAULT 1,
            last_seen_visibility TEXT NOT NULL DEFAULT 'contacts',
            group_add_policy TEXT NOT NULL DEFAULT 'contacts', call_policy TEXT NOT NULL DEFAULT 'contacts');
        CREATE TABLE IF NOT EXISTS chat_preferences(
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL,
            target INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0, muted INTEGER NOT NULL DEFAULT 0,
            updated INTEGER NOT NULL, PRIMARY KEY(uid,kind,target));
        CREATE TABLE IF NOT EXISTS pinned_messages(
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, kind TEXT NOT NULL,
            target INTEGER NOT NULL, message INTEGER NOT NULL, created INTEGER NOT NULL,
            PRIMARY KEY(uid,kind,target,message));
        CREATE TABLE IF NOT EXISTS group_e2ee_keys(
            gid INTEGER NOT NULL REFERENCES chat_groups(id) ON DELETE CASCADE,
            recipient INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            package TEXT NOT NULL, sender INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL,
            PRIMARY KEY(gid,recipient));
        CREATE TABLE IF NOT EXISTS channels(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
            owner INTEGER NOT NULL REFERENCES users(id), created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS channel_members(
            cid INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            uid INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role TEXT NOT NULL DEFAULT 'subscriber', created INTEGER NOT NULL, PRIMARY KEY(cid,uid));
        CREATE TABLE IF NOT EXISTS channel_messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT, cid INTEGER NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
            sender INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS bots(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, description TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'assistant', created INTEGER NOT NULL);
        INSERT OR IGNORE INTO bots(name,description,kind,created)
            VALUES('Ucok AI','Asisten AI NetPro untuk teks, file, gambar, suara dan video','ai',strftime('%s','now'));
        """)
        c.commit()
    finally:
        c.close()
        migration_ctx.pop()

    def own_message(mid):
        return db().execute("SELECT * FROM messages WHERE id=? AND (sender=? OR recipient=?)",
                            (mid, g.uid, g.uid)).fetchone()

    def visible_message(mid):
        return db().execute("""SELECT * FROM messages WHERE id=? AND deleted=0 AND once=0
            AND ((sender=? AND recipient=?) OR (sender=? AND recipient=?))
            AND NOT EXISTS(SELECT 1 FROM hidden WHERE user=? AND message=messages.id)""",
            (mid, g.uid, g.uid, g.uid, g.uid, g.uid)).fetchone()

    def group_member(gid, uid=None):
        return db().execute("SELECT * FROM group_members WHERE gid=? AND uid=?", (gid, g.uid if uid is None else uid)).fetchone()

    def group_message(mid):
        return db().execute("""SELECT gm.*,cg.owner FROM group_messages gm JOIN chat_groups cg ON cg.id=gm.gid
            WHERE gm.id=? AND gm.deleted=0 AND EXISTS(SELECT 1 FROM group_members WHERE gid=gm.gid AND uid=?)""",
            (mid, g.uid)).fetchone()

    def target_user(uid):
        row = db().execute("SELECT id FROM users WHERE id=? AND suspended=0", (uid,)).fetchone()
        if not row:
            raise ValueError("Akun tidak tersedia")
        return uid

    @app.get("/api/devices")
    @auth
    def devices():
        token = request.cookies.get("np_session", "")
        hashed = hashlib.sha256(token.encode()).hexdigest()
        rows = db().execute("""SELECT device_id,device_name,created,last_seen,expires,
            CASE WHEN token=? THEN 1 ELSE 0 END current FROM sessions WHERE user_id=?
            ORDER BY current DESC,last_seen DESC""", (hashed, g.uid)).fetchall()
        return jsonify(devices=[dict(row) for row in rows])

    @app.post("/api/devices/<device_id>/revoke")
    @auth
    def revoke_device(device_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,100}", device_id):
            return fail("Perangkat tidak valid")
        db().execute("DELETE FROM sessions WHERE user_id=? AND device_id=?", (g.uid, device_id))
        db().commit()
        return jsonify(ok=True)

    @app.post("/api/devices/revoke-all")
    @auth
    def revoke_devices():
        token = request.cookies.get("np_session", "")
        hashed = hashlib.sha256(token.encode()).hexdigest()
        db().execute("DELETE FROM sessions WHERE user_id=? AND token!=?", (g.uid, hashed))
        db().commit()
        return jsonify(ok=True)

    @app.get("/api/security/2fa/status")
    @auth
    def two_fa_status():
        row = db().execute("SELECT enabled,created,updated FROM user_2fa WHERE uid=?", (g.uid,)).fetchone()
        return jsonify(enabled=bool(row and row["enabled"]), configured=bool(row))

    @app.post("/api/security/2fa/setup")
    @auth
    def two_fa_setup():
        if not rate("2fa-setup:" + str(g.uid), 5, 300):
            return fail("Terlalu banyak percobaan", 429)
        secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
        t = now()
        db().execute("""INSERT INTO user_2fa(uid,secret,enabled,created,updated) VALUES(?,?,0,?,?)
            ON CONFLICT(uid) DO UPDATE SET secret=excluded.secret,enabled=0,updated=excluded.updated""",
            (g.uid, secret, t, t))
        db().commit()
        name = _USER(g.uid)["username"]
        uri = "otpauth://totp/NetPro:" + urllib.parse.quote(name) + "?secret=" + secret + "&issuer=NetPro"
        return jsonify(secret=secret, otpauth=uri, expires_in=300)

    @app.post("/api/security/2fa/enable")
    @auth
    def two_fa_enable():
        code = str(body().get("code", ""))
        row = db().execute("SELECT secret FROM user_2fa WHERE uid=?", (g.uid,)).fetchone()
        if not row or not _verify_secret(row["secret"], code):
            return fail("Kode 2FA tidak valid", 401)
        db().execute("UPDATE user_2fa SET enabled=1,updated=? WHERE uid=?", (now(), g.uid))
        db().commit()
        return jsonify(enabled=True)

    @app.post("/api/security/2fa/disable")
    @auth
    def two_fa_disable():
        code = str(body().get("code", ""))
        if not verify_totp_for_user(g.uid, code):
            return fail("Kode 2FA tidak valid", 401)
        db().execute("DELETE FROM user_2fa WHERE uid=?", (g.uid,))
        db().commit()
        return jsonify(enabled=False)

    @app.route("/api/privacy", methods=["GET", "POST"])
    @auth
    def privacy():
        c = db()
        if request.method == "POST":
            x = body(); current = _default_privacy(c, g.uid)
            discoverable = int(bool(x.get("discoverable", current["discoverable"])))
            receipts = int(bool(x.get("read_receipts", current["read_receipts"])))
            last_seen = x.get("last_seen_visibility", current["last_seen_visibility"])
            group_add = x.get("group_add_policy", current["group_add_policy"])
            call_policy = x.get("call_policy", current["call_policy"])
            if last_seen not in ("public", "contacts", "nobody") or group_add not in ("anyone", "contacts") or call_policy not in ("anyone", "contacts", "blocked"):
                return fail("Pengaturan privasi tidak valid")
            c.execute("UPDATE privacy_settings SET discoverable=?,read_receipts=?,last_seen_visibility=?,group_add_policy=?,call_policy=? WHERE uid=?",
                      (discoverable, receipts, last_seen, group_add, call_policy, g.uid)); c.commit()
        return jsonify(settings=dict(_default_privacy(c, g.uid)))

    @app.get("/api/blocks")
    @auth
    def blocks():
        rows = db().execute("SELECT u.id,u.username,u.name,b.created FROM blocks b JOIN users u ON u.id=b.blocked WHERE b.blocker=? ORDER BY b.created DESC", (g.uid,)).fetchall()
        return jsonify(blocks=[dict(row) for row in rows])

    @app.post("/api/block")
    @auth
    def block_user():
        x = body(); target = integer(x.get("user_id")); target_user(target)
        if target == g.uid: return fail("Tidak dapat memblokir diri sendiri")
        if bool(x.get("blocked", True)):
            db().execute("INSERT OR IGNORE INTO blocks VALUES(?,?,?)", (g.uid, target, now()))
        else:
            db().execute("DELETE FROM blocks WHERE blocker=? AND blocked=?", (g.uid, target))
        db().commit(); return jsonify(ok=True, blocked=bool(x.get("blocked", True)))

    @app.post("/api/report")
    @auth
    def report_user():
        x = body(); target = integer(x.get("user_id")); target_user(target)
        if target == g.uid: return fail("Target laporan tidak valid")
        reason = txt(x.get("reason", "other"), 60); detail = txt(x.get("detail", ""), 1000)
        if not reason: return fail("Alasan laporan wajib diisi")
        cur = db().execute("INSERT INTO user_reports(reporter,target,reason,detail,created) VALUES(?,?,?,?,?)", (g.uid, target, reason, detail, now()))
        db().commit(); return jsonify(ok=True, report_id=cur.lastrowid), 201

    @app.route("/api/chat/preferences", methods=["GET", "POST"])
    @auth
    def chat_preferences():
        c = db()
        if request.method == "POST":
            x = body(); kind = x.get("kind", "private"); target = integer(x.get("target"))
            if kind not in ("private", "group"): return fail("Jenis chat tidak valid")
            if kind == "private": target_user(target)
            elif not group_member(target): return fail("Grup tidak tersedia", 404)
            old = c.execute("SELECT archived,muted FROM chat_preferences WHERE uid=? AND kind=? AND target=?", (g.uid, kind, target)).fetchone()
            archived = int(bool(x.get("archived", old["archived"] if old else 0)))
            muted = int(bool(x.get("muted", old["muted"] if old else 0)))
            c.execute("""INSERT INTO chat_preferences(uid,kind,target,archived,muted,updated) VALUES(?,?,?,?,?,?)
                ON CONFLICT(uid,kind,target) DO UPDATE SET archived=excluded.archived,muted=excluded.muted,updated=excluded.updated""", (g.uid, kind, target, archived, muted, now())); c.commit()
        return jsonify(preferences=[dict(row) for row in c.execute("SELECT * FROM chat_preferences WHERE uid=? ORDER BY updated DESC", (g.uid,))])

    @app.post("/api/messages/<int:mid>/edit")
    @auth
    def edit_message(mid):
        m = db().execute("SELECT * FROM messages WHERE id=? AND sender=? AND deleted=0 AND once=0", (mid, g.uid)).fetchone()
        if not m: return fail("Pesan tidak dapat diedit", 404)
        text = txt(body().get("text", ""), 8000)
        if not text: return fail("Pesan kosong")
        db().execute("UPDATE messages SET text=?,kind='text',edited=1,edited_at=? WHERE id=?", (text, now(), mid)); db().commit()
        return jsonify(ok=True, edited=True)

    @app.post("/api/groups/messages/<int:mid>/edit")
    @auth
    def edit_group_message(mid):
        m = group_message(mid)
        if not m or m["sender"] != g.uid: return fail("Pesan grup tidak dapat diedit", 404)
        text = txt(body().get("text", ""), 4000)
        if not text: return fail("Pesan kosong")
        db().execute("UPDATE group_messages SET text=?,kind='text',edited=1,edited_at=? WHERE id=?", (text, now(), mid)); db().commit()
        return jsonify(ok=True, edited=True)

    @app.post("/api/messages/<int:mid>/pin")
    @auth
    def pin_message(mid):
        m = visible_message(mid)
        if not m: return fail("Pesan tidak tersedia", 404)
        target = m["recipient"] if m["sender"] == g.uid else m["sender"]
        pinned = bool(body().get("pinned", True)); c = db()
        if pinned: c.execute("INSERT OR IGNORE INTO pinned_messages VALUES(?,?,?,?,?)", (g.uid, "private", target, mid, now()))
        else: c.execute("DELETE FROM pinned_messages WHERE uid=? AND kind='private' AND target=? AND message=?", (g.uid, target, mid))
        c.commit(); return jsonify(ok=True, pinned=pinned)

    @app.get("/api/messages/pins")
    @auth
    def pinned_messages():
        target = integer(request.args.get("peer")); target_user(target)
        rows = db().execute("SELECT p.*,m.text,m.kind,m.sender,m.created FROM pinned_messages p JOIN messages m ON m.id=p.message WHERE p.uid=? AND p.kind='private' AND p.target=? ORDER BY p.created DESC", (g.uid, target)).fetchall()
        return jsonify(pins=[dict(row) for row in rows])

    @app.post("/api/messages/<int:mid>/forward")
    @auth
    def forward_message(mid):
        source = visible_message(mid)
        if not source: return fail("Pesan tidak tersedia", 404)
        target = integer(body().get("peer")); _ACTIVE(target)
        if target == g.uid: return fail("Target tidak valid")
        x = body(); text = x.get("text", source["text"])
        if not isinstance(text, str) or len(text) > 8000: return fail("Isi pesan tidak valid")
        kind = source["kind"] if not x.get("text") else "text"
        rid = secrets.token_hex(16); c = db()
        cur = c.execute("""INSERT INTO messages(sender,recipient,text,kind,filename,mime,digest,data,reply,once,created,drive_id,file_size,request_id,forwarded_from)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (g.uid,target,text,kind,source["filename"],source["mime"],source["digest"],source["data"],None,0,now(),source["drive_id"],source["file_size"],rid,mid))
        c.commit(); _PUSH.notify(target, "message")
        return jsonify(message_id=cur.lastrowid, forwarded=True), 201

    @app.post("/api/groups/<int:gid>/messages/<int:mid>/pin")
    @auth
    def pin_group_message(gid, mid):
        if not group_member(gid): return fail("Grup tidak tersedia", 404)
        m = db().execute("SELECT id FROM group_messages WHERE id=? AND gid=? AND deleted=0", (mid, gid)).fetchone()
        if not m: return fail("Pesan tidak tersedia", 404)
        pinned = bool(body().get("pinned", True)); c = db()
        if pinned: c.execute("INSERT OR IGNORE INTO pinned_messages VALUES(?,?,?,?,?)", (g.uid, "group", gid, mid, now()))
        else: c.execute("DELETE FROM pinned_messages WHERE uid=? AND kind='group' AND target=? AND message=?", (g.uid, gid, mid))
        c.commit(); return jsonify(ok=True, pinned=pinned)

    @app.get("/api/groups/<int:gid>/e2ee/key")
    @auth
    def group_key_get(gid):
        if not group_member(gid): return fail("Grup tidak tersedia", 404)
        row = db().execute("SELECT package,sender,created FROM group_e2ee_keys WHERE gid=? AND recipient=?", (gid, g.uid)).fetchone()
        if not row: return fail("Kunci grup belum dikirim ke perangkat ini", 404)
        return jsonify(package=row["package"], sender=row["sender"], created=row["created"])

    @app.post("/api/groups/<int:gid>/e2ee/key")
    @auth
    def group_key_put(gid):
        group = db().execute("SELECT owner FROM chat_groups WHERE id=?", (gid,)).fetchone()
        if not group or group["owner"] != g.uid: return fail("Hanya pemilik grup yang dapat mendistribusikan kunci", 403)
        recipient = integer(body().get("recipient")); package = body().get("package", "")
        if not group_member(gid, recipient) or not isinstance(package, str) or not 20 <= len(package) <= 20000: return fail("Envelope kunci tidak valid")
        db().execute("""INSERT INTO group_e2ee_keys(gid,recipient,package,sender,created) VALUES(?,?,?,?,?)
            ON CONFLICT(gid,recipient) DO UPDATE SET package=excluded.package,sender=excluded.sender,created=excluded.created""", (gid, recipient, package, g.uid, now())); db().commit()
        return jsonify(ok=True)

    @app.get("/api/channels")
    @auth
    def channels():
        rows = db().execute("""SELECT c.*,cm.role,(SELECT COUNT(*) FROM channel_members x WHERE x.cid=c.id) subscribers
            FROM channels c LEFT JOIN channel_members cm ON cm.cid=c.id AND cm.uid=? ORDER BY c.created DESC""", (g.uid,)).fetchall()
        return jsonify(channels=[dict(row) for row in rows])

    @app.post("/api/channels")
    @auth
    def create_channel():
        if _USER(g.uid)["role"] not in ("admin", "superadmin"): return fail("Hanya Admin/Superadmin dapat membuat channel", 403)
        x = body(); name = txt(x.get("name", ""), 80); description = txt(x.get("description", ""), 500)
        if not name: return fail("Nama channel wajib diisi")
        c = db(); cur = c.execute("INSERT INTO channels(name,description,owner,created) VALUES(?,?,?,?)", (name, description, g.uid, now())); cid = cur.lastrowid
        c.execute("INSERT INTO channel_members VALUES(?,?,?,?)", (cid, g.uid, "owner", now())); c.commit()
        return jsonify(id=cid), 201

    @app.post("/api/channels/<int:cid>/subscribe")
    @auth
    def subscribe_channel(cid):
        if not db().execute("SELECT 1 FROM channels WHERE id=?", (cid,)).fetchone(): return fail("Channel tidak tersedia", 404)
        subscribe = bool(body().get("subscribe", True)); c = db()
        if subscribe: c.execute("INSERT OR IGNORE INTO channel_members VALUES(?,?,?,?)", (cid, g.uid, "subscriber", now()))
        else: c.execute("DELETE FROM channel_members WHERE cid=? AND uid=?", (cid, g.uid))
        c.commit(); return jsonify(ok=True, subscribed=subscribe)

    @app.route("/api/channels/<int:cid>/messages", methods=["GET", "POST"])
    @auth
    def channel_messages(cid):
        c = db(); channel = c.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()
        member = c.execute("SELECT role FROM channel_members WHERE cid=? AND uid=?", (cid, g.uid)).fetchone()
        if not channel or not member: return fail("Channel tidak tersedia", 404)
        if request.method == "POST":
            if member["role"] not in ("owner", "admin") and _USER(g.uid)["role"] not in ("admin", "superadmin"): return fail("Tidak memiliki izin broadcast", 403)
            text = txt(body().get("text", ""), 4000)
            if not text: return fail("Pesan kosong")
            cur = c.execute("INSERT INTO channel_messages(cid,sender,text,created) VALUES(?,?,?,?)", (cid, g.uid, text, now())); c.commit()
            for row in c.execute("SELECT uid FROM channel_members WHERE cid=? AND uid!=?", (cid, g.uid)): _PUSH.notify(row["uid"], "channel")
            return jsonify(id=cur.lastrowid), 201
        rows = c.execute("SELECT cm.*,u.name,u.username FROM channel_messages cm JOIN users u ON u.id=cm.sender WHERE cm.cid=? ORDER BY cm.id DESC LIMIT 100", (cid,)).fetchall()
        return jsonify(messages=[dict(row) for row in reversed(rows)])

    @app.get("/api/bots")
    @auth
    def bots():
        return jsonify(bots=[dict(row) for row in db().execute("SELECT * FROM bots ORDER BY id")])

    @app.post("/api/broadcast")
    @auth
    def broadcast():
        x = body(); targets = x.get("targets", []); text_value = txt(x.get("text", ""), 8000)
        if not isinstance(targets, list) or not targets or len(targets) > 100 or not text_value: return fail("Broadcast tidak valid")
        unique = []
        for value in targets:
            uid = integer(value)
            if uid != g.uid and uid not in unique: unique.append(uid)
        c = db(); sent = 0
        for target in unique:
            try: _ACTIVE(target)
            except ValueError: continue
            c.execute("INSERT INTO messages(sender,recipient,text,kind,created,request_id,forwarded_from) VALUES(?,?,?,?,?,?,NULL)", (g.uid,target,text_value,"text",now(),secrets.token_hex(16))); _PUSH.notify(target, "message"); sent += 1
        c.commit(); return jsonify(sent=sent, requested=len(unique)), 201
