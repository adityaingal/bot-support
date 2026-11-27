"""Safe helpers for the advanced ``/greet`` welcome configuration.

This module contains no bot state and never executes uploaded code.  JavaScript
object *literals* are accepted by tokenising the input and rebuilding a Python
literal for :func:`ast.literal_eval`; function calls, names and other expressions
are rejected before evaluation.  JSON is a strict subset of what is accepted.

All configuration is stored in the existing ``welcome.db`` table.  The only
schema addition is an ``enabled`` flag (default 1), which lets ``/greet enable``
and ``/greet disable`` preserve the configured message instead of deleting it.
"""

from __future__ import annotations

import ast
import json
import os
import re
import sqlite3
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple
from urllib.parse import urlparse

from utils.db_paths import resolve_db_path

WELCOME_DB_PATH = resolve_db_path("welcome.db")

MAX_MODAL_CHARS = 4000          # discord.ui.TextInput hard limit
MAX_UPLOAD_BYTES = 256 * 1024   # 256 KiB is plenty for a welcome config
MAX_CONFIG_CHARS = 200_000      # defensive ceiling before tokenising

PLACEHOLDERS: Tuple[str, ...] = (
    "user",
    "user_avatar",
    "user_name",
    "user_id",
    "user_nick",
    "user_joindate",
    "user_createdate",
    "server_name",
    "server_id",
    "server_membercount",
    "server_icon",
    "timestamp",
)

TEXT_FIELDS: Tuple[str, ...] = (
    "message",
    "title",
    "description",
    "footer_text",
    "footer_icon",
    "author_name",
    "author_icon",
    "thumbnail",
    "image",
)

URL_FIELDS: Tuple[str, ...] = (
    "footer_icon",
    "author_icon",
    "thumbnail",
    "image",
)

ALLOWED_FIELDS: Tuple[str, ...] = TEXT_FIELDS + ("color",)

FIELD_LIMITS: Dict[str, int] = {
    "message": 2000,      # Discord message content
    "title": 256,
    "description": 4096,
    "footer_text": 2048,
    "author_name": 256,
}

TOTAL_EMBED_LIMIT = 6000
URL_MAX_LENGTH = 2048
DEFAULT_COLOR = 0x2F3136

_PLACEHOLDER_RE = re.compile(r"\{\w+\}")
_KNOWN_PLACEHOLDERS = {p.lower() for p in PLACEHOLDERS}

_TOKEN_RE = re.compile(
    r"""
      (?P<ws>\s+)
    | (?P<comment>//[^\r\n]*|/\*.*?\*/)
    | (?P<string>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*")
    | (?P<number>0[xX][0-9a-fA-F]+|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?)
    | (?P<ident>[A-Za-z_$][A-Za-z0-9_$]*)
    | (?P<punct>[{}\[\]:,])
    """,
    re.VERBOSE | re.DOTALL,
)


class WelcomeConfigError(ValueError):
    """Raised when submitted configuration is malformed or invalid."""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _tokenise(text: str) -> List[Tuple[str, str]]:
    tokens: List[Tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if match is None:
            raise WelcomeConfigError(
                f"Unsupported character {text[pos]!r} at position {pos}. "
                "Use JSON or a plain JavaScript-style object literal."
            )
        tokens.append((match.lastgroup or "punct", match.group()))
        pos = match.end()
    return tokens


def _next_significant(tokens: List[Tuple[str, str]], index: int) -> Optional[Tuple[str, str]]:
    for kind, value in tokens[index + 1:]:
        if kind not in ("ws", "comment"):
            return kind, value
    return None


def _normalise_js_like(text: str) -> str:
    """Turn a restricted JS object literal into a Python literal string."""
    tokens = _tokenise(text)
    out: List[str] = []

    for index, (kind, value) in enumerate(tokens):
        if kind in ("ws", "comment"):
            continue

        # Ignore trailing commas before } or ].
        if kind == "punct" and value == ",":
            following = _next_significant(tokens, index)
            if following is None or following[1] in ("}", "]"):
                continue

        if kind == "string":
            # Python accepts both quote styles, so the token can be passed
            # straight to ast.literal_eval.
            out.append(value)
        elif kind == "number":
            if value.lower().startswith("0x"):
                out.append(str(int(value, 16)))
            else:
                out.append(value)
        elif kind == "ident":
            following = _next_significant(tokens, index)
            is_key = following is not None and following[0] == "punct" and following[1] == ":"
            if is_key:
                out.append(json.dumps(value))
            elif value in ("null", "true", "false"):
                out.append({"null": "None", "true": "True", "false": "False"}[value])
            else:
                raise WelcomeConfigError(
                    f"Unsupported value {value!r}. Only literals (strings, numbers, "
                    "null, true, false) are allowed."
                )
        else:
            out.append(value)

    return "".join(out)


def _normalise_color(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bool):
        raise WelcomeConfigError("color must be a hex string, an integer, or null.")

    if isinstance(value, int):
        if not 0 <= value <= 0xFFFFFF:
            raise WelcomeConfigError("color integer must be between 0 and 16777215.")
        return "#%06X" % value

    if not isinstance(value, str):
        raise WelcomeConfigError("color must be a hex string, an integer, or null.")

    raw = value.strip()
    if not raw:
        return None
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    elif raw.startswith("#"):
        raw = raw[1:]
    if re.fullmatch(r"[0-9a-fA-F]{3}", raw):
        raw = "".join(char * 2 for char in raw)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", raw):
        raise WelcomeConfigError(
            "color must look like #RRGGBB, #RGB, 0xRRGGBB, an integer, or null."
        )
    return "#" + raw.upper()


def _validate_url(key: str, value: str) -> str:
    text = value.strip()
    if not text:
        return ""
    if len(text) > URL_MAX_LENGTH:
        raise WelcomeConfigError(f"{key} URL is too long (max {URL_MAX_LENGTH} characters).")

    if _PLACEHOLDER_RE.fullmatch(text):
        if text[1:-1].lower() not in _KNOWN_PLACEHOLDERS:
            raise WelcomeConfigError(
                f"{key} uses unknown placeholder {text}. Supported placeholders: "
                + ", ".join(PLACEHOLDERS)
            )
        return text

    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise WelcomeConfigError(
            f"{key} must be a full http:// or https:// URL, or a supported "
            "placeholder such as {user_avatar}."
        )
    return text


def validate_config(raw: Any) -> Dict[str, Any]:
    """Validate and normalise a parsed configuration object."""
    if not isinstance(raw, Mapping):
        raise WelcomeConfigError("Configuration must be an object, e.g. { ... }.")

    unknown = sorted(set(raw) - set(ALLOWED_FIELDS))
    if unknown:
        raise WelcomeConfigError(
            "Unknown configuration field(s): " + ", ".join(unknown)
            + ". Allowed fields: " + ", ".join(ALLOWED_FIELDS)
        )

    result: Dict[str, Any] = {}
    for field in ALLOWED_FIELDS:
        value = raw.get(field)

        if field == "color":
            result[field] = _normalise_color(value)
            continue

        if value is None:
            result[field] = None
            continue
        if not isinstance(value, str):
            raise WelcomeConfigError(f"{field} must be a string or null.")

        value = value.strip()
        limit = FIELD_LIMITS.get(field)
        if limit and len(value) > limit:
            raise WelcomeConfigError(
                f"{field} is {len(value)} characters; Discord allows {limit}."
            )
        result[field] = _validate_url(field, value) if field in URL_FIELDS else value

    if not any(result.get(field) for field in ("message", "title", "description")):
        raise WelcomeConfigError(
            "Provide at least one of message, title, or description."
        )

    total = sum(len(result.get(field) or "") for field in (
        "title", "description", "footer_text", "author_name"
    ))
    if total > TOTAL_EMBED_LIMIT:
        raise WelcomeConfigError(
            f"Combined embed text is {total} characters; Discord allows "
            f"{TOTAL_EMBED_LIMIT}."
        )

    return result


def parse_config(text: str) -> Dict[str, Any]:
    """Parse JSON or a safe JavaScript-object-like literal into a config dict."""
    if not isinstance(text, str):
        raise WelcomeConfigError("Configuration must be text.")
    if len(text) > MAX_CONFIG_CHARS:
        raise WelcomeConfigError(
            f"Configuration is too large (max {MAX_CONFIG_CHARS} characters). "
            "Shorten it or use a smaller file."
        )
    if not text.strip():
        raise WelcomeConfigError("Configuration is empty.")

    try:
        parsed = ast.literal_eval(_normalise_js_like(text.strip()))
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        raise WelcomeConfigError(
            "Invalid configuration syntax. Check braces, quotes and commas. "
            f"Details: {exc}"
        ) from exc

    return validate_config(parsed)


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def format_placeholders(text: Optional[str], values: Mapping[str, Any]) -> str:
    """Resolve {name} placeholders case-insensitively; keep unknown ones intact."""
    if not text:
        return ""
    lowered = {str(key).lower(): value for key, value in values.items()}

    def replace(match: "re.Match[str]") -> str:
        token = match.group(1).lower()
        if token in lowered:
            return str(lowered[token])
        return match.group(0)

    return re.sub(r"\{(\w+)\}", replace, text)


def _format_date(value: Any, fallback: Any) -> str:
    moment = value or fallback
    try:
        return moment.strftime("%a, %b %d, %Y")
    except (AttributeError, TypeError):
        return str(moment)


def _format_dt(moment: Any) -> str:
    try:
        return f"<t:{int(moment.timestamp())}:F>"
    except (AttributeError, TypeError, ValueError, OverflowError):
        return str(moment)


def placeholder_values(member: Any, guild: Any, now: Any = None) -> Dict[str, Any]:
    """Build the placeholder mapping from a Discord member and guild."""
    created = getattr(member, "created_at", None)
    joined = getattr(member, "joined_at", None) or created or now
    avatar = getattr(member, "avatar", None)
    guild_icon = getattr(guild, "icon", None)
    moment = now or created or joined

    return {
        "user": getattr(member, "mention", str(member)),
        "user_avatar": getattr(avatar, "url", None) or getattr(
            getattr(member, "default_avatar", None), "url", ""
        ),
        "user_name": getattr(member, "name", str(member)),
        "user_id": getattr(member, "id", 0),
        "user_nick": getattr(member, "display_name", getattr(member, "name", str(member))),
        "user_joindate": _format_date(joined, moment),
        "user_createdate": _format_date(created, moment),
        "server_name": getattr(guild, "name", "this server"),
        "server_id": getattr(guild, "id", 0),
        "server_membercount": getattr(guild, "member_count", 0),
        "server_icon": getattr(guild_icon, "url", None)
        or "https://cdn.discordapp.com/embed/avatars/0.png",
        "timestamp": _format_dt(moment),
    }


def _clamp(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def _safe_url(value: str) -> Optional[str]:
    if not value:
        return None
    if _PLACEHOLDER_RE.fullmatch(value):
        return value
    parsed = urlparse(value)
    return value if parsed.scheme.lower() in ("http", "https") and parsed.netloc else None


def _color_int(value: Any) -> int:
    if not value:
        return DEFAULT_COLOR
    raw = str(value).lstrip("#")
    if raw.lower().startswith("0x"):
        raw = raw[2:]
    try:
        return int(raw, 16)
    except ValueError:
        return DEFAULT_COLOR


def build_welcome(cfg: Mapping[str, Any], values: Mapping[str, Any]) -> Tuple[Optional[str], Any]:
    """Render a saved config into ``(content, discord.Embed)``.

    Discord's own limits are re-applied here because placeholders can expand
    after the raw configuration was validated.
    """
    import discord  # local import keeps the pure helpers importable without discord.py

    content = format_placeholders(cfg.get("message") or "", values).strip()
    content = _clamp(content, 2000) if content else None

    title = _clamp(format_placeholders(cfg.get("title") or "", values), 256)
    description = _clamp(format_placeholders(cfg.get("description") or "", values), 4096)
    footer_text = _clamp(format_placeholders(cfg.get("footer_text") or "", values), 2048)
    author_name = _clamp(format_placeholders(cfg.get("author_name") or "", values), 256)

    embed = discord.Embed(
        title=title or None,
        description=description or None,
        color=_color_int(cfg.get("color")),
    )
    embed.timestamp = discord.utils.utcnow()

    footer_icon = _safe_url(format_placeholders(cfg.get("footer_icon") or "", values))
    author_icon = _safe_url(format_placeholders(cfg.get("author_icon") or "", values))
    thumbnail = _safe_url(format_placeholders(cfg.get("thumbnail") or "", values))
    image = _safe_url(format_placeholders(cfg.get("image") or "", values))

    if footer_text:
        embed.set_footer(text=footer_text, icon_url=footer_icon or None)
    if author_name:
        embed.set_author(name=author_name, icon_url=author_icon or None)
    if thumbnail:
        embed.set_thumbnail(url=thumbnail)
    if image:
        embed.set_image(url=image)

    total = sum(len(part or "") for part in (title, description, footer_text, author_name))
    if total > TOTAL_EMBED_LIMIT and description:
        excess = total - TOTAL_EMBED_LIMIT
        embed.description = description[: max(0, len(description) - excess)]
    return content, embed


# ---------------------------------------------------------------------------
# SQLite helpers
# ---------------------------------------------------------------------------

def ensure_schema(db_path: Optional[str] = None) -> str:
    """Create/upgrade the welcome table without touching existing rows."""
    path = db_path or WELCOME_DB_PATH
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)

    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS welcome (
                guild_id INTEGER PRIMARY KEY,
                welcome_type TEXT,
                welcome_message TEXT,
                channel_id INTEGER,
                embed_data TEXT,
                auto_delete_duration INTEGER,
                enabled INTEGER NOT NULL DEFAULT 1
            )"""
        )
        columns = {row[1] for row in conn.execute("PRAGMA table_info(welcome)")}
        if "enabled" not in columns:
            conn.execute(
                "ALTER TABLE welcome ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1"
            )
        conn.commit()
    finally:
        conn.close()
    return path


def save_config(
    guild_id: int,
    cfg: Mapping[str, Any],
    db_path: Optional[str] = None,
) -> None:
    """Save a validated embed config for one guild, preserving channel/autodelete."""
    path = ensure_schema(db_path)
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            """INSERT INTO welcome
               (guild_id, welcome_type, welcome_message, channel_id,
                embed_data, auto_delete_duration, enabled)
               VALUES (?, 'embed', ?, NULL, ?, NULL, 1)
               ON CONFLICT(guild_id) DO UPDATE SET
                   welcome_type = 'embed',
                   welcome_message = excluded.welcome_message,
                   embed_data = excluded.embed_data,
                   enabled = 1""",
            (int(guild_id), cfg.get("message") or "", json.dumps(dict(cfg))),
        )
        conn.commit()
    finally:
        conn.close()


def set_enabled(guild_id: int, enabled: bool, db_path: Optional[str] = None) -> int:
    """Enable or disable greetings for one guild without deleting its config."""
    path = ensure_schema(db_path)
    conn = sqlite3.connect(path)
    try:
        cursor = conn.execute(
            "UPDATE welcome SET enabled = ? WHERE guild_id = ?",
            (1 if enabled else 0, int(guild_id)),
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


def pretty_config(cfg: Mapping[str, Any]) -> str:
    """Return a paste-friendly copy of a saved config."""
    return json.dumps(dict(cfg), indent=4, ensure_ascii=False)
