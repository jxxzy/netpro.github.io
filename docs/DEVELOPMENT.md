# Development

Node 22+, Python 3.12. Run npm install, npm test, npm run build, npx playwright install chromium, npm run test:browser. Serve dist with python -m http.server 8000 --directory dist. Root also supports static hosting. Each route has its own HTML and shared runtime. Original module IDs are immutable to preserve browser progress. Lesson JSON snapshots and browser datasets must agree: build validates drift. Update cache name for changed assets. GitHub Pages Settings → Source: GitHub Actions.
