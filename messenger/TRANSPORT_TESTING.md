# NetPro Messenger transport verification

The Messenger production API is HTTPS and session-authenticated. Its internal TCP bridge binds only to `127.0.0.1`, uses a 4-byte big-endian length prefix, validates UTF-8 JSON objects, authenticates every frame with HMAC-SHA256, bounds concurrent handlers, applies socket timeouts, retries transient connects, and supports clean shutdown.

## Automated evidence

Run from the repository root:

```bash
python -m unittest messenger.test_server messenger.test_transport -v
find messenger/client messenger/legacy -type f -name '*.js' -print0 | xargs -0 -n1 node --check
```

The transport regression suite covers:

- UTF-8, emoji, and embedded newline data without delimiter ambiguity.
- Oversized frame rejection before a large buffer is allocated.
- Eight simultaneous clients and bounded handler completion.
- One transient connection refusal followed by successful reconnect.
- Clean shutdown and post-shutdown rejection.

## Three-client proof

Use three independent browser sessions against the HTTPS Messenger URL. Log in with three different test accounts, send a message from each account, and save:

1. The three session windows showing different accounts.
2. The received message and timestamp in each destination chat.
3. The server deployment log containing the transport event count.
4. The `/api/admin/network` result from a Superadmin session, with secrets and credentials redacted.

Do not expose passwords, cookies, TURN credentials, Drive tokens, or HMAC material in screenshots.

## Packet capture

For a local lab-only capture, capture the loopback interface while running the transport test. The payload is length-prefixed JSON and the internal frame contains a signature, not the shared HMAC secret. Production user traffic remains HTTPS at the Railway edge. Redact account identifiers and any message content before attaching a capture to a report.

## Platform notes

The test suite uses Python's cross-platform `socketserver`, `socket.create_connection`, UTF-8, and explicit network timeouts. Run the same commands on Windows PowerShell, Linux, and macOS. The expected result is all tests passing; an unavailable dependency or blocked local socket must be recorded as an environment blocker rather than marked PASS.
