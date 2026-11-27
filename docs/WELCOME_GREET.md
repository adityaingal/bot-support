# Advanced Welcome (`/greet`) — Usage & Reference

## Commands

| Command | Access | Purpose |
| --- | --- | --- |
| `/greet` | Administrator / bot owner | Opens the configuration interface (paste modal, upload instructions, help). Bare prefix `>greet` still shows command help. |
| `/greet upload <attachment>` | Administrator / bot owner | Upload a `.js`, `.json`, or `.txt` config file (max 256 KiB). |
| `/greet test` | Administrator / bot owner | Report channel, config type, auto-delete and enabled status, then send a live preview to the configured channel. |
| `/greet edit` | Administrator / bot owner | Legacy field-by-field editor (kept for compatibility). |
| `/greet enable` | Administrator / bot owner | Resume join greetings without changing the saved config. |
| `/greet disable` | Administrator / bot owner | Pause join greetings without deleting the saved config. |
| `/greet config` | Administrator / bot owner | Show the saved config, channel, auto-delete and status. |
| `/greet reset` | Administrator / bot owner | Delete the saved config (confirmation required). |

`>greet setup`, `>greet channel`, `>greet autodelete` and their aliases are unchanged.
The old `disable` alias on `reset` was removed because it collided with `/greet disable`.

## Configuring

Run `/greet`, then choose **Paste JSON**. The popup accepts up to 4000 characters.
For longer configs use `/greet upload` with a file attachment (Discord modals cannot
accept files, so the upload button explains this).

Two syntaxes are accepted:

1. **JSON** (strict-ish): quoted keys and values, `null` for empty fields.
2. **JavaScript-style object literal**: unquoted keys, single quotes, `//` and `/* */`
   comments, trailing commas, `null` / `true` / `false`, hex numbers such as `0x2f3136`.

JavaScript is **never executed**. Only literals are parsed — function calls, variables,
arithmetic and other expressions are rejected.

### Example (JSON)

```json
{
  "message": "Welcome {user} to {server_name}!",
  "title": "{server_name}",
  "description": "Check out #general — we're glad you're here.",
  "color": "#2f3136",
  "footer_text": "Member #{server_membercount}",
  "footer_icon": "{user_avatar}",
  "author_name": "Community Team",
  "author_icon": null,
  "thumbnail": "{user_avatar}",
  "image": "https://example.com/banner.png"
}
```

### Example (JS-style)

```js
{
  // single quotes and bare keys are fine
  message: 'Welcome {USER} to {SERVER_NAME}!',
  title: '{server_name}',
  color: 0x2f3136,
  footer_text: '{server_membercount}',
  image: 'https://example.com/{user_id}.png',
}
```

### Fields

| Field | Type | Limit | Notes |
| --- | --- | --- | --- |
| `message` | string / null | 2000 | Sent as normal message content above the embed. |
| `title` | string / null | 256 | Embed title. |
| `description` | string / null | 4096 | Embed description. |
| `color` | string / int / null | — | `#RRGGBB`, `#RGB`, `0xRRGGBB`, or integer `0`–`16777215`. Normalised to `#RRGGBB`. |
| `footer_text` | string / null | 2048 | Embed footer text. |
| `footer_icon` | URL / placeholder / null | 2048 | `http(s)` URL or a supported placeholder. |
| `author_name` | string / null | 256 | Embed author name. |
| `author_icon` | URL / placeholder / null | 2048 | Same rules as `footer_icon`. |
| `thumbnail` | URL / placeholder / null | 2048 | Same rules as `footer_icon`. |
| `image` | URL / placeholder / null | 2048 | Same rules as `footer_icon`. |

At least one of `message`, `title` or `description` is required. Combined embed text
(title + description + footer + author) may not exceed 6000 characters. Unknown fields
are rejected with their names listed in the error.

## Placeholders

Case-insensitive: `{USER}` and `{user}` are equivalent. Unknown placeholders are left
untouched in the output.

`{user}` · `{user_avatar}` · `{user_name}` · `{user_id}` · `{user_nick}` ·
`{user_joindate}` · `{user_createdate}` · `{server_name}` · `{server_id}` ·
`{server_membercount}` · `{server_icon}` · `{timestamp}`

URL fields accept a *single* supported placeholder (e.g. `{user_avatar}`), or a full
`http://` / `https://` URL. Literal text such as `YOUR_IMAGE_URL` is rejected — replace
it with a real URL, a placeholder, or `null`.

## Storage & migration

Configs live in `bot/db/welcome.db` in the existing `welcome` table's `embed_data`
JSON column, keyed by `guild_id`. One idempotent migration adds
`enabled INTEGER NOT NULL DEFAULT 1`; existing rows keep their data and are treated as
enabled. Saving uses an UPSERT that preserves `channel_id` and `auto_delete_duration`,
and never touches other guilds' rows. All SQL is parameterised. No restart is needed —
the join listener reads the DB on each event.

## Security notes

- Uploads are checked by extension, declared size, actual byte size and UTF-8 decoding.
- Config text is parsed with a restricted tokenizer + `ast.literal_eval`; no `eval`,
  no JS runtime, no arbitrary file writes, no path traversal.
- All configuration buttons, the modal and upload commands are restricted to the
  command author / administrators / owner, with ephemeral responses.
