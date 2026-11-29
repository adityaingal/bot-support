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

import os
import json
import random
import hashlib
import discord
from utils.emoji import FORWARD, ICONLOAD, ICONS_MUSIC, ICONS_PAUSE, ICONS_WARNING_ALT1, MUSICSTOP_ICONS, MUSIC_ALT1, MUTE, REWIND, REWIND_ALT1, SHUFFLE, SKIP, TICK, WARNING, ZMUSICPAUSE, ZPLUS, ZUNMUTE
from discord.ext import commands, tasks
import datetime
from discord.ui import Button, View, LayoutView, TextDisplay, Separator, Container, ActionRow
import wavelink
from wavelink.enums import TrackSource
from utils import Paginator, DescriptionEmbedPaginator
from core import Cog, zyrox, Context
from PIL import Image, ImageDraw, ImageFont, ImageOps
import io
import aiohttp
from typing import cast
import asyncio
from utils.Tools import *
from utils.cv2 import CV2, build_container, CV2Embed
from utils.logging_setup import get_logger

_LOG = get_logger("music")
track_histories = {}
import base64
import re
from utils.config import *

SPOTIFY_TRACK_REGEX = r"https?://open\.spotify\.com/track/([a-zA-Z0-9]+)"
SPOTIFY_PLAYLIST_REGEX = r"https?://open\.spotify\.com/playlist/([a-zA-Z0-9]+)"
SPOTIFY_ALBUM_REGEX = r"https?://open\.spotify\.com/album/([a-zA-Z0-9]+)"


class VoiceJoinError(Exception):
    """A voice join was refused for a known, user-fixable reason."""

    def __init__(self, reason: str, detail: str = ""):
        self.reason = reason
        self.detail = detail
        super().__init__(detail or reason)

class SpotifyAPI:
    BASE_URL = "https://api.spotify.com/v1"

    def __init__(self, client_id, client_secret):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token = None

    async def get_token(self):
        if not self.client_id or not self.client_secret:
            raise RuntimeError("Spotify credentials are not configured")
        auth_url = "https://accounts.spotify.com/api/token"
        auth_value = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode('utf-8')).decode('utf-8')
        headers = {"Authorization": f"Basic {auth_value}"}
        data = {"grant_type": "client_credentials"}
        async with aiohttp.ClientSession() as session:
            async with session.post(auth_url, headers=headers, data=data) as response:
                text = await response.text()
                if response.status != 200:
                    raise Exception(f"Failed to fetch token: {response.status}, response: {text}")
                self.token = (await response.json()).get("access_token")

    async def get(self, endpoint, params=None):
        retries = 2
        for attempt in range(retries):
            if not self.token or attempt > 0:
                await self.get_token()

            url = f"{self.BASE_URL}/{endpoint}"
            headers = {"Authorization": f"Bearer {self.token}"}
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers=headers, params=params) as response:
                    if response.status == 401 and attempt < retries - 1:
                        continue
                    elif response.status != 200:
                        raise Exception(f"Failed to fetch data from Spotify: {response.status}")
                    return await response.json()
        raise Exception("Exceeded max retries to fetch Spotify data")

    
    async def get_track(self, track_id):
        return await self.get(f"tracks/{track_id}")

    async def get_playlist(self, playlist_id):
        return await self.get(f"playlists/{playlist_id}")

spotify_api = SpotifyAPI(
    os.getenv("SPOTIFY_CLIENT_ID", "").strip(),
    os.getenv("SPOTIFY_CLIENT_SECRET", "").strip(),
)
class PlatformSelectView(LayoutView):
    def __init__(self, ctx, query):
        super().__init__(timeout=60)
        self.ctx = ctx
        self.query = query

        platforms = [
            ("YouTube", "ytsearch", discord.ButtonStyle.red),
            ("JioSaavn", "jssearch", discord.ButtonStyle.green),
            ("SoundCloud", "scsearch", discord.ButtonStyle.grey),
        ]
        buttons = []
        for name, source, style in platforms:
            btn = Button(label=name, style=style)
            btn.callback = self.create_callback(source)
            buttons.append(btn)

        container = build_container(
            TextDisplay("**Select a platform to search from:**"),
            Separator(visible=True),
            TextDisplay("Click a button below to choose."),
            Separator(visible=True),
            ActionRow(*buttons),
        )
        self.add_item(container)

    def create_callback(self, source):
        async def callback(interaction: discord.Interaction):
            if interaction.user != self.ctx.author:
                await interaction.response.send_message("Only the command author can select a platform.", ephemeral=True)
                return
            await interaction.response.send_message(f"Searching...", ephemeral=True)
            await self.perform_search(source)
            await interaction.message.delete()
        return callback

    async def perform_search(self, source):
        results = await wavelink.Playable.search(self.query, source=source)
        if not results:
            return await self.ctx.send(view=CV2("No results found."))

        top_results = results[:5]
        await self.ctx.send(view=SearchResultView(self.ctx, top_results, self.query, source))

    

class SearchResultView(LayoutView):
    def __init__(self, ctx, results, query="", source=""):
        super().__init__(timeout=60)
        self.ctx = ctx
        self.results = results

        lines = [f"**Top 5 Results for '{query}'**", ""]
        for i, track in enumerate(results, start=1):
            dur = f"{track.length // 1000 // 60}:{track.length // 1000 % 60:02d}"
            lines.append(f"`{i}.` **{track.title}** • `{dur}`")

        buttons = []
        for i in range(min(5, len(results))):
            btn = Button(label=str(i + 1), style=discord.ButtonStyle.primary)
            btn.callback = self.create_callback(i)
            buttons.append(btn)

        container = build_container(
            TextDisplay("\n".join(lines)),
            Separator(visible=True),
            ActionRow(*buttons),
        )
        self.add_item(container)

    def create_callback(self, index):
        async def callback(interaction: discord.Interaction):
            if interaction.user != self.ctx.author:
                await interaction.response.send_message("Only the command author can select a track.", ephemeral=True)
                return

            track = self.results[index]
            vc = self.ctx.voice_client
            if vc is None or not vc.connected:
                if not self.ctx.author.voice:
                    await interaction.response.send_message(
                        "You need to be in a voice channel first.", ephemeral=True)
                    return
                if await self.ctx.cog.wait_for_node() is None:
                    await interaction.response.send_message(
                        "The music node isn't ready yet — try again in a few seconds. "
                        f"({self.ctx.cog.node_status_text()})", ephemeral=True)
                    return
                try:
                    vc = await self.ctx.cog.join_voice(self.ctx.author.voice.channel)
                except VoiceJoinError as e:
                    await interaction.response.send_message(e.detail, ephemeral=True)
                    return
                except wavelink.ChannelTimeoutException:
                    await interaction.response.send_message(
                        "Couldn't connect to voice in time (30s) — the voice server "
                        "or music node didn't respond. Try again in a few seconds.",
                        ephemeral=True)
                    return
                except wavelink.InvalidNodeException:
                    await interaction.response.send_message(
                        "The music node isn't ready yet — try again in a few seconds. "
                        f"({self.ctx.cog.node_status_text()})", ephemeral=True)
                    return
                except discord.ClientException:
                    await interaction.response.send_message(
                        "I'm already connected to a different voice channel. Use "
                        "`/disconnect` first, or pick a track from the channel I'm in.",
                        ephemeral=True)
                    return
            vc.ctx = self.ctx

            if not vc.playing:
                await vc.play(track)
                await interaction.response.send_message(f"Started playing `{track.title}`.")
                await self.ctx.cog.display_player_embed(vc, track, self.ctx)
            else:
                await vc.queue.put_wait(track)
                await interaction.response.send_message(f"Added `{track.title}` to the queue.")

        return callback


class MusicControlView(LayoutView):
    def __init__(self, player, ctx, track=None, autoplay=False):
        super().__init__(timeout=None)
        self.player = player
        self.ctx = ctx
        self._build_ui(track, autoplay)

    def _build_ui(self, track=None, autoplay=False):
        from discord.ui import Section, Thumbnail, TextDisplay

        items = []

        if track:
            sec = track.length // 1000
            duration = f"{sec // 60:02d}:{sec % 60:02d}"
            
            requester = self.ctx.author.display_name
            if autoplay: requester += " (Autoplay)"

            title_text = f"**Now Playing [{track.title}]({track.uri})**"
            items.append(TextDisplay(title_text))

            bullet_text = (
                f"• **Author:** `{track.author}`\n"
                f"• **Duration:** `{duration}`\n"
                f"• **Requester:** {requester}"
            )

            if getattr(track, 'artwork', None):
                accessory = Thumbnail(media=track.artwork)
                items.append(Section(TextDisplay(bullet_text), accessory=accessory))
            else:
                items.append(TextDisplay(bullet_text))

        # Row 1 buttons (Main 5 from screenshot with exact styles)
        btn_pause = Button(emoji=ICONS_PAUSE, label="Pause", style=discord.ButtonStyle.primary)
        btn_skip = Button(emoji=SKIP, label="Skip", style=discord.ButtonStyle.secondary)
        btn_stop = Button(emoji=MUSICSTOP_ICONS, label="Stop", style=discord.ButtonStyle.danger)
        btn_loop = Button(emoji=ICONLOAD, label="Loop", style=discord.ButtonStyle.secondary)
        btn_autoplay = Button(emoji=ZUNMUTE, label="Autoplay", style=discord.ButtonStyle.secondary)

        # Row 2 buttons (Remaining controls)
        btn_prev = Button(emoji=REWIND, style=discord.ButtonStyle.secondary)
        btn_shuffle = Button(emoji=SHUFFLE, style=discord.ButtonStyle.secondary)
        btn_rewind = Button(emoji=REWIND_ALT1, style=discord.ButtonStyle.secondary)
        btn_forward = Button(emoji=FORWARD, style=discord.ButtonStyle.secondary)
        btn_replay = Button(emoji=ICONS_MUSIC, style=discord.ButtonStyle.secondary)

        btn_pause.callback = self._cb_pause
        btn_skip.callback = self._cb_skip
        btn_stop.callback = self._cb_stop
        btn_loop.callback = self._cb_loop
        btn_autoplay.callback = self._cb_autoplay

        btn_prev.callback = self._cb_previous
        btn_shuffle.callback = self._cb_shuffle
        btn_rewind.callback = self._cb_rewind
        btn_forward.callback = self._cb_forward
        btn_replay.callback = self._cb_replay

        items.append(ActionRow(btn_pause, btn_skip, btn_stop, btn_loop, btn_autoplay))
        items.append(ActionRow(btn_prev, btn_shuffle, btn_rewind, btn_forward, btn_replay))

        container = build_container(*items)
        self.add_item(container)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not self.ctx.voice_client or not self.player.playing:
            await interaction.response.send_message("I'm not currently playing this anymore.", ephemeral=True)
            return False
        if interaction.user in self.ctx.voice_client.channel.members:
            return True
        await interaction.response.send_message("Only members in the same voice channel can control the player.", ephemeral=True)
        return False

    async def _cb_autoplay(self, interaction):
        self.player.autoplay = (
            wavelink.AutoPlayMode.enabled if self.player.autoplay != wavelink.AutoPlayMode.enabled else wavelink.AutoPlayMode.disabled
        )
        await interaction.response.send_message(f"Autoplay {'enabled' if self.player.autoplay == wavelink.AutoPlayMode.enabled else 'disabled'} by **{interaction.user.display_name}**.")

    async def _cb_previous(self, interaction):
        guild_id = interaction.guild.id
        if guild_id in track_histories and len(track_histories[guild_id]) > 1:
            track_histories[guild_id].pop()
            previous_track = track_histories[guild_id][-1]
            if self.player.playing:
                await self.player.stop()
            await self.ctx.voice_client.queue.put_wait(previous_track)
            await interaction.response.send_message(f"Playing previous track: `{previous_track.title}`.")
        else:
            await interaction.response.send_message("No previous track available.", ephemeral=True)

    async def _cb_pause(self, interaction):
        if self.player.paused:
            await self.player.pause(False)
            await self.player.channel.edit(status=f"{ICONS_PAUSE} Playing: {self.player.current.title}")
            await interaction.response.send_message(f"Resumed by **{interaction.user.display_name}**.")
        elif self.player.playing:
            await self.player.pause(True)
            await self.player.channel.edit(status=f"{ICONS_PAUSE} Paused: {self.player.current.title}")
            await interaction.response.send_message(f"Paused by **{interaction.user.display_name}**.")

    async def _cb_skip(self, interaction):
        if self.player.autoplay == wavelink.AutoPlayMode.enabled:
            await self.player.stop()
            return await interaction.response.send_message(f"Skipped by **{interaction.user.display_name}**.")
        if self.player and self.player.playing and not self.player.queue.is_empty:
            await self.player.stop()
            await interaction.response.send_message(f"Skipped by **{interaction.user.display_name}**.")
        else:
            await interaction.response.send_message("No song in queue to skip.", ephemeral=True)

    async def _cb_loop(self, interaction):
        self.player.queue.mode = wavelink.QueueMode.loop if self.player.queue.mode != wavelink.QueueMode.loop else wavelink.QueueMode.normal
        await interaction.response.send_message(f"Loop {'enabled' if self.player.queue.mode == wavelink.QueueMode.loop else 'disabled'} by **{interaction.user.display_name}**.")

    async def _cb_shuffle(self, interaction):
        if self.player.queue:
            random.shuffle(self.player.queue)
            await interaction.response.send_message(f"Queue shuffled by **{interaction.user.display_name}**.")
        else:
            await interaction.response.send_message("Queue is empty.", ephemeral=True)

    async def _cb_rewind(self, interaction):
        if self.player.playing:
            new_position = max(self.player.position - 10000, 0)
            await self.player.seek(new_position)
            await interaction.response.send_message("Rewinded 10 seconds.", ephemeral=True)
        else:
            await interaction.response.send_message("No track is currently playing.", ephemeral=True)

    async def _cb_stop(self, interaction):
        if self.player:
            voice_channel = self.player.channel
            if voice_channel:
                await voice_channel.edit(status=None)
            guild_id = getattr(getattr(self.player, "guild", None), "id", None)
            await self.player.disconnect()
            if guild_id is not None:
                self._cancel_inactivity(guild_id)
            await interaction.response.send_message(f"Stopped and disconnected by **{interaction.user.display_name}**.")
        else:
            await interaction.response.send_message("Not connected.", ephemeral=True)

    async def _cb_forward(self, interaction):
        if self.player.playing:
            new_position = min(self.player.position + 10000, self.player.current.length)
            await self.player.seek(new_position)
            await interaction.response.send_message("Forwarded 10 seconds.", ephemeral=True)
        else:
            await interaction.response.send_message("No track is currently playing.", ephemeral=True)

    async def _cb_replay(self, interaction):
        if self.player.playing:
            await self.player.seek(0)
            await interaction.response.send_message("Replaying the current track.", ephemeral=True)
        else:
            await interaction.response.send_message("No track is currently playing.", ephemeral=True)


class Music(commands.Cog):
    def __init__(self, client: zyrox):
        self.client = client
        # Human-readable progress of connect_nodes(), surfaced to the user when
        # a command has to say the node is not ready yet. Set before the task is
        # scheduled so it is always readable.
        self.node_state = "connecting to Lavalink"
        # Single reconnect loop. A mid-run Lavalink drop must be able to restart
        # it without spawning a second copy (which would double-probe nodes).
        self._node_connect_task: asyncio.Task | None = None
        self._schedule_node_connect()
        # A node can stay "CONNECTED" (websocket alive) while its REST API is
        # dead, so voice joins still time out. Track rapid timeouts to reload it.
        self._voice_timeout_streak = 0
        self._last_voice_timeout_at = 0.0
        # guild_id -> (channel_id, retries): voice sessions that were live when
        # the node dropped. Rejoined automatically once a node is ready again.
        self._rejoin_queue: dict[int, tuple[int, int]] = {}
        # Only one rejoin pass at a time. Multiple "node ready" / health ticks
        # used to run this concurrently and force-disconnect the same player
        # again and again (join -> leave -> join loop).
        self._restore_task: asyncio.Task | None = None
        self._last_health_reconnect = 0.0
        self.client.loop.create_task(self.monitor_inactivity())
        # A silently dead node may not dispatch `node_disconnected`. This
        # watchdog notices "no usable node" within seconds instead of waiting
        # for the next voice timeout or manual `lr`.
        self._health_task = self.client.loop.create_task(self.monitor_lavalink_health())

        self.inactivity_timeout = 120 
        self.player_inactivity = {}
        # Defensive: no rate limit on any music command, including join/leave.
        # discord.py expects a CooldownMapping; an empty mapping disables the
        # check without breaking _prepare_cooldowns().
        for command in self.get_commands():
            command._buckets = commands.CooldownMapping(
                None, commands.BucketType.user
            )

    async def cog_check(self, ctx: commands.Context) -> bool:
        """Voice commands need a guild; DM users get the clean NoPrivateMessage reply."""
        if ctx.guild is None:
            raise commands.NoPrivateMessage(
                "Music commands can only be used in a server."
            )
        return True

    def node_status_text(self) -> str:
        """Short description of why no playable node exists (or which one does)."""
        nodes = list(wavelink.Pool.nodes.values())
        connected = [n for n in nodes if n.status is wavelink.NodeStatus.CONNECTED]
        if connected:
            standby = len(connected) - 1
            suffix = f" (+{standby} standby)" if standby else ""
            return f"connected to {connected[0].uri}{suffix}"
        if nodes:
            states = ", ".join(f"{n.uri}={n.status.name}" for n in nodes)
            return f"node(s) open but not ready ({states})"
        return self.node_state

    @staticmethod
    def _node_identifier(uri: str) -> str:
        """Stable Pool identifier so reconnects replace, not duplicate, a node."""
        digest = hashlib.sha1(uri.rstrip("/").encode("utf-8")).hexdigest()[:12]
        return f"lava-{digest}"

    @staticmethod
    def _connected_uris() -> set[str]:
        return {
            node.uri.rstrip("/")
            for node in wavelink.Pool.nodes.values()
            if node.status is wavelink.NodeStatus.CONNECTED
        }

    @staticmethod
    def _reconnect_delay() -> float:
        """Short retry only; never wait longer than 5 seconds."""
        try:
            delay = float(os.getenv("LAVALINK_RECONNECT_DELAY", "5"))
        except (TypeError, ValueError):
            delay = 5.0
        return max(2.0, min(5.0, delay))

    @staticmethod
    def _target_node_count() -> int:
        """Primary plus up to two standby nodes for instant failover."""
        try:
            standby = int(os.getenv("LAVALINK_STANDBY_NODES", "1"))
        except (TypeError, ValueError):
            standby = 1
        return max(1, min(3, 1 + max(0, standby)))

    def _schedule_node_connect(self, *, force: bool = False) -> None:
        """Run exactly one connect_nodes() loop; optionally restart it."""
        task = self._node_connect_task
        if task is not None and not task.done():
            if not force:
                return
            task.cancel()
        self._node_connect_task = self.client.loop.create_task(self.connect_nodes())

    async def monitor_inactivity(self):
        while True:
            for guild in self.client.guilds:
                await self.check_inactivity(guild.id)
            # Safety net: a queued rejoin may be added after the ready event
            # fired, so retry on the next tick while a node is available.
            if self._rejoin_queue:
                try:
                    wavelink.Pool.get_node()
                    self._schedule_restore_voice_sessions()
                except Exception:
                    pass
            await asyncio.sleep(60)

    async def _check_lavalink_health(self) -> bool:
        """Force a fast reconnect if no usable node exists and none is pending.

        Returns True when the system is healthy or already recovering. This is
        split out of the loop so the decision is directly testable.
        """
        try:
            wavelink.Pool.get_node()
            return True
        except Exception:
            pass

        task = self._node_connect_task
        if task is not None and not task.done():
            # The reconnect loop is already probing; don't restart it every
            # tick or it would never finish a candidate scan.
            return True

        now = asyncio.get_running_loop().time()
        if now - self._last_health_reconnect < 10:
            return True
        self._last_health_reconnect = now
        self.node_state = "health check: no usable Lavalink node — reconnecting"
        _LOG.warning("[Music] Health check found no usable Lavalink node - reconnecting now")
        self._schedule_node_connect(force=True)
        return False

    async def monitor_lavalink_health(self):
        while True:
            await asyncio.sleep(5)
            try:
                await self._check_lavalink_health()
            except Exception as exc:
                _LOG.debug("[Music] Health check skipped: %s: %s", type(exc).__name__, exc)

    async def wait_for_node(self, timeout: float = 15.0):
        """Wait until a Lavalink node in the Pool reaches CONNECTED state.

        Public nodes need a moment after startup (and can drop mid-run). Joining
        before that makes wavelink raise a misleading 30s ChannelTimeoutException
        because the voice update can never be dispatched to the node.
        """
        for _ in range(int(timeout / 0.5)):
            try:
                return wavelink.Pool.get_node()
            except wavelink.InvalidNodeException:
                await asyncio.sleep(0.5)
        _LOG.warning(
            "[Music] wait_for_node timed out after %ss: %s",
            timeout,
            self.node_status_text(),
        )
        return None

    async def reload_nodes(self) -> None:
        """Force-close every Lavalink node and schedule a fresh connection."""
        self.node_state = "reloading Lavalink nodes..."
        nodes = list(wavelink.Pool.nodes.values())
        lavalink_node = getattr(self.client, "lavalink_node", None)
        if lavalink_node is not None and lavalink_node not in nodes:
            nodes.append(lavalink_node)
        for node in nodes:
            await self._close_node(node)
        self.client.lavalink_node = None
        self._schedule_node_connect(force=True)
        _LOG.info("[Music] Lavalink node reload scheduled")

    async def clear_stuck_voice(self, guild: discord.Guild) -> None:
        """Remove a half-open voice client left behind by a failed join.

        wavelink's connect() raises ChannelTimeoutException, which is NOT an
        asyncio.TimeoutError, so discord.py's Connectable.connect() skips its
        cleanup branch and the dead player stays registered. Every later join
        then fails with ClientException ("Already connected to a voice
        channel") even though the bot is not in any voice channel.
        """
        vc = guild.voice_client
        if vc is not None:
            try:
                await vc.disconnect(force=True)
            except Exception:
                pass
        try:
            guild._state._remove_voice_client(guild.id)
        except Exception:
            pass
        try:
            await guild.change_voice_state(channel=None)
        except Exception:
            pass
        await asyncio.sleep(1.0)

    def _schedule_restore_voice_sessions(self) -> None:
        """Run a single rejoin pass even if several events ask for one."""
        if self._restore_task is not None and not self._restore_task.done():
            return
        self._restore_task = self.client.loop.create_task(
            self.restore_voice_sessions()
        )

    async def restore_voice_sessions(self) -> None:
        """Rejoin voice channels that were live before the node dropped.

        Never tear down a healthy connection just because the node recovered.
        That used to produce a join -> leave -> join loop on every node flap.
        """
        targets = dict(self._rejoin_queue)
        self._rejoin_queue.clear()
        for guild_id, (channel_id, tries) in targets.items():
            channel = self.client.get_channel(channel_id)
            if channel is None:
                continue

            existing = channel.guild.voice_client
            current = getattr(existing, "channel", None)
            if existing is not None and getattr(existing, "connected", False):
                if current is not None and current.id == channel_id:
                    _LOG.info(
                        "[Music] Already in voice channel %s (guild %s); "
                        "skipping rejoin",
                        channel.name, guild_id,
                    )
                    continue
                # Connected somewhere else in the same guild: move instead of
                # disconnecting and reconnecting (no audible leave/join cycle).
                try:
                    await existing.move_to(channel)
                    _LOG.info(
                        "[Music] Moved to voice channel %s (guild %s) after node recovery",
                        channel.name, guild_id,
                    )
                    continue
                except Exception as exc:
                    _LOG.warning(
                        "[Music] Could not move player in guild %s (%s): %s: %s",
                        guild_id, channel.name, type(exc).__name__, exc,
                    )

            try:
                await self.clear_stuck_voice(channel.guild)
                await self.join_voice(channel, attempts=2)
                _LOG.info(
                    "[Music] Auto-rejoined voice channel %s (guild %s) after node recovery",
                    channel.name, guild_id,
                )
            except Exception as e:
                if tries < 3:
                    self._rejoin_queue[guild_id] = (channel_id, tries + 1)
                _LOG.warning(
                    "[Music] Auto-rejoin failed for guild %s (%s): %s: %s",
                    guild_id, channel.name, type(e).__name__, e,
                )

    async def join_voice(self, channel, *, attempts: int = 2):
        """Connect a wavelink Player to ``channel``.

        Pre-checks Connect/Speak, clears any dead voice client left by an
        earlier failed join, and retries once after a timeout (re-verifying
        the Lavalink node first). Raises VoiceJoinError, wavelink exceptions
        or discord.ClientException for the caller to turn into a message.
        """
        guild = channel.guild
        # Already in the requested channel: nothing to join, so never trigger a
        # leave/rejoin cycle from a duplicate event or health tick.
        existing = guild.voice_client
        if (existing is not None
                and getattr(existing, "connected", False)
                and getattr(existing, "channel", None) is not None
                and existing.channel.id == channel.id):
            return existing
        me = guild.me
        if me is not None:
            perms = channel.permissions_for(me)
            if not perms.connect or not perms.speak:
                raise VoiceJoinError(
                    "permissions",
                    f"I need the **Connect** and **Speak** permissions in "
                    f"{channel.mention} before I can join.",
                )

        last_error: Exception = RuntimeError("voice join did not run")
        for attempt in range(attempts):
            try:
                return await channel.connect(cls=wavelink.Player)
            except wavelink.InvalidNodeException as e:
                raise e
            except (wavelink.ChannelTimeoutException,
                    discord.ClientException,
                    asyncio.TimeoutError) as e:
                # Never tear down a genuinely live connection elsewhere (the
                # caller handles move_to) — only clear dead/half-open ones.
                existing = guild.voice_client
                if (isinstance(e, discord.ClientException)
                        and existing is not None
                        and existing.connected):
                    raise
                last_error = e
                _LOG.warning(
                    "[Music] Voice join %s/%s to %s (guild %s) failed: %s: %s | %s",
                    attempt + 1, attempts, channel.name, guild.id,
                    type(e).__name__, e, self.node_status_text(),
                )
                now = asyncio.get_running_loop().time()
                if now - self._last_voice_timeout_at > 120:
                    self._voice_timeout_streak = 0
                self._voice_timeout_streak += 1
                self._last_voice_timeout_at = now
                if attempt == attempts - 1:
                    if self._voice_timeout_streak >= 3:
                        # Three timeouts inside two minutes: the node is
                        # probably half-dead even though its socket is up.
                        streak = self._voice_timeout_streak
                        self._voice_timeout_streak = 0
                        _LOG.warning(
                            "[Music] %s consecutive voice timeouts - reloading Lavalink node",
                            streak,
                        )
                        asyncio.create_task(self.reload_nodes())
                        self._rejoin_queue[guild.id] = (channel.id, 0)
                    raise
                await self.clear_stuck_voice(guild)
                if await self.wait_for_node(timeout=5.0) is None:
                    # The node went away mid-join. Queue this channel so it is
                    # joined automatically once a healthy node is back.
                    self._schedule_node_connect()
                    self._rejoin_queue[guild.id] = (channel.id, 0)
                    raise VoiceJoinError(
                        "node",
                        "The music node dropped — reconnecting automatically. "
                        "I'll join this voice channel as soon as it's back; no command needed.",
                    )
        raise last_error

    def _cancel_inactivity(self, guild_id) -> None:
        """Stop any pending inactivity disconnect for a guild."""
        task = self.player_inactivity.pop(guild_id, None)
        if task is not None and not task.done():
            task.cancel()

    async def check_inactivity(self, guild_id):
        guild = self.client.get_guild(guild_id)
        if not guild:
            return

        player = next(
            (vc for vc in self.client.voice_clients if vc.guild.id == guild.id),
            None,
        )
        channel = getattr(player, "channel", None) if player else None
        alone = (
            player is not None
            and getattr(player, "connected", False)
            and getattr(player, "playing", False)
            and channel is not None
            and len(channel.members) == 1
        )

        task = self.player_inactivity.get(guild_id)
        if not alone:
            # Someone joined, playback stopped, or the bot left: cancel the
            # pending timer so it can never disconnect an active session.
            if task is not None and not task.done():
                task.cancel()
            self.player_inactivity.pop(guild_id, None)
            return

        if task is not None and not task.done():
            return
        self.player_inactivity[guild_id] = self.client.loop.create_task(
            self.inactivity_timer(guild_id, channel.id)
        )

    async def inactivity_timer(self, guild_id, channel_id):
        try:
            await asyncio.sleep(self.inactivity_timeout)
            player = next(
                (vc for vc in self.client.voice_clients if vc.guild.id == guild_id),
                None,
            )
            channel = getattr(player, "channel", None) if player else None
            # Re-check the channel the bot is actually in. The old code looked
            # at guild.voice_channels[0], which could be a different, empty
            # channel and disconnected a busy player.
            if (
                player is None
                or not getattr(player, "connected", False)
                or not getattr(player, "playing", False)
                or channel is None
                or channel.id != channel_id
                or len(channel.members) != 1
            ):
                return
            await player.disconnect(force=True)
            try:
                support = Button(label='Support', style=discord.ButtonStyle.link, url='https://discord.gg/UVRWygSpJq')
                vote = Button(label='Vote', style=discord.ButtonStyle.link, url='https://top.gg/bot//vote')
                view = LayoutView(timeout=None)
                container = build_container(
                    TextDisplay("**Inactive Timeout**"),
                    Separator(visible=True),
                    TextDisplay("Bot has been disconnected due to inactivity (being idle in Voice Channel) for more than 2 minutes."),
                    Separator(visible=True),
                    ActionRow(support, vote),
                    Separator(visible=True),
                    TextDisplay(f"*Thanks for choosing {BRAND_NAME}!*"),
                )
                view.add_item(container)
                await player.ctx.channel.send(view=view)
            except Exception:
                pass
        except asyncio.CancelledError:
            raise
        finally:
            self.player_inactivity.pop(guild_id, None)

    # Public Lavalink nodes die often. Candidates are tried in order until one
    # connects; env vars override the primary (LAVALINK_HOST/PASSWORD/...).
    # Ordered by a live probe: the first three complete the handshake AND send
    # `ready`; the last two open a socket but never announce themselves, so
    # they stay only as last-resort fallbacks.
    LAVALINK_CANDIDATES = [
        # (host, password, secure, port)
        ("lavalink-v4.triniumhost.com", "free", True, ""),
        ("lavalink.nazha.online", "nazhafreelava", True, ""),
        ("lava-v4.millohost.my.id", "https://discord.gg/mjS5J2K3ep", True, ""),
        ("lavalink.jirayu.net", "youshallnotpass", True, ""),
        ("lavalink.serenetia.com", "https://dsc.gg/ajidevserver", True, ""),
    ]

    @staticmethod
    def _node_uri(host: str, secure: bool, port: str) -> str:
        if secure:
            return f"https://{host}"
        return f"http://{host}:{port}" if port else f"http://{host}"

    @staticmethod
    async def _preflight_ws(uri: str, password: str, user_id: str) -> str | None:
        """Probe a node's websocket for a real Lavalink `ready` op.

        A successful handshake is NOT enough: several public proxies accept the
        websocket and then drop it (1006) or sit idle without ever sending
        ``{"op": "ready"}``. wavelink only marks a node CONNECTED once that op
        arrives, so a handshake-only probe accepts dead candidates and
        `Pool.get_node()` keeps raising InvalidNodeException afterwards.

        401/403/404/network errors and "no ready op" -> skip candidate.
        Returns None only when the node actually announced itself ready.
        """
        url = f"{uri}/v4/websocket"
        headers = {
            "Authorization": password,
            "User-Id": user_id,
            "Client-Name": f"Wavelink/{wavelink.__version__}",
        }
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
                async with session.ws_connect(url=url, headers=headers) as ws:
                    try:
                        while True:
                            msg = await asyncio.wait_for(ws.receive(), timeout=10)
                            if msg.type == aiohttp.WSMsgType.TEXT:
                                try:
                                    data = json.loads(msg.data)
                                except (TypeError, ValueError):
                                    continue
                                if isinstance(data, dict) and data.get("op") == "ready":
                                    return None
                            elif msg.type in (
                                aiohttp.WSMsgType.CLOSED,
                                aiohttp.WSMsgType.CLOSING,
                                aiohttp.WSMsgType.ERROR,
                            ):
                                return f"closed before ready (close code {ws.close_code})"
                    except asyncio.TimeoutError:
                        return "no ready op within 10s"
        except aiohttp.WSServerHandshakeError as e:
            return f"HTTP {e.status}"
        except Exception as e:
            return f"{type(e).__name__}"

    @staticmethod
    async def _await_node_ready(node: wavelink.Node, timeout: float = 15.0) -> bool:
        """True once ``node`` reaches NodeStatus.CONNECTED (received `ready`)."""
        deadline = asyncio.get_running_loop().time() + timeout
        while asyncio.get_running_loop().time() < deadline:
            if node.status is wavelink.NodeStatus.CONNECTED:
                return True
            await asyncio.sleep(0.25)
        return node.status is wavelink.NodeStatus.CONNECTED

    @staticmethod
    async def _preflight_candidates(candidates, user_id: str):
        """Probe every candidate at once; a dead node must not serialize all others."""
        async def probe(candidate):
            host, password, secure, port = candidate
            uri = Music._node_uri(host, secure, port)
            reason = await Music._preflight_ws(uri, password, user_id)
            return candidate, uri, reason

        return await asyncio.gather(*(probe(candidate) for candidate in candidates))

    @staticmethod
    async def _close_node(node) -> None:
        """Close a failed node and its HTTP session, ejecting it from the Pool."""
        try:
            await node.close(eject=True)
        except Exception:
            pass
        session = getattr(node, "_session", None)
        if session is not None and not session.closed:
            try:
                await session.close()
            except Exception:
                pass

    async def connect_nodes(self) -> None:
        self._node_connect_task = asyncio.current_task()
        # wavelink builds its handshake headers from client.user (it asserts),
        # so connecting before login just fails and burns retry/backoff time
        # before audio can start.
        try:
            await self.client.wait_until_ready()
        except Exception:
            pass

        # Drop nodes left behind by earlier failures. Without this a dead node
        # stays in the Pool forever and every reconnect cycle is polluted with
        # "connected" entries that Pool.get_node() will never select.
        for _stale in list(wavelink.Pool.nodes.values()):
            # A cancelled reconnect can leave a node stuck in CONNECTING. It
            # blocks the same identifier forever unless it is ejected too.
            if _stale.status is wavelink.NodeStatus.CONNECTED:
                continue
            await self._close_node(_stale)

        env_host = os.getenv("LAVALINK_HOST")
        if env_host:
            password = os.getenv("LAVALINK_PASSWORD", "youshallnotpass")
            secure = os.getenv("LAVALINK_SECURE", "true").strip().lower() == "true"
            env_candidate = (env_host, password, secure, os.getenv("LAVALINK_PORT", "").strip())
            # Env node first (explicit config wins), but never a dead end:
            # public nodes die, so fall through to the built-in list on failure.
            candidates = [env_candidate] + [
                c for c in self.LAVALINK_CANDIDATES if c[0] != env_host
            ]
        else:
            candidates = list(self.LAVALINK_CANDIDATES)

        user_id = str(self.client.user.id)
        target = self._target_node_count()
        retry_delay = self._reconnect_delay()
        # Keep trying for a standby node, but retry within the same 5s window.
        standby_delay = 5.0

        while True:
            connected_uris = self._connected_uris()
            if len(connected_uris) >= target:
                self.node_state = f"connected to {len(connected_uris)} Lavalink node(s)"
                return

            # A standby node already covers failover; never connect the same
            # URI twice just because a reconnect loop was restarted.
            pending = [
                candidate for candidate in candidates
                if self._node_uri(candidate[0], candidate[2], candidate[3]).rstrip("/")
                not in connected_uris
            ]
            if not pending:
                self.node_state = f"connected to {len(connected_uris)} Lavalink node(s)"
                return

            self.node_state = (
                f"probing {len(pending)} Lavalink candidate(s) "
                f"({len(connected_uris)}/{target} nodes ready)"
            )
            notes: list[str] = []
            # Sequential preflights meant one dead proxy could delay every
            # healthy backup by 10s. Probe in parallel instead.
            probes = await self._preflight_candidates(pending, user_id)
            for i, (candidate, uri, skip_reason) in enumerate(probes, 1):
                host, password, _secure, _port = candidate
                self.node_state = (
                    f"checking candidate {i}/{len(probes)} ({uri}) "
                    f"({len(self._connected_uris())}/{target} nodes ready)"
                )
                if skip_reason is not None:
                    notes.append(f"{host}: {skip_reason}")
                    _LOG.warning(
                        "[Music] Lavalink candidate %s/%s skipped (%s): preflight %s",
                        i, len(probes), uri, skip_reason,
                    )
                    continue
                if uri.rstrip("/") in self._connected_uris():
                    continue

                # Stable identifier + retries=0: our loop owns recovery, and a
                # reconnect replaces the dead node instead of duplicating it.
                node = wavelink.Node(
                    uri=uri,
                    password=password,
                    retries=0,
                    identifier=self._node_identifier(uri),
                )
                try:
                    await asyncio.wait_for(
                        wavelink.Pool.connect(
                            nodes=[node], client=self.client, cache_capacity=None
                        ),
                        timeout=30,
                    )
                except Exception as e:
                    notes.append(f"{host}: {type(e).__name__}")
                    _LOG.warning(
                        "[Music] Lavalink candidate %s/%s failed (%s): %s",
                        i, len(probes), uri, type(e).__name__,
                    )
                    await self._close_node(node)
                    continue

                if node.identifier in wavelink.Pool.nodes:
                    # Pool.connect() only waits for the socket to open; the
                    # node is usable once Lavalink sends `ready`.
                    self.node_state = f"waiting for ready from {uri}"
                    if await self._await_node_ready(node, timeout=15.0):
                        if getattr(self.client, "lavalink_node", None) is None:
                            # Shutdown code closes this plus the whole Pool.
                            self.client.lavalink_node = node
                        count = len(self._connected_uris())
                        self.node_state = f"connected to {count} Lavalink node(s)"
                        _LOG.info("[Music] Lavalink node connected: %s (%s/%s)", uri, count, target)
                        if count >= target:
                            return
                        continue
                    notes.append(f"{host}: opened but never sent ready")
                    _LOG.warning(
                        "[Music] Lavalink candidate %s/%s opened but never sent ready (%s)",
                        i, len(probes), uri,
                    )
                    await self._close_node(node)
                    if getattr(self.client, "lavalink_node", None) is node:
                        self.client.lavalink_node = None
                    continue
                notes.append(f"{host}: rejected by Pool.connect")
                _LOG.warning("[Music] Lavalink node rejected: %s", uri)
                await self._close_node(node)

            count = len(self._connected_uris())
            detail = "; ".join(notes) or "no candidates evaluated"
            if count:
                delay = standby_delay
                self.node_state = (
                    f"connected to {count} node(s), looking for standby "
                    f"({detail}) - retrying in {delay:.0f}s"
                )
                _LOG.warning(
                    "[Music] %s/%s Lavalink node(s) ready; standby search failed: %s - retrying in %.0fs",
                    count, target, detail, delay,
                )
            else:
                delay = retry_delay
                self.node_state = f"all {len(probes)} failed ({detail}) - retrying in {delay:.0f}s"
                _LOG.warning(
                    "[Music] All %s Lavalink candidates failed: %s - retrying in %.0fs",
                    len(probes), detail, delay,
                )
            await asyncio.sleep(delay)


    async def display_player_embed(self, player, track, ctx, autoplay=False):
        await ctx.send(view=MusicControlView(player, ctx, track, autoplay))


    async def on_track_end(self, payload: wavelink.TrackEndEventPayload):
        player = payload.player
        if not player.queue:
            if player.queue.mode == wavelink.QueueMode.loop:
                await player.play(payload.track)
            elif player.autoplay == wavelink.AutoPlayMode.enabled:
                await asyncio.sleep(5)
                if player.current:
                    await self.display_player_embed(player, player.current, player.ctx, autoplay=True)
                else:
                    # Automatic playback failures belong in the console.
                    _LOG.warning("[Music] No suitable autoplay track found")
            else:
                await player.disconnect()
                # Queue completion is an internal lifecycle event, not a
                # user command. Report it on the console only.
                _LOG.info("[Music] Queue ended; disconnected from voice")
        else:
            next_track = await player.queue.get_wait()
            await player.play(next_track)
            await self.display_player_embed(player, next_track, player.ctx)



    async def play_source(self, ctx, query):
        if not ctx.author.voice:
            await ctx.send(view=CV2(f"{WARNING} you need to be in a voice channel to use this command."))
            return

        vc = ctx.voice_client
        if vc is None or not vc.connected:
            if await self.wait_for_node(timeout=5) is None:
                await ctx.send(view=CV2(
                    f"{WARNING} The music node is down — reconnecting automatically. "
                    "I'll join and play as soon as it's back."))
                self._schedule_node_connect()
                if await self.wait_for_node(timeout=60) is None:
                    await ctx.send(view=CV2(
                        f"{WARNING} Still reconnecting the music node ({self.node_status_text()}). "
                        "I'll keep trying — no command needed."))
                    return
            try:
                vc = await self.join_voice(ctx.author.voice.channel)
            except VoiceJoinError as e:
                await ctx.send(view=CV2(f"{WARNING} {e.detail}"))
                return
            except wavelink.ChannelTimeoutException:
                await ctx.send(view=CV2(
                    f"{WARNING} Couldn't connect to voice in time (30s) — the voice "
                    "server or music node didn't respond. Try again in a few seconds."))
                return
            except wavelink.InvalidNodeException:
                await ctx.send(view=CV2(
                    f"{WARNING} The music node isn't ready yet — try again in a few "
                    f"seconds. ({self.node_status_text()})"))
                return
            except discord.ClientException:
                await ctx.send(view=CV2(
                    f"{WARNING} I'm already connected to a different voice channel. "
                    "Use `>disconnect` first, or run `>play` from the channel I'm in."))
                return
        vc.ctx = ctx
        
        
        if vc.playing:
            if ctx.voice_client and ctx.voice_client.channel != ctx.author.voice.channel:
                await ctx.send(view=CV2(f"You must be connected to {ctx.voice_client.channel.mention} to play."))
                return
        vc.autoplay = wavelink.AutoPlayMode.disabled

        """if re.match(SPOTIFY_TRACK_REGEX, query):
            await self.handle_spotify_link(ctx, vc, query, "track")
        elif re.match(SPOTIFY_PLAYLIST_REGEX, query):
            await self.handle_spotify_link(ctx, vc, query, "playlist")
        elif re.match(SPOTIFY_ALBUM_REGEX, query):
            await self.handle_spotify_link(ctx, vc, query, "album")
        
            return"""
            
        tracks = await wavelink.Playable.search(query)
        if not tracks:
            await ctx.send(view=CV2("No results found."))
            return

        if isinstance(tracks, wavelink.Playlist):
            await vc.queue.put_wait(tracks.tracks)
            await ctx.send(view=CV2(f"{ZPLUS} Added playlist [{tracks.name}](https://discord.gg/UVRWygSpJq) with **{len(tracks.tracks)} songs** to the queue."))
            if not vc.playing:
                track = await vc.queue.get_wait()
                await vc.play(track)
                await self.display_player_embed(vc, track, ctx)
        else:
            track = tracks[0]
            await vc.queue.put_wait(track)
            await ctx.send(view=CV2(f"{ZPLUS}   Added [{track.title}](https://discord.gg/UVRWygSpJq) to the queue."))
            if not vc.playing:
                await vc.play(await vc.queue.get_wait())
                await self.display_player_embed(vc, track, ctx)
            self.client.loop.create_task(self.check_inactivity(ctx.guild.id))
           # await interaction.response.defer()


    
    async def handle_spotify_link(self, ctx, vc, link, type_):
        try:
            if type_ == "track":
                track_id = re.search(SPOTIFY_TRACK_REGEX, link).group(1)
                track_info = await spotify_api.get_track(track_id)

                
                title = track_info['name']
                author = ', '.join(artist['name'] for artist in track_info['artists'])

                
                search_query = f"{title} by {author}"
                search_results = await wavelink.Playable.search(search_query, source=wavelink.enums.TrackSource.YouTube)

                if not search_results:
                    await ctx.send("Can't play this track from Spotify, please try with another track.")
                    return

                track = search_results[0]
                await vc.queue.put_wait(track)
                await ctx.send(view=CV2(f"{ZPLUS}  Added [{track.title}](https://discord.gg/UVRWygSpJq) to the queue."))
                if not vc.playing:
                    await vc.play(track)
                    await self.display_player_embed(vc, track, ctx)

                #await self.display_player_embed(vc, track, ctx)
                
            elif type_ == "playlist":
                lmao = await ctx.send("⏳ Processing to add tracks from the playlist, this may take a while...")
                
                playlist_id = re.search(SPOTIFY_PLAYLIST_REGEX, link).group(1)
                playlist_info = await spotify_api.get(f"playlists/{playlist_id}")
                tracks = playlist_info.get("tracks", {}).get("items", [])
                playlist_length = len(tracks)

                if not tracks:
                    await ctx.send("No tracks found in the playlist.")
                    return

                c = 0
                for track in tracks:
                    title = track['track']['name']
                    author = ', '.join(artist['name'] for artist in track['track']['artists'])
                    search_query = f"{title} {author}"

                    track_results = await wavelink.Playable.search(search_query, source=wavelink.enums.TrackSource.YouTube)
                    if track_results:
                        await vc.queue.put_wait(track_results[0])
                        c += 1
                        await ctx.message.add_reaction("✅")

                await ctx.send(view=CV2(f"{ZPLUS} Added **{c}** of **{playlist_length}** tracks from **playlist** **[{playlist_info['name']}](https://discord.gg/UVRWygSpJq)** to the queue."))
                await lmao.delete()
                
                if not vc.playing:
                    next_track = await vc.queue.get_wait()
                    await vc.play(next_track)
                    await self.display_player_embed(vc, next_track, ctx)


            elif type_ == "album":
                await ctx.message.add_reaction("⌛")
                album_id = re.search(SPOTIFY_ALBUM_REGEX, link).group(1)
                album_info = await spotify_api.get(f"albums/{album_id}")
                tracks = album_info.get("tracks", {}).get("items", [])

                if not tracks:
                    await ctx.send("No tracks found in the album.")
                    return

                for track in tracks:
                    title = track['name']
                    author = ', '.join(artist['name'] for artist in track['artists'])
                    search_query = f"{title} {author}"

                    track_results = await wavelink.Playable.search(search_query, source=wavelink.enums.TrackSource.YouTube)
                    if track_results:
                        await vc.queue.put_wait(track_results[0])

                await ctx.send(view=CV2(f"{ZPLUS} Added all tracks from album **[{album_info['name']}](https://discord.gg/UVRWygSpJq)** to the queue."))
                if not vc.playing:
                    next_track = await vc.queue.get_wait()
                    await vc.play(next_track)
                    await self.display_player_embed(vc, next_track, ctx)

                
        except Exception:
            _LOG.exception("[Music] Spotify link handling failed")
            await ctx.send(
                view=CV2(
                    "❌ Spotify error",
                    "Spotify integration is unavailable or not configured.",
                )
            )



    def create_progress_bar(self, completed, total, length=10):
        filled_length = int(length * (completed / total))
        bar = '█' * filled_length + '░' * (length - filled_length)
        return bar

    @commands.command(name="play", aliases=['p'], usage="play <query>", help="Plays a song or playlist.")
    @blacklist_check()
    @ignore_check()
    async def play(self, ctx: commands.Context, *, query: str):
        
        await self.play_source(ctx, query)


    @commands.command(name="search", usage="search <query>", help="Searches music from multiple platforms.")
    @blacklist_check()
    @ignore_check()
    async def search2(self, ctx: commands.Context, *, query: str):
        if not ctx.author.voice:
            await ctx.send(view=CV2(f"{WARNING} You need to be in a voice channel to use this command."))
            return

        await ctx.send(view=PlatformSelectView(ctx, query))


    @commands.command(name="nowplaying", aliases=["nop"], usage="nowplaying", help="Shows the info about current playing song.")
    @blacklist_check()
    @ignore_check()
    async def nowplaying(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2("No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2("You need to be in the same voice channel as me to use this command."))
            return

        track = vc.current
        position = vc.position / 1000  
        length = track.length / 1000  

        progress_bar = self.create_progress_bar(position, length, length=10)
        position_str = f"{int(position // 60)}:{int(position % 60):02}"
        length_str = f"{int(length // 60)}:{int(length % 60):02}"


        queue_length = len(vc.queue) if vc.queue else 0


        if "spotify" in track.uri:
            source_name = "Spotify"
        elif "youtube" in track.uri:
            source_name = "YouTube"
        elif "soundcloud" in track.uri:
            source_name = "SoundCloud"
        elif "jiosaavn" in track.uri:
            source_name = "JioSaavn"
        else:
            source_name = "Unknown Source"


        view = CV2Embed(
            title="🎶 Now Playing",
            color=0x1DB954 if source_name == "Spotify" else 0xFF0000
        )
        view.add_field(name="Track", value=f"[{track.title}]({track.uri})", inline=False)
        view.add_field(name="Song By", value=track.author, inline=False)
        view.add_field(name="Progress", value=f"{position_str} [{progress_bar}] {length_str}", inline=False)
        view.add_field(name="Duration", value=length_str, inline=False)
        view.add_field(name="Queue Length", value=str(queue_length), inline=False)
        view.add_field(name="Source", value=f"{source_name} - [Link]({track.uri})", inline=False)
        view.set_thumbnail(url=track.artwork if track.artwork else "")
        view.set_footer(text=f"Requested by {ctx.author.display_name}", icon_url=ctx.author.avatar.url if ctx.author.avatar else ctx.author.default_avatar.url)

        await ctx.send(view=view)

    @commands.command(name="autoplay", usage="autoplay", help="Toggles autoplay mode.")
    @blacklist_check()
    @ignore_check()
    async def autoplay(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING} No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc:
            vc.autoplay = (
                wavelink.AutoPlayMode.enabled if vc.autoplay != wavelink.AutoPlayMode.enabled else wavelink.AutoPlayMode.disabled
            )
            await ctx.send(view=CV2(f"{TICK} Autoplay {'enabled' if vc.autoplay == wavelink.AutoPlayMode.enabled else 'disabled'} by {ctx.author.mention}."))

    @commands.command(name="loop", usage="loop", help="Toggles loop mode.")
    @blacklist_check()
    @ignore_check()
    async def loop(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING} No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc:
            vc.queue.mode = wavelink.QueueMode.loop if vc.queue.mode != wavelink.QueueMode.loop else wavelink.QueueMode.normal
            await ctx.send(view=CV2(f"{TICK} Loop {'enabled' if vc.queue.mode == wavelink.QueueMode.loop else 'disabled'} by {ctx.author.mention}."))
        else:
            await ctx.send(view=CV2("I'm not connected to a voice channel."))


    @commands.command(name="pause", usage="pause", help="Pauses the current song.")
    @blacklist_check()
    @ignore_check()
    async def pause(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING} No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc and vc.playing and not vc.paused:
            await vc.pause(True)
            await vc.channel.edit(status=f"{ZMUSICPAUSE} Paused: {vc.current.title}")
            await ctx.send(view=CV2(f"Paused by {ctx.author.mention}."))
        else:
            await ctx.send(view=CV2(f"{WARNING}   Nothing is playing or already paused."))

    @commands.command(name="resume", usage="resume", help="Resumes the paused song.")
    @blacklist_check()
    @ignore_check()
    async def resume(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING} No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{ICONS_WARNING_ALT1} You need to be in the same voice channel as me to use this command."))
            return

        if vc and vc.paused:
            await vc.pause(False)
            await vc.channel.edit(status=f"{MUSIC_ALT1} Playing: {vc.current.title}")
            await ctx.send(view=CV2(f"Resumed by {ctx.author.mention}."))
        else:
            await ctx.send(view=CV2("Player is not paused."))

    @commands.command(name="skip", usage="skip", help="Skips the current song.")
    @blacklist_check()
    @ignore_check()
    async def skip(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2("No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc.autoplay == wavelink.AutoPlayMode.enabled:
            await vc.stop()
            return await ctx.send(view=CV2(f"Skipped by {ctx.author.mention}."))


        if vc and vc.playing and not vc.queue.is_empty:
            await vc.stop()
            await ctx.send(view=CV2(f"Skipped by {ctx.author.mention}."))
        else:
            await ctx.send(view=CV2(f"{WARNING} No song is playing or in the queue to skip."))

    @commands.command(name="shuffle", usage="shuffle", help="Shuffles the queue.")
    @blacklist_check()
    @ignore_check()
    async def shuffle(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING}  No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc and vc.queue:
            random.shuffle(vc.queue)
            await ctx.send(view=CV2(f"Queue shuffled by {ctx.author.mention}."))
        else:
            await ctx.send(view=CV2("Queue is empty."))

    @commands.command(name="stop", usage="stop", help="Stops the current song and clears the queue.")
    @blacklist_check()
    @ignore_check()
    async def stop(self, ctx: commands.Context):
        player: wavelink.Player = cast(wavelink.Player, ctx.voice_client)
        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING} No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc and player:
            await vc.channel.edit(status=None)
            vc.queue.clear()
            await vc.disconnect(force=True)
            await ctx.send(view=CV2(f"Stopped and queue cleared by {ctx.author.mention}."))
        else:
            await ctx.send(view=CV2("Nothing is playing to stop."))

    @commands.command(name="volume", aliases=["vol"], usage="volume <level>", help="Sets the volume of the player.")
    @blacklist_check()
    @ignore_check()
    async def volume(self, ctx: commands.Context, level: int):
        vc = ctx.voice_client

        if not vc:
            await ctx.send(view=CV2(f"{WARNING} I'm not connected to a voice channel."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc:
            if 1 <= level <= 150:
                await vc.set_volume(level)
                await ctx.send(view=CV2(f"{MUTE} Volume set to {level}% by {ctx.author.mention}."))
            else:
                await ctx.send(view=CV2(f"{WARNING} Volume must be between 1 and 150."))
        else:
            await ctx.send(view=CV2("Bot is not connected to a voice channel."))

    @commands.command(name="queue", usage="queue", help="Shows the current queue.")
    @blacklist_check()
    @ignore_check()
    async def queue(self, ctx: commands.Context):
        vc = ctx.voice_client

        if not vc or not vc.queue or vc.queue.is_empty:
            await ctx.send(view=CV2(f"{WARNING} The queue is currently empty."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} you need to be in the same voice channel as me to use this command."))
            return


        entries = [f"{index + 1}. [{track.title} - {track.author}]({track.uri})" for index, track in enumerate(vc.queue)]
        paginator = Paginator(source=DescriptionEmbedPaginator(
            entries=entries,
            title="Current Queue",
            description="List of upcoming songs.",
            per_page=10,
            color=0xFF0000),
            ctx=ctx)
        await paginator.paginate()

    @commands.command(name="clearqueue", usage="clearqueue", help="Clears the queue.")
    @blacklist_check()
    @ignore_check()
    async def clearqueue(self, ctx: commands.Context):
        vc = ctx.voice_client

        if not vc or not vc.queue or vc.queue.is_empty:
            await ctx.send(view=CV2(f"{WARNING} No Queue to clear."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc and vc.queue:
            vc.queue.clear()
            await ctx.send(view=CV2("Queue has been cleared."))
        else:
            await ctx.send(view=CV2("No queue to clear."))

    @commands.command(name="replay", usage="replay", help="Replays the current song.")
    @blacklist_check()
    @ignore_check()
    async def replay(self, ctx: commands.Context):
        vc = ctx.voice_client

        if not vc or not vc.playing:
            await ctx.send(view=CV2(f"{WARNING} I'm not connected to any voice channel."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc and vc.playing:
            await vc.seek(0)
            await ctx.send(view=CV2("Replaying the current track."))
        else:
            await ctx.send(view=CV2("No track is currently playing."))

    @commands.command(name="join", aliases=["connect"], usage="join", help="Joins the voice channel.")
    @blacklist_check()
    @ignore_check()
    async def join(self, ctx: commands.Context):
        if not ctx.author.voice:
            await ctx.send(view=CV2("You need to join a voice channel first."))
            return

        target = ctx.author.voice.channel
        vc = ctx.voice_client

        # Already connected to the channel the user is in — nothing to do.
        if vc and vc.connected and vc.channel and vc.channel.id == target.id:
            await ctx.send(view=CV2("I'm already connected to this voice channel."))
            return

        if await self.wait_for_node(timeout=5) is None:
            # Remember the requested channel. Without this the promise "no
            # command needed" was false: nothing queued it, so the bot only
            # joined if the node happened to return inside the wait below.
            self._rejoin_queue[ctx.guild.id] = (target.id, 0)
            self._schedule_node_connect(force=True)
            await ctx.send(view=CV2(
                f"{WARNING} The music node is down — reconnecting automatically. "
                "I've queued your voice channel and will join it as soon as it's back."))
            if await self.wait_for_node(timeout=60) is None:
                await ctx.send(view=CV2(
                    f"{WARNING} Still reconnecting the music node ({self.node_status_text()}). "
                    "Your channel is queued — I'll join automatically, no command needed."))
                return

        try:
            if vc and vc.connected:
                # Connected elsewhere in this guild — move instead of reconnecting.
                await vc.move_to(target)
                self._rejoin_queue.pop(ctx.guild.id, None)
                await ctx.send(view=CV2("Moved to your voice channel."))
            else:
                await self.join_voice(target)
                self._rejoin_queue.pop(ctx.guild.id, None)
                await ctx.send(view=CV2("Joined the voice channel."))
        except VoiceJoinError as e:
            await ctx.send(view=CV2(f"{WARNING} {e.detail}"))
            return
        except wavelink.ChannelTimeoutException:
            await ctx.send(view=CV2(
                f"{WARNING} Couldn't connect to voice in time (30s), even after a retry. "
                "The voice server or music node didn't respond — try again in a few seconds."))
            return
        except wavelink.InvalidNodeException:
            await ctx.send(view=CV2(
                f"{WARNING} The music node isn't ready yet — reconnecting automatically. "
                f"Try again in a few seconds. ({self.node_status_text()})"))
            return
        except discord.ClientException:
            # Already connected (race) or move failed — don't crash the command.
            await ctx.send(view=CV2(
                f"{WARNING} I'm already connected to a voice channel. "
                "Use `>disconnect` first, or run `>join` from the channel I'm in."))
            return

    @commands.hybrid_command(name="disconnect", aliases=["dc", "leave"], usage="disconnect", help="Disconnects the bot from the voice channel.")
    @blacklist_check()
    @ignore_check()
    async def disconnect(self, ctx: commands.Context):
        vc = ctx.voice_client
        if not vc:
            await ctx.send(view=CV2(f"{ICONS_WARNING_ALT1}  I'm not connected to any voice channel."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2(f"{WARNING} You need to be in the same voice channel as me to use this command."))
            return

        if vc:
            await vc.disconnect()
            self._cancel_inactivity(ctx.guild.id)
            await ctx.send(view=CV2("Disconnected from the voice channel."))
        else:
            await ctx.send(view=CV2("Bot is not connected to any voice channel."))

    @commands.command(name="seek", usage="seek <percentage>", help="Seeks to a specific percentage of the song.")
    @blacklist_check()
    @ignore_check()
    async def seek(self, ctx: commands.Context, percentage: int):
        if not 1 <= percentage <= 100:
            await ctx.send(view=CV2("Please provide a percentage between 1 and 100."))
            return

        vc = ctx.voice_client
        if not vc or not vc.playing:
            await ctx.send(view=CV2("No song is currently playing."))
            return

        if not ctx.author.voice or ctx.author.voice.channel.id != vc.channel.id:
            await ctx.send(view=CV2("You need to be in the same voice channel as me to use this command."))
            return

        track = vc.current
        target_position = int(track.length * (percentage / 100))  
        await vc.seek(target_position)

        await ctx.send(view=CV2(f"Seeked to {percentage}% of the current track."))

    @commands.Cog.listener()
    async def on_wavelink_track_start(self, payload: wavelink.TrackStartEventPayload):
        player = payload.player
        track = player.current
        guild_id = player.guild.id

        voice_channel = player.channel
        if voice_channel:
            await voice_channel.edit(status=f"{MUSIC_ALT1} Playing: {track.title}")  # type: ignore

        if guild_id not in track_histories:
            track_histories[guild_id] = []

        if not track_histories[guild_id] or track_histories[guild_id][-1] != track:
            track_histories[guild_id].append(track)


            if len(track_histories[guild_id]) > 10:
                track_histories[guild_id].pop(0)

    @commands.command(name="lavalink_reload", aliases=["lr", "node_reload", "music_reload"], help="Force-reload the Lavalink music node (owner only).")
    @commands.is_owner()
    async def _lavalink_reload(self, ctx: Context):
        await self.reload_nodes()
        await ctx.reply(f"{TICK} | Lavalink node reload scheduled. Reconnecting... (may take up to 30s)", mention_author=False)

    @commands.Cog.listener()
    async def on_wavelink_track_end(self, payload: wavelink.TrackEndEventPayload):
        player = payload.player
        if player is None:
            # Stale/duplicate end events arrive with no player after a node
            # reconnect or disconnect; there is nothing to clean up.
            return
        voice_channel = player.channel

        if voice_channel:
            await voice_channel.edit(status=None)  # type: ignore
        await self.on_track_end(payload)

    @commands.Cog.listener()
    async def on_wavelink_node_ready(self, payload: wavelink.NodeReadyEventPayload):
        # Fires on the initial connect and on every reconnect, so "no audio"
        # can be diagnosed straight from the logs.
        _LOG.info("[Music] Lavalink node ready: %s", payload.node.uri)
        self._voice_timeout_streak = 0
        self._last_voice_timeout_at = 0.0
        if self._rejoin_queue:
            self._schedule_restore_voice_sessions()

    @commands.Cog.listener()
    async def on_wavelink_node_disconnected(self, payload: wavelink.NodeDisconnectedEventPayload):
        dead_node = payload.node
        alive = [
            node for node in wavelink.Pool.nodes.values()
            if node is not dead_node and node.status is wavelink.NodeStatus.CONNECTED
        ]

        if alive:
            # A standby node is already ready: move live players to it instead
            # of disconnecting everyone while a fresh node is probed.
            target_node = min(alive, key=lambda node: len(getattr(node, "players", {}) or {}))
            moved = 0
            failed = 0
            for vc in list(self.client.voice_clients):
                if getattr(vc, "node", None) is not dead_node:
                    continue
                try:
                    await vc.switch_node(target_node)
                    moved += 1
                except Exception as exc:
                    failed += 1
                    channel = getattr(vc, "channel", None)
                    guild = getattr(vc, "guild", None)
                    if channel is not None and guild is not None:
                        self._rejoin_queue[guild.id] = (channel.id, 0)
                    _LOG.warning(
                        "[Music] Failed to move player from dead node %s to %s: %s: %s",
                        dead_node.uri, target_node.uri, type(exc).__name__, exc,
                    )
            self.node_state = (
                f"node {dead_node.uri} failed — {len(alive)} standby node(s) active "
                f"({moved} player(s) moved)"
            )
            _LOG.warning(
                "[Music] Lavalink node disconnected: %s — %s standby node(s) active, "
                "%s player(s) moved, %s queued",
                dead_node.uri, len(alive), moved, failed,
            )
            # Replace the lost standby in the background. No force: if the
            # connect loop is already replenishing, leave it alone.
            self._schedule_node_connect()
            return

        # No standby: preserve every live voice session so it is rejoined
        # automatically when a node comes back. Force a restart because this
        # event can arrive while the loop is sleeping between retries.
        for vc in list(self.client.voice_clients):
            channel = getattr(vc, "channel", None)
            if channel is not None and getattr(vc, "guild", None) is not None:
                self._rejoin_queue[vc.guild.id] = (channel.id, 0)
        _LOG.warning(
            "[Music] Lavalink node disconnected: %s — no standby available; "
            "restarting reconnect (%s voice session(s) queued)",
            dead_node.uri, len(self._rejoin_queue),
        )
        self.node_state = "Lavalink node disconnected — reconnecting automatically"
        self._schedule_node_connect(force=True)
