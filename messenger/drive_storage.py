"""Google Drive storage with explicit private-folder gate and verified object writes."""
import hashlib, json, os, threading, time, uuid
from urllib.parse import quote
import requests
from .groups import SCHEMA as GROUP_SCHEMA

class DriveError(RuntimeError):
    def __init__(self,message,code="drive_error"):
        super().__init__(message);self.code=code

class DriveStorage:
    def __init__(self,conn):
        self.conn=conn;self.lock=threading.RLock();self.token=None;self.exp=0;self.checked=0;self.auth_retry_at=0;self.auth_error=None
        self.folder=os.environ.get("NETPRO_DRIVE_FOLDER_ID","")
        self.client=os.environ.get("NETPRO_DRIVE_CLIENT_ID","")
        self.secret=os.environ.get("NETPRO_DRIVE_CLIENT_SECRET","")
        self.refresh=os.environ.get("NETPRO_DRIVE_REFRESH_TOKEN","")
        # Azure Files is the production persistence layer after the Azure migration.
        # Keep Google Drive as an optional legacy provider without attempting OAuth when Azure Files is selected.
        self.azure_files=os.environ.get("NETPRO_STORAGE_MODE","").strip().lower()=="azure_files"
        self.configured=bool(self.folder and self.client and self.secret and self.refresh) and not self.azure_files
        self.verified=self.azure_files
        self.reason="verified" if self.azure_files else ("checking" if self.configured else "not_configured")
        self.last_report=None
        self.probe={"state":"pass","checked_at":int(time.time()),"provider":"azure_files"} if self.azure_files else {"state":"not_run","checked_at":None}
        self.probe_lock=threading.Lock()
        with conn() as c:
            cols={r["name"] for r in c.execute("PRAGMA table_info(messages)")}
            if "drive_id" not in cols:c.execute("ALTER TABLE messages ADD COLUMN drive_id TEXT")
            if "file_size" not in cols:c.execute("ALTER TABLE messages ADD COLUMN file_size INTEGER")
            if "request_id" not in cols:c.execute("ALTER TABLE messages ADD COLUMN request_id TEXT")
            c.execute("UPDATE messages SET file_size=length(data) WHERE data IS NOT NULL AND file_size IS NULL")
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS msg_request ON messages(sender,request_id) WHERE request_id IS NOT NULL")
            c.execute("CREATE TABLE IF NOT EXISTS drive_cleanup(id TEXT PRIMARY KEY,created INTEGER NOT NULL)")
            c.executescript("""
                CREATE TABLE IF NOT EXISTS profile_media(id INTEGER PRIMARY KEY AUTOINCREMENT,owner INTEGER NOT NULL REFERENCES users(id),
                    kind TEXT NOT NULL CHECK(kind IN ('avatar','story')),caption TEXT NOT NULL,mime TEXT NOT NULL,data BLOB,drive_id TEXT,
                    size INTEGER NOT NULL,digest TEXT NOT NULL,created INTEGER NOT NULL);
                CREATE UNIQUE INDEX IF NOT EXISTS avatar_owner ON profile_media(owner) WHERE kind='avatar';
                CREATE INDEX IF NOT EXISTS story_owner ON profile_media(kind,owner,created);
                CREATE TABLE IF NOT EXISTS story_views(story INTEGER REFERENCES profile_media(id) ON DELETE CASCADE,viewer INTEGER REFERENCES users(id),viewed INTEGER NOT NULL,PRIMARY KEY(story,viewer));
                CREATE TABLE IF NOT EXISTS deliveries(user INTEGER REFERENCES users(id),peer INTEGER REFERENCES users(id),last_id INTEGER NOT NULL,PRIMARY KEY(user,peer));
                CREATE TABLE IF NOT EXISTS typing(user INTEGER REFERENCES users(id),peer INTEGER REFERENCES users(id),until INTEGER NOT NULL,PRIMARY KEY(user,peer));
                CREATE TRIGGER IF NOT EXISTS media_delete_cleanup AFTER DELETE ON profile_media WHEN OLD.drive_id IS NOT NULL
                    BEGIN INSERT OR IGNORE INTO drive_cleanup VALUES(OLD.drive_id,strftime('%s','now'));END;
            """)
            c.executescript(GROUP_SCHEMA)
            cols={r["name"] for r in c.execute("PRAGMA table_info(calls)")}
            if "end_reason" not in cols:c.execute("ALTER TABLE calls ADD COLUMN end_reason TEXT NOT NULL DEFAULT ''")
            if "accepted_at" not in cols:c.execute("ALTER TABLE calls ADD COLUMN accepted_at INTEGER NOT NULL DEFAULT 0")
            c.execute("CREATE TABLE IF NOT EXISTS call_presence(cid TEXT REFERENCES calls(id),uid INTEGER REFERENCES users(id),seen INTEGER NOT NULL,PRIMARY KEY(cid,uid))")
            c.execute("CREATE INDEX IF NOT EXISTS signals_call_order ON signals(call,id)")
            c.execute("""CREATE TRIGGER IF NOT EXISTS drive_cleanup_on_update AFTER UPDATE OF drive_id ON messages
                WHEN OLD.drive_id IS NOT NULL AND NEW.drive_id IS NULL
                BEGIN INSERT OR IGNORE INTO drive_cleanup VALUES(OLD.drive_id,strftime('%s','now')); END""")
        if self.configured:threading.Thread(target=self.worker,daemon=True).start()
    def access(self):
        if not self.configured:raise DriveError("OAuth Google Drive belum dikonfigurasi","not_configured")
        with self.lock:
            if self.token and self.exp>time.time()+60:return self.token
            if self.auth_error and time.monotonic()<self.auth_retry_at:
                raise DriveError("OAuth Google Drive gagal: "+self.auth_error[6:],self.auth_error)
            try:
                res=requests.post("https://oauth2.googleapis.com/token",data={"client_id":self.client,"client_secret":self.secret,"refresh_token":self.refresh,"grant_type":"refresh_token"},timeout=15,allow_redirects=False)
                if res.status_code!=200:
                    try:kind=res.json().get("error")
                    except ValueError:kind=None
                    safe=kind if kind in ("invalid_grant","invalid_client","unauthorized_client","invalid_scope","access_denied") else "http_"+str(res.status_code)
                    if safe in ("invalid_grant","invalid_client","unauthorized_client","invalid_scope","access_denied"):
                        # Fail closed while avoiding repeated invalid refreshes from worker and requests.
                        self.auth_error="oauth_"+safe;self.auth_retry_at=time.monotonic()+60
                    raise DriveError("OAuth Google Drive gagal: "+safe,"oauth_"+safe)
                j=res.json();self.token=j["access_token"];self.exp=time.time()+int(j.get("expires_in",3600));self.auth_error=None;self.auth_retry_at=0;return self.token
            except (requests.RequestException,ValueError,KeyError):raise DriveError("OAuth Google Drive tidak tersedia","oauth_unavailable") from None
    def request(self,method,path,**kw):
        headers=kw.pop("headers",{});headers["Authorization"]="Bearer "+self.access()
        try:r=requests.request(method,path,headers=headers,timeout=(10,40),allow_redirects=False,**kw)
        except requests.RequestException:raise DriveError("Koneksi Google Drive gagal","network_error") from None
        if r.status_code==401:
            with self.lock:self.token=None;self.exp=0
        if not 200<=r.status_code<300:
            if method=="DELETE" and r.status_code==404:return r
            # Never log Google's raw response, URL, account details or OAuth credentials.
            kind=None
            try:
                error=r.json().get("error",{})
                values=[x.get("reason") for x in error.get("errors",[]) if isinstance(x,dict)]
                values.extend(x.get("reason") for x in error.get("details",[]) if isinstance(x,dict))
                allowed={"accessNotConfigured","SERVICE_DISABLED","insufficientPermissions","insufficientFilePermissions","notFound","forbidden","rateLimitExceeded","userRateLimitExceeded","storageQuotaExceeded","ACCESS_TOKEN_SCOPE_INSUFFICIENT","PERMISSION_DENIED"}
                kind=next((v for v in values if v in allowed),None)
            except (ValueError,AttributeError,TypeError):pass
            stage="permissions" if path.endswith("/permissions") else "folder" if path.endswith("/"+quote(self.folder,safe="")) else "object"
            code=stage+"_http_"+str(r.status_code)+("_"+kind if kind else "")
            raise DriveError("Google Drive: "+code,code)
        return r
    def report(self,reason):
        self.reason=reason
        if self.last_report!=reason:
            self.last_report=reason
            print("NETPRO drive verification: "+reason,flush=True)
    def validate_folder(self,force=False):
        with self.lock:
            try:
                self._validate_folder(force)
                self.report("verified")
            except DriveError as exc:
                self.verified=False;self.report(exc.code);raise
            except Exception:
                self.verified=False;self.report("unexpected_response")
                raise DriveError("Respons verifikasi Google Drive tidak valid","unexpected_response") from None
    def _validate_folder(self,force=False):
        with self.lock:
            if not force and self.verified and time.monotonic()-self.checked<30:return
            self.verified=False
            endpoint="https://www.googleapis.com/drive/v3/files/"+quote(self.folder,safe="")
            info=self.request("GET",endpoint,params={"fields":"id,mimeType,trashed,capabilities(canAddChildren)","supportsAllDrives":"true"}).json()
            if info.get("mimeType")!="application/vnd.google-apps.folder" or info.get("trashed") or not info.get("capabilities",{}).get("canAddChildren"):raise DriveError("Folder Drive tidak dapat ditulis","folder_not_writable")
            token=None;owner=False
            for _ in range(100):
                args={"fields":"nextPageToken,permissions(type,role,deleted)","supportsAllDrives":"true","pageSize":100}
                if token:args["pageToken"]=token
                j=self.request("GET",endpoint+"/permissions",params=args).json()
                for perm in j.get("permissions",[]):
                    if perm.get("deleted"):continue
                    if perm.get("type")!="user" or perm.get("role")!="owner":raise DriveError("Folder harus Restricted dan hanya memiliki izin pemilik","folder_not_private")
                    owner=True
                token=j.get("nextPageToken")
                if not token:break
            if token or not owner:raise DriveError("Privasi folder tidak terverifikasi","folder_privacy_unverified")
            self.verified=True;self.checked=time.monotonic()
    def put(self,raw):
        self.validate_folder(force=True)
        # Use opaque names; never publish any public permission or direct Drive URL.
        boundary="netpro_"+uuid.uuid4().hex
        meta=json.dumps({"name":uuid.uuid4().hex+".bin","parents":[self.folder],"mimeType":"application/octet-stream","appProperties":{"netpro":"attachment"}},separators=(",",":")).encode()
        content=(("--"+boundary+"\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n").encode()+meta+
            ("\r\n--"+boundary+"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()+raw+("\r\n--"+boundary+"--\r\n").encode())
        j=self.request("POST","https://www.googleapis.com/upload/drive/v3/files",params={"uploadType":"multipart","fields":"id,size,md5Checksum,parents","supportsAllDrives":"true"},headers={"Content-Type":"multipart/related; boundary="+boundary},data=content).json()
        fid=j.get("id")
        if not isinstance(fid,str) or not fid:raise DriveError("Drive object ID missing")
        # Mark as an orphan candidate immediately; commit removes this entry.
        with self.conn() as c:c.execute("INSERT OR IGNORE INTO drive_cleanup VALUES(?,?)",(fid,int(time.time())))
        if str(j.get("size"))!=str(len(raw)) or j.get("md5Checksum")!=hashlib.md5(raw).hexdigest() or self.folder not in j.get("parents",[]):
            raise DriveError("Verifikasi upload Google Drive gagal")
        return fid
    def get(self,fid,size,digest):
        self.validate_folder()
        r=self.request("GET","https://www.googleapis.com/drive/v3/files/"+quote(fid,safe=""),params={"alt":"media","supportsAllDrives":"true"},stream=True)
        with r:
            out=bytearray()
            for chunk in r.iter_content(65536):
                out.extend(chunk)
                if len(out)>size:raise DriveError("Ukuran file Drive berbeda")
        raw=bytes(out)
        if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=digest:raise DriveError("SHA-256 Google Drive berbeda")
        return raw
    def remove_object(self,fid):
        self.request("DELETE","https://www.googleapis.com/drive/v3/files/"+quote(fid,safe=""),params={"supportsAllDrives":"true"})
        with self.conn() as c:c.execute("DELETE FROM drive_cleanup WHERE id=?",(fid,))
    def verify_roundtrip(self,ftp):
        """Synthetic attachment only. Never read or delete a user's file."""
        if not self.configured:return
        if not self.probe_lock.acquire(False):return
        fid=None;stage="folder"
        try:
            self.validate_folder(force=True)
            raw=b"NETPRO synthetic storage probe\n"+os.urandom(128)
            stage="ftp_upload";data=ftp.roundtrip(raw)
            stage="drive_upload";fid=self.put(data)
            stage="drive_download";download=self.get(fid,len(raw),hashlib.sha256(raw).hexdigest())
            stage="ftp_download"
            if ftp.roundtrip(download)!=raw:raise DriveError("Synthetic roundtrip mismatch")
            stage="drive_delete";self.remove_object(fid);fid=None
            self.probe={"state":"pass","checked_at":int(time.time()),"bytes":len(raw),"ftp":True,"drive_upload":True,"drive_download":True,"drive_delete":True,"sha256":True}
            print("NETPRO storage roundtrip: PASS FTP STOR/RETR, Drive upload/download/delete, SHA-256",flush=True)
        except Exception:
            self.probe={"state":"failed","checked_at":int(time.time()),"stage":stage}
            print("NETPRO storage roundtrip: FAIL "+stage,flush=True)
        finally:
            if fid:
                try:self.remove_object(fid)
                except Exception:pass # orphan remains queued
            self.probe_lock.release()
    def worker(self):
        while True:
            try:
                self.validate_folder(force=True)
                # Delete only application-generated orphan/deletion queue entries
                # older than 10 minutes, never any file referenced by a message.
                with self.conn() as c:
                    c.execute("DELETE FROM profile_media WHERE kind='story' AND created<=?",(int(time.time())-86400,))
                    rows=c.execute("SELECT id FROM drive_cleanup WHERE created<? AND NOT EXISTS(SELECT 1 FROM messages WHERE drive_id=drive_cleanup.id) AND NOT EXISTS(SELECT 1 FROM profile_media WHERE drive_id=drive_cleanup.id) AND NOT EXISTS(SELECT 1 FROM group_messages WHERE drive_id=drive_cleanup.id) LIMIT 20",(int(time.time())-600,)).fetchall()
                for row in rows:
                    fid=row["id"]
                    self.request("DELETE","https://www.googleapis.com/drive/v3/files/"+quote(fid,safe=""),params={"supportsAllDrives":"true"})
                    with self.conn() as c:c.execute("DELETE FROM drive_cleanup WHERE id=?",(fid,))
            except DriveError:
                pass # Validation records its own failure; cleanup failure is not a folder failure.
            except Exception:
                print("NETPRO drive maintenance: unexpected_error",flush=True)
            time.sleep(60)
    def status(self):
        mode="azure_files" if self.azure_files else "google_drive" if self.configured and self.verified else "drive_blocked" if self.configured else "local_legacy"
        return {"configured":self.azure_files or self.configured,"verified":self.verified,"reason":self.reason,"probe":dict(self.probe),"mode":mode}
