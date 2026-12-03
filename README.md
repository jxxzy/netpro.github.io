# Network Academy 2026

Pendamping belajar independen Network Programming (MTI74112), D4 Teknik Informatika ULBI. Terinspirasi [Algoritima1](https://github.com/jxxzy/algoritima1).

- 16 pertemuan + routing statis, 51 soal pilihan ganda, esai, checklist.
- Modul 1, 2, 7, pra-UTS dan routing mengacu pada materi dosen; materi lain adalah pengayaan. Simulasi UTS/UAS bukan soal resmi.
- Python Studio menggunakan Pyodide melalui CDN; runtime butuh internet. Worker disposable dengan timeout, bukan sandbox keamanan. Socket asli, Flask dan perintah OS dijalankan di terminal lokal.
- Lima simulator/visualizer: IPv4/CIDR, routing, chat, OSI dan TCP handshake; simulasi konsep saja.
- Assessment Center, bookmark, catatan, flashcard, timer fokus dan progres lokal. PWA menyimpan shell dan materi setelah instalasi cache; runtime CDN tidak dicache.

## Menjalankan

`python -m http.server 8000`, buka http://localhost:8000. GitHub Pages: Settings → Pages → Deploy from a branch → main / (root). Publikasi bergantung pengaturan repo.

## Struktur

- index.html: shell website.
- curriculum.js: materi dan kuis.
- app.js: interaksi.
- styles.css: tampilan responsif.
- python-worker.js: Python Studio, diadaptasi dari Algoritima1.
- manifest.webmanifest, sw.js, icon.svg: PWA.
- modul-07/: source praktikum asli, dipertahankan.

## Status verifikasi

Uji browser/runtime aktual masih diperlukan sebelum klaim stable. PDF dosen tidak dipublikasikan. Tidak ada pengiriman nilai ke EDLINK.
