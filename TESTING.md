# Testing

## Environment

Verified on Python 3.11.9, Windows 11. Python 3.14+ is rejected at startup
(`discord.py`/`aiohttp` login failure). Tests use mocks and temporary SQLite
files; they never require a real Discord token, OAuth app, or Lavalink node.

## Commands

From the repository root (`bot-support/`):

```powershell
python -m compileall -q bot
python -m pytest -q bot/tests
node --check dashboard/assets/app.js
git diff --check
```

Last full run:

```text
python -m compileall -q bot      -> exit 0
python -m pytest -q bot/tests    -> 118 passed, 1 warning, 27 subtests passed
node --check dashboard/assets/app.js -> exit 0
git diff --check                 -> exit 0 (one LF/CRLF advisory warning only)
```

The single warning is the pre-existing `audioop` deprecation emitted by
`discord.py` on Python 3.11. The CRLF advisory is cosmetic (a rewritten file
uses LF while the repository stores CRLF) and does not indicate whitespace
errors.

## Test suites

| File | Covers |
|---|---|
| `bot/tests/test_say_regression.py` | `msg`/`say` forbidden, success, and generic failure paths |
| `bot/tests/test_api_guilds_regressions.py` | duplicate routes, ticket `staff_roles`, J2C/RR DB paths, backup staging collision |
| `bot/tests/test_access_control_regressions.py` | wrapped permission checks, prefix/interaction gates, subcommands |
| `bot/tests/test_api_downtime.py` | `/health`, `/api/status`, dashboard while Discord is edge-banned; netcheck auth |
| `bot/tests/test_console_only_regressions.py` | console formatter, per-guild stats/feature config, no hardcoded IDs, no automatic Discord announcements |
| `bot/tests/test_runtime_hardening.py` | readiness, CORS, NaN latency, admin config auth honesty, cloudbreaker task cleanup |
| `bot/tests/test_dm_event_regressions.py` | DM guards in guild-only listeners, DM help fallback, music guild check, full CommandInvokeError traceback |
| `bot/tests/test_configuration_hardening.py` | environment-only third-party credentials, JSON missing-file defaults and atomic writes, bounded game waits, Pillow 10 font API |
| `bot/tests/test_owner_bypass.py`, plus pre-existing suites | inherited baseline behaviour |

## What is not covered

- Real Discord gateway login, interaction delivery, and slash-command sync.
- Real Lavalink audio playback or node failover.
- Browser end-to-end flows requiring a live API key and guild data.
- Exhaustive antinuke/automod event behaviour across every rule combination.

These paths were reviewed statically and exercised with mocks only. They are
listed as limitations in `REPAIR_REPORT.md`, not claimed as verified.
