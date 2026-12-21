# Legacy client

`app.js` is retained only for the `/app.js` compatibility endpoint while older browser caches expire. The active Messenger shell loads the modular client under `client/` and does not execute this file.

New UI or feature work must go into `client/core`, `client/features`, or `client/diagnostics`.
