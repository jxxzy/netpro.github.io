# client_udp.py (file terpisah)
import socket
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as c:
    c.settimeout(3)
    c.sendto(b'Halo', ('127.0.0.1', 5051))
    try:
        print(c.recvfrom(4096))
    except TimeoutError:
        print('Tidak ada balasan')
