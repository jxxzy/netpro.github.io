"""Local-only HTTP bridge to the lecturer's original TCP/FTP package.
Run on a trusted LAN; no CORS, no public exposure. Python 3.9+.
"""
import argparse
import json
import queue
import secrets
import sys
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote

LIMIT = 10 * 1024 * 1024
MAX_FILES = 50
MAX_BYTES = 50 * 1024 * 1024
SESSIONS = {}
LOCK = threading.RLock()
TRANSFER = threading.Lock()
ROOT = Path(__file__).resolve().parent.parent


class Session:
    def __init__(self, nickname, connection_cls, port):
        self.nickname = nickname
        self.events = queue.Queue()
        self.account = None
        self.files = {}
        self.online = False
        self.last = time.monotonic()
        self.connection = connection_cls("127.0.0.1", port, nickname, self.events)
        self.connection.start()
        self.lock = threading.RLock()

    def drain(self):
        result = []
        with self.lock:
            for _ in range(500):
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    break
                kind, value = event[:2]
                if kind == "ftp_account":
                    self.account = value
                elif kind in ("file_shared", "file_existing"):
                    self.files[value["id"]] = value
                    if kind == "file_shared":
                        result.append(f"{value['sender']} membagikan {value['name']} ({value['size']} byte)")
                elif kind == "connected":
                    self.online = True
                    result.append("TCP terhubung")
                elif kind == "disconnected":
                    self.online = False
                    result.append(str(value))
                elif kind == "sent":
                    result.append(f"[{self.nickname}] {value}")
                elif kind == "received":
                    result.append(str(value))
            return result


def public_files(server):
    with server.ftp.lock:
        return [{k: x[k] for k in ("id", "name", "size", "sender", "sha256") if k in x}
                for x in reversed(list(server.ftp.catalog.values()))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--desktop-dir", required=True, type=Path)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--chat-port", type=int, default=5050)
    parser.add_argument("--ftp-port", type=int, default=2121)
    args = parser.parse_args()
    desktop = args.desktop_dir.resolve()
    if not (desktop / "chat_core.py").is_file():
        parser.error("Folder paket DesktopChatTCP tidak ditemukan")
    sys.path.insert(0, str(desktop))
    from chat_core import ChatServer, ChatConnection
    from file_transfer import transfer, valid_name
    from http import HTTPStatus
    pin = secrets.token_urlsafe(8)
    storage = desktop / "uploads"
    server = ChatServer("127.0.0.1", args.chat_port, queue.Queue(),
                        desktop / "gateway-chat.log", ftp_port=args.ftp_port,
                        storage_path=storage)
    server.start()

    def cleanup():
        now = time.monotonic()
        with LOCK:
            for token, session in list(SESSIONS.items()):
                if now - session.last > 1800:
                    session.connection.stop()
                    SESSIONS.pop(token, None)

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(ROOT), **kw)

        def setup(self):
            super().setup()
            self.connection.settimeout(60)

        def end_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            super().end_headers()

        def output(self, payload, code=200):
            raw = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def body(self, cap):
            try:
                n = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                raise ValueError("Content-Length tidak valid")
            if n < 0 or n > cap:
                raise ValueError("Ukuran request melebihi batas")
            data = self.rfile.read(n)
            if len(data) != n:
                raise ValueError("Request tidak lengkap")
            return data

        def data(self):
            value = json.loads(self.body(8192))
            if not isinstance(value, dict):
                raise ValueError("JSON tidak valid")
            return value

        def session(self):
            cleanup()
            auth = self.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                raise PermissionError("Sesi diperlukan")
            with LOCK:
                s = SESSIONS.get(auth[7:])
                if not s:
                    raise PermissionError("Sesi tidak valid atau kedaluwarsa")
                s.last = time.monotonic()
                return s

        def do_GET(self):
            path = urlparse(self.path).path
            if path.startswith("/ftp-api/"):
                self.dispatch("GET")
                return
            # Only serve the teaching page and its explicitly listed assets.
            if path == "/":
                self.send_response(302)
                self.send_header("Location", "/ftp-chat/")
                self.end_headers()
                return
            allowed = {"/ftp-chat/", "/ftp-chat/index.html", "/ftp-chat/ftp.css",
                       "/ftp-chat/ftp.js", "/ftp-chat/README.md", "/ftp-chat/gateway.py",
                       "/icon.svg", "/manifest.webmanifest"}
            if path not in allowed:
                self.send_error(404)
                return
            super().do_GET()

        def do_HEAD(self):
            self.send_error(405)

        def do_POST(self):
            self.dispatch("POST")

        def dispatch(self, method):
            route = urlparse(self.path).path
            try:
                origin = self.headers.get("Origin")
                if origin and origin != "http://" + self.headers.get("Host", ""):
                    raise PermissionError("Origin tidak diizinkan")
                if route == "/ftp-api/health" and method == "GET":
                    self.output({"mode": "native", "online": not server.stopping.is_set(),
                                 "chat_port": server.address[1], "ftp_port": server.ftp.port})
                    return
                if route == "/ftp-api/join" and method == "POST":
                    data = self.data()
                    if not isinstance(data.get("pin"), str) or not secrets.compare_digest(data["pin"], pin):
                        raise PermissionError("PIN gateway salah")
                    nick = data.get("nickname")
                    if not isinstance(nick, str) or not 1 <= len(nick.strip()) <= 40 or not all(
                        c.isalnum() or c in " _.-" for c in nick):
                        raise ValueError("Nickname tidak valid")
                    nick = nick.strip()
                    cleanup()
                    with LOCK:
                        if len(SESSIONS) >= 16:
                            raise ValueError("Batas client tercapai")
                        if any(s.nickname.casefold() == nick.casefold() for s in SESSIONS.values()):
                            raise ValueError("Nickname sudah dipakai")
                        token = secrets.token_urlsafe(32)
                        s = Session(nick, ChatConnection, server.address[1])
                        SESSIONS[token] = s
                    try:
                        for _ in range(80):
                            s.drain()
                            if s.online and s.account:
                                break
                            time.sleep(.05)
                        if not s.online or not s.account:
                            raise ValueError("Akun FTP belum tersedia")
                    except Exception:
                        s.connection.stop()
                        with LOCK:
                            SESSIONS.pop(token, None)
                        raise
                    self.output({"token": token, "files": public_files(server)})
                    return
                s = self.session()
                if route == "/ftp-api/state" and method == "GET":
                    events = s.drain()
                    self.output({"online": s.online, "events": events, "files": public_files(server)})
                    return
                if route == "/ftp-api/leave" and method == "POST":
                    self.data()
                    s.connection.stop()
                    with LOCK:
                        SESSIONS.pop(self.headers["Authorization"][7:], None)
                    self.output({"ok": True})
                    return
                if not s.online or not s.account:
                    raise ValueError("Client tidak terhubung")
                if route == "/ftp-api/send" and method == "POST":
                    msg = self.data().get("message")
                    if not isinstance(msg, str) or not msg.strip() or len(msg.encode()) > 4000:
                        raise ValueError("Pesan tidak valid")
                    s.connection.send(msg.replace("\r", " ").replace("\n", " "))
                    self.output({"ok": True})
                    return
                if route == "/ftp-api/upload" and method == "POST":
                    name = unquote(self.headers.get("X-File-Name", ""))
                    if not valid_name(name):
                        raise ValueError("Nama file tidak valid")
                    payload = self.body(LIMIT)
                    with TRANSFER, tempfile.TemporaryDirectory() as folder:
                        catalog = public_files(server)
                        if len(catalog) >= MAX_FILES or sum(x["size"] for x in catalog) + len(payload) > MAX_BYTES:
                            raise ValueError("Kuota gateway 50 file / 50 MiB tercapai")
                        source = Path(folder) / "source"
                        source.write_bytes(payload)
                        transfer("127.0.0.1", s.account, {"name": name, "size": len(payload)},
                                 source, True, threading.Event(), lambda n: None)
                    self.output({"files": public_files(server)})
                    return
                if route == "/ftp-api/download" and method == "GET":
                    key = parse_qs(urlparse(self.path).query).get("id", [""])[0]
                    item = next((x for x in public_files(server) if x["id"] == key), None)
                    if not item or item["size"] > LIMIT:
                        raise ValueError("File tidak tersedia atau melebihi batas gateway")
                    with tempfile.TemporaryDirectory() as folder:
                        target = Path(folder) / "result"
                        transfer("127.0.0.1", s.account, item, target, False,
                                 threading.Event(), lambda n: None)
                        raw = target.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(raw)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                self.output({"error": "Endpoint tidak tersedia"}, 404)
            except PermissionError as exc:
                self.output({"error": str(exc)}, 403)
            except (ValueError, OSError, RuntimeError) as exc:
                self.output({"error": str(exc)}, 400)
            except Exception as exc:
                # Do not return credentials, paths or internal tracebacks.
                self.output({"error": "Operasi TCP/FTP gagal: " + type(exc).__name__}, 502)

    httpd = None
    try:
        httpd = ThreadingHTTPServer((args.bind, args.port), Handler)
        print(f"URL: http://127.0.0.1:{httpd.server_port}/ftp-chat/ | PIN: {pin}", flush=True)
        print(f"TCP {server.address[1]} / FTP {server.ftp.port} (loopback); uploads: {storage}", flush=True)
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if httpd:
            httpd.server_close()
        with LOCK:
            for session in SESSIONS.values():
                session.connection.stop()
            SESSIONS.clear()
        server.stop()
        server.thread.join(timeout=10)


if __name__ == "__main__":
    main()
