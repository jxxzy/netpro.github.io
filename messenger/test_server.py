"""Integration tests against real FTP sockets, auth isolation and WebRTC signalling."""
import os
import tempfile
import unittest
import hashlib
import io
from pathlib import Path
STORE=tempfile.TemporaryDirectory()
os.environ["DATA_DIR"]=STORE.name
os.environ["COOKIE_SECURE"]="0"
from messenger.server import app, FTP
H={"X-NetPro":"1"}

class MessengerTest(unittest.TestCase):
    def setUp(self):
        self.a=app.test_client()
        self.b=app.test_client()
        self.c=app.test_client()
        for cli,username in ((self.a,"alya"),(self.b,"bima"),(self.c,"citra")):
            r=cli.post("/api/register",json={"username":username,"name":username.title(),"password":"test-password-123"},headers=H)
            self.assertEqual(r.status_code,200,r.get_json())
            if cli is self.a: self.aid=r.json["user"]["id"]
            elif cli is self.b: self.bid=r.json["user"]["id"]
            else: self.cid=r.json["user"]["id"]
    def post(self,cli,path,payload):
        r=cli.post("/api/"+path,json=payload,headers=H)
        self.assertLess(r.status_code,300,r.get_json())
        return r.json
    def test_all(self):
        self.assertTrue(FTP.ready)
        self.assertEqual(app.test_client().get("/api/me").status_code,401)
        self.assertEqual(self.a.post("/api/profile",json={"name":"X"}).status_code,403)
        self.post(self.a,"profile",{"name":"Alya Baru","bio":"NetPro"})
        self.post(self.a,"status",{"status":"Belajar FTP"})
        self.assertEqual(self.b.get("/api/search?q=aly").json["users"][0]["status"],"Belajar FTP")
        self.post(self.a,"contact",{"peer":self.bid})
        self.assertEqual(self.a.get("/api/contacts").json["contacts"][0]["id"],self.bid)
        m=self.post(self.a,"messages",{"peer":self.bid,"text":"Halo Bima 😀"})["message"]["id"]
        self.assertEqual(self.b.get("/api/messages?peer="+str(self.aid)).json["messages"][0]["text"],"Halo Bima 😀")
        self.assertEqual(self.c.get("/api/messages?peer="+str(self.aid)).json["messages"],[])
        self.post(self.b,"messages",{"peer":self.aid,"text":"Reply","reply":m})
        self.post(self.b,"reaction/"+str(m),{"emoji":"👍"})
        self.post(self.a,"messages",{"peer":self.bid,"contact":self.cid})
        raw=b"NetPro FTP\x00\xff"*10000
        for name,contents in [("audio.mp3",raw),("video.mp4",raw),("empty.txt",b"")]:
            resp=self.a.post("/api/messages",data={"peer":str(self.bid),"file":(io.BytesIO(contents),name)},headers=H)
            self.assertEqual(resp.status_code,201,resp.get_json());item=resp.json["message"]
            self.assertEqual(item["digest"],hashlib.sha256(contents).hexdigest())
            download=self.b.get("/api/file/"+str(item["id"]))
            self.assertEqual(download.data,contents)
            self.assertEqual(self.c.get("/api/file/"+str(item["id"])).status_code,400)
        once=self.post(self.a,"messages",{"peer":self.bid,"text":"Rahasia","once":True})["message"]["id"]
        self.assertEqual(self.a.post("/api/open/"+str(once),json={},headers=H).status_code,410)
        self.assertEqual(self.post(self.b,"open/"+str(once),{})["text"],"Rahasia")
        self.assertEqual(self.b.post("/api/open/"+str(once),json={},headers=H).status_code,410)
        self.assertEqual(self.b.post("/api/delete/"+str(m),json={"everyone":True},headers=H).status_code,403)
        self.post(self.a,"delete/"+str(m),{"everyone":True})
        for kind in ("audio","video"):
            call=self.post(self.a,"calls",{"peer":self.bid,"kind":kind})["call"]["id"]
            self.post(self.b,"calls/"+call,{"action":"accept"})
            self.post(self.a,"signals/"+call,{"type":"offer","payload":{"type":"offer","sdp":"test"}})
            self.assertEqual(self.b.get("/api/signals/"+call).json["signals"][0]["type"],"offer")
            self.assertEqual(self.c.get("/api/signals/"+call).status_code,400)
            self.post(self.b,"signals/"+call,{"type":"answer","payload":{"type":"answer","sdp":"test"}})
            self.post(self.a,"calls/"+call,{"action":"end"})
        self.post(self.a,"logout",{})
        self.assertEqual(self.a.get("/api/me").status_code,401)
        self.post(self.a,"login",{"username":"alya","password":"test-password-123"})
if __name__=="__main__": unittest.main()
