from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.game.orders import signed
from bot.checks import require_unlocked
from bot.cogs._order_base import OrderBase


def _order_value(order: str, key: str) -> str:
    """A setting for a command description, e.g. "+10"."""
    return signed(game().order(order, key))


class SocialOrdersCog(OrderBase):
    """Social and political action commands."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    social_group = app_commands.Group(
        name="social", description="Social and political actions"
    )

    @social_group.command(
        name="move",
        description="Move to a province or follow a player to their current location.",
    )
    @require_unlocked()
    @app_commands.describe(
        province="Province to move to.",
        target_player="Move to this character's current location (resolved at start of turn).",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._travel_autocomplete,
        target_player=OrderBase._characters_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def move(
        self,
        interaction: discord.Interaction,
        province: str | None = None,
        target_player: str | None = None,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            if target_player is not None:
                from bot.services.queries import characters as char_queries

                all_chars = await char_queries.get_all_characters(self.bot.db)
                follow_char = next(
                    (c for c in all_chars if c.get("discord_id") == target_player),
                    None,
                )
                if not follow_char:
                    await interaction.followup.send(
                        "Character not found.", ephemeral=True
                    )
                    return
                reach = game().order("travel", "range")
                limit = (
                    f" You won't move if that is more than {reach} province(s) away."
                    if reach is not None
                    else ""
                )
                await self._set_character_mission(
                    character.get("discord_id"),
                    "move",
                    "",
                    order_meta=f"follow:{follow_char['discord_id']}",
                    submitted_by=str(interaction.user.id),
                    character=character,
                )
                await interaction.followup.send(
                    f"Action set: **Move** to follow **{follow_char.get('character_name', target_player)}** (will move to their location at turn start).{limit}",
                    ephemeral=True,
                )
                return

            if province is None:
                await interaction.followup.send(
                    "Provide a province or a player to follow.", ephemeral=True
                )
                return

            province = (await self._canonical_province_name(province)) or province
            reach = game().order("travel", "range")
            if reach is not None:
                from bot.cogs._resolvers_social import within_reach
                from bot.services.queries import provinces as prov_queries

                start = character.get("current_location") or ""
                connections = await prov_queries.get_all_connections(self.bot.db)
                if not within_reach(start, province, connections, reach):
                    await interaction.followup.send(
                        f"**{province}** is too far from **{start}**: characters can "
                        f"travel up to {reach} province(s) a turn.",
                        ephemeral=True,
                    )
                    return

            await self._set_character_mission(
                character.get("discord_id"),
                "move",
                province,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Move** to **{province}**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="establish-relations",
        description="Establish a Discord channel between your Clan and another Clan. Shogunate already has all channels.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        target_clan=OrderBase._other_clans_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def establish_relations(
        self,
        interaction: discord.Interaction,
        target_clan: str,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            from bot.services.queries import clans

            clan_row = await clans.get_clan(self.bot.db, target_clan)
            if not clan_row:
                await interaction.followup.send(
                    f"Clan **{target_clan}** not found.", ephemeral=True
                )
                return

            capital = clan_row.get("capital", "")

            if await self._check_faction_conflict(
                character.get("faction", ""),
                "establish_relations",
                capital,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already establishing relations with **{target_clan}**.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "establish_relations",
                character.get("current_location", ""),
                order_meta=target_clan,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Establish Relations** with **{target_clan}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="slander-opponent",
        description="Slander another Character. Their Authority: "
        f"{_order_value('slander_opponent', 'target_authority')}.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        target=OrderBase._characters_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def slander_opponent(
        self, interaction: discord.Interaction, target: str, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "slander_opponent",
                character.get("current_location", ""),
                order_meta=target,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Slander Opponent** targeting **{target}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="bestow-praises",
        description="Praise another Character. Their Authority: "
        f"{_order_value('bestow_praises', 'target_authority')}.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        target=OrderBase._characters_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def bestow_praises(
        self, interaction: discord.Interaction, target: str, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "bestow_praises",
                character.get("current_location", ""),
                order_meta=target,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Bestow Praises** on **{target}**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="promote-self",
        description="Proclaim your Character's greatness. Authority: "
        f"{_order_value('promote_self', 'authority')}.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def promote_self(
        self, interaction: discord.Interaction, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "praise_self",
                character.get("current_location", ""),
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                "Action set: **Promote Self**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="infamize-clan",
        description="Spread shame upon your own clan. Reputation: "
        f"{_order_value('infamize_clan', 'reputation')}. Character stays in place.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def infamize_clan(
        self, interaction: discord.Interaction, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "infamize_clan",
                character.get("current_location", ""),
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                "Action set: **Infamize Clan**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="promote-clan",
        description="Promote your clan's honour. Reputation: "
        f"{_order_value('promote_clan', 'reputation')}. Character stays in place.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def promote_clan(
        self, interaction: discord.Interaction, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "promote_clan",
                character.get("current_location", ""),
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                "Action set: **Promote Clan**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    # The advice in this description is sound: trying to coup Athens when you are in the
    # Adriatic is ill advised.
    @social_group.command(
        name="claim-daimyo",
        description="Attempt to seize the Daimyo position. Pro tip, don't do this while on the other side of Greece.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def claim_daimyo(
        self, interaction: discord.Interaction, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            if character.get("title") == game().leader_title:
                await interaction.followup.send(
                    "That character is already the **Daimyo**.", ephemeral=True
                )
                return
            capital = await self._get_own_capital(character.get("faction", ""))
            await self._set_character_mission(
                character.get("discord_id"),
                "claim_daimyo",
                capital,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                "Action set: **Claim Daimyo**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="claim-shogunate",
        description="Daimyo only. Claim Shogunate with "
        f"{game().order('claim_shogunate', 'lead_percent')}%+ more provinces/units "
        "and higher Authority than the Shogun.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def claim_shogunate(
        self, interaction: discord.Interaction, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            if character.get("title") != game().leader_title:
                await interaction.followup.send(
                    "Only the **Daimyo** may claim the Shogunate.", ephemeral=True
                )
                return
            capital = await self._get_own_capital(character.get("faction", ""))
            await self._set_character_mission(
                character.get("discord_id"),
                "claim_shogunate",
                capital,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                "Action set: **Claim Shogunate**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="infiltrate-province",
        description="Reduce a province's stockpiles and gather intel. Risks capture and death.",
    )
    @require_unlocked()
    @app_commands.describe(
        province="Province to infiltrate.",
        sabotage="Drain province stockpiles (default: True). Set False for stealth mode.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._all_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def infiltrate_province(
        self,
        interaction: discord.Interaction,
        province: str,
        sabotage: bool = True,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            province = (await self._canonical_province_name(province)) or province
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            order_meta = "" if sabotage else "no_sabotage"
            await self._set_character_mission(
                character.get("discord_id"),
                "infiltrate_province",
                province,
                order_meta=order_meta,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Infiltrate Province** in **{province}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="counterspy",
        description="Capture enemy characters running Infiltrate Province in your territory.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def counterspy(
        self,
        interaction: discord.Interaction,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            capital = await self._get_own_capital(character.get("faction", ""))
            await self._set_character_mission(
                character.get("discord_id"),
                "counterspy",
                capital,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                "Action set: **Counterspy**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="rally-peasants",
        description="Ronin only: agitate the population across multiple turns to found a new clan. One success per ronin.",
    )
    @require_unlocked()
    @app_commands.describe(clan_name="Name of the new clan to found.")
    async def rally_peasants(
        self, interaction: discord.Interaction, clan_name: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters as char_queries
            from bot.services.queries import clans as clan_queries

            char = await char_queries.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if not char:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            if char.get("faction"):
                await interaction.followup.send(
                    "Only a **ronin** (no clan) may rally peasants.", ephemeral=True
                )
                return
            if char.get("used_rally_peasants"):
                await interaction.followup.send(
                    "You have already successfully founded a clan this game — one rebellion per ronin.",
                    ephemeral=True,
                )
                return
            if not clan_name.strip():
                await interaction.followup.send(
                    "Clan name cannot be empty.", ephemeral=True
                )
                return
            # Case-insensitive: channel config keys are {clan.lower()}_orders, so
            # "oda" would collide with Oda's channels and role.
            name_lower = clan_name.strip().lower()
            all_clans = await clan_queries.get_all_clans(self.bot.db)
            existing = (
                any((c.get("clan_name") or "").lower() == name_lower for c in all_clans)
                or f"{name_lower}_orders" in self.bot.config.channels
            )
            if existing:
                await interaction.followup.send(
                    f"A clan named **{clan_name}** already exists.", ephemeral=True
                )
                return

            # Check that the controlling clan (if any) is neutral, dishonorable, or pariah
            from bot.cogs.resolvers import _reputation_tier
            from bot.services.queries import provinces as prov_queries

            current_location = char.get("current_location", "")
            province_row = await prov_queries.get_province(
                self.bot.db, current_location
            )
            controlling_clan = (province_row or {}).get("controlled_by", "")
            controlling_tier = ""
            if controlling_clan:
                controlling_clan_row = await clan_queries.get_clan(
                    self.bot.db, controlling_clan
                )
                rep_score = int(
                    (controlling_clan_row or {}).get("reputation_score") or 0
                )
                controlling_tier = _reputation_tier(rep_score)
                if not game().rally_attempts(controlling_tier):
                    allowed = [
                        tier
                        for tier, _ in game().reputation_tiers
                        if game().rally_attempts(tier)
                    ]
                    await interaction.followup.send(
                        f"**Rally Peasants** cannot target **{controlling_clan}** — "
                        f"they are {controlling_tier}. You may only rally peasants "
                        f"against these clans: {', '.join(allowed) or 'none'}.",
                        ephemeral=True,
                    )
                    return

            # Look up current attempt progress for feedback
            progress_row = await self.bot.db.fetchrow(
                "SELECT province, attempt_count FROM rally_peasants_progress WHERE discord_id = $1",
                char.get("discord_id"),
            )
            threshold = game().rally_attempts(controlling_tier)
            prior_count = 0
            if progress_row and progress_row["province"] == current_location:
                prior_count = progress_row["attempt_count"] or 0

            await self._set_character_mission(
                char.get("discord_id"),
                "rally_peasants",
                char.get("current_location", ""),
                order_meta=clan_name.strip(),
                submitted_by=str(interaction.user.id),
                character=char,
            )
            progress_note = f" (attempt {prior_count + 1}/{threshold})"
            await interaction.followup.send(
                f"Action set: **Rally Peasants** to found clan **{clan_name}**{progress_note}.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @social_group.command(
        name="track-down",
        description="Reveal a character's location and mission. Does NOT move you (use /social move to follow).",
    )
    @require_unlocked()
    @app_commands.describe(
        target="The character to track down.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        target=OrderBase._characters_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def track_down(
        self, interaction: discord.Interaction, target: str, set_for: str | None = None
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            from bot.services.queries import characters as char_queries

            all_chars = await char_queries.get_all_characters(self.bot.db)
            target_char = next(
                (c for c in all_chars if c.get("discord_id") == target), None
            ) or next(
                (
                    c
                    for c in all_chars
                    if (c.get("character_name") or "").lower() == target.lower()
                ),
                None,
            )
            if not target_char:
                await interaction.followup.send(
                    "Character not found — pick one from the list.", ephemeral=True
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "track_down",
                character.get("current_location", ""),
                order_meta=target_char["discord_id"],
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Track Down** targeting "
                f"**{target_char.get('character_name') or target}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(SocialOrdersCog(bot))
