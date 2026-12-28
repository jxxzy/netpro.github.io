"""Opt-in Web Push, generic notifications and bounded provider-only requests."""
import base64,json,os,queue,threading,time
from urllib.parse import urlsplit
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import webpush,WebPushException
import requests
from flask import request,jsonify,g,send_file

def b64u(raw):return base64.urlsafe_b64encode(raw).decode().rstrip("=")
def decode(s):return base64.urlsafe_b64decode(s+"="*((4-len(s)%4)%4))
def endpoint_ok(endpoint):
    try:
        if not isinstance(endpoint,str) or len(endpoint)>2048:return False
        p=urlsplit(endpoint);host=p.hostname or ""
        return p.scheme=="https" and p.port in (None,443) and not p.username and not p.password and not p.fragment and bool(p.path) and (host in {"fcm.googleapis.com","updates.push.services.mozilla.com","web.push.apple.com"} or host.endswith(".push.apple.com"))
    except ValueError:return False
def valid_subscription(x):
    if not isinstance(x,dict) or not endpoint_ok(x.get("endpoint")) or not isinstance(x.get("keys"),dict):return False
    try:
        a=x["keys"]["auth"];p=x["keys"]["p256dh"]
        if not isinstance(a,str) or not isinstance(p,str) or len(a)>30 or len(p)>100:return False
        return len(decode(a))==16 and len(decode(p))==65 and decode(p)[0]==4
    except Exception:return False
class NoRedirect(requests.Session):
    def request(self,*a,**kw):
        kw["allow_redirects"]=False;return super().request(*a,**kw)
class Push:
    def __init__(self,app,conn,db,auth,body,fail,token_hash,now,DATA,rate):
        self.conn=conn;self.path=Path(DATA)/"vapid.pem"
        if not self.path.exists():
            key=ec.generate_private_key(ec.SECP256R1())
            raw=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
            fd=os.open(self.path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"wb") as out:out.write(raw)
        key=serialization.load_pem_private_key(self.path.read_bytes(),password=None)
        self.public=b64u(key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint))
        with conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS push_subscriptions(endpoint TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),session TEXT NOT NULL,subscription TEXT NOT NULL,created INTEGER NOT NULL)")
            c.execute("CREATE INDEX IF NOT EXISTS push_user ON push_subscriptions(user_id)")
        self.queue=queue.Queue(maxsize=128)
        threading.Thread(target=self.run,daemon=True).start()
        @app.get("/sw.js")
        def sw():return send_file(app.root_path+"/sw.js",mimetype="text/javascript",max_age=0)
        @app.get("/manifest.webmanifest")
        def manifest():return send_file(app.root_path+"/manifest.webmanifest",mimetype="application/manifest+json")
        @app.get("/icon.svg")
        def icon():return send_file(app.root_path+"/icon.svg",mimetype="image/svg+xml")
        @app.get("/api/push/key")
        @auth
        def public_key():return jsonify(key=self.public)
        @app.post("/api/push/subscribe")
        @auth
        def subscribe():
            if not rate("push:"+str(g.uid),12,60):return fail("Batas subscription",429)
            x=body()
            if not valid_subscription(x):return fail("Subscription tidak valid")
            c=db();c.execute("DELETE FROM push_subscriptions WHERE session NOT IN(SELECT token FROM sessions WHERE expires>?)",(now(),))
            if c.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id=? AND endpoint!=?",(g.uid,x["endpoint"])).fetchone()[0]>=8:return fail("Maksimum 8 perangkat",409)
            payload={"endpoint":x["endpoint"],"keys":{"auth":x["keys"]["auth"],"p256dh":x["keys"]["p256dh"]}}
            c.execute("INSERT INTO push_subscriptions VALUES(?,?,?,?,?) ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id,session=excluded.session,subscription=excluded.subscription,created=excluded.created",
                (x["endpoint"],g.uid,token_hash(request.cookies["np_session"]),json.dumps(payload),now()));c.commit()
            return jsonify(ok=True)
        @app.post("/api/push/unsubscribe")
        @auth
        def unsubscribe():
            endpoint=body().get("endpoint")
            if isinstance(endpoint,str):db().execute("DELETE FROM push_subscriptions WHERE endpoint=? AND user_id=?",(endpoint,g.uid));db().commit()
            return jsonify(ok=True)
        @app.post("/api/push/test")
        @auth
        def test():
            if not rate("push-test:"+str(g.uid),3,60):return fail("Batas tes push",429)
            self.notify(g.uid,"test");return jsonify(queued=True)
    def notify(self,uid,kind):
        try:self.queue.put_nowait((uid,kind))
        except queue.Full:pass
    def run(self):
        while True:
            uid,kind=self.queue.get()
            try:
                with self.conn() as c:
                    rows=c.execute("""SELECT p.endpoint,p.subscription FROM push_subscriptions p JOIN sessions s ON s.token=p.session AND s.user_id=p.user_id JOIN users u ON u.id=p.user_id
                        WHERE p.user_id=? AND s.expires>? AND u.suspended=0 LIMIT 8""",(uid,int(time.time()))).fetchall()
                for row in rows:
                    if not endpoint_ok(row["endpoint"]):continue
                    try:
                        with NoRedirect() as session:
                            webpush(subscription_info=json.loads(row["subscription"]),data=json.dumps({"type":kind}),vapid_private_key=str(self.path),vapid_claims={"sub":"https://netpro-messenger-1798436164.indonesiacentral.cloudapp.azure.com/"},ttl=60 if kind=="call" else 3600,timeout=5,requests_session=session)
                    except WebPushException as e:
                        if e.response is not None and e.response.status_code in (404,410):
                            with self.conn() as c:c.execute("DELETE FROM push_subscriptions WHERE endpoint=?",(row["endpoint"],))
                    except Exception:pass
            except Exception:pass
            finally:self.queue.task_done()
