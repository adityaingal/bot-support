# Security

## Credentials

| Variable | Purpose | Handling |
|---|---|---|
| `TOKEN` | Discord bot token | Required. Loaded from environment/`bot/.env`; never logged, echoed, or committed. |
| `DASHBOARD_API_KEY` | Bearer key for every `/api/v1` route and `?netcheck=1` | Required. Entered by the operator in the dashboard; not embedded in the SPA. |
| `DB_BACKUP_WEBHOOK_URL` | Discord webhook used for encrypted-at-rest-by-Discord DB backups | Redacted from all HTTP logs (`utils/http.py`). |
| `LAVALINK_PASSWORD` | Music node password | Kept in environment only. |

`bot/.env` is local configuration and was never modified during the repair.
Do not commit it. `git status` shows no `.env` change.

## Authentication and authorization

- All `/api/v1/**` routes use `Depends(verify_api_key)` applied at router
  inclusion time in `api/server.py`. A missing key returns 401.
- `GET /api/status` is public and read-only. `?netcheck=1` is operator-only:
  it makes live outbound requests and can trip the REST breaker, so it
  requires the same Bearer key and returns 401 before probing.
- Prefix commands are gated by `utils/access_control.py`; interactions by
  `CommandTree.interaction_check`. Owner bypass preserves wrapped check
  metadata (`functools.wraps`) so permission requirements cannot be lost.
- `admin_ids` is **display preference data only**. The previous
  client-supplied `dev_id` field was removed from the API schema and UI:
  a value typed into a browser never proved identity. There is no per-user
  authorization in this API.

### Known limitation: shared operator key

`DASHBOARD_API_KEY` is a single shared secret. Anyone who holds it can call
every management route. There is no Discord OAuth client ID/secret/callback
configured in this repository, so Discord OAuth2 is intentionally **not**
implemented. If per-user identity or audit trails are required, add OAuth and
replace the shared-key dependency before exposing the API publicly.

## Network exposure

- CORS defaults to localhost only. Additional browser origins must be listed
  explicitly in `CORS_ORIGINS` (comma separated). The old placeholder Vercel
  domain and wildcard `*.onrender.com` regex were removed.
- Credentials are not allowed in CORS; the API expects an `Authorization`
  header, not cookies.
- Bound the API to a private network or trusted reverse proxy. The uvicorn
  thread listens on `0.0.0.0:$PORT` because Render requires it.

## Data safety

- The three pre-existing modified databases (`bot/db/fastgreet.db`,
  `bot/db/rr.db`, `bot/db/ticket.db`) were treated as user data and not
  overwritten.
- Database health checks quarantine corrupt files into `.corrupt` copies and
  apply forward-only migrations; they never delete live rows.
- `bot/utils/db_paths.py` resolves J2C/reaction-role DB paths consistently so
  API and cogs read the same file.
- Backup staging preserves relative paths, preventing root and `db/` copies
  with the same basename from overwriting each other.
- Webhook URLs are redacted before any HTTP diagnostic is logged.
- GIPHY and Spotify credentials are read from `GIPHY_API_KEY`,
  `SPOTIFY_CLIENT_ID`, and `SPOTIFY_CLIENT_SECRET`. The values previously
  embedded in source are considered compromised and must be rotated; no
  replacement value is stored in the repository.

## Console-only diagnostics

Internal activity (guild join/leave, command completion, REST breaker,
database health, API status, Lavalink lifecycle, stats) is written to stdout
through `utils/logging_setup.py`. It never sends Discord messages, DMs,
embeds, or webhooks. Discord messages are reserved for responses to user
commands and explicit feature interactions.

## Secret scan

```powershell
git diff | Select-String -Pattern 'Bot [A-Za-z0-9_-]{20,}|https://discord\.com/api/webhooks/|discordapp\.com/api/webhooks/'
```

Expected: no output. (The regression tests use obvious fake IDs such as
`111111111111111111` and the placeholder `unit-test-key`; these are not secrets.)
