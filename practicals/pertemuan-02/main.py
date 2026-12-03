import ipaddress

network = ipaddress.ip_network('192.168.1.0/26', strict=False)
print('Network:', network.network_address)
print('Mask:', network.netmask)
print('Broadcast:', network.broadcast_address)
print('Host:', network.num_addresses - 2)
print('First:', network.network_address + 1)
print('Last:', network.broadcast_address - 1)
