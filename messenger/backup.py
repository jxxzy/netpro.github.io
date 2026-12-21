"""Password-encrypted portable SQLite snapshots; offline recovery never overwrites a live DB."""
import getpass,os,sqlite3,tempfile,threading,shutil
from pathlib import Path
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from flask import request,g,send_file,jsonify
from werkzeug.security import check_password_hash
MAGIC=b"NETPRODB1"
CHUNK=1024*1024
MAX=450*1024*1024
LOCK=threading.Lock()
def key(passphrase,salt):
    if not isinstance(passphrase,str) or not 16<=len(passphrase)<=256:raise ValueError("Passphrase backup 16–256 karakter")
    return Scrypt(salt=salt,length=32,n=2**15,r=8,p=1).derive(passphrase.encode("utf-8"))
def verify_db(path):
    with sqlite3.connect(str(path)) as c:
        if c.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:raise ValueError("Integritas SQLite gagal")
        if c.execute("PRAGMA foreign_key_check").fetchone():raise ValueError("Relasi SQLite tidak valid")
        names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"users","messages","group_messages","lms_state"}<=names:raise ValueError("Bukan database NetPro")
def snapshot(db_path,dest):
    with sqlite3.connect(str(db_path),timeout=15) as src,sqlite3.connect(str(dest)) as target:
        pages=src.execute("PRAGMA page_count").fetchone()[0];size=src.execute("PRAGMA page_size").fetchone()[0]*pages
        if size>MAX:raise ValueError("Database melampaui batas ekspor 450 MiB")
        src.backup(target,pages=128,sleep=.05)
        # Invalidate old authentication and browser push state in the backup only.
        target.execute("PRAGMA foreign_keys=ON")
        target.execute("DELETE FROM sessions")
        target.execute("DELETE FROM push_subscriptions")
        target.execute("DELETE FROM signals")
        target.execute("DELETE FROM call_presence")
        target.execute("DELETE FROM group_call_signals")
        target.execute("DELETE FROM group_call_members")
        target.execute("UPDATE group_calls SET ended=created WHERE ended IS NULL")
        target.execute("UPDATE calls SET state='ended',end_reason='restored' WHERE state IN ('ringing','accepted')")
        target.commit()
        target.execute("PRAGMA journal_mode=DELETE")
    verify_db(dest)
def encrypt(src,dest,passphrase):
    salt=os.urandom(16);nonce=os.urandom(12);header=MAGIC+salt+nonce
    enc=Cipher(algorithms.AES(key(passphrase,salt)),modes.GCM(nonce)).encryptor()
    enc.authenticate_additional_data(header)
    with open(src,"rb") as inp,open(dest,"xb") as out:
        out.write(header)
        while chunk:=inp.read(CHUNK):out.write(enc.update(chunk))
        out.write(enc.finalize());out.write(enc.tag)
def restore(src,dest,passphrase):
    """Authenticate ciphertext, validate SQLite and create NEW output only."""
    src,dest=Path(src),Path(dest)
    if dest.exists():raise FileExistsError("Destination exists; never overwrite a database")
    size=src.stat().st_size;hlen=len(MAGIC)+28
    if size<=hlen+16 or size>MAX+hlen+16:raise ValueError("Ukuran backup tidak valid")
    fd,tmp=tempfile.mkstemp(prefix=".netpro-restore-",dir=dest.parent);os.close(fd)
    try:
        with src.open("rb") as inp,open(tmp,"wb") as out:
            header=inp.read(hlen)
            if not header.startswith(MAGIC):raise ValueError("Format backup tidak valid")
            salt=header[len(MAGIC):len(MAGIC)+16];nonce=header[-12:]
            inp.seek(-16,2);tag=inp.read(16);inp.seek(hlen)
            dec=Cipher(algorithms.AES(key(passphrase,salt)),modes.GCM(nonce,tag)).decryptor()
            dec.authenticate_additional_data(header)
            remaining=size-hlen-16
            while remaining:
                chunk=inp.read(min(CHUNK,remaining))
                if not chunk:raise ValueError("Backup terpotong")
                remaining-=len(chunk);out.write(dec.update(chunk))
            out.write(dec.finalize())
        verify_db(tmp)
        os.link(tmp,dest) # atomic no-overwrite, same filesystem
    finally:Path(tmp).unlink(missing_ok=True)
def install(app,auth,fail,body,rate,db,db_path,now):
    @app.post("/api/admin/backup/export")
    @auth
    def backup_export():
        if g.role!="superadmin":return fail("Akses superadmin diperlukan",403)
        if not rate("backup:"+str(g.uid),3,900):return fail("Batas ekspor",429)
        x=body();password=x.get("password");phrase=x.get("passphrase")
        if not isinstance(password,str) or len(password)>128 or not isinstance(phrase,str) or not 16<=len(phrase)<=256 or phrase==password:return fail("Gunakan passphrase backup unik minimal 16 karakter")
        user=db().execute("SELECT password,role,suspended FROM users WHERE id=?",(g.uid,)).fetchone()
        if not user or user["role"]!="superadmin" or user["suspended"] or not check_password_hash(user["password"],password):return fail("Otorisasi backup ditolak",403)
        if not LOCK.acquire(False):return fail("Ekspor sedang berjalan",409)
        work=None
        try:
            # Use ephemeral space, not the small production volume. No plaintext download.
            if shutil.disk_usage(tempfile.gettempdir()).free<2*Path(db_path).stat().st_size+32*1024*1024:return fail("Ruang sementara tidak cukup",507)
            work=tempfile.TemporaryDirectory(prefix="netpro-backup-");root=Path(work.name)
            plain=root/"snapshot.sqlite3";encrypted=root/"snapshot.npb"
            snapshot(db_path,plain);encrypt(plain,encrypted,phrase)
            plain.unlink()
            c=db();c.execute("INSERT INTO moderation_audit(actor,target,action,detail,created) VALUES(?,?,?,?,?)",(g.uid,g.uid,"backup_export","Encrypted database snapshot",now()));c.commit()
            # Keep the temporary file alive for the response and delete it on close.
            out=encrypted.open("rb")
            response=send_file(out,mimetype="application/octet-stream",as_attachment=True,download_name="netpro-"+str(now())+".npb",conditional=False)
            response.direct_passthrough=False
            response.call_on_close(lambda directory=work,handle=out: (handle.close(),directory.cleanup()))
            work=None # response owns the reference, captured below
            return response
        except Exception:
            return fail("Ekspor gagal; database asli tidak diubah",503)
        finally:
            if work:work.cleanup()
            LOCK.release()

    @app.post("/api/admin/backup/self-test")
    @auth
    def backup_self_test():
        """Run an encrypted export + isolated restore against the live DB without replacing it."""
        if g.role!="superadmin":return fail("Akses superadmin diperlukan",403)
        if not rate("backup-self-test:"+str(g.uid),2,900):return fail("Batas uji backup",429)
        x=body();password=x.get("password");phrase=x.get("passphrase")
        if not isinstance(password,str) or len(password)>128 or not isinstance(phrase,str) or not 16<=len(phrase)<=256 or phrase==password:
            return fail("Gunakan passphrase backup unik minimal 16 karakter")
        current=db().execute("SELECT password,role,suspended FROM users WHERE id=?",(g.uid,)).fetchone()
        if not current or current["role"]!="superadmin" or current["suspended"] or not check_password_hash(current["password"],password):
            return fail("Otorisasi backup ditolak",403)
        if not LOCK.acquire(False):return fail("Uji backup sedang berjalan",409)
        try:
            if shutil.disk_usage(tempfile.gettempdir()).free<2*Path(db_path).stat().st_size+32*1024*1024:
                return fail("Ruang sementara tidak cukup",507)
            with tempfile.TemporaryDirectory(prefix="netpro-backup-self-test-") as folder:
                root=Path(folder);plain=root/"snapshot.sqlite3";encrypted=root/"snapshot.npb";restored=root/"restored.sqlite3"
                snapshot(db_path,plain);encrypt(plain,encrypted,phrase);plain.unlink()
                restore(encrypted,restored,phrase);verify_db(restored)
                with sqlite3.connect(restored) as check:
                    users=check.execute("SELECT COUNT(*) FROM users").fetchone()[0]
                    messages=check.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
                    sessions=check.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
                db().execute("INSERT INTO moderation_audit(actor,target,action,detail,created) VALUES(?,?,?,?,?)",(g.uid,g.uid,"backup_self_test","Encrypted export and isolated restore verified",now()));db().commit()
                return jsonify(export="pass",restore="pass",integrity="ok",users=users,messages=messages,sessions_in_snapshot=sessions)
        except Exception:
            return fail("Uji backup/restore gagal; database asli tidak diubah",503)
        finally:
            LOCK.release()

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("backup");parser.add_argument("new_database")
    args=parser.parse_args();restore(args.backup,args.new_database,getpass.getpass("Backup passphrase: "))
    print("Verified restore created:",args.new_database)
