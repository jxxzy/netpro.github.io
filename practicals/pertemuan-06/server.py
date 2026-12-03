# server_udp.py
import socket
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    s.bind(('127.0.0.1', 5051))
    s.settimeout(30)
    try:
        data, addr = s.recvfrom(4096)
        s.sendto(data, addr)
    except TimeoutError:
        print('Server timeout')
