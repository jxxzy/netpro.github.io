"""Private framed TCP chat transport with bounded concurrency and safe recovery.

The socket is loopback-only and authenticated with a per-frame HMAC signature.
The public Messenger API remains HTTP; this transport is an internal commit bridge.
Frames are: 4-byte big-endian JSON length + UTF-8 JSON object.
"""
import atexit
import hashlib
import hmac
import json
import secrets
import socket
import socketserver
import struct
import threading
import time
from collections import deque

LIMIT = 65536
PROTOCOL_VERSION = 1
DEFAULT_TIMEOUT = 20
DEFAULT_CLIENTS = 16
DEFAULT_RETRIES = 2
MAX_TICKET = 64


class FrameError(ValueError):
    """A malformed or oversized transport frame."""


def receive_exact(sock, n):
    if not isinstance(n, int) or n < 0 or n > LIMIT + 4:
        raise FrameError("Invalid read length")
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("Incomplete TCP frame")
        data.extend(chunk)
    return bytes(data)


def receive(sock):
    header = receive_exact(sock, 4)
    size = struct.unpack("!I", header)[0]
    if not 0 < size <= LIMIT:
        raise FrameError("Invalid frame length")
    try:
        value = json.loads(receive_exact(sock, size).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FrameError("Invalid JSON frame") from exc
    if not isinstance(value, dict):
        raise FrameError("Frame must be a JSON object")
    return value


def send(sock, obj):
    if not isinstance(obj, dict):
        raise FrameError("Frame must be a JSON object")
    try:
        raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise FrameError("Object cannot be encoded") from exc
    if not 0 < len(raw) <= LIMIT:
        raise FrameError("Frame too large")
    sock.sendall(struct.pack("!I", len(raw)) + raw)


def _auth_payload(ticket, message):
    encoded = json.dumps(
        {"ticket": ticket, "message": message},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return str(PROTOCOL_VERSION).encode("ascii") + b"\0" + encoded


class TCPChat:
    def __init__(
        self,
        commit,
        *,
        timeout=DEFAULT_TIMEOUT,
        max_clients=DEFAULT_CLIENTS,
        retries=DEFAULT_RETRIES,
    ):
        if not callable(commit):
            raise TypeError("TCP commit handler must be callable")
        self.commit = commit
        self.key = secrets.token_bytes(32)
        self.timeout = max(1, int(timeout))
        self.max_clients = max(1, int(max_clients))
        self.retries = max(0, int(retries))
        self.lock = threading.RLock()
        self.pending = {}
        self.events = deque(maxlen=100)
        self.active = 0
        self.slots = threading.BoundedSemaphore(self.max_clients)
        self.closed = threading.Event()
        bridge = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                acquired = bridge.slots.acquire(False)
                if not acquired:
                    try:
                        send(self.request, {"error": "TCP capacity reached", "status": 503})
                    except Exception:
                        pass
                    return

                started = time.monotonic()
                ticket = None
                payload = None
                ok = False
                error = None
                with bridge.lock:
                    bridge.active += 1
                try:
                    self.request.settimeout(bridge.timeout)
                    packet = receive(self.request)
                    if packet.get("version") != PROTOCOL_VERSION:
                        raise FrameError("Unsupported transport version")
                    ticket = packet.get("ticket")
                    supplied_auth = packet.get("auth")
                    if (
                        not isinstance(ticket, str)
                        or not ticket
                        or len(ticket) > MAX_TICKET
                        or not isinstance(supplied_auth, str)
                    ):
                        raise FrameError("Invalid transport authentication")
                    expected_auth = hmac.new(
                        bridge.key,
                        _auth_payload(ticket, packet.get("message")),
                        hashlib.sha256,
                    ).hexdigest()
                    if not hmac.compare_digest(supplied_auth, expected_auth):
                        raise PermissionError("Invalid transport signature")
                    with bridge.lock:
                        payload = bridge.pending.get(ticket)
                    if payload is None or packet.get("message") != payload[0]:
                        send(self.request, {"error": "Invalid ticket", "status": 400})
                        return
                    result = bridge.commit(*payload)
                    if not isinstance(result, dict):
                        raise RuntimeError("TCP commit returned invalid result")
                    send(self.request, result)
                    ok = "id" in result
                except (PermissionError, FrameError):
                    error = "invalid_frame"
                    try:
                        send(self.request, {"error": "Invalid TCP frame", "status": 400})
                    except Exception:
                        pass
                except (ConnectionError, OSError, TimeoutError):
                    error = "connection"
                    try:
                        send(self.request, {"error": "TCP connection failed", "status": 502})
                    except Exception:
                        pass
                except Exception:
                    error = "commit"
                    try:
                        send(self.request, {"error": "TCP commit failed", "status": 502})
                    except Exception:
                        pass
                finally:
                    with bridge.lock:
                        if ticket and bridge.pending.get(ticket) is payload:
                            bridge.pending.pop(ticket, None)
                        bridge.active -= 1
                        bridge.events.append(
                            {
                                "at": int(time.time()),
                                "ok": ok,
                                "error": error,
                                "ms": round((time.monotonic() - started) * 1000),
                            }
                        )
                    bridge.slots.release()

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True
            block_on_close = False
            request_queue_size = max(16, self.max_clients)

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            name="netpro-tcp-server",
            daemon=True,
        )
        self.thread.start()
        atexit.register(self.shutdown)

    def deliver(self, metadata, data):
        if self.closed.is_set():
            raise RuntimeError("TCP chat is shut down")
        if not isinstance(metadata, dict):
            raise ValueError("TCP metadata must be an object")
        ticket = secrets.token_hex(24)
        payload = (metadata, data)
        with self.lock:
            if len(self.pending) >= self.max_clients:
                raise RuntimeError("TCP queue full")
            self.pending[ticket] = payload

        signature = hmac.new(
            self.key,
            _auth_payload(ticket, metadata),
            hashlib.sha256,
        ).hexdigest()
        last = None
        try:
            for attempt in range(self.retries + 1):
                if self.closed.is_set():
                    raise RuntimeError("TCP chat is shut down")
                try:
                    with socket.create_connection(
                        ("127.0.0.1", self.port), timeout=self.timeout
                    ) as sock:
                        sock.settimeout(self.timeout)
                        send(
                            sock,
                            {
                                "version": PROTOCOL_VERSION,
                                "ticket": ticket,
                                "auth": signature,
                                "message": metadata,
                            },
                        )
                        result = receive(sock)
                        if not isinstance(result, dict):
                            raise FrameError("Invalid TCP response")
                        return result
                except (ConnectionError, OSError, TimeoutError, FrameError) as exc:
                    last = exc
                    if attempt >= self.retries:
                        raise
                    time.sleep(min(0.25 * (2**attempt), 1.0))
            raise last or RuntimeError("TCP delivery failed")
        finally:
            with self.lock:
                self.pending.pop(ticket, None)

    def shutdown(self):
        if self.closed.is_set():
            return
        self.closed.set()
        try:
            self.server.shutdown()
        finally:
            self.server.server_close()
            if self.thread is not threading.current_thread():
                self.thread.join(timeout=self.timeout + 1)

    close = shutdown

    def stats(self):
        with self.lock:
            return {
                "online": not self.closed.is_set(),
                "port": self.port,
                "active": self.active,
                "capacity": self.max_clients,
                "queue": len(self.pending),
                "framing": "uint32-big-endian-json",
                "authentication": "hmac-sha256-per-frame",
                "timeout_seconds": self.timeout,
                "retries": self.retries,
                "events": list(self.events),
            }
