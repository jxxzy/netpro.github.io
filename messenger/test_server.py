"""Integration tests against real FTP sockets, auth isolation and WebRTC signalling."""
import os
import tempfile
import unittest
import hashlib
import io
import base64
from pathlib import Path
STORE=tempfile.TemporaryDirectory()
os.environ["DATA_DIR"]=STORE.name
os.environ["COOKIE_SECURE"]="0"
from messenger.server import app, FTP
H={"X-NetPro":"1"}

class DriveOAuthBackoffTest(unittest.TestCase):
    def test_invalid_grant_backoff_and_recovery(self):
        from unittest.mock import patch, Mock
        from messenger.drive_storage import DriveStorage, DriveError
        import threading
        storage=DriveStorage.__new__(DriveStorage)
        storage.lock=threading.RLock()
        storage.configured=True
        storage.client="test-client";storage.secret="test-secret";storage.refresh="test-refresh"
        storage.token=None;storage.exp=0;storage.auth_retry_at=0;storage.auth_error=None
        denied=Mock(status_code=400);denied.json.return_value={"error":"invalid_grant"}
        valid=Mock(status_code=200);valid.json.return_value={"access_token":"test-access","expires_in":3600}
        with patch("messenger.drive_storage.requests.post",side_effect=[denied,valid]) as post, patch("messenger.drive_storage.time.monotonic",return_value=100) as clock:
            for _ in range(2):
                with self.assertRaises(DriveError) as err:
                    storage.access()
                self.assertEqual(err.exception.code,"oauth_invalid_grant")
            self.assertEqual(post.call_count,1)
            clock.return_value=161
            self.assertEqual(storage.access(),"test-access")
            self.assertEqual(post.call_count,2)
            self.assertIsNone(storage.auth_error)
            self.assertEqual(storage.access(),"test-access")
            self.assertEqual(post.call_count,2)

class HealthStatusTest(unittest.TestCase):
    def test_liveness_is_not_mistaken_for_production_acceptance(self):
        client=app.test_client()
        health=client.get("/health")
        self.assertEqual(health.status_code,200)
        self.assertEqual(health.headers["Cache-Control"],"no-store")
        self.assertTrue(health.json["ok"])
        self.assertTrue(health.json["ready"])
        self.assertFalse(health.json["acceptance_ready"])
        self.assertIn("storage:not_google_drive",health.json["blockers"])
        readiness=client.get("/ready")
        self.assertEqual(readiness.status_code,503)
        self.assertEqual(readiness.headers["Cache-Control"],"no-store")
        self.assertEqual(client.get("/client/styles/mobile-responsive.css").headers["Cache-Control"],"no-store")
        self.assertFalse(readiness.json["acceptance_ready"])

class NvidiaProbeRetryTest(unittest.TestCase):
    def test_startup_probe_retries_transient_failure(self):
        from unittest.mock import patch
        from messenger import nvidia_ai
        nvidia_ai.PROBE.clear()
        nvidia_ai.PROBE.update(state="not_run",checked_at=None)
        with patch.dict(os.environ,{"NETPRO_NVIDIA_API_KEY":"test-key"}),patch.object(nvidia_ai,"complete_multi",side_effect=[(None,None,None),("OK",200,nvidia_ai.model())]) as complete,patch.object(nvidia_ai.time,"sleep") as sleep:
            nvidia_ai.probe(attempts=3,delay=0)
        self.assertEqual(nvidia_ai.PROBE["state"],"pass")
        self.assertEqual(nvidia_ai.PROBE["http"],200)
        self.assertEqual(complete.call_count,2)
        sleep.assert_called_once()

    def test_auto_mode_falls_back_after_model_rate_limit(self):
        from unittest.mock import patch
        from messenger import nvidia_ai
        with patch.object(nvidia_ai,"complete",side_effect=[(None,429),("OK",200)]) as complete:
            answer,code,used=nvidia_ai.complete_multi(
                [{"role":"user","content":"test"}],
                candidates=["provider/first","provider/second"],
            )
        self.assertEqual((answer,code),("OK",200))
        self.assertIn(used,{"provider/first","provider/second"})
        self.assertEqual(complete.call_count,2)

class LoginSecondFactorTest(unittest.TestCase):
    def test_login_second_factor_challenge(self):
        from messenger.server import conn
        from unittest.mock import patch
        registered=app.test_client().post("/api/register",json={"username":"totp_case","name":"TOTP test","password":"test-password-123"},headers=H)
        self.assertEqual(registered.status_code,200)
        uid=registered.json["user"]["id"]
        with conn() as c:
            c.execute("INSERT OR REPLACE INTO user_2fa VALUES(?,?,1,0,0)",(uid,"test-secret"))
        client=app.test_client()
        result=client.post("/api/login",json={"username":"totp_case","password":"test-password-123"},headers=H)
        self.assertEqual(result.status_code,202)
        self.assertTrue(result.json["two_factor_required"])
        self.assertEqual(client.get("/api/me").status_code,401)
        with patch("messenger.server.verify_totp_for_user",return_value=False):
            self.assertEqual(client.post("/api/login/2fa",json={"code":"123456"},headers=H).status_code,401)
        with patch("messenger.server.verify_totp_for_user",return_value=True):
            self.assertEqual(client.post("/api/login/2fa",json={"code":"123456"},headers=H).status_code,200)
        self.assertEqual(client.get("/api/me").json["user"]["id"],uid)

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
        # TURN regression: authentication, provider parsing, per-user cache and fallback.
        from unittest.mock import patch, MagicMock
        import json
        from messenger.server import _turn_cache
        self.assertEqual(app.test_client().get("/api/ice").status_code,401)
        fake={"iceServers":[{"urls":["turn:relay.example:3478","turn:relay.example:53?transport=udp"],"username":"temporary","credential":"temporary-secret"}]}
        response=MagicMock()
        response.__enter__.return_value.read.return_value=json.dumps(fake).encode()
        with patch.dict(os.environ,{"CLOUDFLARE_TURN_KEY_ID":"a"*32,"CLOUDFLARE_TURN_API_TOKEN":"test-token"}),patch("urllib.request.urlopen",return_value=response) as upstream:
            _turn_cache.clear()
            first=self.a.get("/api/ice")
            self.assertEqual(first.status_code,200)
            self.assertEqual(first.json["provider"],"cloudflare")
            self.assertEqual(first.headers["Cache-Control"],"no-store")
            self.assertEqual(first.json["iceServers"][0]["urls"],["turn:relay.example:3478"])
            self.assertEqual(self.a.get("/api/ice").json,first.json)
            self.assertEqual(upstream.call_count,1)
            self.assertEqual(self.b.get("/api/ice").status_code,200)
            self.assertEqual(upstream.call_count,2)
            _turn_cache.clear()
            upstream.side_effect=OSError("offline")
            with patch.dict(os.environ,{"TURN_URL":"","TURN_USERNAME":"","TURN_PASSWORD":""}):
                failed=self.a.get("/api/ice").json
                self.assertFalse(failed["turn"])
                self.assertEqual(failed["turn_error"],"credential_generation_failed")
                # The first successful request and failed request used two issuance slots.
                for _ in range(6):
                    self.assertEqual(self.a.get("/api/ice").status_code,200)
                limited=self.a.get("/api/ice")
                self.assertEqual(limited.status_code,429)
                self.assertEqual(limited.headers["Retry-After"],"60")
                self.assertEqual(limited.headers["Cache-Control"],"no-store")
                self.assertEqual(limited.json["turn_error"],"credential_rate_limited")
                self.assertEqual(self.b.get("/api/ice").status_code,200)

        _turn_cache.clear()
        # Production regression: an upstream auth failure is shared across users,
        # but credential details and provider credentials are not exposed.
        from urllib.error import HTTPError
        from messenger.server import _turn_auth_failures
        with patch.dict(_turn_auth_failures,{},clear=True),patch.dict(os.environ,{"CLOUDFLARE_TURN_KEY_ID":"b"*32,"CLOUDFLARE_TURN_API_TOKEN":"rejected-token","TURN_URL":"","TURN_USERNAME":"","TURN_PASSWORD":""}),patch("urllib.request.urlopen",side_effect=HTTPError("https://example.invalid",403,"Forbidden",None,None)) as upstream:
            first=self.b.get("/api/ice")
            self.assertEqual(first.status_code,200)
            self.assertFalse(first.json["turn"])
            self.assertEqual(first.json["turn_error"],"credential_generation_failed")
            self.assertIsNone(first.json["turn_detail"])
            self.assertEqual(first.headers["Cache-Control"],"no-store")
            health=self.b.get("/health")
            self.assertFalse(health.json["turn_configured"])
            self.assertEqual(health.json["turn_status"],"credential_generation_failed")
            self.assertIn("turn:credential_generation_failed",health.json["blockers"])
            self.assertEqual(self.b.get("/ready").status_code,503)
            second=self.c.get("/api/ice")
            self.assertEqual(second.json,first.json)
            self.assertEqual(upstream.call_count,1)
            with patch.dict(os.environ,{"TURN_URL":"turn:relay.example:3478","TURN_USERNAME":"static-test","TURN_PASSWORD":"static-test"}):
                self.assertEqual(self.c.get("/api/ice").json["provider"],"static")
            self.assertEqual(upstream.call_count,1)
            # A replacement token must bypass the previous configuration's backoff.
            upstream.side_effect=None
            upstream.return_value=response
            with patch.dict(os.environ,{"CLOUDFLARE_TURN_API_TOKEN":"replacement-token"}):
                self.assertEqual(self.c.get("/api/ice").json["provider"],"cloudflare")
                recovered=self.c.get("/health")
                self.assertTrue(recovered.json["turn_configured"])
                self.assertEqual(recovered.json["turn_status"],"configured")
                self.assertNotIn("turn:credential_generation_failed",recovered.json["blockers"])
            self.assertEqual(upstream.call_count,2)
        _turn_cache.clear()
        # Concurrent rate limiter stress: exactly eight grants under contention.
        from concurrent.futures import ThreadPoolExecutor
        from messenger.server import rate
        with ThreadPoolExecutor(max_workers=16) as pool:
            grants=list(pool.map(lambda _:rate("test-turn-concurrent",8,60),range(128)))
        self.assertEqual(sum(grants),8)
        self.assertTrue(rate("test-turn-independent",8,60))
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
            self.post(self.a,"calls/"+call+"/heartbeat",{})
            self.post(self.b,"calls/"+call+"/heartbeat",{})
            self.assertEqual(self.c.post("/api/calls/"+call+"/heartbeat",json={},headers=H).status_code,400)
            self.post(self.a,"signals/"+call,{"type":"offer","payload":{"type":"offer","sdp":"test"}})
            self.assertEqual(self.b.get("/api/signals/"+call).json["signals"][0]["type"],"offer")
            for _ in range(20):
                duplicate=self.post(self.a,"signals/"+call,{"type":"offer","payload":{"type":"offer","sdp":"test"}})
                self.assertTrue(duplicate["duplicate"])
            self.assertEqual(len(self.b.get("/api/signals/"+call).json["signals"]),1)
            self.assertEqual(self.b.post("/api/signals/"+call,json={"type":"offer","payload":{"type":"offer","sdp":"test"}},headers=H).status_code,403)
            self.assertEqual(self.a.post("/api/signals/"+call,json={"type":"answer","payload":{"type":"answer","sdp":"test"}},headers=H).status_code,403)

            self.assertEqual(self.c.get("/api/signals/"+call).status_code,400)
            self.post(self.b,"signals/"+call,{"type":"answer","payload":{"type":"answer","sdp":"test"}})
            self.post(self.a,"calls/"+call,{"action":"end"})
            self.assertEqual(self.a.post("/api/calls/"+call+"/heartbeat",json={},headers=H).status_code,409)
        stolen=self.a.get_cookie("np_session").value
        self.assertEqual(self.a.post("/api/profile",json={"name":"Cross origin"},headers={**H,"Origin":"https://untrusted.example"}).status_code,403)
        self.assertEqual(self.a.get("/api/me").headers["Cache-Control"],"no-store")
        self.post(self.a,"logout",{})
        replay=app.test_client()
        replay.set_cookie("np_session",stolen)
        self.assertEqual(replay.get("/api/me").status_code,401)
        self.assertEqual(replay.get("/api/ice").status_code,401)

        self.assertEqual(self.a.get("/api/me").status_code,401)
        self.post(self.a,"login",{"username":"alya","password":"test-password-123"})
        # Idempotent send; retries must not create duplicate messages.
        rid="a"*32
        first=self.post(self.a,"messages",{"peer":self.bid,"text":"Retry safe","request_id":rid})["message"]["id"]
        second=self.post(self.a,"messages",{"peer":self.bid,"text":"Retry safe","request_id":rid})["message"]["id"]
        self.assertEqual(first,second)
        self.assertEqual(self.a.post("/api/messages",json={"peer":self.cid,"text":"Conflict","request_id":rid},headers=H).status_code,409)
        # Real framed TCP and file transport instrumentation; no public raw ports.
        from messenger.server import TCP
        self.assertGreater(len(TCP.stats()["events"]),0)
        self.assertTrue(any(x["ok"] for x in TCP.stats()["events"]))
        self.assertTrue(any(x["stor_bytes"]==len(raw) and x["retr_bytes"]==len(raw) and x["ok"] for x in FTP.events))
        self.assertEqual(self.a.get("/api/admin/network").status_code,403)
        for endpoint in ("admin/users","admin/audit","admin/network"):
            self.assertEqual(self.a.get("/api/"+endpoint).status_code,403)
            self.assertEqual(app.test_client().get("/api/"+endpoint).status_code,401)
        for endpoint in ("admin/storage/verify","admin/storage/migrate","admin/storage/self-test","admin/users/"+str(self.bid)):
            self.assertEqual(self.a.post("/api/"+endpoint,json={"action":"grant_admin"},headers=H).status_code,403)

        self.assertEqual(self.a.get("/api/push/key").status_code,200)
        self.assertEqual(self.a.post("/api/push/subscribe",json={"endpoint":"https://localhost/test","keys":{}},headers=H).status_code,400)
        self.assertEqual(app.test_client().get("/api/push/key").status_code,401)
        # Photo, status, mutual contact access, read receipt, typing and bulk authorization.
        png=b"\x89PNG\r\n\x1a\n"+b"fixture"
        resp=self.a.post("/api/avatar",data={"file":(io.BytesIO(png),"avatar.png")},headers=H)
        self.assertEqual(resp.status_code,200,resp.get_json())
        self.assertEqual(self.b.get("/api/avatar/"+str(self.aid)).data,png)
        self.post(self.b,"contact",{"peer":self.aid})
        resp=self.a.post("/api/stories",data={"caption":"Status foto","file":(io.BytesIO(png),"story.png")},headers=H)
        self.assertEqual(resp.status_code,201,resp.get_json());sid=resp.json["id"]
        self.assertEqual(self.b.get("/api/stories").json["stories"][0]["id"],sid)
        self.assertEqual(self.c.get("/api/stories/"+str(sid)+"/media").status_code,404)
        self.assertEqual(self.b.get("/api/stories/"+str(sid)+"/media").data,png)
        self.post(self.b,"stories/"+str(sid)+"/view",{})
        self.assertEqual(self.a.get("/api/stories/"+str(sid)+"/viewers").json["viewers"][0]["username"],"bima")
        self.assertEqual(self.b.get("/api/stories/"+str(sid)+"/viewers").status_code,404)
        self.post(self.a,"stories/"+str(sid)+"/delete",{})
        self.assertEqual(self.b.get("/api/stories/"+str(sid)+"/media").status_code,404)
        message=self.post(self.a,"messages",{"peer":self.bid,"text":"Receipt and search"})["message"]["id"]
        self.post(self.b,"delivered",{"peer":self.aid,"id":message})
        self.assertEqual(self.a.get("/api/messages?peer="+str(self.bid)+"&q=Receipt").json["messages"][0]["receipt"],"delivered")
        self.post(self.b,"read",{"peer":self.aid,"id":message})
        self.assertEqual(self.a.get("/api/messages?peer="+str(self.bid)+"&q=Receipt").json["messages"][0]["receipt"],"read")
        self.post(self.b,"typing",{"peer":self.aid})
        self.assertTrue(self.a.get("/api/messages?peer="+str(self.bid)).json["typing"])
        self.assertEqual(self.b.post("/api/messages/bulk-delete",json={"peer":self.aid,"ids":[message],"everyone":True},headers=H).status_code,403)
        self.post(self.a,"messages/bulk-delete",{"peer":self.bid,"ids":[message],"everyone":True})
        self.assertEqual(self.b.get("/api/messages?peer="+str(self.aid)+"&q=Receipt").json["messages"],[])
        self.assertEqual(self.a.get("/api/messages?peer=99999999999999999999999").status_code,400)
        self.assertEqual(self.a.post("/api/messages",json={"peer":True,"text":"Bad ID"},headers=H).status_code,400)
        # Shared account LMS state; no cross-account data, optimistic revisions.
        self.assertEqual(app.test_client().get("/api/lms/state").status_code,401)
        self.assertEqual(self.post(self.a,"lms/state",{"uid":self.aid,"key":"netpro.done","value":[0,2],"revision":0})["revision"],1)
        self.assertEqual(self.a.get("/api/lms/summary").json["done"],2)
        self.assertEqual(self.b.get("/api/lms/state").json["items"],{})
        self.assertEqual(self.a.post("/api/lms/state",json={"uid":self.bid,"key":"netpro.done","value":[1],"revision":0},headers=H).status_code,409)
        self.assertEqual(self.a.post("/api/lms/state",json={"uid":self.aid,"key":"netpro.done","value":[1],"revision":0},headers=H).status_code,409)
        self.assertEqual(self.a.post("/api/lms/state",json={"uid":self.aid,"key":"password","value":"x","revision":0},headers=H).status_code,400)
        self.assertEqual(self.a.post("/api/lms/announcements",json={"title":"Test","content":"Test","kind":"assignment"},headers=H).status_code,403)
        # Group is distinct from direct chat; no global admin bypass.
        gid=self.post(self.a,"groups",{"name":"NetPro Study","members":[self.bid]})["id"]
        prefix="groups/"+str(gid)
        self.assertEqual(self.c.get("/api/"+prefix).status_code,404)
        self.assertEqual(self.c.get("/api/"+prefix+"/messages").status_code,404)
        mid=self.post(self.a,prefix+"/messages",{"text":"Private group hello"})["id"]
        self.assertEqual(self.b.get("/api/"+prefix+"/messages").json["messages"][0]["text"],"Private group hello")
        self.assertEqual(self.c.post("/api/"+prefix+"/messages",json={"text":"not allowed"},headers=H).status_code,404)
        self.assertEqual(self.b.post("/api/"+prefix+"/manage",json={"action":"add","uid":self.cid},headers=H).status_code,403)
        self.post(self.b,prefix+"/messages/"+str(mid)+"/reaction",{"emoji":"👍"})
        self.post(self.b,prefix+"/messages",{"text":"Reply in group","reply":mid})
        self.post(self.b,prefix+"/read",{"id":mid})
        raw_group=b"group attachment bytes"
        file_resp=self.a.post("/api/"+prefix+"/messages",data={"file":(io.BytesIO(raw_group),"group.txt")},headers=H)
        self.assertEqual(file_resp.status_code,201,file_resp.get_json())
        file_mid=file_resp.json["id"]
        self.assertEqual(self.b.get("/api/"+prefix+"/file/"+str(file_mid)).data,raw_group)
        self.assertEqual(self.c.get("/api/"+prefix+"/file/"+str(file_mid)).status_code,404)
        self.post(self.a,prefix+"/manage",{"action":"add","uid":self.cid})
        self.assertEqual(self.c.get("/api/"+prefix+"/messages").json["messages"],[])
        self.assertEqual(self.c.get("/api/"+prefix+"/file/"+str(file_mid)).status_code,404)
        new=self.post(self.a,prefix+"/messages",{"text":"Welcome"})["id"]
        self.assertEqual(self.c.get("/api/"+prefix+"/messages").json["messages"][0]["id"],new)
        self.post(self.a,prefix+"/manage",{"action":"promote","uid":self.bid})
        self.post(self.b,prefix+"/manage",{"action":"remove","uid":self.cid})
        self.assertEqual(self.c.get("/api/"+prefix+"/messages").status_code,404)
        self.assertEqual(self.b.post("/api/"+prefix+"/manage",json={"action":"remove","uid":self.aid},headers=H).status_code,403)
        # Group call signaling and membership are separate from private calls.
        gc=self.post(self.a,prefix+"/call",{"kind":"video"})["call"];cid=gc["id"];path="group-calls/"+cid
        self.assertEqual(self.c.post("/api/"+path+"/join",json={},headers=H).status_code,404)
        joined=self.post(self.b,path+"/join",{})["call"]
        gen={u["id"]:u["generation"] for u in joined["participants"]}
        self.assertEqual(self.a.post("/api/calls",json={"peer":self.bid,"kind":"audio"},headers=H).status_code,409)
        self.post(self.a,path+"/signal",{"target":self.bid,"generation":gen[self.aid],"target_generation":gen[self.bid],"type":"offer","payload":{"type":"offer","sdp":"test"}})
        self.assertEqual(self.post(self.b,path+"/poll",{"generation":gen[self.bid],"after":0})["signals"][0]["type"],"offer")
        self.assertEqual(self.c.post("/api/"+path+"/poll",json={"generation":"bad","after":0},headers=H).status_code,404)
        self.post(self.b,path+"/leave",{"generation":gen[self.bid]})
        self.post(self.a,path+"/leave",{"generation":gen[self.aid]})
        self.assertEqual(self.a.get("/api/group-calls").json["calls"],[])
        self.post(self.a,prefix+"/delete",{"ids":[file_mid],"everyone":True})
        self.assertEqual(self.b.get("/api/"+prefix+"/file/"+str(file_mid)).status_code,404)
        # All three attachment types are counted, not just DM.
        from messenger.server import conn,legacy_count,migrate_attachment,DRIVE
        from unittest.mock import patch
        with conn() as c:initial=legacy_count(c)
        self.assertGreater(initial,0)
        with patch.object(DRIVE,"put",side_effect=RuntimeError("test outage")):
            with self.assertRaises(RuntimeError):migrate_attachment()
        with conn() as c:self.assertEqual(legacy_count(c),initial)

        from unittest.mock import patch,Mock
        self.assertEqual(app.test_client().get("/api/ai/status").status_code,401)
        with patch.dict(os.environ,{"NETPRO_NVIDIA_API_KEY":""}):
            self.assertFalse(self.a.get("/api/ai/status").json["configured"])
            self.assertEqual(self.a.post("/api/ai/chat",json={"prompt":"Apa TCP?"},headers=H).status_code,503)
        response=Mock();response.status_code=200;response.json.return_value={"choices":[{"message":{"content":"TCP merupakan protokol transport."}}]}
        # Legacy releases counted failed provider attempts. A full legacy row must
        # not block a first request after the success-only ledger migration.
        from messenger.nvidia_ai import daily_limit
        from messenger.server import now
        with conn() as c:
            c.execute("INSERT OR REPLACE INTO nvidia_usage(day,uid,count) VALUES(?,?,?)",(now()//86400,self.aid,daily_limit()))
        with patch.dict(os.environ,{"NETPRO_NVIDIA_API_KEY":"test-only"}),patch("messenger.nvidia_ai.requests.post",return_value=response) as mocked:
            self.assertIn("TCP",self.post(self.a,"ai/chat",{"prompt":"Apa TCP?","topic":"pertemuan-01"})["answer"])
            self.assertEqual(mocked.call_args.args[0],"https://integrate.api.nvidia.com/v1/chat/completions")
            self.assertEqual(len(mocked.call_args.kwargs["json"]["messages"]),2)
            self.assertIn("asisten AI umum",mocked.call_args.kwargs["json"]["messages"][0]["content"])
            self.assertIn("tidak dibatasi pada NetPro",mocked.call_args.kwargs["json"]["messages"][0]["content"])
            self.assertEqual(self.a.post("/api/ai/chat",json={"prompt":"TCP"},headers=H).status_code,200)
            self.assertTrue(self.post(self.a,"ai/chat",{"prompt":"TCP socket","consent":True})["sources"])
            self.assertTrue(self.a.get("/api/ai/status").json["ready"])
            for kind,mime,raw,part_type in (("image","image/png",b"\x89PNG\r\n\x1a\nimage","image_url"),("audio","audio/wav",b"RIFFaudio","audio_url"),("video","video/mp4",b"\x00\x00\x00\x18ftypmp42video","video_url")):
                encoded=base64.b64encode(raw).decode("ascii")
                result=self.post(self.a,"ai/chat",{"prompt":"Jelaskan media ini","consent":True,"media":{"kind":kind,"mime":mime,"data":"data:"+mime+";base64,"+encoded}})
                self.assertEqual(result["media"],kind)
                parts=mocked.call_args.kwargs["json"]["messages"][1]["content"]
                self.assertEqual(parts[1]["type"],part_type)
                self.assertTrue(parts[1][part_type]["url"].startswith("data:"+mime+";base64,"))
            from messenger.nvidia_ai import probe,PROBE
            probe();self.assertEqual(PROBE["state"],"pass")
            self.assertNotIn("Halo Bima",str(mocked.call_args.kwargs["json"]))
            self.assertEqual(self.a.post("/api/ai/chat",json={"prompt":"X","topic":"../private","consent":True},headers=H).status_code,400)
        # Role migration, self dashboard, one-time owner claim and strict RBAC.
        os.environ["NETPRO_SETUP_TOKEN"]="test-only-setup-secret-long-enough-1234"
        self.assertEqual(self.a.get("/api/me").json["user"]["role"],"user")
        self.assertEqual(self.a.get("/api/admin/users").status_code,403)
        self.assertNotIn("moderation",self.b.get("/api/dashboard").json)
        self.assertEqual(self.a.post("/api/setup-superadmin",json={"token":"wrong"},headers=H).status_code,403)
        self.assertEqual(self.post(self.a,"setup-superadmin",{"token":os.environ["NETPRO_SETUP_TOKEN"]})["user"]["role"],"superadmin")
        self.assertEqual(self.b.post("/api/setup-superadmin",json={"token":os.environ["NETPRO_SETUP_TOKEN"]},headers=H).status_code,409)
        self.assertIn("system",self.a.get("/api/dashboard").json)
        self.assertTrue(self.a.get("/api/admin/network").json["tcp"]["online"])
        self.assertEqual(self.a.post("/api/admin/storage/verify",json={},headers=H).status_code,503)
        from unittest.mock import patch, Mock
        from messenger.server import DRIVE
        from messenger.drive_storage import DriveError
        self.assertEqual(DRIVE.status()["reason"],"not_configured")
        folder=Mock();folder.json.return_value={"mimeType":"application/vnd.google-apps.folder","capabilities":{"canAddChildren":True}}
        permissions=Mock();permissions.json.return_value={"permissions":[{"type":"anyone","role":"writer"}]}
        with patch.object(DRIVE,"request",side_effect=[folder,permissions]):
            with self.assertRaises(DriveError):DRIVE.validate_folder(force=True)
        self.assertEqual(DRIVE.status()["reason"],"folder_not_private")
        permissions.json.return_value={"permissions":[{"type":"user","role":"owner"},{"type":"user","role":"writer"}]}
        with patch.object(DRIVE,"request",side_effect=[folder,permissions]):
            with self.assertRaises(DriveError):DRIVE.validate_folder(force=True)
        self.assertEqual(DRIVE.status()["reason"],"folder_not_private")
        permissions.json.return_value={"permissions":[{"type":"user","role":"owner"}]}
        with patch.object(DRIVE,"request",side_effect=[folder,permissions]):
            DRIVE.validate_folder(force=True)
        self.assertEqual(DRIVE.status()["reason"],"verified")
        self.assertEqual(DRIVE.status()["probe"]["state"],"not_run")
        DRIVE.verified=False;DRIVE.reason="not_configured"

        self.post(self.a,"admin/users/"+str(self.bid),{"action":"grant_admin"})
        self.assertEqual(self.b.get("/api/me").json["user"]["role"],"admin")
        self.assertIn("moderation",self.b.get("/api/dashboard").json)
        self.assertNotIn("system",self.b.get("/api/dashboard").json)
        self.assertEqual(self.b.post("/api/admin/users/"+str(self.cid),json={"action":"grant_admin"},headers=H).status_code,403)
        self.assertEqual(self.b.post("/api/admin/users/"+str(self.aid),json={"action":"suspend"},headers=H).status_code,403)
        self.assertEqual(self.c.get("/api/admin/audit").status_code,403)
        self.post(self.b,"admin/users/"+str(self.cid),{"action":"suspend"})
        self.assertEqual(self.c.get("/api/me").status_code,401)
        self.assertEqual(self.c.post("/api/login",json={"username":"citra","password":"test-password-123"},headers=H).status_code,403)
        self.assertEqual(self.a.post("/api/messages",json={"peer":self.cid,"text":"Blocked"},headers=H).status_code,400)
        self.post(self.b,"admin/users/"+str(self.cid),{"action":"activate"})
        self.post(self.c,"login",{"username":"citra","password":"test-password-123"})
        self.assertEqual(self.c.get("/api/me").json["user"]["role"],"user")
        self.assertEqual(len(self.b.get("/api/admin/audit").json["events"]),2)
        self.assertGreaterEqual(len(self.a.get("/api/admin/audit").json["events"]),4)
        self.assertNotIn("password",self.a.get("/api/admin/users").json["users"][0])
        self.post(self.a,"admin/users/"+str(self.bid),{"action":"revoke_admin"})
        self.assertEqual(self.b.get("/api/admin/users").status_code,403)
        self.assertEqual(self.c.get("/api/messages?peer="+str(self.aid)).json["messages"],[])
        # Test one-time deployment provisioning after completing the role-claim fixtures.
        from messenger import server
        from werkzeug.security import generate_password_hash
        keys=["NETPRO_OWNER_USERNAME","NETPRO_OWNER_PASSWORD_HASH","NETPRO_ADMIN_USERNAME","NETPRO_ADMIN_PASSWORD_HASH"]
        saved={k:os.environ.get(k) for k in keys}
        try:
            os.environ.update(dict(zip(keys,["owner_test",generate_password_hash("test-owner-password"),"admin_test",generate_password_hash("test-admin-password")])))
            self.assertEqual(server.provision_accounts(),"another_owner_exists")
            with server.conn() as c:
                c.execute("UPDATE users SET role='user' WHERE role='superadmin'")
            self.assertEqual(server.provision_accounts(),"created")
            self.assertEqual(server.provision_accounts(),"already_provisioned")
            owner=app.test_client();admin=app.test_client()
            self.assertEqual(self.post(owner,"login",{"username":"owner_test","password":"test-owner-password"})["user"]["role"],"superadmin")
            # Encrypted backup, RBAC, reauthentication and non-destructive offline restore.
            from messenger.backup import restore
            from cryptography.exceptions import InvalidTag
            phrase="fixture-backup-passphrase-123"
            self.post(admin,"login",{"username":"admin_test","password":"test-admin-password"})
            self.assertEqual(admin.post("/api/admin/backup/export",json={"password":"test-admin-password","passphrase":phrase},headers=H).status_code,403)
            self.assertEqual(owner.post("/api/admin/backup/export",json={"password":"wrong-password","passphrase":phrase},headers=H).status_code,403)
            exported=owner.post("/api/admin/backup/export",json={"password":"test-owner-password","passphrase":phrase},headers=H)
            self.assertEqual(exported.status_code,200)
            with tempfile.TemporaryDirectory() as folder:
                import sqlite3
                from pathlib import Path
                enc=Path(folder)/"backup.npb";enc.write_bytes(exported.data);exported.close()
                self.assertTrue(enc.read_bytes().startswith(b"NETPRODB1"))
                dest=Path(folder)/"restored.sqlite3"
                with self.assertRaises(InvalidTag):restore(enc,dest,"incorrect-passphrase-123")
                self.assertFalse(dest.exists())
                restore(enc,dest,phrase)
                with sqlite3.connect(dest) as restored:
                    self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0],"ok")
                    self.assertEqual(restored.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],0)
                    self.assertEqual(restored.execute("SELECT role FROM users WHERE username='owner_test'").fetchone()[0],"superadmin")
                with self.assertRaises(FileExistsError):restore(enc,dest,phrase)
            self.assertEqual(owner.get("/api/me").status_code,200)

            self.assertEqual(self.post(admin,"login",{"username":"admin_test","password":"test-admin-password"})["user"]["role"],"admin")
            aid=admin.get("/api/me").json["user"]["id"]
            self.post(owner,"admin/users/"+str(aid),{"action":"revoke_admin"})
            self.assertEqual(server.provision_accounts(),"already_provisioned")
            self.assertEqual(admin.get("/api/me").json["user"]["role"],"user")
            self.post(owner,"password",{"current":"test-owner-password","password":"replacement-password-123"})
            self.assertEqual(app.test_client().post("/api/login",json={"username":"owner_test","password":"test-owner-password"},headers=H).status_code,401)
            self.assertEqual(self.post(app.test_client(),"login",{"username":"owner_test","password":"replacement-password-123"})["user"]["role"],"superadmin")
        finally:
            for k,v in saved.items():
                if v is None: os.environ.pop(k,None)
                else: os.environ[k]=v
if __name__=="__main__": unittest.main()

