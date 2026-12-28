"""Temporary, authenticated encrypted snapshot staging for an approved migration."""
import base64, hashlib, json, os, re
from pathlib import Path
from cryptography.fernet import Fernet, InvalidToken
from flask import request, jsonify

def install(app, data):
    @app.post("/api/migration/chunk")
    def migration_chunk():
        secret=os.environ.get("NETPRO_SETUP_TOKEN","")
        if os.environ.get("NETPRO_MIGRATION_RECEIVE")!="1" or len(secret)<32:
            return jsonify(error="Unavailable"),404
        if request.content_length is None or request.content_length>900000:
            return jsonify(error="Invalid size"),413
        cipher=Fernet(base64.urlsafe_b64encode(hashlib.sha256(("netpro-migrate-v1:"+secret).encode()).digest()))
        try:
            obj=json.loads(cipher.decrypt(request.get_data()))
            ident=obj["id"]; digest=obj["sha256"]; index=obj["index"]; total=obj["total"]
            raw=base64.b64decode(obj["data"],validate=True)
            if not re.fullmatch(r"[a-f0-9]{32}",ident) or not re.fullmatch(r"[a-f0-9]{64}",digest):
                raise ValueError()
            if type(index)!=int or type(total)!=int or not 0<=index<total<=1024 or not 0<len(raw)<=524288:
                raise ValueError()
            root=Path(data)/"migration-staging"/ident
            root.mkdir(mode=0o700,parents=True,exist_ok=True)
            meta=root/"manifest.json"
            manifest=json.dumps({"sha256":digest,"total":total},sort_keys=True)
            try:
                fd=os.open(meta,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"w") as f:f.write(manifest)
            except FileExistsError:
                if meta.read_text()!=manifest:raise ValueError()
            path=root/("%04d.part"%index)
            try:
                fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                with os.fdopen(fd,"wb") as f:f.write(raw)
            except FileExistsError:
                if path.read_bytes()!=raw:raise ValueError()
            return jsonify(ok=True,index=index)
        except (InvalidToken,ValueError,KeyError,TypeError,UnicodeError):
            return jsonify(error="Invalid encrypted chunk"),400
