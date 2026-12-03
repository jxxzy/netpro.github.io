import ipaddress
try:
    n = ipaddress.ip_network(input('IPv4/prefix: '), strict=False)
    if n.version != 4: raise ValueError('Gunakan IPv4')
    print(n.network_address, n.netmask, n.broadcast_address)
except ValueError as e:
    print(e)
