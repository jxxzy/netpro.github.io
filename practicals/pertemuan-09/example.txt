# Jalankan di folder latihan kosong:
# python -m http.server 8000 --bind 127.0.0.1
import urllib.request
with urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3) as r:
    print(r.status, r.headers.get('Content-Type'))
    print(r.read(100).decode(errors='replace'))
