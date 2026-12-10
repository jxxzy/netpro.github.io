"""Private framed TCP chat service: actual socket receives message metadata and commits it."""
import json,socket,socketserver,struct,threading,secrets,hmac,time
from collections import deque

LIMIT=65536
def receive_exact(sock,n):
    data=bytearray()
    while len(data)<n:
        x=sock.recv(n-len(data))
        if not x:raise ConnectionError("Incomplete TCP frame")
        data.extend(x)
    return bytes(data)
def receive(sock):
    n=struct.unpack("!I",receive_exact(sock,4))[0]
    if not 0<n<=LIMIT:raise ValueError("Invalid frame")
    return json.loads(receive_exact(sock,n))
def send(sock,obj):
    raw=json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode()
    if len(raw)>LIMIT:raise ValueError("Frame too large")
    sock.sendall(struct.pack("!I",len(raw))+raw)

class TCPChat:
    def __init__(self,commit):
        self.key=secrets.token_urlsafe(32);self.lock=threading.Lock();self.pending={};self.events=deque(maxlen=100);self.active=0;self.slots=threading.BoundedSemaphore(16)
        bridge=self
        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                if not bridge.slots.acquire(False):return
                with bridge.lock:bridge.active+=1
                start=time.monotonic();ok=False
                try:
                    self.request.settimeout(20);packet=receive(self.request)
                    if not isinstance(packet,dict) or not isinstance(packet.get("key"),str) or not hmac.compare_digest(packet["key"],bridge.key):return
                    ticket=packet.get("ticket")
                    with bridge.lock:payload=bridge.pending.pop(ticket,None) if isinstance(ticket,str) else None
                    if payload is None or packet.get("message")!=payload[0]:send(self.request,{"error":"Invalid ticket"});return
                    result=commit(*payload);ok="id" in result;send(self.request,result)
                except Exception:
                    try:send(self.request,{"error":"TCP commit failed"})
                    except Exception:pass
                finally:
                    with bridge.lock:
                        bridge.active-=1;bridge.events.append({"at":int(time.time()),"ok":ok,"ms":round((time.monotonic()-start)*1000)})
                    bridge.slots.release()
        class Server(socketserver.ThreadingTCPServer):
            daemon_threads=True
            request_queue_size=16
        self.server=Server(("127.0.0.1",0),Handler);self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def deliver(self,metadata,data):
        ticket=secrets.token_hex(24)
        with self.lock:
            if len(self.pending)>=16:raise RuntimeError("TCP queue full")
            self.pending[ticket]=(metadata,data)
        try:
            with socket.create_connection(("127.0.0.1",self.port),timeout=20) as sock:
                sock.settimeout(30);send(sock,{"key":self.key,"ticket":ticket,"message":metadata});return receive(sock)
        finally:
            with self.lock:self.pending.pop(ticket,None)
    def stats(self):
        with self.lock:return {"online":True,"port":self.port,"active":self.active,"events":list(self.events)}
