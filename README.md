# Network Academy 2026

Independent Network Programming learning companion (MTI74112), D4 Teknik Informatika ULBI. Inspired by [Algoritima1](https://github.com/jxxzy/algoritima1).

**17 core topics, 1 FTP supplement, 26 pages, 149 core questions plus 5 FTP quiz questions** (51 concept questions and 98 numerical variants). Per-line review, native practicals, Python Studio, multi-file manager, flowchart builder, achievements, journal generator, assessment history and offline PWA.

Production: https://jxxzy.github.io/netpro.github.io/ (verify current release in [Actions](https://github.com/jxxzy/netpro.github.io/actions)).

The shared study workspace includes notes, checklist, flashcards, focus timer and validated JSON backup. The release workflow uses the actual Pages deployment URL and verifies its commit before browser tests.

## Structure

```
content/lessons/        17 lesson JSON snapshots
content/assessment/     question bank
content/learning-data.js browser datasets
pertemuan-01/ ... pertemuan-16/
pendahuluan/ routing-statis/ lab/ studio/
assessment/ study/ achievement/ jurnal/
practicals/             per-topic Python or command examples
modul-07/               original working multi-client programs
scripts/                build and Chromium UAT
tests/                  data and logic tests
.github/workflows/      quality and Pages deployment
docs/                   development and release gates
dist/                   generated deployment artifact
```

## Build/test/deploy

`npm install` → `npm test` → `npm run build` → `npx playwright install chromium` → `npm run test:browser`. Serve dist with `python -m http.server 8000 --directory dist`. For GitHub Pages use Settings → Source: GitHub Actions. Deployment gated on UAT. See [release checklist](docs/RELEASE-CHECKLIST.md).

Module 1, 2, 7, routing and pra-UTS use provided lecturer materials; other topics and simulated exams are enrichment. Python Studio requires CDN access and cannot run real TCP/UDP sockets. Original PDFs not published. [Privacy](PRIVACY.md) · [Security](SECURITY.md).

## New FTP Chat Lab
[Open FTP Chat Lab](https://jxxzy.github.io/netpro.github.io/ftp-chat/) — lecturer's 10-slide topic, two browser clients, actual file bytes and SHA-256, persistent catalogue, diagnostics, quiz, journal and optional native TCP/FTP gateway. See [gateway setup](ftp-chat/README.md). Browser mode is a simulation; native mode requires the provided lecturer ZIP.

## NetPro Messenger — aplikasi nyata
[NetPro Messenger](https://netpro-messenger-1798436164.indonesiacentral.cloudapp.azure.com/) is a separate authenticated multi-user web service backed by SQLite, private FTP and WebRTC. GitHub Pages links to the service. See [implementation and deployment notes](messenger/README.md). The FTP teaching simulator remains optional and is not the submitted real chat application.

Connected LMS: https://netpro-messenger-1798436164.indonesiacentral.cloudapp.azure.com/lms/ — same account as Messenger, revision-based personal learning state, announcements, share lesson links into private/group messages. Public GitHub Pages remains the offline learning version; export/import is explicit and never overwrites existing server keys.

### NVIDIA AI tutor
Set `NETPRO_NVIDIA_API_KEY` in the NetPro Azure service. Optional `NETPRO_NVIDIA_MODEL` defaults to `nvidia/nemotron-3.5-bolt-e4b`. Authenticated AI tutor sends only the explicit question and selected public lesson context to NVIDIA NIM. No private chats, grades, credentials or raw database retrieval. API errors and rate limits are handled without fake answers. Mocked integration tests do not prove live NVIDIA connectivity.

NVIDIA live readiness is measured by a single synthetic startup inference, not just API-key presence. Explicit opt-in, 20 requests/account/day, 200/day service-wide. Automatic retrieval selects up to three public lesson excerpts. LMS preserves unsynced changes in memory for explicit export on conflict.
