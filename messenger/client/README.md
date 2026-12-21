# NetPro Messenger client architecture

The Messenger UI keeps the WhatsApp/Telegram-style shell, but feature ownership is split by domain. The browser loads classic scripts in the order declared by `../index.html`; this preserves the existing runtime contract while allowing each feature to evolve independently.

```text
messenger/
├── index.html                     # app shell and accessible DOM regions
├── client/
│   ├── core/
│   │   ├── runtime.js             # DOM helpers, API client, shared state, modal/errors
│   │   └── navigation.js          # desktop/mobile navigation and view switching
│   ├── features/
│   │   ├── auth.js                # login, register, logout, profile basics
│   │   ├── contacts.js            # search, contacts, inbox list
│   │   ├── private-chat.js        # DM messages, reply, reaction, deletion, upload
│   │   ├── private-calls.js       # 1:1 WebRTC calls and signaling
│   │   ├── group-chat.js           # group list, membership, group messages
│   │   ├── group-calls.js          # group WebRTC mesh calls
│   │   ├── dashboard.js            # User/Admin/Superadmin role dashboard
│   │   └── media.js                # avatar, stories, recording, push notifications
│   ├── diagnostics/
│   │   └── turn.js                 # authenticated TURN allocation/relay tests
│   └── styles/
│       └── messenger.css           # shared visual system and responsive shell
├── legacy/
│   └── app.js                      # compatibility endpoint only; not loaded by the shell
├── server.py                       # Flask composition root and shared infrastructure
├── features.py                     # direct-message feature routes
├── groups.py                       # group routes and persistence
├── group_calls.py                  # group call signaling routes
├── lms.py                          # LMS integration routes
├── nvidia_ai.py                    # Ucok AI routes
├── push_service.py                 # Web Push routes
├── drive_storage.py                # Google Drive storage adapter
├── backup.py                       # encrypted backup routes
└── transport.py                    # internal TCP message transport
```

## UI ownership

- `AppShell`: header, left conversation rail, central conversation pane, mobile bottom navigation.
- `ConversationRail`: search, private/group tabs, unread badges, recency previews.
- `ConversationPane`: private chat and group chat share the same message-bubble and composer language.
- `RoleDashboard`: one role-aware dashboard surface; it does not replace the Messenger shell for Admin/Superadmin.
- `CallSurface`: private and group calls stay feature modules, but reuse the same dialogs and media controls.

The role boundary is intentional: platform permissions remain server-enforced, while the frontend only changes visible actions. Admin and Superadmin can enter Messenger mode and see the same chat layout as a normal User without leaking moderation or infrastructure data into the conversation UI.

## Loading contract

`server.py` exposes `/client/<path:name>` for modular assets. `/app.js` remains available as a temporary compatibility endpoint for older cached clients and serves `legacy/app.js`; the active shell no longer loads it.

When a module needs a new shared dependency, add it to `core/runtime.js` or create a focused core module before adding cross-feature coupling. Do not add new feature logic back into `legacy/app.js`.
