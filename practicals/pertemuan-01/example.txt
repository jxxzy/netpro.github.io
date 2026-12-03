import platform
import subprocess

targets = ['192.168.1.1', '8.8.8.8'] # sesuaikan gateway
flag = '-n' if platform.system() == 'Windows' else '-c'
for target in targets:
    result = subprocess.run(['ping', flag, '4', target], capture_output=True, text=True)
    print(result.stdout)
    print('Reachable' if result.returncode == 0 else 'Periksa koneksi')
