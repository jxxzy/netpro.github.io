"""Account-scoped LMS storage; never exposes raw SQLite or private chat data."""
import json,os,re
from pathlib import Path
from flask import g,request,jsonify,send_from_directory,redirect,abort
KEY=re.compile(r"^(?:netpro\.(?:done|theme|editor|runs|bookmarks|files|flow|scores|notes|target|readingScale|journal\.(?:name|nim|class|module|goal|steps|code|result|analysis)|(?:step|essay)\.\d{1,2}\.\d{1,2}|(?:prep|introessay)\.[\w-]{1,40})|learning-academy\.workspace\.v2)$")
ROUTES={"","pendahuluan/","routing-statis/","lab/","studio/","assessment/","study/","achievement/","jurnal/","ftp-chat/"}|{f"pertemuan-{i:02d}/" for i in range(1,17)}
def encode(k,v):
    if not isinstance(k,str) or not KEY.fullmatch(k):raise ValueError("Key LMS tidak diizinkan")
    if k in ("netpro.done","netpro.bookmarks"):
        if not isinstance(v,list) or len(v)>17 or any(type(x)!=int or not 0<=x<17 for x in v):raise ValueError("Progres tidak valid")
        v=sorted(set(v))
    elif k=="netpro.runs":
        if type(v)!=int or not 0<=v<=1000000:raise ValueError("Jumlah eksekusi tidak valid")
    elif k=="netpro.theme":
        if v not in ("light","dark"):raise ValueError("Tema tidak valid")
    elif k=="netpro.readingScale":
        if type(v) not in (int,float) or not .9<=v<=1.3:raise ValueError("Skala tidak valid")
    elif k.startswith(("netpro.step.","netpro.prep.")):
        if type(v)!=bool:raise ValueError("Checklist tidak valid")
    elif k in ("netpro.files","netpro.flow","netpro.scores"):
        limit={"netpro.files":10,"netpro.flow":25,"netpro.scores":100}[k]
        if not isinstance(v,list) or len(v)>limit or any(not isinstance(x,dict) for x in v):raise ValueError("Daftar tidak valid")
    elif k=="learning-academy.workspace.v2":
        if not isinstance(v,dict) or v.get("version")!=2:raise ValueError("Workspace tidak valid")
    elif not isinstance(v,str) or len(v)>100000:raise ValueError("Teks LMS tidak valid")
    try:raw=json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False)
    except (ValueError,TypeError,RecursionError):raise ValueError("Format LMS tidak valid")
    if len(raw.encode())>400000:raise ValueError("Data per bagian terlalu besar")
    return raw
def install(app,conn,db,auth,fail,body,txt,integer,rate,now,user,public):
    root=Path(os.environ.get("LMS_DIR",str(Path(__file__).resolve().parent.parent/"dist"))).resolve()
    with conn() as c:c.executescript("""
        CREATE TABLE IF NOT EXISTS lms_state(uid INTEGER NOT NULL REFERENCES users(id),key TEXT NOT NULL,value TEXT NOT NULL,revision INTEGER NOT NULL,updated INTEGER NOT NULL,PRIMARY KEY(uid,key));
        CREATE TABLE IF NOT EXISTS lms_announcements(id INTEGER PRIMARY KEY AUTOINCREMENT,author INTEGER NOT NULL REFERENCES users(id),title TEXT NOT NULL,content TEXT NOT NULL,kind TEXT NOT NULL CHECK(kind IN ('announcement','assignment')),route TEXT NOT NULL,created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS lms_reads(uid INTEGER REFERENCES users(id),aid INTEGER REFERENCES lms_announcements(id) ON DELETE CASCADE,PRIMARY KEY(uid,aid));
    """)
    @app.get("/lms")
    def lms_redirect():return redirect("/lms/")
    @app.get("/lms/")
    @app.get("/lms/<path:asset>")
    def lms_asset(asset=""):
        # Do not serve executable code playgrounds on the authenticated origin.
        if asset.rstrip("/") in ("studio","studio/index.html","ftp-chat","ftp-chat/index.html"):
            path="studio/" if asset.startswith("studio") else "ftp-chat/"
            return redirect("https://jxxzy.github.io/netpro.github.io/"+path)
        if asset.startswith(("studio/","ftp-chat/")) or asset=="python-worker.js":abort(404)
        if not asset or asset.endswith("/"):asset+="index.html"
        # Restrict to known public build outputs; never serve DB or server source.
        if not (root/asset).resolve().is_relative_to(root):abort(404)
        if Path(asset).suffix.lower() in (".html",".htm") and asset not in ({route+"index.html" for route in ROUTES}|{"privacy.html","terms.html"}):abort(404)
        if not (root/asset).is_file() and asset.rstrip("/")+"/" in ROUTES:return redirect("/lms/"+asset+"/")
        return send_from_directory(root,asset)
    @app.get("/api/lms/state")
    @auth
    def lms_state():
        return jsonify(user={**public(user(g.uid)),"role":g.role},items={r["key"]:{"value":json.loads(r["value"]),"revision":r["revision"]} for r in db().execute("SELECT key,value,revision FROM lms_state WHERE uid=?",(g.uid,))})
    @app.post("/api/lms/state")
    @auth
    def lms_save():
        if not rate("lms-save:"+str(g.uid),180,60):return fail("Batas sinkronisasi",429)
        x=body()
        if type(x.get("uid"))!=int or x["uid"]!=g.uid:return fail("Akun berubah; muat ulang",409)
        k=x.get("key");v=encode(k,x.get("value"));rev=x.get("revision")
        if type(rev)!=int or rev<0:return fail("Revision tidak valid")
        c=db();c.execute("BEGIN IMMEDIATE")
        old=c.execute("SELECT revision FROM lms_state WHERE uid=? AND key=?",(g.uid,k)).fetchone()
        current=old["revision"] if old else 0
        if current!=rev:c.rollback();return fail("Data berubah di perangkat lain. Ekspor cadangan, lalu muat ulang.",409)
        total=c.execute("SELECT COALESCE(SUM(length(CAST(value AS BLOB))),0) FROM lms_state WHERE uid=? AND key!=?",(g.uid,k)).fetchone()[0]
        if total+len(v.encode())>2*1024*1024:c.rollback();return fail("Kuota LMS 2 MiB tercapai",507)
        c.execute("INSERT INTO lms_state VALUES(?,?,?,?,?) ON CONFLICT(uid,key) DO UPDATE SET value=excluded.value,revision=excluded.revision,updated=excluded.updated",(g.uid,k,v,current+1,now()));c.commit()
        return jsonify(revision=current+1)
    @app.get("/api/lms/summary")
    @auth
    def lms_summary():
        c=db();r=c.execute("SELECT value FROM lms_state WHERE uid=? AND key='netpro.done'",(g.uid,)).fetchone()
        done=len(json.loads(r["value"])) if r else 0
        unread=c.execute("SELECT COUNT(*) FROM lms_announcements a WHERE NOT EXISTS(SELECT 1 FROM lms_reads WHERE uid=? AND aid=a.id)",(g.uid,)).fetchone()[0]
        return jsonify(done=done,total=17,unread=unread)
    @app.get("/api/lms/announcements")
    @auth
    def lms_announcements():
        rows=db().execute("""SELECT a.id,a.title,a.content,a.kind,a.route,a.created,u.name author,(a.author=? OR ?=\'superadmin\') can_delete,
            EXISTS(SELECT 1 FROM lms_reads WHERE uid=? AND aid=a.id) seen FROM lms_announcements a JOIN users u ON u.id=a.author ORDER BY a.id DESC LIMIT 100""",(g.uid,g.role,g.uid)).fetchall()
        return jsonify(items=[dict(r) for r in rows])
    @app.post("/api/lms/announcements")
    @auth
    def lms_publish():
        if g.role not in ("admin","superadmin"):return fail("Akses admin diperlukan",403)
        if not rate("lms-publish:"+str(g.uid),10,3600):return fail("Batas publikasi",429)
        x=body();title=txt(x.get("title",""),120);content=txt(x.get("content",""),4000);kind=x.get("kind");route=x.get("route","")
        if not title or not content or kind not in ("announcement","assignment") or not isinstance(route,str) or route not in ROUTES:return fail("Pengumuman tidak valid")
        cur=db().execute("INSERT INTO lms_announcements(author,title,content,kind,route,created) VALUES(?,?,?,?,?,?)",(g.uid,title,content,kind,route,now()));db().commit();return jsonify(id=cur.lastrowid),201
    @app.post("/api/lms/announcements/<int:aid>/read")
    @auth
    def lms_read(aid):
        if not db().execute("SELECT 1 FROM lms_announcements WHERE id=?",(aid,)).fetchone():return fail("Tidak ditemukan",404)
        db().execute("INSERT OR IGNORE INTO lms_reads VALUES(?,?)",(g.uid,aid));db().commit();return jsonify(ok=True)
    @app.post("/api/lms/announcements/<int:aid>/delete")
    @auth
    def lms_delete(aid):
        if g.role not in ("admin","superadmin"):return fail("Akses ditolak",403)
        c=db();cur=c.execute("DELETE FROM lms_announcements WHERE id=? AND (author=? OR ?='superadmin')",(aid,g.uid,g.role));c.commit()
        return jsonify(ok=True) if cur.rowcount else fail("Pengumuman tidak tersedia atau bukan milik Anda",404)
