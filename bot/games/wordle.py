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

from __future__ import annotations

import pathlib
import random
import asyncio
from typing import Optional, Final
from io import BytesIO

import discord
from discord.ext import commands
from PIL import Image, ImageDraw, ImageFont

from .utils import *

BORDER: Final[int] = 40
SQ: Final[int] = 100
SPACE: Final[int] = 10

WIDTH: Final[int] = BORDER * 2 + SQ * 5 + SPACE * 4
HEIGHT: Final[int] = BORDER * 2 + SQ * 6 + SPACE * 5

GRAY: Final[tuple[int, int, int]] = (119, 123, 125)
ORANGE: Final[tuple[int, int, int]] = (200, 179, 87)
GREEN: Final[tuple[int, int, int]] = (105, 169, 99)
LGRAY: Final[tuple[int, int, int]] = (198, 201, 205)

# Active games: (channel_id, user_id) — used to keep game input out of command parsing.
_ACTIVE: set[tuple[int, int]] = set()


def is_active(channel_id: int, user_id: int) -> bool:
    """Return True if this user has a live Wordle in this channel."""
    return (channel_id, user_id) in _ACTIVE


# Secret answers only — curated common words. words.txt still validates guesses
# but contains junk entries (e.g. "quayd") that must never be picked as answers.
_ANSWERS: Final[tuple[str, ...]] = (
    "about", "above", "abuse", "actor", "acute", "admit", "adopt", "adult",
    "after", "again", "agent", "agree", "ahead", "alarm", "album", "alert",
    "alien", "align", "alike", "alive", "allow", "alone", "along", "alter",
    "among", "anger", "angle", "angry", "apart", "apple", "apply", "arena",
    "argue", "arise", "armor", "array", "aside", "asset", "audio", "audit",
    "avoid", "award", "aware", "badly", "baker", "bases", "basic", "beach",
    "began", "begin", "being", "below", "bench", "birth", "black", "blame",
    "blind", "block", "blood", "board", "brain", "brand", "bread", "break",
    "breed", "brief", "bring", "broad", "broke", "brown", "build", "built",
    "buyer",     "cable", "camel", "carry", "catch", "cause", "chain", "chair",
    "chart", "chase", "cheap", "check", "chest", "chief", "child", "china",
    "chose", "civil", "claim", "class", "clean", "clear", "climb", "clock",
    "close", "cloud", "coach", "coast", "could", "count", "court", "cover",
    "crack", "craft", "crash", "crazy", "cream", "crime", "cross", "crowd",
    "crown", "curve", "cycle", "daily", "dance", "dealt", "death", "debut",
    "delay", "depth", "doing", "doubt", "dozen", "draft", "drama", "drawn",
    "dream", "dress", "drill", "drink", "drive", "drove", "dying", "eager",
    "early", "earth", "eight", "elite", "empty", "enemy", "enjoy", "enter",
    "entry", "equal", "error", "event", "every", "exact", "exist", "extra",
    "faint", "faith", "false", "fault", "fiber", "field", "fifth", "fifty",
    "fight", "final", "first", "fixed", "flame", "flash", "fleet", "floor",
    "fluid", "focus", "force", "forth", "forty", "forum", "found", "frame",
    "frank", "fraud", "fresh", "front", "fruit", "fully", "funny", "giant",
    "given", "glass", "globe", "going", "grace", "grade", "grain", "grand",
    "grant", "grass", "great", "green", "gross", "group", "grown", "guard",
    "guess", "guest", "guide", "happy", "harsh", "heart", "heavy", "hence",
    "horse", "hotel", "house", "human", "ideal", "image", "index", "inner",
    "input", "issue", "joint", "judge", "known", "label", "large", "laser",
    "later", "laugh", "layer", "learn", "lease", "least", "leave", "legal",
    "level", "light", "limit", "local", "logic", "loose", "lower", "lucky",
    "lunch", "major", "maker", "march", "match", "mayor", "media", "mercy",
    "might", "minor", "model", "money", "month", "moral", "motor", "mount",
    "mouse", "mouth", "movie", "music", "nerve", "never", "night", "noise",
    "north", "noted", "novel", "nurse", "occur", "ocean", "offer", "often",
    "olive", "order", "other", "ought", "outer", "owner", "paint", "panel",
    "paper", "party", "peace", "phase", "phone", "photo", "piece", "pilot",
    "pitch", "place", "plain", "plane", "plant", "plate", "point", "pound",
    "power", "press", "price", "pride", "prime", "print", "prior", "prize",
    "proof", "proud", "prove", "queen", "quick", "quiet", "quite", "radio",
    "raise", "range", "rapid", "ratio", "reach", "ready", "refer", "right",
    "rival", "river", "robot", "rocky", "rough", "round", "route", "royal",
    "rural", "scale", "scene", "scope", "score", "sense", "serve", "seven",
    "shall", "shape", "share", "sharp", "sheet", "shelf", "shell", "shift",
    "shirt", "shock", "shoot", "shore", "short", "sight", "since", "skill",
    "sleep", "small", "smart", "smile", "solid", "solve", "sorry", "sound",
    "south", "space", "spare", "speak", "speed", "spend", "spent", "split",
    "spoke", "sport", "staff", "stage", "stake", "stand", "start", "state",
    "steam", "steel", "stick", "still", "stock", "stone", "stood", "store",
    "storm", "story", "strip", "stuck", "study", "stuff", "style", "sugar",
    "suite", "sunny", "super", "sweet", "table", "taken", "taste", "taxes",
    "teach", "teeth", "thank", "their", "theme", "there", "these", "thick",
    "thing", "think", "third", "those", "three", "threw", "throw", "tight",
    "times", "tired", "title", "today", "topic", "total", "touch", "tough",
    "tower", "track", "trade", "train", "treat", "trend", "trial", "tribe",
    "trick", "tried", "tries", "truck", "truly", "trust", "truth", "twice",
    "under", "undue", "union", "unity", "until", "upper", "upset", "urban",
    "usage", "usual", "valid", "value", "video", "virus", "visit", "vital",
    "voice", "waste", "watch", "water", "wheel", "where", "which", "while",
    "white", "whole", "whose", "woman", "world", "worry", "worse", "worst",
    "worth", "would", "wound", "write", "wrong", "wrote", "yield", "young",
    "youth",
)


class Wordle:
    """
    Wordle Game
    """

    def __init__(self, word: Optional[str] = None, *, text_size: int = 55) -> None:
        self.embed_color: Optional[DiscordColor] = None

        parent = pathlib.Path(__file__).parent
        self._valid_words = tuple(
            open(parent / "assets/words.txt", "r").read().splitlines()
        )
        self._text_size = text_size
        self._font = ImageFont.truetype(
            str(parent / "assets/HelveticaNeuBold.ttf"), self._text_size
        )

        self.guesses: list[list[dict[str, str]]] = []

        if word:
            if len(word) != 5:
                raise ValueError("Word must be of length 5")

            if not word.isalpha():
                raise ValueError("Word must be an alphabetical string")

            self.word = word
        else:
            self.word: str = random.choice(_ANSWERS)

    def parse_guess(self, guess: str) -> bool:
        self.guesses.append([])
        for ind, l in enumerate(guess):
            if l in self.word:
                color = GREEN if self.word[ind] == l else ORANGE
            else:
                color = GRAY
            self.guesses[-1].append({"letter": l, "color": color})

        return guess == self.word

    @executor()
    def render_image(self) -> BytesIO:
        with Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255)) as img:
            cursor = ImageDraw.Draw(img)

            x = y = BORDER
            for i in range(6):
                for j in range(5):
                    try:
                        letter = self.guesses[i][j]
                        color = letter["color"]
                        act_letter = letter["letter"]
                    except (IndexError, KeyError):
                        cursor.rectangle((x, y, x + SQ, y + SQ), outline=LGRAY, width=4)
                    else:
                        cursor.rectangle((x, y, x + SQ, y + SQ), width=0, fill=color)
                        cursor.text(
                            (x + SQ / 2, y + SQ / 2),
                            act_letter.upper(),
                            font=self._font,
                            anchor="mm",
                            fill=(255, 255, 255),
                        )

                    x += SQ + SPACE
                x = BORDER
                y += SQ + SPACE

            buf = BytesIO()
            img.save(buf, "PNG")
        buf.seek(0)
        return buf

    async def start(
        self,
        ctx: commands.Context[commands.Bot],
        *,
        timeout: Optional[float] = None,
        embed_color: DiscordColor = DEFAULT_COLOR,
    ) -> discord.Message:
        """
        starts the wordle game

        Parameters
        ----------
        ctx : commands.Context
            the context of the invokation command
        timeout : Optional[float], optional
            the timeout for when waiting, by default None
        embed_color : DiscordColor, optional
            the color of the game embed, by default DEFAULT_COLOR

        Returns
        -------
        discord.Message
            returns the game message
        """
        self.embed_color = discord.Color.random()

        buf = await self.render_image()

        embed = discord.Embed(title="Wordle!", color=discord.Color.random())
        embed.set_image(url="attachment://wordle.png")
        embed.set_footer(text='Say "stop" to cancel the game!')

        self.message = await ctx.send(embed=embed, file=discord.File(buf, "wordle.png"))

        key = (ctx.channel.id, ctx.author.id)
        _ACTIVE.add(key)
        try:
            while not ctx.bot.is_closed():

                def check(m: discord.Message) -> bool:
                    if m.author != ctx.author or m.channel != ctx.channel:
                        return False
                    content = m.content.strip()
                    # Bare "stop" or a pure 5-letter guess — never prefixed input,
                    # so ">stop" (music command) is left alone.
                    if content.lower() == "stop":
                        return True
                    return len(content) == 5 and content.isalpha()

                try:
                    guess: discord.Message = await ctx.bot.wait_for(
                        "message", timeout=timeout, check=check
                    )
                except asyncio.TimeoutError:
                    break

                content = guess.content.strip().lower()

                if content == "stop":
                    await ctx.send(f"Game Over! cancelled, the word was: **{self.word}**")
                    break

                if content not in self._valid_words:
                    await ctx.send("That is not a valid word!")
                else:
                    won = self.parse_guess(content)
                    buf = await self.render_image()

                    await self.message.delete()

                    embed = discord.Embed(title="Wordle!", color=discord.Color.random())
                    embed.set_image(url="attachment://wordle.png")

                    self.message = await ctx.send(
                        embed=embed, file=discord.File(buf, "wordle.png")
                    )

                    if won:
                        await ctx.send("Game Over! You won!")
                        break
                    elif len(self.guesses) >= 6:
                        await ctx.send(
                            f"Game Over! You lose, the word was: **{self.word}**"
                        )
                        break
        finally:
            _ACTIVE.discard(key)

        return self.message
