"""Small-group WebRTC mesh signalling; authenticated group membership is checked on every operation."""
import json,secrets
from flask import g,jsonify,request
SCHEMA="""
CREATE TABLE IF NOT EXISTS group_calls(id TEXT PRIMARY KEY,gid INTEGER NOT NULL REFERENCES chat_groups(id),owner INTEGER NOT NULL REFERENCES users(id),kind TEXT NOT NULL CHECK(kind IN ('audio','video')),created INTEGER NOT NULL,ended INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS gc_active ON group_calls(gid) WHERE ended IS NULL;
CREATE TABLE IF NOT EXISTS group_call_members(cid TEXT REFERENCES group_calls(id),uid INTEGER REFERENCES users(id),generation TEXT NOT NULL,seen INTEGER NOT NULL,PRIMARY KEY(cid,uid));
CREATE TABLE IF NOT EXISTS group_call_signals(id INTEGER PRIMARY KEY AUTOINCREMENT,cid TEXT REFERENCES group_calls(id),sender INTEGER REFERENCES users(id),recipient INTEGER REFERENCES users(id),sender_generation TEXT NOT NULL,recipient_generation TEXT NOT NULL,payload TEXT NOT NULL,created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS gc_signal_inbox ON group_call_signals(cid,recipient,id);
"""
def expire(c,t):
    c.execute("""DELETE FROM group_call_members WHERE seen<? OR NOT EXISTS(
        SELECT 1 FROM group_calls gc JOIN group_members gm ON gm.gid=gc.gid AND gm.uid=group_call_members.uid
        JOIN users u ON u.id=gm.uid AND u.suspended=0 WHERE gc.id=group_call_members.cid AND gc.ended IS NULL)""",(t-90,))
    c.execute("UPDATE group_calls SET ended=? WHERE ended IS NULL AND (created<? OR NOT EXISTS(SELECT 1 FROM group_call_members WHERE cid=group_calls.id))",(t,t-7200))
    c.execute("DELETE FROM group_call_members WHERE cid IN (SELECT id FROM group_calls WHERE ended IS NOT NULL)")
    c.execute("DELETE FROM group_call_signals WHERE created<? OR cid IN(SELECT id FROM group_calls WHERE ended IS NOT NULL)",(t-180,))
def install(app,conn,db,auth,body,fail,integer,rate,now,notify):
    with conn() as c:c.executescript(SCHEMA)
    def member(c,gid,uid):
        return c.execute("SELECT 1 FROM group_members gm JOIN users u ON u.id=gm.uid WHERE gm.gid=? AND gm.uid=? AND u.suspended=0",(gid,uid)).fetchone()
    def find(c,cid):
        row=c.execute("SELECT * FROM group_calls WHERE id=? AND ended IS NULL",(cid,)).fetchone()
        return row if row and member(c,row["gid"],g.uid) else None
    def participant(c,cid,uid):
        return c.execute("SELECT * FROM group_call_members WHERE cid=? AND uid=?",(cid,uid)).fetchone()
    def state(c,row):
        return {**dict(row),"participants":[dict(x) for x in c.execute("SELECT m.uid id,m.generation,u.name FROM group_call_members m JOIN users u ON u.id=m.uid WHERE m.cid=? ORDER BY m.uid",(row["id"],))]}
    @app.get("/api/group-calls")
    @auth
    def gc_list():
        c=db();expire(c,now());c.commit()
        return jsonify(calls=[state(c,row) for row in c.execute("SELECT gc.* FROM group_calls gc JOIN group_members gm ON gm.gid=gc.gid WHERE gm.uid=? AND gc.ended IS NULL",(g.uid,))])
    @app.post("/api/groups/<int:gid>/call")
    @auth
    def gc_start(gid):
        if not rate("gc-start:"+str(g.uid),8,60):return fail("Batas panggilan",429)
        kind=body().get("kind")
        if kind not in ("audio","video"):return fail("Jenis panggilan tidak valid")
        c=db();c.execute("BEGIN IMMEDIATE");expire(c,now())
        if not member(c,gid,g.uid):c.rollback();return fail("Grup tidak tersedia",404)
        if c.execute("SELECT 1 FROM group_calls WHERE gid=? AND ended IS NULL",(gid,)).fetchone():c.rollback();return fail("Panggilan grup sudah aktif",409)
        if c.execute("SELECT 1 FROM group_call_members WHERE uid=?",(g.uid,)).fetchone() or c.execute("SELECT 1 FROM calls WHERE state IN ('ringing','accepted') AND (caller=? OR callee=?)",(g.uid,g.uid)).fetchone():c.rollback();return fail("Sedang menelepon",409)
        cid=secrets.token_hex(16);c.execute("INSERT INTO group_calls VALUES(?,?,?,?,?,NULL)",(cid,gid,g.uid,kind,now()))
        c.execute("INSERT INTO group_call_members VALUES(?,?,?,?)",(cid,g.uid,secrets.token_hex(8),now()))
        result=state(c,find(c,cid));c.commit()
        for x in c.execute("SELECT uid FROM group_members WHERE gid=? AND uid!=?",(gid,g.uid)):notify(x["uid"],"call")
        return jsonify(call=result),201
    @app.post("/api/group-calls/<cid>/join")
    @auth
    def gc_join(cid):
        if not rate("gc-join:"+str(g.uid),10,60):return fail("Batas bergabung",429)
        c=db();c.execute("BEGIN IMMEDIATE");expire(c,now());row=find(c,cid)
        if not row:c.rollback();return fail("Panggilan tidak tersedia",404)
        if participant(c,cid,g.uid):c.rollback();return fail("Akun sudah bergabung pada perangkat lain",409)
        if c.execute("SELECT COUNT(*) FROM group_call_members WHERE cid=?",(cid,)).fetchone()[0]>=8:c.rollback();return fail("Maksimal 8 peserta",409)
        if c.execute("SELECT 1 FROM group_call_members WHERE uid=?",(g.uid,)).fetchone() or c.execute("SELECT 1 FROM calls WHERE state IN ('ringing','accepted') AND (caller=? OR callee=?)",(g.uid,g.uid)).fetchone():c.rollback();return fail("Sedang menelepon",409)
        c.execute("INSERT INTO group_call_members VALUES(?,?,?,?)",(cid,g.uid,secrets.token_hex(8),now()));result=state(c,row);c.commit();return jsonify(call=result)
    @app.post("/api/group-calls/<cid>/leave")
    @auth
    def gc_leave(cid):
        c=db();c.execute("BEGIN IMMEDIATE");row=find(c,cid)
        if not row:c.rollback();return fail("Panggilan tidak tersedia",404)
        gen=body().get("generation")
        c.execute("DELETE FROM group_call_members WHERE cid=? AND uid=? AND generation=?",(cid,g.uid,gen))
        expire(c,now());c.commit();return jsonify(ok=True)
    @app.post("/api/group-calls/<cid>/poll")
    @auth
    def gc_poll(cid):
        if not rate("gc-poll:"+str(g.uid),80,60):return fail("Batas polling",429)
        x=body();after=x.get("after",0)
        if type(after)!=int or not 0<=after<=9223372036854775807:return fail("Cursor tidak valid")
        c=db();c.execute("BEGIN IMMEDIATE");expire(c,now());row=find(c,cid);p=participant(c,cid,g.uid)
        if not row or not p or p["generation"]!=x.get("generation"):c.commit();return fail("Panggilan berakhir",404)
        c.execute("UPDATE group_call_members SET seen=? WHERE cid=? AND uid=?",(now(),cid,g.uid))
        events=[{"id":v["id"],"sender":v["sender"],"generation":v["sender_generation"],**json.loads(v["payload"])} for v in c.execute("""SELECT s.* FROM group_call_signals s JOIN group_call_members m ON m.cid=s.cid AND m.uid=s.sender AND m.generation=s.sender_generation
            WHERE s.cid=? AND s.recipient=? AND s.recipient_generation=? AND s.id>? ORDER BY s.id LIMIT 200""",(cid,g.uid,p["generation"],after))]
        result=state(c,row);c.commit();return jsonify(call=result,signals=events)
    @app.post("/api/group-calls/<cid>/signal")
    @auth
    def gc_signal(cid):
        if not rate("gc-signal:"+str(g.uid),350,60):return fail("Batas sinyal",429)
        x=body();target=integer(x.get("target"));typ=x.get("type");payload=x.get("payload")
        if target==g.uid or typ not in ("offer","answer","candidate") or not isinstance(payload,dict):return fail("Sinyal tidak valid")
        if typ in ("offer","answer") and (payload.get("type")!=typ or not isinstance(payload.get("sdp"),str)):return fail("SDP tidak valid")
        if typ=="candidate" and not isinstance(payload.get("candidate"),str):return fail("ICE tidak valid")
        raw=json.dumps({"type":typ,"payload":payload})
        if len(raw)>60000:return fail("Sinyal terlalu besar")
        if (typ=="offer" and g.uid>target) or (typ=="answer" and g.uid<target):return fail("Arah negosiasi tidak valid",403)
        c=db();c.execute("BEGIN IMMEDIATE");expire(c,now());row=find(c,cid);p=participant(c,cid,g.uid);q=participant(c,cid,target)
        if not row or not p or not q or p["generation"]!=x.get("generation") or q["generation"]!=x.get("target_generation"):c.commit();return fail("Peserta tidak tersedia",404)
        if c.execute("SELECT COUNT(*) FROM group_call_signals WHERE cid=? AND sender=?",(cid,g.uid)).fetchone()[0]>=1500:c.rollback();return fail("Batas sinyal panggilan",429)
        c.execute("INSERT INTO group_call_signals(cid,sender,recipient,sender_generation,recipient_generation,payload,created) VALUES(?,?,?,?,?,?,?)",(cid,g.uid,target,p["generation"],q["generation"],raw,now()));c.commit();return jsonify(ok=True)
