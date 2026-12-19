# Security

## Reporting a problem

Do not open a public issue for a security problem. Write to the owner privately through GitHub
(`Security` tab → `Report a vulnerability`, if private reporting is on) or the contact on the owner's GitHub profile.
Expect a first answer within 14 days.

## Rules every agent follows

- No key, token, seed or secret value in a file, commit, log, chat or report. Name where it lives, never what it is.
- Workspace lines in handoff entries record environment variable **names** only.
- `node .agents/handoff.mjs release-check` scans every tracked file for key patterns before a release.
- Deploys, sends, payouts and anything that signs stay with the owner.

## The HTTP/MCP server (R-SEC-1, 2026-12-19)

Safe by default: it listens on 127.0.0.1 only, sends no CORS wildcard, and its file tools read only under one root.
To reach it from another machine, the owner sets these environment variables (names only; values never committed):

| Setting | What it does |
| --- | --- |
| `HONEYCOMB_HTTP_TOKEN` | bearer token. Required before the server will bind anything but loopback; once set, every route but `GET /health` answers 401 without `Authorization: Bearer <token>`. |
| `HONEYCOMB_CORS_ORIGINS` | comma list of browser origins (for example `https://cockpit.example`) that get CORS headers. A `*` entry is ignored. Unset: no browser origin may call it. |
| `HONEYCOMB_SCAN_ROOT` | the only directory `scan_directory` and `audit_code` may read. Unset: the app's own root. |

The bind host is the caller's `host` argument (the Dockerfile's `--host 0.0.0.0`), so a container that keeps that
flag must also have `HONEYCOMB_HTTP_TOKEN` set or it refuses to start.
