# ╔══════════════════════════════════════════════════════════════════╗
# ║                                                                  ║
# ║   ░█▀▀░█▀█░█▀▄░█▀▀░█░█   ░█▀▄░█▀▀░█░█░█▀▀                     ║
# ║   ░█░░░█░█░█░█░█▀▀░▄▀▄   ░█░█░█▀▀░▀▄▀░▀▀█                     ║
# ║   ░▀▀▀░▀▀▀░▀▀░░▀▀▀░▀░▀   ░▀▀░░▀▀▀░░▀░░▀▀▀                     ║
# ║                                                                  ║
# ║            © 2026 OGADI — All Rights Reserved                    ║
# ║                                                                  ║
# ║   discord  ──  https://discord.gg/UVRWygSpJq                    ║
# ║                                                                  ║
# ╚══════════════════════════════════════════════════════════════════╝

from fastapi import FastAPI, Depends, Header, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from pathlib import Path
import os
import socket
import time
import json
import logging
import aiohttp
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from utils.config import *


from api.routes import bot, guilds, admin
from api.dependencies import verify_api_key, limiter
from api.db_manager import db_manager
from utils.keepalive import snapshot as keepalive_snapshot
from utils.logging_setup import get_logger
from utils import cloudbreaker

_API_LOG = get_logger("api")
from utils import dbhealth

try:
    from utils import db_backup
except Exception:  # pragma: no cover
    db_backup = None

# Configure logging
logger = logging.getLogger("api_request_logs")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(message)s'))
    logger.addHandler(handler)

# --- Operator dashboard (repo-root static SPA) ----------------------------
# server.py lives at <repo>/bot/api/server.py. Resolve the dashboard from the
# repo root *relative to BOT_DIR* so the same code works locally and when
# Render deploys with rootDir: bot. If the static directory is absent (e.g. a
# bot-only deployment), /dashboard falls back to the inline status page below.
BOT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BOT_DIR.parent
DASHBOARD_DIR = REPO_ROOT / "dashboard"
DASHBOARD_ASSETS_DIR = DASHBOARD_DIR / "assets"

# --- Netcheck (?netcheck=1 on /api/status) ---------------------------------
# On-demand outbound diagnosis from inside the instance: is THIS box's
# egress IP blocked by Discord's Cloudflare edge, and does IPv6 work?
# Cached so repeated polling can never turn into a request storm.
_NETCHECK_CACHE = {"at": 0.0, "data": None}
_NETCHECK_TTL = 300.0
_PROBE_HEADERS = {"User-Agent": "DiscordBot (https://discord.com, 2.0) Python/3.11 aiohttp/3.9"}


def _require_netcheck_key(authorization: str | None) -> None:
    """Netcheck sends real requests and can trip the REST breaker.

    It is therefore an operator action, not part of the public status surface.
    """
    expected = os.getenv("DASHBOARD_API_KEY")
    if not expected:
        raise HTTPException(
            status_code=500, detail="DASHBOARD_API_KEY environment variable is not set."
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")
    if authorization[7:].strip() != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing API key.")


async def _probe_discord(family: int) -> dict:
    """GET /users/@me over one address family; 429/HTML = edge-blocked."""
    # Raw aiohttp call — bypasses cloudbreaker's HTTPClient patch. One
    # on-demand probe during a ban is fine (login probe is exempt), but
    # report the ban so other callers stay suppressed.
    out = {}
    connector = aiohttp.TCPConnector(family=family, limit=1)
    timeout = aiohttp.ClientTimeout(total=10)
    try:
        async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
            async with session.get("https://discord.com/api/v10/users/@me",
                                   headers=_PROBE_HEADERS) as resp:
                out["status"] = resp.status
                out["via"] = resp.headers.get("Via")
                if resp.status == 429:
                    out["retry_after_s"] = resp.headers.get("Retry-After")
                    out["cf_ray"] = resp.headers.get("CF-RAY")
                    try:
                        retry_after = float(resp.headers.get("Retry-After") or 0.0)
                    except (TypeError, ValueError):
                        retry_after = 0.0
                    # Long Retry-After = Cloudflare edge ban; keep REST suppressed.
                    if retry_after >= 600.0:
                        cloudbreaker.report_ban(retry_after)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


async def _netcheck() -> dict:
    """Outbound reachability report (Discord login diagnosis, no secrets)."""
    now = time.time()
    cached = _NETCHECK_CACHE["data"]
    if cached and now - _NETCHECK_CACHE["at"] < _NETCHECK_TTL:
        return {**cached, "cached_for_s": int(_NETCHECK_TTL - (now - _NETCHECK_CACHE["at"]))}
    data = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    try:
        infos = socket.getaddrinfo("discord.com", 443)
        data["discord_dns_families"] = sorted({info[0] for info in infos})  # 2=IPv4, 10=IPv6
    except Exception as e:
        data["discord_dns_error"] = f"{type(e).__name__}: {e}"
    try:
        timeout = aiohttp.ClientTimeout(total=8)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get("https://api.ipify.org") as resp:
                data["egress_ipv4"] = (await resp.text()).strip()[:64]
    except Exception as e:
        data["egress_ipv4_error"] = f"{type(e).__name__}: {e}"
    data["discord_ipv4"] = await _probe_discord(socket.AF_INET)
    data["discord_ipv6"] = await _probe_discord(socket.AF_INET6)
    _NETCHECK_CACHE.update(at=now, data=data)
    _API_LOG.info(
        "[netcheck] egress=%s discord/IPv4=%s discord/IPv6=%s",
        data.get("egress_ipv4", "?"),
        data["discord_ipv4"].get("status", data["discord_ipv4"].get("error")),
        data["discord_ipv6"].get("status", data["discord_ipv6"].get("error")),
    )
    return data


# --- Live status dashboard (/dashboard) ------------------------------------
# Self-contained HTML page (no external assets) that polls /api/status every
# 5s, shows a live clock, a ticking countdown to the next login probe, and
# the fetch latency. Works even while the bot is Cloudflare-banned.
DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Support — Live Status</title>
<style>
  * { box-sizing: border-box; margin: 0; }
  body { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
         background: #0b0f14; color: #d7e0ea; min-height: 100vh; padding: 24px; }
  h1 { font-size: 18px; letter-spacing: .08em; margin-bottom: 4px; }
  .sub { color: #7c8ea0; font-size: 12px; margin-bottom: 20px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
          gap: 12px; max-width: 960px; }
  .card { background: #121a22; border: 1px solid #1e2a36; border-radius: 10px;
          padding: 14px 16px; }
  .card h2 { font-size: 11px; text-transform: uppercase; letter-spacing: .12em;
             color: #7c8ea0; margin-bottom: 8px; font-weight: 600; }
  .big { font-size: 22px; font-weight: 700; }
  .badge { display: inline-block; padding: 3px 10px; border-radius: 999px;
           font-size: 12px; font-weight: 700; }
  .ok { background: #0f3d24; color: #4ade80; }
  .warn { background: #3d320f; color: #fbbf24; }
  .bad { background: #3d1418; color: #f87171; }
  .muted { color: #7c8ea0; }
  .err { font-size: 12px; word-break: break-all; color: #f87171; margin-top: 6px; }
  .clock { font-size: 28px; font-weight: 700; }
  #next { font-size: 28px; font-weight: 700; }
  .foot { margin-top: 20px; font-size: 11px; color: #5c6f80; max-width: 960px; }
  button { background: #1e2a36; color: #d7e0ea; border: 1px solid #2b3b4c;
           border-radius: 8px; padding: 6px 12px; cursor: pointer;
           font: inherit; font-size: 12px; }
  button:hover { background: #2b3b4c; }
</style>
</head>
<body>
  <h1>SUPPORT — LIVE STATUS</h1>
  <div class="sub">auto-refreshes every 5s · public · no login required</div>
  <div class="grid">
    <div class="card">
      <h2>Live Time</h2>
      <div class="clock" id="clock">--:--:--</div>
      <div class="muted" id="date" style="font-size:12px"></div>
    </div>
    <div class="card">
      <h2>Web Service</h2>
      <div class="big"><span class="badge" id="web">...</span></div>
      <div class="muted" style="margin-top:8px">status fetch: <span id="lat">-</span> ms</div>
    </div>
    <div class="card">
      <h2>Discord Gateway</h2>
      <div class="big"><span class="badge" id="dc">...</span></div>
      <div class="muted" id="phase" style="margin-top:8px"></div>
    </div>
    <div class="card">
      <h2>Next Login Probe</h2>
      <div id="next" class="muted">-</div>
      <div class="muted" id="attempt" style="font-size:12px"></div>
    </div>
    <div class="card">
      <h2>Discord REST</h2>
      <div class="big"><span class="badge" id="rest">...</span></div>
      <div class="muted" id="restdetail" style="margin-top:8px;font-size:12px"></div>
    </div>
    <div class="card">
      <h2>Database</h2>
      <div class="big"><span class="badge" id="db">...</span></div>
      <div class="muted" id="dbdetail" style="margin-top:8px;font-size:12px"></div>
    </div>
    <div class="card">
      <h2>Lavalink</h2>
      <div class="big"><span class="badge" id="lava">...</span></div>
      <div class="muted" id="lavdetail" style="margin-top:8px;font-size:12px"></div>
    </div>
    <div class="card">
      <h2>Guilds / Users</h2>
      <div class="big"><span id="guilds">-</span> / <span id="users">-</span></div>
    </div>
    <div class="card">
      <h2>Last Error</h2>
      <div class="err" id="err">none</div>
    </div>
  </div>
  <div class="foot">
    <button onclick="tick()">Refresh now</button>
    <span id="upd" class="muted" style="margin-left:10px"></span>
  </div>
<script>
let nextAt = null;
function pad(n) { return String(n).padStart(2, '0'); }
function clockTick() {
  const d = new Date();
  document.getElementById('clock').textContent =
    pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds());
  document.getElementById('date').textContent = d.toDateString();
  if (nextAt != null) {
    const left = Math.max(0, Math.round(nextAt - Date.now() / 1000));
    const el = document.getElementById('next');
    if (left > 0) {
      el.textContent = pad(Math.floor(left / 60)) + ':' + pad(left % 60);
      el.className = 'muted';
    } else {
      el.textContent = 'probing...';
      el.className = 'big';
    }
  }
}
async function tick() {
  const t0 = performance.now();
  try {
    const r = await fetch('/api/status', { cache: 'no-store' });
    const ms = Math.round(performance.now() - t0);
    const d = await r.json();
    document.getElementById('lat').textContent = ms;
    const web = document.getElementById('web');
    web.textContent = 'ONLINE'; web.className = 'badge ok';
    const dc = document.getElementById('dc');
    const st = (d.discord && d.discord.status) || 'offline';
    if (st === 'online') { dc.textContent = 'ONLINE'; dc.className = 'badge ok'; }
    else if (st === 'starting') { dc.textContent = 'STARTING'; dc.className = 'badge warn'; }
    else { dc.textContent = 'OFFLINE'; dc.className = 'badge bad'; }
    const ph = (d.discord && d.discord.phase) || '';
    document.getElementById('phase').textContent = ph ? ('phase: ' + ph) : '';
    const restNow = d.rest || {};
    const nr = (restNow.cooldown_remaining_s > 0) ? restNow.cooldown_remaining_s
              : ((d.discord && d.discord.next_retry_in_s) || null);
    if (nr != null && st !== 'online') {
      nextAt = Date.now() / 1000 + nr;
    } else {
      nextAt = null;
      document.getElementById('next').textContent = st === 'online' ? 'connected' : '-';
    }
    const at = d.discord && d.discord.attempt;
    document.getElementById('attempt').textContent = at != null ? ('attempt ' + at) : '';
    document.getElementById('guilds').textContent = (d.guilds != null) ? d.guilds : '-';
    document.getElementById('users').textContent = (d.users != null) ? d.users : '-';
    const le = (d.discord && d.discord.last_error) || '';
    document.getElementById('err').textContent = le || 'none';
    // REST state machine (full lifecycle: STARTING/CONNECTING/CONNECTED/
    // RATE_LIMITED/EDGE_BLOCKED/RECOVERING/DEGRADED/FAILED)
    const rest = d.rest || {};
    const restEl = document.getElementById('rest');
    const rs = rest.state || 'unknown';
    restEl.textContent = rs;
    let restCls = 'bad';
    if (rs === 'CONNECTED') restCls = 'ok';
    else if (rs === 'RECOVERING') restCls = 'warn';
    else if (rs === 'RATE_LIMITED' || rs === 'STARTING' || rs === 'CONNECTING'
             || rs === 'DEGRADED' || rs === 'unknown') restCls = 'warn';
    restEl.className = 'badge ' + restCls;
    let rd = [];
    if (rest.cf_ray) rd.push('CF-RAY ' + rest.cf_ray);
    if (rest.classification) rd.push(rest.classification);
    if (rest.cooldown_remaining_s > 0) rd.push('cooldown ' + Math.round(rest.cooldown_remaining_s) + 's left');
    if (rest.next_attempt_utc) rd.push('next attempt ' + rest.next_attempt_utc);
    if (rest.last_ok) {
      const age = Math.max(0, Math.round(Date.now() / 1000 - rest.last_ok));
      rd.push('last success ' + (age < 90 ? age + 's' : Math.round(age / 60) + 'm') + ' ago');
    }
    document.getElementById('restdetail').textContent = rd.join(' · ') || 'idle';
    // Database
    const db = d.database || {};
    const dbEl = document.getElementById('db');
    const dbs = db.status || 'unknown';
    dbEl.textContent = String(dbs).toUpperCase();
    dbEl.className = 'badge ' + (dbs === 'healthy' ? 'ok' : (dbs === 'degraded' ? 'bad' : 'warn'));
    const bk = db.backup || {};
    document.getElementById('dbdetail').textContent =
      (db.databases || 0) + ' dbs · corrupt ' + (db.corrupt || 0) +
      ' · backup ' + (bk.last_status || '-') + (bk.op_in_progress ? ' · ' + bk.op_in_progress : '');
    // Lavalink
    const lv = d.lavalink || {};
    const lvEl = document.getElementById('lava');
    const lvs = lv.status || 'unknown';
    lvEl.textContent = String(lvs).toUpperCase();
    lvEl.className = 'badge ' + (lvs === 'connected' ? 'ok' : (lvs === 'disconnected' ? 'warn' : 'bad'));
    document.getElementById('lavdetail').textContent =
      (lv.connected != null) ? (lv.connected + '/' + (lv.nodes || 0) + ' nodes') : '';
    document.getElementById('upd').textContent =
      'status updated ' + ((d.discord && d.discord.updated) || '?') + ' · fetched in ' + ms + ' ms';
  } catch (e) {
    document.getElementById('err').textContent = 'status fetch failed: ' + e;
  }
}
clockTick(); setInterval(clockTick, 1000);
tick(); setInterval(tick, 5000);
</script>
</body>
</html>
"""

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Setup: Nothing special needed for now
    yield
    # Shutdown: Close all shared database connections
    await db_manager.close_all()

def create_app() -> FastAPI:
    """
    Initializes the FastAPI application for the CodeX Bot Dashboard.
    The bot instance will be attached to app.state.bot in CodeX.py at runtime.
    """
    app = FastAPI(
        title=f"{BRAND_NAME} Bot API",
        description=f"REST API to manage the {BRAND_NAME} Discord Bot features",
        version="1.0",
        lifespan=lifespan
    )

    # Liveness (/health) is always 200 while the process answers. Readiness is
    # explicit: main() sets this to True only after databases validated and
    # restored, so a browser cannot drive a half-migrated database.
    app.state.ready = False

    # Structured Logging Middleware
    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start_time = time.time()
        response = await call_next(request)
        process_time = time.time() - start_time
        
        log_data = {
            "timestamp": time.strftime('%Y-%m-%d %H:%M:%S'),
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round(process_time * 1000, 2),
            "client_ip": request.client.host if request.client else "unknown"
        }
        
        logger.info(json.dumps(log_data))
        return response

    # Attach limiter and handler
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)

    # CORS is only needed when a browser app is hosted on a *different* origin.
    # The bundled dashboard is same-origin, so the default is localhost only.
    # Operators add their real frontend origin via CORS_ORIGINS (comma
    # separated). No placeholder domains or wildcard *.onrender.com regex:
    # those would let any Render app read a protected API from a browser.
    _allowed_origins = [
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "").split(",")
        if o.strip()
    ] or ["http://localhost:3000", "http://127.0.0.1:3000"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(dict.fromkeys(_allowed_origins)),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    # Static SPA assets. check_dir=False keeps app creation safe on bot-only
    # deployments where the repo-root dashboard/ directory is not shipped.
    app.mount(
        "/dashboard-assets",
        StaticFiles(directory=str(DASHBOARD_ASSETS_DIR), check_dir=False),
        name="dashboard-assets",
    )

    # Register Routers
    # Keep health checks public for Render; protect all dashboard data routes.
    protected = [Depends(verify_api_key)]
    app.include_router(bot.router, prefix="/api/v1/bot", tags=["Bot"], dependencies=protected)
    app.include_router(guilds.router, prefix="/api/v1/guilds", tags=["Guilds"], dependencies=protected)
    app.include_router(admin.router, prefix="/api/v1/admin", tags=["Admin"], dependencies=protected)

    @app.get("/", summary="API Root", description="Returns basic API information and online status.")
    async def root():
        return {
            "status": "online",
            "bot_name": BRAND_NAME,
            "api_version": "1.0"
        }

    @app.head("/", summary="API Root (HEAD)", include_in_schema=False)
    async def root_head():
        # Uptime monitors and CDNs often probe with HEAD; FastAPI does not map
        # HEAD to GET automatically, so answer it explicitly (body-less).
        return Response(status_code=200)

    @app.get("/api/status", summary="Service status",
             description="Web service status vs Discord gateway status. Public, lightweight, no secrets. "
                         "?netcheck=1 requires a Bearer API key because it performs live outbound probes.")
    async def api_status(
        netcheck: str | None = None,
        authorization: str | None = Header(default=None),
    ):
        """Honest split between the HTTP service and the Discord connection.

        Web ONLINE does NOT imply Discord ONLINE - the two are reported
        separately and guild/user counts are only included when the gateway
        is actually ready (never invented).
        """
        bot = getattr(app.state, "bot", None)
        state = _discord_state(bot)

        payload = {
            "service": BRAND_NAME,
            "web": {"status": "online"},
            "discord": {
                "status": {"connected": "online", "connecting": "starting"}.get(state, "offline"),
                "connected": state == "connected",
            },
            "keepalive": keepalive_snapshot(),
        }

        # REST recovery state (cloudbreaker state machine — no secrets).
        try:
            payload["rest"] = cloudbreaker.snapshot()
        except Exception:
            payload["rest"] = {"state": "unknown"}

        # Database health + backup status.
        try:
            health = dbhealth.get_health()
            payload["database"] = {
                "status": health.get("status", "unchecked"),
                "databases": health.get("databases", 0),
                "size_bytes": health.get("size_bytes", 0),
                "corrupt": len(health.get("corrupt") or []),
                "repaired": len(health.get("repaired") or []),
                "last_integrity_check": health.get("last_integrity_check"),
            }
        except Exception:
            payload["database"] = {"status": "unknown"}
        if db_backup is not None:
            try:
                st = db_backup.get_status()
                payload["database"]["backup"] = {
                    "enabled": st.get("enabled"),
                    "last_backup": st.get("last_backup_time"),
                    "last_status": st.get("last_backup_status"),
                    "last_restore": st.get("last_restore_time"),
                    "op_in_progress": st.get("op_in_progress"),
                    "interval_s": st.get("interval_seconds"),
                }
            except Exception:
                pass

        # Lavalink node state (read-only pool inspection).
        try:
            import wavelink
            nodes = list(wavelink.Pool.nodes.values())
            connected = sum(
                1 for n in nodes
                if str(getattr(n, "status", "" )).endswith("CONNECTED")
            )
            payload["lavalink"] = {
                "status": "connected" if connected else ("disconnected" if nodes else "unavailable"),
                "nodes": len(nodes),
                "connected": connected,
            }
        except Exception:
            payload["lavalink"] = {"status": "unknown"}

        # Startup diagnostics (no secrets): lets you see WHY the bot is not
        # online from a single GET instead of digging through Render logs.
        startup = getattr(app.state, "startup", None)
        if isinstance(startup, dict) and startup.get("phase") not in (None, "init"):
            payload["discord"]["phase"] = startup.get("phase")
            for key in ("attempt", "last_error", "next_retry_in"):
                if startup.get(key) is not None:
                    payload["discord"][key if key != "next_retry_in" else "next_retry_in_s"] = startup[key]
            if startup.get("updated"):
                payload["discord"]["updated"] = startup["updated"]
        if state == "connected" and bot is not None:
            try:
                payload["guilds"] = len(bot.guilds)
                payload["users"] = sum(g.member_count or 0 for g in bot.guilds)
            except Exception:
                pass
        if netcheck == "1":
            _require_netcheck_key(authorization)
            try:
                payload["netcheck"] = await _netcheck()
            except Exception as e:
                payload["netcheck"] = {"error": f"{type(e).__name__}: {e}"}
        return payload

    @app.head("/api/status", summary="Service status (HEAD)", include_in_schema=False)
    async def api_status_head():
        return Response(status_code=200)

    @app.get("/dashboard", summary="Operator Dashboard",
             description="Responsive operator SPA served from dashboard/index.html when present. "
                         "Public status cards poll /api/status every 5 seconds; management panels "
                         "use the protected /api/v1 routes with a Bearer API key. Falls back to the "
                         "built-in lightweight status page on bot-only deployments.",
             response_class=HTMLResponse)
    async def dashboard():
        index = DASHBOARD_DIR / "index.html"
        if index.is_file():
            return FileResponse(index, media_type="text/html")
        return HTMLResponse(DASHBOARD_HTML)

    @app.get("/ready", summary="Readiness Check",
             description="200 only after databases are validated/restored. 503 while starting.")
    async def ready():
        """Readiness for load balancers and operators.

        Deliberately distinct from /health: a Discord outage must keep the
        service alive (liveness), but an unvalidated database must not be
        considered ready to serve management traffic.
        """
        if not getattr(app.state, "ready", False):
            return JSONResponse(
                status_code=503,
                content={"status": "starting", "service": BRAND_NAME},
            )
        return {"status": "ready", "service": BRAND_NAME}

    @app.get("/health", summary="Health Check", description="Performs a health check for container orchestration and uptime monitoring.")
    async def health():
        """Honest health report for Render.

        Always answers HTTP 200 while the process is alive (a transient
        Discord outage must not make Render restart a working service), but
        never claims the Discord side is healthy when it is not.
        """
        bot = getattr(app.state, "bot", None)
        discord_state = _discord_state(bot)

        return {
            "status": "ok" if discord_state == "connected" else "degraded",
            "service": BRAND_NAME,
            "discord": discord_state,
        }

    @app.head("/health", summary="Health Check (HEAD)", include_in_schema=False)
    async def health_head():
        # Same contract as GET /health: 200 whenever the process answers.
        return Response(status_code=200)

    return app


def _discord_state(bot) -> str:
    """Report gateway state for plain and auto-sharded clients.

    ``AutoShardedClient`` never populates ``client.ws`` (sockets live on the
    per-shard objects), so checking ``ws`` alone would wrongly report
    ``disconnected`` for a healthy sharded bot.
    """
    if bot is None:
        return "disconnected"
    try:
        if bot.is_closed():
            return "disconnected"

        ws = getattr(bot, "ws", None)
        if ws is not None:
            return "connected" if getattr(ws, "open", False) else "disconnected"

        shards = getattr(bot, "shards", None)
        if isinstance(shards, dict):
            if not shards:
                return "connecting"
            open_shards = 0
            for info in shards.values():
                try:
                    closed = info.is_closed()
                except Exception:
                    closed = True
                if not closed:
                    open_shards += 1
            if open_shards == len(shards):
                return "connected"
            return "connecting" if open_shards else "disconnected"

        return "connected" if bot.is_ready() else "connecting"
    except Exception:
        return "disconnected"
