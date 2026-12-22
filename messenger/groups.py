"""Private group conversations. Membership and local roles are independent of platform roles."""
import hashlib,io,json,re,secrets
from flask import request,jsonify,g,send_file


LOCATION_PREFIX="NP-LOCATION1:"
def normalize_location(value):
    if not isinstance(value,dict): raise ValueError("Lokasi tidak valid")
    typ=value.get("type","point")
    if typ not in ("point","live","live_update","live_stop"): raise ValueError("Jenis lokasi tidak valid")
    live_id=value.get("live_id","")
    if typ in ("live","live_update","live_stop") and (not isinstance(live_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{12,80}",live_id)): raise ValueError("ID lokasi live tidak valid")
    result={"type":typ}
    if typ!="live_stop":
        try: lat=float(value.get("lat"));lon=float(value.get("lon"))
        except (TypeError,ValueError): raise ValueError("Koordinat lokasi tidak valid")
        if not -90<=lat<=90 or not -180<=lon<=180: raise ValueError("Koordinat lokasi di luar batas")
        result.update(lat=round(lat,7),lon=round(lon,7))
        if value.get("accuracy") is not None:
            try: accuracy=float(value.get("accuracy"))
            except (TypeError,ValueError): raise ValueError("Akurasi lokasi tidak valid")
            if accuracy<0 or accuracy>100000: raise ValueError("Akurasi lokasi tidak valid")
            result["accuracy"]=round(accuracy,1)
    if typ in ("live","live_update","live_stop"):
        result["live_id"]=live_id
        if value.get("expires_at") is not None:
            try: expires=int(value.get("expires_at"))
            except (TypeError,ValueError): raise ValueError("Masa berlaku lokasi tidak valid")
            if expires<now() or expires>now()+86400: raise ValueError("Masa berlaku lokasi tidak valid")
            result["expires_at"]=expires
        if value.get("started_at") is not None:
            try: result["started_at"]=int(value.get("started_at"))
            except (TypeError,ValueError): raise ValueError("Waktu mulai lokasi tidak valid")
    return result

def decode_location(text):
    if not isinstance(text,str) or not text.startswith(LOCATION_PREFIX): return None
    try: return normalize_location(json.loads(text[len(LOCATION_PREFIX):]))
    except (TypeError,ValueError,json.JSONDecodeError): return None

SCHEMA="""
CREATE TABLE IF NOT EXISTS chat_groups(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,description TEXT NOT NULL DEFAULT '',owner INTEGER NOT NULL REFERENCES users(id),created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS group_members(gid INTEGER REFERENCES chat_groups(id),uid INTEGER REFERENCES users(id),role TEXT NOT NULL CHECK(role IN ('owner','admin','member')),joined_after INTEGER NOT NULL DEFAULT 0,last_read INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(gid,uid));
CREATE TABLE IF NOT EXISTS group_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,gid INTEGER NOT NULL REFERENCES chat_groups(id),sender INTEGER NOT NULL REFERENCES users(id),text TEXT NOT NULL DEFAULT '',kind TEXT NOT NULL,filename TEXT NOT NULL DEFAULT '',mime TEXT NOT NULL DEFAULT '',digest TEXT NOT NULL DEFAULT '',data BLOB,drive_id TEXT,file_size INTEGER,reply INTEGER REFERENCES group_messages(id),deleted INTEGER NOT NULL DEFAULT 0,created INTEGER NOT NULL,request_id TEXT NOT NULL,UNIQUE(sender,request_id));
CREATE INDEX IF NOT EXISTS group_message_order ON group_messages(gid,id);
CREATE INDEX IF NOT EXISTS group_member_user ON group_members(uid,gid);
CREATE TABLE IF NOT EXISTS group_reactions(mid INTEGER REFERENCES group_messages(id),uid INTEGER REFERENCES users(id),emoji TEXT NOT NULL,PRIMARY KEY(mid,uid));
CREATE TABLE IF NOT EXISTS group_hidden(mid INTEGER REFERENCES group_messages(id),uid INTEGER REFERENCES users(id),PRIMARY KEY(mid,uid));
CREATE TRIGGER IF NOT EXISTS group_file_cleanup AFTER UPDATE OF drive_id ON group_messages WHEN OLD.drive_id IS NOT NULL AND NEW.drive_id IS NULL BEGIN INSERT OR IGNORE INTO drive_cleanup VALUES(OLD.drive_id,strftime('%s','now')); END;
"""
def commit_group(c,m,data,quota,now):
    member=c.execute("""SELECT gm.* FROM group_members gm JOIN users u ON u.id=gm.uid
        WHERE gm.gid=? AND gm.uid=? AND u.suspended=0""",(m["gid"],m["sender"])).fetchone()
    if not member:return {"error":"Bukan anggota grup","status":403}
    old=c.execute("SELECT id,gid FROM group_messages WHERE sender=? AND request_id=?",(m["sender"],m["request_id"])).fetchone()
    if old:return {"id":old["id"],"duplicate":True} if old["gid"]==m["gid"] else {"error":"Request ID konflik","status":409}
    if m["reply"] and not c.execute("""SELECT 1 FROM group_messages WHERE id=? AND gid=? AND id>? AND deleted=0
        AND NOT EXISTS(SELECT 1 FROM group_hidden WHERE mid=group_messages.id AND uid=?)""",(m["reply"],m["gid"],member["joined_after"],m["sender"])).fetchone():
        return {"error":"Reply tidak tersedia","status":400}
    if m["size"] is not None:
        used=c.execute("""SELECT (SELECT COALESCE(SUM(file_size),0) FROM messages WHERE deleted=0)+(SELECT COALESCE(SUM(size),0) FROM profile_media)+(SELECT COALESCE(SUM(file_size),0) FROM group_messages WHERE deleted=0)""").fetchone()[0]
        if used+m["size"]>quota:return {"error":"Kuota penyimpanan tercapai","status":507}
    cur=c.execute("""INSERT INTO group_messages(gid,sender,text,kind,filename,mime,digest,data,drive_id,file_size,reply,created,request_id)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",(m["gid"],m["sender"],m["text"],m["kind"],m["name"],m["mime"],m["digest"],data,m["drive_id"],m["size"],m["reply"],now(),m["request_id"]))
    if m["drive_id"]:c.execute("DELETE FROM drive_cleanup WHERE id=?",(m["drive_id"],))
    return {"id":cur.lastrowid}

def install(app,db,auth,fail,body,txt,integer,rate,now,FTP,DRIVE,TCP,PUSH,safe_file,MAX,SAFE_MIME,EMOJI):
    def member(gid):
        return db().execute("SELECT * FROM group_members WHERE gid=? AND uid=?",(gid,g.uid)).fetchone()
    def group_info(row,uid):
        return dict(row)
    def payload(row):
        x={k:row[k] for k in ("id","sender","sender_name","username","kind","filename","mime","digest","reply","deleted","created")}
        x["text"]="" if row["deleted"] else row["text"]
        x["size"]=None if row["deleted"] else row["file_size"]
        if row["deleted"]:x.update(filename="",mime="",digest="")
        if row["kind"]=="location" and not row["deleted"]:
            x["location"]=decode_location(row["text"]);x["text"]=""
        x["reactions"]=[dict(r) for r in db().execute("SELECT r.uid user,r.emoji,u.name FROM group_reactions r JOIN users u ON u.id=r.uid WHERE r.mid=?",(row["id"],))]
        if row["kind"]=="contact" and not row["deleted"]:
            c=db().execute("SELECT id,name,username FROM users WHERE id=? AND suspended=0",(row["text"],)).fetchone()
            x["contact"]=dict(c) if c else None
        return x
    def getmsg(gid,mid,m):
        return db().execute("""SELECT gm.*,u.name sender_name,u.username FROM group_messages gm JOIN users u ON u.id=gm.sender
            WHERE gm.gid=? AND gm.id=? AND gm.id>? AND NOT EXISTS(SELECT 1 FROM group_hidden WHERE mid=gm.id AND uid=?)""",(gid,mid,m["joined_after"],g.uid)).fetchone()
    @app.get("/api/groups")
    @auth
    def group_api_groups_list():
        rows=db().execute("""SELECT cg.id,cg.name,cg.description,gm.role,
            (SELECT COUNT(*) FROM group_members WHERE gid=cg.id) members,
            (SELECT COUNT(*) FROM group_messages msg WHERE msg.gid=cg.id AND msg.id>max(gm.joined_after,gm.last_read) AND msg.sender!=? AND msg.deleted=0 AND NOT EXISTS(SELECT 1 FROM group_hidden WHERE mid=msg.id AND uid=?)) unread
            FROM chat_groups cg JOIN group_members gm ON gm.gid=cg.id WHERE gm.uid=? ORDER BY cg.name,cg.id""",(g.uid,g.uid,g.uid)).fetchall()
        items=[]
        for row in rows:
            x=dict(row)
            latest=db().execute("""SELECT msg.created,CASE WHEN msg.deleted=1 THEN 'Pesan dihapus' WHEN msg.kind='file' THEN 'Lampiran: '||msg.filename WHEN msg.kind='contact' THEN 'Kontak dibagikan' WHEN msg.kind='location' THEN 'Lokasi dibagikan' ELSE substr(msg.text,1,120) END preview,u.name sender_name
                FROM group_messages msg JOIN group_members gm ON gm.gid=msg.gid AND gm.uid=? JOIN users u ON u.id=msg.sender
                WHERE msg.gid=? AND msg.id>gm.joined_after AND NOT EXISTS(SELECT 1 FROM group_hidden WHERE mid=msg.id AND uid=?) ORDER BY msg.id DESC LIMIT 1""",(g.uid,row["id"],g.uid)).fetchone()
            x.update(dict(latest) if latest else {"created":None,"preview":None,"sender_name":None});items.append(x)
        items.sort(key=lambda x: (-(x["created"] or 0),x["name"].lower()))
        return jsonify(groups=items)
    @app.post("/api/groups")
    @auth
    def group_api_create_group():
        if not rate("group-create:"+str(g.uid),8,3600):return fail("Batas pembuatan grup",429)
        x=body();name=txt(x.get("name",""),80);desc=txt(x.get("description",""),250);ids=x.get("members",[])
        if not name or not isinstance(ids,list) or not 1<=len(ids)<=49:return fail("Nama dan 1–49 anggota diperlukan")
        ids=set(integer(i) for i in ids)-{g.uid}
        if not ids:return fail("Pilih anggota lain")
        c=db();c.execute("BEGIN IMMEDIATE")
        for uid in ids:
            if not c.execute("SELECT 1 FROM users WHERE id=? AND suspended=0",(uid,)).fetchone():c.rollback();return fail("Anggota tidak tersedia")
        if c.execute("SELECT COUNT(*) FROM group_members WHERE uid=?",(g.uid,)).fetchone()[0]>=100:c.rollback();return fail("Maksimum 100 grup",409)
        for uid in ids:
            if c.execute("SELECT COUNT(*) FROM group_members WHERE uid=?",(uid,)).fetchone()[0]>=100:c.rollback();return fail("Batas grup anggota tercapai",409)
        cur=c.execute("INSERT INTO chat_groups(name,description,owner,created) VALUES(?,?,?,?)",(name,desc,g.uid,now()));gid=cur.lastrowid
        c.execute("INSERT INTO group_members(gid,uid,role) VALUES(?,?,'owner')",(gid,g.uid))
        for uid in ids:c.execute("INSERT INTO group_members(gid,uid,role) VALUES(?,?,'member')",(gid,uid))
        c.commit();return jsonify(id=gid),201
    @app.get("/api/groups/<int:gid>")
    @auth
    def group_api_group_detail(gid):
        m=member(gid)
        if not m:return fail("Grup tidak tersedia",404)
        c=db();row=c.execute("SELECT * FROM chat_groups WHERE id=?",(gid,)).fetchone()
        rows=c.execute("""SELECT u.id,u.name,u.username,gm.role,u.suspended FROM group_members gm JOIN users u ON u.id=gm.uid WHERE gm.gid=? ORDER BY CASE gm.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 ELSE 2 END,u.name""",(gid,)).fetchall()
        return jsonify(group=dict(row),role=m["role"],members=[dict(r) for r in rows])
    @app.post("/api/groups/<int:gid>/manage")
    @auth
    def group_api_group_manage(gid):
        if not rate("group-manage:"+str(g.uid),40,60):return fail("Batas perubahan grup",429)
        x=body();action=x.get("action");c=db();c.execute("BEGIN IMMEDIATE")
        m=member(gid)
        if not m:c.rollback();return fail("Grup tidak tersedia",404)
        role=m["role"]
        if action=="leave":
            if role=="owner":c.rollback();return fail("Alihkan kepemilikan sebelum keluar",409)
            c.execute("DELETE FROM group_members WHERE gid=? AND uid=?",(gid,g.uid))
        elif action=="edit" and role in ("owner","admin"):
            name=txt(x.get("name",""),80);desc=txt(x.get("description",""),250)
            if not name:c.rollback();return fail("Nama wajib")
            c.execute("UPDATE chat_groups SET name=?,description=? WHERE id=?",(name,desc,gid))
        elif action in ("add","remove","promote","demote","transfer") and role in ("owner","admin"):
            uid=integer(x.get("uid"))
            if uid==g.uid:c.rollback();return fail("Pilih anggota lain")
            target=c.execute("SELECT role FROM group_members WHERE gid=? AND uid=?",(gid,uid)).fetchone()
            if action=="add":
                if target:c.rollback();return fail("Sudah menjadi anggota",409)
                if not c.execute("SELECT 1 FROM users WHERE id=? AND suspended=0",(uid,)).fetchone():c.rollback();return fail("Akun tidak tersedia")
                if c.execute("SELECT COUNT(*) FROM group_members WHERE gid=?",(gid,)).fetchone()[0]>=50 or c.execute("SELECT COUNT(*) FROM group_members WHERE uid=?",(uid,)).fetchone()[0]>=100:
                    c.rollback();return fail("Batas anggota/grup tercapai",409)
                cutoff=c.execute("SELECT COALESCE(MAX(id),0) FROM group_messages WHERE gid=?",(gid,)).fetchone()[0]
                c.execute("INSERT INTO group_members VALUES(?,?,'member',?,?)",(gid,uid,cutoff,cutoff))
            elif not target or target["role"]=="owner" or (role=="admin" and target["role"]!="member"):
                c.rollback();return fail("Akses ditolak",403)
            elif action=="remove":c.execute("DELETE FROM group_members WHERE gid=? AND uid=?",(gid,uid))
            elif role!="owner":c.rollback();return fail("Hanya pemilik grup",403)
            elif action in ("promote","demote"):
                expected="member" if action=="promote" else "admin"
                if target["role"]!=expected:c.rollback();return fail("Role tidak sesuai",409)
                c.execute("UPDATE group_members SET role=? WHERE gid=? AND uid=?",("admin" if action=="promote" else "member",gid,uid))
            else:
                if not c.execute("SELECT 1 FROM users WHERE id=? AND suspended=0",(uid,)).fetchone():c.rollback();return fail("Akun tidak aktif")
                c.execute("UPDATE group_members SET role='admin' WHERE gid=? AND uid=?",(gid,g.uid))
                c.execute("UPDATE group_members SET role='owner' WHERE gid=? AND uid=?",(gid,uid))
                c.execute("UPDATE chat_groups SET owner=? WHERE id=?",(uid,gid))
        else:c.rollback();return fail("Akses ditolak",403)
        c.commit();return jsonify(ok=True)
    @app.get("/api/groups/<int:gid>/messages")
    @auth
    def group_api_messages(gid):
        m=member(gid)
        if not m:return fail("Grup tidak tersedia",404)
        before=integer(request.args["before"]) if request.args.get("before") else 9223372036854775807
        q=txt(request.args.get("q",""),120)
        rows=db().execute("""SELECT gm.*,u.name sender_name,u.username FROM group_messages gm JOIN users u ON u.id=gm.sender
            WHERE gm.gid=? AND gm.id>? AND gm.id<? AND NOT EXISTS(SELECT 1 FROM group_hidden WHERE mid=gm.id AND uid=?)
            AND (?='' OR (gm.deleted=0 AND (instr(lower(gm.text),lower(?))>0 OR instr(lower(gm.filename),lower(?))>0)))
            ORDER BY gm.id DESC LIMIT 101""",(gid,m["joined_after"],before,g.uid,q,q,q)).fetchall()
        return jsonify(messages=[payload(r) for r in reversed(rows[:100])],before=rows[99]["id"] if len(rows)>100 else None)
    @app.post("/api/groups/<int:gid>/messages")
    @auth
    def group_api_send_group(gid):
        if not member(gid):return fail("Grup tidak tersedia",404)
        if not rate("group-send:"+str(g.uid),80,60):return fail("Batas pesan",429)
        x=request.form if request.files else body()
        rid=x.get("request_id") or secrets.token_hex(16)
        if not isinstance(rid,str) or not re.fullmatch(r"[a-f0-9]{32}",rid):return fail("Request ID tidak valid")
        old=db().execute("SELECT id,gid FROM group_messages WHERE sender=? AND request_id=?",(g.uid,rid)).fetchone()
        if old:
            if old["gid"]!=gid:return fail("Request ID konflik",409)
            return jsonify(id=old["id"],duplicate=True)
        text=txt(x.get("text",""),4000);kind="text";name=mime=digest="";data=None;size=None;fid=None
        if x.get("once") in (True,"true","1",1):return fail("Sekali lihat hanya untuk chat pribadi")
        reply=integer(x["reply"]) if x.get("reply") else None
        if request.files:
            if not rate("group-file:"+str(g.uid),12,60):return fail("Batas file",429)
            item=request.files.get("file")
            if not item:return fail("File diperlukan")
            name=safe_file(item.filename or "");raw=item.stream.read(MAX+1)
            if len(raw)>MAX:return fail("Maksimum 10 MiB",413)
            mime=item.mimetype or "application/octet-stream";kind="file"
            try:
                data=FTP.roundtrip(raw);size=len(data);digest=hashlib.sha256(data).hexdigest()
                if DRIVE.configured:fid=DRIVE.put(data);DRIVE.get(fid,size,digest);data=None
            except Exception:return fail("Transfer FTP/Drive gagal",503)
        elif x.get("location") is not None:
            location=normalize_location(x.get("location"))
            text=LOCATION_PREFIX+json.dumps(location,separators=(",",":"),ensure_ascii=False);kind="location"
        elif x.get("contact"):
            uid=integer(x["contact"])
            if not db().execute("SELECT 1 FROM users WHERE id=? AND suspended=0",(uid,)).fetchone():return fail("Kontak tidak tersedia")
            text=str(uid);kind="contact"
        elif x.get("sticker") is not None:
            sticker=txt(x.get("sticker"),80)
            if not sticker or not re.fullmatch(r"[\w\-\u2600-\u27ff\u1f300-\u1faff ]+",sticker):return fail("Sticker tidak valid")
            text=sticker;kind="sticker"
        elif x.get("gif") is not None:
            gif=txt(x.get("gif"),1000)
            if not re.fullmatch(r"https://(?:media\.giphy\.com|i\.giphy\.com|media\.tenor\.com)/[A-Za-z0-9_./?=&%-]+",gif):return fail("GIF tidak valid")
            text=gif;kind="gif"
        elif not text:return fail("Pesan kosong")
        meta={"group":True,"gid":gid,"sender":g.uid,"text":text,"kind":kind,"name":name,"mime":mime,"digest":digest,"reply":reply,"drive_id":fid,"size":size,"request_id":rid}
        try:result=TCP.deliver(meta,data)
        except Exception:
            old=db().execute("SELECT id FROM group_messages WHERE sender=? AND request_id=? AND gid=?",(g.uid,rid,gid)).fetchone()
            if not old:return fail("TCP tidak tersedia",502)
            result={"id":old["id"],"duplicate":True}
        if "id" not in result:return fail(result.get("error","TCP gagal"),result.get("status",502))
        if not result.get("duplicate"):
            for r in db().execute("SELECT uid FROM group_members WHERE gid=? AND uid!=?",(gid,g.uid)):
                PUSH.notify(r["uid"],"message")
        return jsonify(id=result["id"]),201
    @app.get("/api/groups/<int:gid>/file/<int:mid>")
    @auth
    def group_api_group_file(gid,mid):
        m=member(gid)
        if not m:return fail("File tidak tersedia",404)
        r=getmsg(gid,mid,m)
        if not r or r["deleted"] or r["kind"]!="file":return fail("File tidak tersedia",404)
        try:
            raw=DRIVE.get(r["drive_id"],r["file_size"],r["digest"]) if r["drive_id"] else r["data"]
            raw=FTP.roundtrip(raw)
            if hashlib.sha256(raw).hexdigest()!=r["digest"]:raise ValueError()
        except Exception:return fail("Transfer FTP/Drive gagal",502)
        mime=r["mime"] if r["mime"] in SAFE_MIME else "application/octet-stream"
        return send_file(io.BytesIO(raw),mimetype=mime,as_attachment=mime=="application/octet-stream" or request.args.get("download")=="1",download_name=r["filename"],conditional=True)
    @app.post("/api/groups/<int:gid>/read")
    @auth
    def group_api_group_read(gid):
        m=member(gid)
        if not m:return fail("Grup tidak tersedia",404)
        mid=integer(body().get("id"))
        if not getmsg(gid,mid,m):return fail("Pesan tidak tersedia",404)
        db().execute("UPDATE group_members SET last_read=max(last_read,?) WHERE gid=? AND uid=?",(mid,gid,g.uid));db().commit();return jsonify(ok=True)
    @app.post("/api/groups/<int:gid>/messages/<int:mid>/reaction")
    @auth
    def group_api_react(gid,mid):
        c=db();c.execute("BEGIN IMMEDIATE");m=member(gid);r=getmsg(gid,mid,m) if m else None
        if not r or r["deleted"]:c.rollback();return fail("Pesan tidak tersedia",404)
        e=body().get("emoji","")
        if e=="":c.execute("DELETE FROM group_reactions WHERE mid=? AND uid=?",(mid,g.uid))
        elif isinstance(e,str) and e in EMOJI:c.execute("INSERT INTO group_reactions VALUES(?,?,?) ON CONFLICT(mid,uid) DO UPDATE SET emoji=excluded.emoji",(mid,g.uid,e))
        else:c.rollback();return fail("Reaction tidak valid")
        c.commit();return jsonify(ok=True)
    @app.post("/api/groups/<int:gid>/delete")
    @auth
    def group_api_group_delete(gid):
        x=body();ids=x.get("ids");everyone=x.get("everyone") is True;clear=x.get("clear") is True
        c=db();c.execute("BEGIN IMMEDIATE");m=member(gid)
        if not m:c.rollback();return fail("Grup tidak tersedia",404)
        if clear:
            if everyone:c.rollback();return fail("Bersihkan hanya untuk saya")
            c.execute("INSERT OR IGNORE INTO group_hidden SELECT id,? FROM group_messages WHERE gid=? AND id>?",(g.uid,gid,m["joined_after"]))
        else:
            if not isinstance(ids,list) or not 1<=len(ids)<=100:c.rollback();return fail("Pilih 1–100 pesan")
            ids=set(integer(i) for i in ids)
            for mid in ids:
                r=getmsg(gid,mid,m)
                if not r or (everyone and r["sender"]!=g.uid and m["role"] not in ("owner","admin")):
                    c.rollback();return fail("Tidak berwenang",403)
            for mid in ids:
                if everyone:
                    c.execute("UPDATE group_messages SET deleted=1,text='',data=NULL,drive_id=NULL,file_size=NULL,filename='',mime='',digest='' WHERE id=?",(mid,));c.execute("DELETE FROM group_reactions WHERE mid=?",(mid,))
                else:c.execute("INSERT OR IGNORE INTO group_hidden VALUES(?,?)",(mid,g.uid))
        c.commit();return jsonify(ok=True)
