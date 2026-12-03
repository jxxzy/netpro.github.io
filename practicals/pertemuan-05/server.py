# server.py (terminal 1)
import socket
with socket.socket() as s:
    s.bind(('127.0.0.1', 5050))
    s.listen(1)
    c, addr = s.accept()
    with c:
        while True:
            data = c.recv(4096)
            if not data: break
            c.sendall(data)
