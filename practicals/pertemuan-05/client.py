# client.py (pisahkan ke file sendiri)
import socket
with socket.create_connection(('127.0.0.1', 5050), timeout=5) as c:
    c.sendall(b'Halo')
    c.shutdown(socket.SHUT_WR)
    chunks = []
    while True:
        b = c.recv(4096)
        if not b: break
        chunks.append(b)
    print(b''.join(chunks).decode())
