"""Umpire Assist.

1. Forwarding: any player message that mentions the Umpire role is reposted to the
   umpire channel as an action-item embed.
2. Assessment: when an umpire (or admin) reacts ❓ to a message in the umpire
   channel, a DeepSeek-backed agent checks the question against the rules and the
   live game state and replies with a short advisory briefing.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

import discord
from discord.ext import commands

from bot.game.vocab import raw
from bot.services.queries import characters as char_queries
from bot.services.queries import game_state as gs_queries
from bot.services.deepseek import DEFAULT_MODEL, DeepSeekClient
from bot.services.umpire_agent import AssessmentRequest, UmpireAgent

logger = logging.getLogger(__name__)

ASSESS_EMOJIS = {"❓", "❔"}
FOOTER_PREFIX = "player:"
_JUMP_RE = re.compile(r"/channels/(\d+)/(\d+)/(\d+)")
_FOOTER_RE = re.compile(re.escape(FOOTER_PREFIX) + r"(\d+)")
EMBED_DESC_LIMIT = 4000
MESSAGE_LIMIT = 2000
SEARCH_SNIPPET_CHARS = 700


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def message_text(m: discord.Message) -> str:
    """Message body plus embed titles/descriptions/fields (declarations are often embeds)."""
    parts = [m.content or ""]
    for e in m.embeds:
        parts.append(e.title or "")
        parts.append(e.description or "")
        parts.extend(f"{f.name}: {f.value}" for f in e.fields)
    return "\n".join(p for p in parts if p)


def split_for_discord(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    """Split text into Discord-sized chunks, preferring line breaks."""
    chunks: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        chunks.append(text)
    return chunks


class UmpireCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.settings: dict = getattr(bot.config, "umpire_assist", {}) or {}
        self.client = DeepSeekClient(
            os.environ.get("DEEPSEEK_TOKEN", ""),
            model=self.settings.get("model") or DEFAULT_MODEL,
        )
        self._agent: UmpireAgent | None = None
        self._assessed: set[int] = set()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @property
    def agent(self) -> UmpireAgent:
        if self._agent is None:
            self._agent = UmpireAgent(
                self.bot.db, self.client, channel_searcher=self.search_channels
            )
        return self._agent

    @property
    def umpire_channel_id(self) -> int | None:
        return self.bot.config.channels.get("umpire")

    def _is_umpire_role(self, role: discord.Role) -> bool:
        role_id = self.settings.get("role_id")
        if role_id:
            return role.id == int(role_id)
        return role.name.strip().lstrip("@").lower() == "umpire"

    def _can_assess(self, member: discord.Member | None, user_id: int) -> bool:
        if user_id in self.bot.config.admin_user_ids:
            return True
        if member is None:
            return False
        return any(self._is_umpire_role(r) for r in member.roles)

    async def _character_summary(self, discord_id: int) -> dict | None:
        try:
            return await char_queries.get_character(self.bot.db, str(discord_id))
        except Exception:
            logger.warning("Umpire Assist: character lookup failed", exc_info=True)
            return None

    async def search_channels(
        self, channel_key: str, keywords: list[str], limit: int
    ) -> str:
        """Scan world_decs / graveyard history (newest first) for messages that
        contain every keyword. Backs the agent's search_channels tool."""
        keys = ["world_decs", "graveyard"] if channel_key == "both" else [channel_key]
        needles = [k.lower() for k in keywords]
        found: list[tuple[datetime, str]] = []
        notes: list[str] = []
        for key in keys:
            channel = self.bot.get_channel(self.bot.config.channels.get(key) or 0)
            if channel is None:
                notes.append(f"({key}: channel not found)")
                continue
            hits = 0
            async for m in channel.history(limit=None, oldest_first=False):
                text = message_text(m)
                if needles and not all(n in text.lower() for n in needles):
                    continue
                found.append(
                    (
                        m.created_at,
                        f"[{key} · {m.created_at:%Y-%m-%d}] "
                        f"{_truncate(text, SEARCH_SNIPPET_CHARS)}",
                    )
                )
                hits += 1
                if hits >= limit:
                    break
        found.sort(key=lambda t: t[0], reverse=True)
        lines = [line for _, line in found[:limit]] + notes
        return "\n---\n".join(lines) if lines else "No matching messages."

    # ------------------------------------------------------------------
    # 1. Forward @Umpire pings
    # ------------------------------------------------------------------

    def build_forward_embed(
        self,
        message: discord.Message,
        character: dict | None,
        replied_to: discord.Message | None,
    ) -> discord.Embed:
        embed = discord.Embed(
            title=f"Umpire ping in #{getattr(message.channel, 'name', 'unknown')}",
            url=message.jump_url,
            description=_truncate(message.content or "(no text)", EMBED_DESC_LIMIT),
            colour=discord.Colour.orange(),
            timestamp=message.created_at,
        )
        embed.set_author(
            name=message.author.display_name,
            icon_url=message.author.display_avatar.url,
        )
        if character:
            embed.add_field(
                name="Character",
                value=(
                    f"{character.get('character_name')} — {character.get('faction')} "
                    f"({character.get('title') or 'no title'})\n"
                    f"At {character.get('current_location')}, "
                    f"mission: {character.get('mission') or 'none'}"
                ),
                inline=False,
            )
        if replied_to is not None:
            embed.add_field(
                name=f"Replying to {replied_to.author.display_name}",
                value=_truncate(replied_to.content or "(no text)", 1000),
                inline=False,
            )
        if message.attachments:
            embed.add_field(
                name="Attachments",
                value="\n".join(a.url for a in message.attachments[:5]),
                inline=False,
            )
        embed.set_footer(
            text=f"{FOOTER_PREFIX}{message.author.id} · react ❓ for an assessment"
        )
        return embed

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if not self.settings.get("forward_enabled", True):
            return
        if message.author.bot or message.guild is None:
            return
        if message.guild.id != self.bot.config.guild_id:
            return
        if not any(self._is_umpire_role(r) for r in message.role_mentions):
            return
        umpire_id = self.umpire_channel_id
        if not umpire_id or message.channel.id == umpire_id:
            return
        channel = self.bot.get_channel(umpire_id)
        if channel is None:
            logger.warning("Umpire Assist: umpire channel %s not found", umpire_id)
            return
        replied_to = None
        ref = message.reference
        if ref is not None and ref.message_id:
            replied_to = (
                ref.resolved if isinstance(ref.resolved, discord.Message) else None
            )
            if replied_to is None:
                try:
                    replied_to = await message.channel.fetch_message(ref.message_id)
                except discord.HTTPException:
                    replied_to = None
        character = await self._character_summary(message.author.id)
        try:
            with raw():  # quotes the player's message
                await channel.send(
                    embed=self.build_forward_embed(message, character, replied_to),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
        except discord.HTTPException:
            logger.exception("Umpire Assist: failed to forward umpire ping")

    # ------------------------------------------------------------------
    # 2. ❓ reaction → assessment
    # ------------------------------------------------------------------

    async def _context_from_jump(
        self, embed: discord.Embed
    ) -> tuple[str, list[str], str]:
        """Return (channel name, recent messages before the ping, replied-to text)."""
        match = _JUMP_RE.search(embed.url or "")
        if not match:
            return "", [], ""
        channel_id, message_id = int(match.group(2)), int(match.group(3))
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            return "", [], ""
        name = getattr(channel, "name", "")
        limit = int(self.settings.get("context_messages", 8) or 0)
        recent: list[str] = []
        replied = ""
        try:
            original = await channel.fetch_message(message_id)
            if limit > 0:
                async for m in channel.history(
                    limit=limit, before=original, oldest_first=False
                ):
                    recent.append(
                        f"[{m.author.display_name}]: {_truncate(m.content, 500)}"
                    )
                recent.reverse()
            ref = original.reference
            if ref is not None and ref.message_id:
                target = await channel.fetch_message(ref.message_id)
                replied = f"[{target.author.display_name}]: {target.content}"
        except discord.HTTPException:
            logger.info("Umpire Assist: could not read context for %s", embed.url)
        return name, recent, replied

    async def build_request(self, message: discord.Message) -> AssessmentRequest:
        forwarded = (
            message.author.id == getattr(self.bot.user, "id", None)
            and message.embeds
            and _FOOTER_RE.search(message.embeds[0].footer.text or "")
        )
        if forwarded:
            embed = message.embeds[0]
            asker_id = int(_FOOTER_RE.search(embed.footer.text).group(1))
            channel_name, recent, replied = await self._context_from_jump(embed)
            req = AssessmentRequest(
                question=embed.description or "",
                asker_name=embed.author.name or "",
                asker_character=await self._character_summary(asker_id),
                origin_channel=channel_name,
                replied_to=replied,
                recent_messages=recent,
            )
        else:
            req = AssessmentRequest(
                question=message.content or "",
                asker_name=message.author.display_name,
                asker_character=await self._character_summary(message.author.id),
                origin_channel=getattr(message.channel, "name", ""),
            )
        try:
            req.game_state = await gs_queries.get_game_state(self.bot.db)
        except Exception:
            logger.warning("Umpire Assist: game_state lookup failed", exc_info=True)
        return req

    @commands.Cog.listener()
    async def on_raw_reaction_add(
        self, payload: discord.RawReactionActionEvent
    ) -> None:
        if not self.settings.get("assess_enabled", True):
            return
        if str(payload.emoji) not in ASSESS_EMOJIS:
            return
        if payload.channel_id != self.umpire_channel_id:
            return
        if payload.user_id == getattr(self.bot.user, "id", None):
            return
        if not self._can_assess(payload.member, payload.user_id):
            return
        if payload.message_id in self._assessed:
            return
        self._assessed.add(payload.message_id)

        channel = self.bot.get_channel(payload.channel_id)
        if channel is None:
            return
        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.HTTPException:
            logger.warning(
                "Umpire Assist: could not fetch message %s", payload.message_id
            )
            self._assessed.discard(payload.message_id)
            return

        if not self.client.configured:
            await message.reply(
                "Umpire Assist is not configured (DEEPSEEK_TOKEN is missing).",
                mention_author=False,
            )
            self._assessed.discard(payload.message_id)
            return

        try:
            async with channel.typing():
                req = await self.build_request(message)
                if not req.question.strip():
                    await message.reply(
                        "Nothing to assess — that message has no text.",
                        mention_author=False,
                    )
                    return
                answer = await self.agent.assess(req)
        except Exception as e:
            logger.exception("Umpire Assist: assessment failed")
            self._assessed.discard(payload.message_id)
            await message.reply(
                f"Umpire Assist failed: {_truncate(str(e), 300)}",
                mention_author=False,
            )
            return

        header = "🔍 **Umpire Assist** *(advisory — verify before ruling)*\n"
        chunks = split_for_discord(header + answer)
        first = True
        for chunk in chunks:
            if first:
                await message.reply(
                    chunk,
                    mention_author=False,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                first = False
            else:
                await channel.send(
                    chunk, allowed_mentions=discord.AllowedMentions.none()
                )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(UmpireCog(bot))
