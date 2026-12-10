"""Media profiles/statuses and message management. All media follows the FTP/Drive policy."""
import hashlib,io,json,time,re
from flask import request,jsonify,g,send_file
from .drive_storage import DriveError
IMAGE={"image/png","image/jpeg","image/webp","image/gif"}
VIDEO={"video/mp4","video/webm","video/ogg"}
def media_valid(raw,mime):
    if mime=="image/png":return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if mime=="image/jpeg":return raw.startswith(b"\xff\xd8\xff")
    if mime=="image/webp":return raw[:4]==b"RIFF" and raw[8:12]==b"WEBP"
    if mime=="image/gif":return raw.startswith((b"GIF87a",b"GIF89a"))
    if mime=="video/mp4":return raw[4:8]==b"ftyp"
    if mime=="video/webm":return raw.startswith(b"\x1a\x45\xdf\xa3")
    if mime=="video/ogg":return raw.startswith(b"OggS")
    return False
def install(app,db,auth,user,active_peer,fail,body,txt,integer,rate,now,FTP,DRIVE,MAX,QUOTA):
    def used(c):
        return c.execute("""SELECT (SELECT COALESCE(SUM(file_size),0) FROM messages WHERE deleted=0)+
            (SELECT COALESCE(SUM(size),0) FROM profile_media)+(SELECT COALESCE(SUM(file_size),0) FROM group_messages WHERE deleted=0)""").fetchone()[0]
    def upload(item,allowed,limit):
        if not item:raise ValueError("File diperlukan")
        raw=item.stream.read(limit+1);mime=item.mimetype
        if not raw or len(raw)>limit or mime not in allowed or not media_valid(raw,mime):
            raise ValueError("Jenis, isi atau ukuran media tidak valid")
        data=FTP.roundtrip(raw);digest=hashlib.sha256(data).hexdigest();fid=None
        if DRIVE.configured:
            fid=DRIVE.put(data);DRIVE.get(fid,len(data),digest);data=None
        return (mime,data,fid,len(raw),digest)
    def deliver(row):
        if not row["mime"]:return fail("Media tidak tersedia",404)
        try:
            raw=DRIVE.get(row["drive_id"],row["size"],row["digest"]) if row["drive_id"] else row["data"]
            raw=FTP.roundtrip(raw)
            if hashlib.sha256(raw).hexdigest()!=row["digest"]:raise DriveError("Integritas")
        except Exception:return fail("Media tidak tersedia",502)
        return send_file(io.BytesIO(raw),mimetype=row["mime"],conditional=True,etag=row["digest"])
    def can_view(c,row,uid):
        if row["owner"]==uid:return True
        return bool(c.execute("""SELECT 1 FROM contacts a JOIN contacts b ON b.owner=a.peer AND b.peer=a.owner
            JOIN users u ON u.id=a.owner WHERE a.owner=? AND a.peer=? AND u.suspended=0""",(row["owner"],uid)).fetchone())
    def trim(c):
        c.execute("DELETE FROM profile_media WHERE kind='story' AND created<=?",(now()-86400,))
    @app.post("/api/avatar")
    @auth
    def avatar_set():
        if not rate("avatar:"+str(g.uid),8,60):return fail("Batas perubahan foto",429)
        c=db()
        if not request.files:
            if body().get("remove") is not True:return fail("Foto diperlukan")
            c.execute("DELETE FROM profile_media WHERE owner=? AND kind='avatar'",(g.uid,));c.commit();return jsonify(ok=True)
        try:values=upload(request.files.get("file"),IMAGE,512*1024)
        except ValueError:raise
        except Exception:return fail("Transfer media gagal",503)
        c.execute("BEGIN IMMEDIATE")
        old=c.execute("SELECT COALESCE(SUM(size),0) FROM profile_media WHERE owner=? AND kind='avatar'",(g.uid,)).fetchone()[0]
        if used(c)-old+values[3]>QUOTA:c.rollback();return fail("Kuota penuh",507)
        c.execute("DELETE FROM profile_media WHERE owner=? AND kind='avatar'",(g.uid,))
        cur=c.execute("INSERT INTO profile_media(owner,kind,caption,mime,data,drive_id,size,digest,created) VALUES(?,'avatar','',?,?,?,?,?,?)",(g.uid,*values,now()))
        if values[2]:c.execute("DELETE FROM drive_cleanup WHERE id=?",(values[2],))
        c.commit();return jsonify(ok=True,version=cur.lastrowid)
    @app.get("/api/avatar/<int:uid>")
    @auth
    def avatar_get(uid):
        row=db().execute("SELECT m.* FROM profile_media m JOIN users u ON u.id=m.owner WHERE m.owner=? AND m.kind='avatar' AND u.suspended=0",(uid,)).fetchone()
        return deliver(row) if row else fail("Foto tidak tersedia",404)
    @app.get("/api/stories")
    @auth
    def stories():
        c=db();trim(c);c.commit()
        rows=c.execute("""SELECT m.id,m.owner,m.caption,m.mime,m.created,u.name,u.username,
            EXISTS(SELECT 1 FROM story_views v WHERE v.story=m.id AND v.viewer=?) viewed,
            (SELECT COUNT(*) FROM story_views v WHERE v.story=m.id) views
            FROM profile_media m JOIN users u ON u.id=m.owner WHERE m.kind='story' AND m.created>? AND u.suspended=0
            AND (m.owner=? OR EXISTS(SELECT 1 FROM contacts a JOIN contacts b ON b.owner=a.peer AND b.peer=a.owner WHERE a.owner=m.owner AND a.peer=?))
            ORDER BY m.id DESC LIMIT 100""",(g.uid,now()-86400,g.uid,g.uid)).fetchall()
        return jsonify(stories=[{**dict(x),"views":x["views"] if x["owner"]==g.uid else None} for x in rows])
    @app.post("/api/stories")
    @auth
    def create_story():
        if not rate("story:"+str(g.uid),10,3600):return fail("Batas status",429)
        x=request.form if request.files else body();caption=txt(x.get("caption",""),500)
        values=("",None,None,0,"")
        if request.files:
            try:values=upload(request.files.get("file"),IMAGE|VIDEO,MAX)
            except ValueError:raise
            except Exception:return fail("Transfer status gagal",503)
        if not caption and not values[0]:return fail("Status kosong")
        c=db();c.execute("BEGIN IMMEDIATE");trim(c)
        if c.execute("SELECT COUNT(*) FROM profile_media WHERE owner=? AND kind='story'",(g.uid,)).fetchone()[0]>=20:
            c.rollback();return fail("Maksimum 20 status aktif")
        if used(c)+values[3]>QUOTA:c.rollback();return fail("Kuota penuh",507)
        cur=c.execute("INSERT INTO profile_media(owner,kind,caption,mime,data,drive_id,size,digest,created) VALUES(?,'story',?,?,?,?,?,?,?)",(g.uid,caption,*values,now()))
        if values[2]:c.execute("DELETE FROM drive_cleanup WHERE id=?",(values[2],))
        c.commit();return jsonify(id=cur.lastrowid),201
    def story(sid):
        row=db().execute("SELECT * FROM profile_media WHERE id=? AND kind='story' AND created>?",(sid,now()-86400)).fetchone()
        if not row or not can_view(db(),row,g.uid):return None
        return row
    @app.get("/api/stories/<int:sid>/media")
    @auth
    def story_media(sid):
        row=story(sid);return deliver(row) if row else fail("Status tidak tersedia",404)
    @app.post("/api/stories/<int:sid>/view")
    @auth
    def view_story(sid):
        row=story(sid)
        if not row:return fail("Status tidak tersedia",404)
        if row["owner"]!=g.uid:db().execute("INSERT OR IGNORE INTO story_views VALUES(?,?,?)",(sid,g.uid,now()));db().commit()
        return jsonify(ok=True)
    @app.get("/api/stories/<int:sid>/viewers")
    @auth
    def viewers(sid):
        row=story(sid)
        if not row or row["owner"]!=g.uid:return fail("Status tidak tersedia",404)
        rows=db().execute("SELECT u.name,u.username,v.viewed FROM story_views v JOIN users u ON u.id=v.viewer WHERE story=? ORDER BY viewed DESC",(sid,)).fetchall()
        return jsonify(viewers=[dict(x) for x in rows])
    @app.post("/api/stories/<int:sid>/delete")
    @auth
    def delete_story(sid):
        db().execute("DELETE FROM profile_media WHERE id=? AND owner=? AND kind='story'",(sid,g.uid));db().commit();return jsonify(ok=True)
    @app.post("/api/messages/bulk-delete")
    @auth
    def bulk_delete():
        x=body();peer=integer(x.get("peer"));user(peer);ids=x.get("ids");everyone=x.get("everyone") is True;clear=x.get("clear") is True
        c=db();c.execute("BEGIN IMMEDIATE")
        if clear:
            if everyone:c.rollback();return fail("Bersihkan hanya untuk akun sendiri")
            c.execute("""INSERT OR IGNORE INTO hidden(user,message) SELECT ?,id FROM messages WHERE
                (sender=? AND recipient=?) OR (sender=? AND recipient=?)""",(g.uid,g.uid,peer,peer,g.uid))
        else:
            if not isinstance(ids,list) or not 1<=len(ids)<=100:c.rollback();return fail("Pilih 1–100 pesan")
            try:ids=list(set(integer(i) for i in ids))
            except ValueError:c.rollback();raise
            for mid in ids:
                m=c.execute("SELECT sender,recipient FROM messages WHERE id=?",(mid,)).fetchone()
                if not m or {m["sender"],m["recipient"]}!={g.uid,peer} or (everyone and m["sender"]!=g.uid):
                    c.rollback();return fail("Pesan di luar kewenangan",403)
            for mid in ids:
                if everyone:
                    c.execute("UPDATE messages SET deleted=1,text='',data=NULL,drive_id=NULL,file_size=NULL,filename='',mime='',digest='' WHERE id=?",(mid,))
                    c.execute("DELETE FROM reactions WHERE message=?",(mid,))
                else:c.execute("INSERT OR IGNORE INTO hidden VALUES(?,?)",(g.uid,mid))
        c.commit();return jsonify(ok=True)
    @app.post("/api/delivered")
    @auth
    def delivered():
        x=body();peer=integer(x.get("peer"));mid=integer(x.get("id"));c=db()
        if not c.execute("SELECT 1 FROM messages WHERE id=? AND sender=? AND recipient=?",(mid,peer,g.uid)).fetchone():return fail("Pesan tidak valid",403)
        c.execute("INSERT INTO deliveries VALUES(?,?,?) ON CONFLICT(user,peer) DO UPDATE SET last_id=max(last_id,excluded.last_id)",(g.uid,peer,mid));c.commit()
        return jsonify(ok=True)
    @app.post("/api/typing")
    @auth
    def typing():
        if not rate("typing:"+str(g.uid),30,60):return fail("Batas typing",429)
        peer=integer(body().get("peer"));active_peer(peer)
        if peer!=g.uid:
            db().execute("INSERT INTO typing VALUES(?,?,?) ON CONFLICT(user,peer) DO UPDATE SET until=excluded.until",(g.uid,peer,now()+5));db().commit()
        return jsonify(ok=True)
