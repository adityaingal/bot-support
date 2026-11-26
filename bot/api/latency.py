"""Convert Discord's gateway latency into safe JSON numbers.

``bot.latency`` is ``NaN`` before the first HEARTBEAT_ACK (and can become
``NaN`` again after a reconnect). JSON has no NaN literal, so FastAPI returns
HTTP 500 with ``Out of range float values are not JSON compliant``. Treat any
missing/non-finite/negative value as "unknown" and report 0 ms instead.
"""

from __future__ import annotations

import math


def latency_ms(bot) -> float:
    """Return gateway latency in milliseconds, or 0.0 when it is unknown."""
    raw = getattr(bot, "latency", None)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(value) or value < 0:
        return 0.0
    return round(value * 1000.0, 2)
