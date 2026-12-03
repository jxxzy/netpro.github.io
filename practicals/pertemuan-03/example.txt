import socket
import ipaddress

hostname = socket.gethostname()
try:
    print(hostname, socket.gethostbyname(hostname))
except socket.gaierror:
    print('Resolusi gagal')

for family, kind, proto, name, addr in socket.getaddrinfo(hostname, None):
    print(addr[0])

network = ipaddress.ip_network('192.168.1.0/24')
for subnet in network.subnets(new_prefix=26):
    print(subnet, subnet.netmask, subnet.broadcast_address, subnet.num_addresses)
