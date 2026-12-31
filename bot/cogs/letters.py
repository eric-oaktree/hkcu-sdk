from __future__ import annotations

from datetime import datetime, UTC

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.game.vocab import raw
from bot.checks import require_unlocked
from bot.cogs._order_base import OrderBase


async def _letters_channel(bot: commands.Bot) -> discord.TextChannel:
    """The world declarations channel, which also hosts the letter threads."""
    return await bot.fetch_channel(bot.config.channels["world_decs"])


async def _get_or_create_clan_thread(bot: commands.Bot, faction: str) -> discord.Thread:
    """Fetch the letter thread for *faction* by stored ID, or create and register one."""
    from bot.services.queries import letters as letter_queries

    thread_id = await letter_queries.get_letter_thread(bot.db, faction)
    if thread_id:
        try:
            return await bot.fetch_channel(int(thread_id))
        except (discord.NotFound, discord.HTTPException):
            pass  # Thread was deleted; create a new one below.

    # No valid stored ID — create a new private thread.
    channel = await _letters_channel(bot)
    thread = await channel.create_thread(
        name=f"{faction} Letters",
        type=discord.ChannelType.private_thread,
    )
    role = discord.utils.get(channel.guild.roles, name=faction)
    await thread.send(role.mention if role else f"**{faction} Letters**")

    # Persist the new thread ID.
    await letter_queries.set_letter_thread(bot.db, faction, str(thread.id))
    return thread


async def _get_or_create_personal_thread(
    bot: commands.Bot, discord_id: str, character_name: str
) -> discord.Thread:
    """Fetch the personal letter thread for a ronin character, or create one."""
    from bot.services.queries import letters as letter_queries

    thread_id = await letter_queries.get_character_letter_thread(bot.db, discord_id)
    if thread_id:
        try:
            return await bot.fetch_channel(int(thread_id))
        except (discord.NotFound, discord.HTTPException):
            pass

    channel = await _letters_channel(bot)
    thread = await channel.create_thread(
        name=f"{character_name} Letters",
        type=discord.ChannelType.private_thread,
    )
    await thread.send(f"<@{discord_id}> **{character_name} Letters**")
    await letter_queries.set_character_letter_thread(bot.db, discord_id, str(thread.id))
    return thread


WORLD_RECIPIENT = "World"


async def send_letters(bot: commands.Bot) -> None:
    """Dispatch all pending letters at turn resolution.

    Importable by the turn resolution pipeline. Raises on any error — caller handles.
    """
    import logging

    from bot.services.queries import letters as letter_queries
    from bot.services.queries import knowledge as knowledge_queries
    from bot.services.queries import clans as clan_queries

    pending = await letter_queries.get_pending_letters(bot.db)
    if not pending:
        return

    knowledge_rows = await knowledge_queries.get_all_knowledge(bot.db)
    all_clans_rows = await clan_queries.get_all_clans(bot.db)
    real_clan_names = {c["clan_name"] for c in all_clans_rows if c.get("clan_name")}

    knowledge_dict = {r["clan"]: r for r in knowledge_rows if r.get("clan")}

    # Split into independent dispatch groups.
    clan_world = [l for l in pending if l.get("letter_type", "clan") != "personal"]
    personal = [l for l in pending if l.get("letter_type", "clan") == "personal"]

    # --- Clan / world dispatch (existing logic) ---
    by_clan: dict[str, list[dict]] = {}
    for letter in clan_world:
        by_clan.setdefault(letter["sender_clan"], []).append(letter)

    for clan, letters in by_clan.items():
        is_clanless = clan not in real_clan_names
        if is_clanless:
            selected = [max(letters, key=lambda l: l["created_at"])]
        else:
            if not game().tech(knowledge_dict.get(clan), "unlimited_letters"):
                daimyo = [
                    l for l in letters if l.get("sender_title") == game().leader_title
                ]
                pool = daimyo if daimyo else letters
                selected = [max(pool, key=lambda l: l["created_at"])]
            else:
                selected = letters

        selected_ids = {l["id"] for l in selected}
        for letter in letters:
            if letter["id"] not in selected_ids:
                await letter_queries.mark_letter_skipped(bot.db, letter["id"])

        for letter in selected:
            letter_id = letter["id"]
            if letter["recipient_clan"] == WORLD_RECIPIENT:
                world_channel = await _letters_channel(bot)
                header = (
                    f"📜 **World Declaration**\n"
                    f"**From:** {letter['sender_character']} ({letter['sender_title']}) of {letter['sender_clan']}\n\n"
                )
                content = letter["content"][: 2000 - len(header)]
                with raw():
                    await world_channel.send(header + content)
            else:
                recipient_thread = await _get_or_create_clan_thread(
                    bot, letter["recipient_clan"]
                )
                header = (
                    f"📜 **Letter Received**\n"
                    f"**From:** {letter['sender_character']} ({letter['sender_title']}) of {letter['sender_clan']}\n"
                    f"**Received this turn**\n\n"
                )
                content = letter["content"][: 2000 - len(header)]
                with raw():
                    await recipient_thread.send(header + content)

            if is_clanless:
                sender_thread = await _get_or_create_personal_thread(
                    bot,
                    letter["sender_discord_id"],
                    letter["sender_character"],
                )
            else:
                sender_thread = await _get_or_create_clan_thread(
                    bot, letter["sender_clan"]
                )
            await sender_thread.send(
                f"✉️ Your letter to **{letter['recipient_clan']}** was sent this turn."
            )

            await letter_queries.mark_letter_sent(bot.db, letter_id)

    # --- Personal dispatch (independent quota per sender) ---
    by_sender: dict[str, list[dict]] = {}
    for letter in personal:
        by_sender.setdefault(letter["sender_discord_id"], []).append(letter)

    for sender_id, letters in by_sender.items():
        sender_clan = letters[0]["sender_clan"]
        is_sender_clanless = sender_clan not in real_clan_names
        if is_sender_clanless:
            selected = [max(letters, key=lambda l: l["created_at"])]
        else:
            if not game().tech(knowledge_dict.get(sender_clan), "unlimited_letters"):
                daimyo = [
                    l for l in letters if l.get("sender_title") == game().leader_title
                ]
                pool = daimyo if daimyo else letters
                selected = [max(pool, key=lambda l: l["created_at"])]
            else:
                selected = letters

        selected_ids = {l["id"] for l in selected}
        for letter in letters:
            if letter["id"] not in selected_ids:
                await letter_queries.mark_letter_skipped(bot.db, letter["id"])

        for letter in selected:
            letter_id = letter["id"]
            try:
                recipient_thread = await _get_or_create_personal_thread(
                    bot, letter["recipient_discord_id"], letter["recipient_clan"]
                )
                header = (
                    f"📜 **Letter Received**\n"
                    f"**From:** {letter['sender_character']} ({letter['sender_title']}) of {letter['sender_clan']}\n"
                    f"**Received this turn**\n\n"
                )
                content = letter["content"][: 2000 - len(header)]
                with raw():
                    await recipient_thread.send(header + content)

                sender_thread = await _get_or_create_personal_thread(
                    bot, letter["sender_discord_id"], letter["sender_character"]
                )
                await sender_thread.send(
                    f"✉️ Your letter to **{letter['recipient_clan']}** was sent this turn."
                )
                await letter_queries.mark_letter_sent(bot.db, letter_id)
            except Exception as e:
                logging.getLogger(__name__).warning(
                    "Failed to deliver personal letter %s: %s", letter_id, e
                )


class LetterModal(discord.ui.Modal, title="Write a Letter"):
    content_input = discord.ui.TextInput(
        label="Letter Content",
        style=discord.TextStyle.paragraph,
        max_length=1900,
    )

    def __init__(
        self,
        to_clan: str,
        bot: commands.Bot,
        letter_type: str = "clan",
        recipient_discord_id: str = "",
    ):
        super().__init__()
        self.to_clan = to_clan
        self.bot = bot
        self.letter_type = letter_type
        self.recipient_discord_id = recipient_discord_id

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters as character_queries
            from bot.services.queries import letters as letter_queries

            character = await character_queries.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            if character.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            sender_character = character["character_name"]
            sender_title = character.get("title", "")
            sender_clan = character.get("faction") or None
            is_clanless = sender_clan is None
            effective_sender_clan = sender_clan or sender_character

            await letter_queries.create_letter(
                self.bot.db,
                {
                    "sender_discord_id": str(interaction.user.id),
                    "sender_character": sender_character,
                    "sender_title": sender_title,
                    "sender_clan": effective_sender_clan,
                    "recipient_clan": self.to_clan,
                    "content": self.content_input.value,
                    "letter_type": self.letter_type,
                    "recipient_discord_id": self.recipient_discord_id,
                },
            )

            timestamp = (
                datetime.now(UTC)
                .isoformat(timespec="milliseconds")
                .replace("+00:00", "Z")
            )
            if self.letter_type == "personal" or is_clanless:
                thread = await _get_or_create_personal_thread(
                    self.bot, str(interaction.user.id), sender_character
                )
            else:
                thread = await _get_or_create_clan_thread(self.bot, sender_clan)
            with raw():
                await thread.send(
                    f"📜 **Pending Letter**\n"
                    f"**From:** {sender_character} ({sender_title})\n"
                    f"**To:** {self.to_clan}\n"
                    f"**Written:** {timestamp} UTC\n"
                    f"**Status:** Pending\n\n"
                    f"{self.content_input.value}"
                )
            await interaction.followup.send(
                f"Your letter to **{self.to_clan}** has been submitted.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


class LettersCog(OrderBase):
    """Commands for inter-clan letters."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    letter_group = app_commands.Group(name="letter", description="Inter-clan letters")

    async def _to_clan_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        choices = await OrderBase._other_clans_autocomplete(self, interaction, current)
        if WORLD_RECIPIENT.lower().startswith(current.lower()):
            choices = [
                app_commands.Choice(name=WORLD_RECIPIENT, value=WORLD_RECIPIENT)
            ] + choices
        return choices[:25]

    async def _to_player_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters
        from bot.cogs.resolvers import is_npc_id

        all_characters = await characters.get_all_characters(self.bot.db)
        return [
            app_commands.Choice(name=c["character_name"], value=c["discord_id"])
            for c in all_characters
            if c.get("character_name")
            and not is_npc_id(c.get("discord_id", ""))
            and c.get("discord_id") != str(interaction.user.id)
            and c.get("faction") not in game().npc_factions
            and c.get("status", "").lower() not in ("dead", "captured")
            and current.lower() in c["character_name"].lower()
        ][:25]

    @letter_group.command(
        name="write",
        description="Write a letter to another clan, a specific player, or to the world.",
    )
    @require_unlocked()
    @app_commands.describe(
        to_clan="Clan to write to (or 'World' for a public declaration).",
        to_player="Character to write to privately.",
    )
    @app_commands.autocomplete(
        to_clan=_to_clan_autocomplete, to_player=_to_player_autocomplete
    )
    async def write(
        self,
        interaction: discord.Interaction,
        to_clan: str | None = None,
        to_player: str | None = None,
    ) -> None:
        # NOTE: Do NOT defer here. send_modal must be the first response.
        if to_clan is not None and to_player is not None:
            await interaction.response.send_message(
                "Provide either a clan or a player, not both.", ephemeral=True
            )
            return
        if to_clan is None and to_player is None:
            await interaction.response.send_message(
                "Provide a clan or a player to write to.", ephemeral=True
            )
            return

        from bot.services.queries import characters as character_queries

        character = await character_queries.get_character(
            self.bot.db, str(interaction.user.id)
        )
        if not character:
            await interaction.response.send_message(
                "You are not on the roster.", ephemeral=True
            )
            return

        if to_player is not None:
            recipient = await character_queries.get_character(self.bot.db, to_player)
            if not recipient:
                await interaction.response.send_message(
                    "Character not found.", ephemeral=True
                )
                return
            await interaction.response.send_modal(
                LetterModal(
                    to_clan=recipient["character_name"],
                    bot=self.bot,
                    letter_type="personal",
                    recipient_discord_id=to_player,
                )
            )
            return

        if to_clan != WORLD_RECIPIENT:
            from bot.services.queries import clans as clan_queries

            all_clans = await clan_queries.get_all_clans(self.bot.db)
            known = {c["clan_name"] for c in all_clans if c.get("clan_name")}
            if to_clan not in known:
                await interaction.response.send_message(
                    f"Clan **{to_clan}** not found.", ephemeral=True
                )
                return

        letter_type = "world" if to_clan == WORLD_RECIPIENT else "clan"
        await interaction.response.send_modal(
            LetterModal(to_clan=to_clan, bot=self.bot, letter_type=letter_type)
        )

    @letter_group.command(
        name="re-ping",
        description="Re-ping yourself in all your associated letter threads and clan channels.",
    )
    async def re_ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters as character_queries
            from bot.services.queries import letters as letter_queries

            character = await character_queries.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            name = character.get("character_name", "Unknown")
            faction = character.get("faction") or None
            status = character.get("status", "active")
            mention = f"<@{interaction.user.id}>"
            channels_cfg = self.bot.config.channels

            pinged: list[str] = []
            failed: list[str] = []

            async def _ping(label: str, channel_id: int | None) -> None:
                if not channel_id:
                    return
                try:
                    ch = self.bot.get_channel(
                        channel_id
                    ) or await self.bot.fetch_channel(channel_id)
                    await ch.send(f"{mention} *(re-ping for {name})*")
                    pinged.append(label)
                except Exception:
                    failed.append(label)

            # Personal letter thread
            personal_thread_id = character.get("letter_thread_id") or ""
            if personal_thread_id:
                await _ping("personal letter thread", int(personal_thread_id))

            if faction:
                faction_key = faction.lower()

                # Clan letter thread
                clan_thread_id = await letter_queries.get_letter_thread(
                    self.bot.db, faction
                )
                if clan_thread_id:
                    await _ping(f"{faction} letter thread", int(clan_thread_id))

                # Clan orders channel
                orders_id = channels_cfg.get(f"{faction_key}_orders")
                if orders_id:
                    await _ping(f"{faction} orders", int(orders_id))

                # Clan team chat
                team_chat_id = channels_cfg.get(f"{faction_key}_team_chat")
                if team_chat_id:
                    await _ping(f"{faction} team chat", int(team_chat_id))

            lines = [f"**Re-ping complete** for **{name}** (status: {status})"]
            if pinged:
                lines.append("Pinged in: " + ", ".join(pinged))
            else:
                lines.append("No associated channels found.")
            if failed:
                lines.append("Failed: " + ", ".join(failed))

            await interaction.followup.send("\n".join(lines), ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(LettersCog(bot))
