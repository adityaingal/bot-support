"""Shared console logging setup.

All internal diagnostics go to stdout/stderr only.  Nothing in this module
sends messages to Discord.  The formatter produces lines like::

    [23:45:10] [INFO] Bot started successfully
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime

try:  # colorama is already a project dependency
    from colorama import Fore, Style
    try:
        from colorama import just_fix_windows_console

        just_fix_windows_console()
    except Exception:
        pass
except Exception:  # pragma: no cover - logging must never break startup
    class _NoColour:
        RESET = ""

    class _Fore:
        CYAN = GREEN = YELLOW = RED = MAGENTA = ""

    class _Style:
        RESET_ALL = ""

    Fore, Style = _Fore(), _Style()  # type: ignore[assignment]


_LEVEL_COLOURS = {
    logging.DEBUG: Fore.CYAN,
    logging.INFO: Fore.GREEN,
    logging.WARNING: Fore.YELLOW,
    logging.ERROR: Fore.RED,
    logging.CRITICAL: Fore.MAGENTA,
}

_CONFIGURED = False


class _ConsoleFormatter(logging.Formatter):
    """Timestamped, coloured, single-line console formatter."""

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        colour = _LEVEL_COLOURS.get(record.levelno, "")
        level = record.levelname
        message = record.getMessage()
        line = f"[{stamp}] [{colour}{level}{Style.RESET_ALL}] {message}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def configure_console_logging(level: int | str | None = None) -> logging.Logger:
    """Configure the root `support` logger exactly once.

    Environment:
        SUPPORT_LOG_LEVEL: DEBUG/INFO/WARNING/ERROR/CRITICAL (default INFO).
    """
    global _CONFIGURED
    logger = logging.getLogger("support")

    if level is None:
        raw = (os.getenv("SUPPORT_LOG_LEVEL") or "INFO").strip().upper()
        level = getattr(logging, raw, logging.INFO)

    logger.setLevel(level)
    logger.propagate = False

    if not _CONFIGURED:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_ConsoleFormatter())
        handler.setLevel(level)
        logger.handlers.clear()
        logger.addHandler(handler)
        _CONFIGURED = True
    else:
        for handler in logger.handlers:
            handler.setLevel(level)

    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a child of the shared `support` logger."""
    configure_console_logging()
    if name == "support":
        return logging.getLogger("support")
    return logging.getLogger(f"support.{name}")
