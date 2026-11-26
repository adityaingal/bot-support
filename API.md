# HTTP API

The FastAPI app is built in `bot/api/server.py`. Interactive docs are served
at `/docs`; the machine-readable schema is at `/openapi.json`.

## Public routes

| Route | Purpose |
|---|---|
| `GET /` | Basic service information. |
| `GET /health` | Liveness: 200 while the process answers; body reports Discord state (`connected`/`degraded`). Always 200 during an edge ban. `HEAD` also supported. |
| `GET /ready` | Readiness: 503 until `main()` validates/restores databases, then 200. |
| `GET /api/status` | Honest split between web status and Discord gateway state, plus REST breaker snapshot. No secrets. |
| `GET /api/status?netcheck=1` | Same, plus live outbound IPv4/IPv6 diagnosis (cached 5 min). **Requires** Bearer API key. |
| `GET /dashboard` | Static operator SPA. Served from `dashboard/` when present, otherwise an inline status page. |

## Protected routes

Every `/api/v1/**` route requires:

```text
Authorization: Bearer <DASHBOARD_API_KEY>
```

| Prefix | What it manages |
|---|---|
| `/api/v1/bot` | Bot status and info (NaN-safe latency). |
| `/api/v1/guilds` | Guild list/details, prefix, automod, tickets, welcome, autoreact, antinuke, leveling, verification, logging. |
| `/api/v1/admin` | Global admin config and stats. |

Duplicate registrations of `GET`/`PATCH .../welcome` and `GET .../autoreact`
were removed; the surviving handlers keep the old `.json(exclude_none=True)`
serialization behaviour.

## Error contract

- Missing/invalid key → 401 with `{"detail": "Invalid or missing API key."}`.
- Missing `DASHBOARD_API_KEY` environment variable → 500 with an actionable detail.
- Not ready → 503 from `/ready`.
- Rate limited → SlowAPI handler (`429`).

## Dashboard

`dashboard/` is a same-origin static SPA (HTML + CSS + vanilla JS). The
operator enters the API key in the login card; it is sent as a Bearer header
and held only in browser memory. Features with no backend route are shown as
**Unavailable** rather than mocked. See `dashboard/README.md`.
