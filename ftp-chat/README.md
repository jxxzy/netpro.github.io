# TCP/FTP Chat Lab
Supplemental official slide topic (10 slides), not a renumbered semester meeting. Original lecturer ZIP is a newer FlatStorage revision; it preserves files on server restart. The web lesson describes both versions without treating the older slide statement as current behavior.

## Browser mode
Open https://jxxzy.github.io/netpro.github.io/ftp-chat/. Start server, connect Alya/Bima, exchange messages, upload/download real file bytes, verify SHA-256, simulate blocked passive ports, stop/restart and verify the IndexedDB catalogue. This is a same-page two-client educational simulation, not network FTP or chat between devices. HTTPS or localhost required for browser SHA-256. Limits: 10 MiB/file, 50 files, 50 MiB total. Clear the local catalogue explicitly when stopped. Files remain in the browser profile, not a remote server; avoid sensitive material.

## Native mode (real TCP and FTP)
Extract the lecturer's Desktop_Chat_TCP_FTP_FlatStorage.zip including its bundled dependencies. Clone this repository; run from it:
```
python ftp-chat/gateway.py --desktop-dir "C:\ChatServer\DesktopChatTCP"
```
Open the printed URL, select Gateway TCP/FTP asli, enter the terminal PIN and connect. The bridge uses original ChatServer, ChatConnection, RoomFTP and file_transfer.transfer. The actual native servers bind loopback, default TCP chat 5050, FTP control 2121, passive ports 51000–51031. For LAN web clients use --bind 0.0.0.0 and the actual server IP on port 8766, only on a trusted private network with permission. Do not expose the gateway to the internet; it uses HTTP, not TLS. The UI stop button disconnects its clients; Ctrl+C stops native service. Gateway HTTP requests use the PIN to join and session bearer tokens; no CORS. Inactive tokens expire after 30 minutes on the next API request. A single shared room; 16 browser clients, 10 MiB/file, 50 files and 50 MiB catalogue through the gateway. Original desktop app has its own limits and must not use the same uploads folder simultaneously. Existing uploads are not deleted. Web gateway transfer progress reports completion, while original desktop transfer provides block-level callbacks.

Do not copy the lecturer ZIP into a public repository unless publication is permitted. The original ZIP and PPTX are supplied to the student separately. Native GUI Windows/EXE and physical LAN require hands-on testing. GitHub Pages deployment tests only the browser mode; native tests require the original package.

References: slide deck Network Programming – FTP pada Aplikasi Chat; DesktopChatTCP README.md, chat_core.py, room_ftp.py, file_transfer.py, HASIL_PENGUJIAN.md; RFC 959; Python ftplib; pyftpdlib.
