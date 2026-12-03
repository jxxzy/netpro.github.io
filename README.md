# Network Academy 2026

Independent Network Programming learning companion (MTI74112), D4 Teknik Informatika ULBI. Inspired by [Algoritima1](https://github.com/jxxzy/algoritima1).

**17 topics, 25 pages, 149 questions** (51 concept questions and 98 numerical variants). Per-line review, native practicals, Python Studio, multi-file manager, flowchart builder, achievements, journal generator, assessment history and offline PWA.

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
