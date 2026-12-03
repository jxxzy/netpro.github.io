import hashlib, hmac, secrets
key = secrets.token_bytes(32)
msg = b'NetPro'
tag = hmac.digest(key, msg, 'sha256')
print(hashlib.sha256(msg).hexdigest())
print(hmac.compare_digest(tag, hmac.digest(key, msg, 'sha256')))
print(hmac.compare_digest(tag, hmac.digest(key, b'Changed', 'sha256')))
