"""/special: one command for each order the pack makes up itself (custom_orders)."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.checks import require_unlocked
from bot.cogs._order_base import OrderBase
from bot.game import game
from bot.game.custom import GROUP, CustomOrder


class CustomOrdersCog(OrderBase):
    """The pack's own orders. Without any, there is no /special."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.group = app_commands.Group(
            name=GROUP, description="Orders special to this game"
        )
        for order in game().custom_orders.values():
            self.group.add_command(self._command(order))

    async def cog_load(self) -> None:
        if self.group.commands:
            self.bot.tree.add_command(self.group)

    async def cog_unload(self) -> None:
        self.bot.tree.remove_command(GROUP)

    def _command(self, order: CustomOrder) -> app_commands.Command:
        async def give(
            interaction: discord.Interaction,
            target: str | None = None,
            province: str | None = None,
            set_for: str | None = None,
        ) -> None:
            await interaction.response.defer(ephemeral=True)
            try:
                for message in await self._give(
                    interaction, order, target, province, set_for
                ):
                    await interaction.followup.send(message, ephemeral=True)
            except Exception as e:
                await interaction.followup.send(f"Error: {e}", ephemeral=True)

        whom = "Character" if order.target == "character" else "Clan"
        app_commands.describe(
            target=f"{whom} to aim at.",
            province="Where to do it. Default: the province the character is in.",
            set_for="Daimyo only: set this mission for a clan member who has not "
            "submitted one.",
        )(give)
        app_commands.autocomplete(
            target=(
                self._characters_autocomplete
                if order.target == "character"
                else self._other_clans_autocomplete
            ),
            province=(
                self._owned_controlled_provinces_autocomplete
                if order.where == "owned"
                else self._all_provinces_autocomplete
            ),
            set_for=self._clan_members_without_mission_autocomplete,
        )(give)
        command = app_commands.Command(
            name=order.key.replace("_", "-"),
            description=order.description or order.name[:100],
            callback=give,
        )
        if order.target:
            command._params["target"].required = True
        else:
            command._params.pop("target")
        if order.where == "capital":
            command._params.pop("province")
        return require_unlocked()(command)

    async def _give(
        self,
        interaction: discord.Interaction,
        order: CustomOrder,
        target: str | None,
        province: str | None,
        set_for: str | None,
    ) -> list[str]:
        """Check and store the order. Returns what to tell the player."""
        from bot.cogs._resolvers_custom import find_target, problem
        from bot.services.queries import (
            characters,
            clans as clan_queries,
            game_state,
            knowledge,
            provinces,
        )

        db = self.bot.db
        character = await self._resolve_target(interaction, set_for)
        if not character:
            return ["You are not on the roster."]
        faction = character.get("faction") or ""
        clans = await clan_queries.get_all_clans(db)
        clan = next((c for c in clans if c.get("clan_name") == faction), None)

        place = province or character.get("current_location") or ""
        if order.where == "capital":
            place = (clan or {}).get("capital") or ""
        found = await self._canonical_province_name(place) if place else None
        if place and found is None:
            raise RuntimeError(f"**{place}** is not a province.")

        state = await game_state.get_game_state(db)
        wrong = problem(
            order,
            character,
            province=await provinces.get_province(db, found) if found else None,
            clan=clan,
            knowledge=await knowledge.get_clan_knowledge(db, faction),
            turn=int((state or {}).get("current_turn") or 1),
        )
        if wrong:
            raise RuntimeError(f"**{order.name}**: {wrong}.")

        roster = await characters.get_all_characters(db)
        meta, aim = "", ""
        if order.target:
            row = find_target(order, target or "", faction, roster, clans)
            if row is None or row.get("discord_id", "") == character["discord_id"]:
                raise RuntimeError(f"**{target}** can't be the target of this order.")
            meta = row.get("clan_name") or row.get("discord_id") or ""
            aim = f" on **{row.get('clan_name') or row.get('character_name')}**"

        others = [
            c
            for c in roster
            if c.get("faction") == faction
            and c.get("mission") == order.key
            and c.get("discord_id") != character.get("discord_id")
        ]
        if order.per_turn and len(others) >= order.per_turn:
            raise RuntimeError(
                f"Your clan can only do **{order.name}** {order.per_turn} time(s) a turn."
            )
        if not order.target and any(c.get("location") == found for c in others):
            raise RuntimeError(
                f"Another member of your clan is already doing **{order.name}** in "
                f"**{found}**."
            )

        warning = await self._set_character_mission(
            character.get("discord_id"),
            order.key,
            found,
            order_meta=meta,
            submitted_by=str(interaction.user.id),
            character=character,
        )
        said = f"Action set: **{order.name}**{aim} in **{found}**."
        return [said, warning] if warning else [said]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(CustomOrdersCog(bot))
