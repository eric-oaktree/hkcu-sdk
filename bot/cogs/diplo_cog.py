from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.game.orders import signed
from bot.checks import require_unlocked

_DIPLO_ACTION_TYPES = [
    "declare_war",
    "propose_alliance",
    "propose_defensive_pact",
    "break_alliance",
    "downgrade_alliance",
    "declare_peace",
    "transfer_province",
]


def _reputation_note(change: str) -> str:
    """What ending an old alliance does to Reputation, if anything."""
    amount = game().rep(change)
    if not amount:
        return ""
    return f" If the alliance is a year old: **{signed(amount)} Reputation**."


class DiploCog(commands.Cog):
    """Clan-level diplomacy commands submitted by the Daimyo."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    diplo_group = app_commands.Group(
        name="diplo", description="Clan-level diplomacy actions (Daimyo only)"
    )

    async def _other_clans_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters as char_queries
        from bot.services.queries import clans as clan_queries

        char = await char_queries.get_character(self.bot.db, str(interaction.user.id))
        own_faction = (char or {}).get("faction", "")
        all_clans = await clan_queries.get_all_clans(self.bot.db)
        return [
            app_commands.Choice(name=c["clan_name"], value=c["clan_name"])
            for c in all_clans
            if current.lower() in c.get("clan_name", "").lower()
            and not c.get("eliminated")
            and c["clan_name"] != own_faction
        ][:25]

    async def _action_type_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        return [
            app_commands.Choice(name=t, value=t)
            for t in _DIPLO_ACTION_TYPES
            if current.lower() in t.lower()
        ][:25]

    async def _get_daimyo(self, interaction: discord.Interaction) -> dict | None:
        from bot.services.queries import characters as char_queries

        char = await char_queries.get_character(self.bot.db, str(interaction.user.id))
        if not char or char.get("title") != game().leader_title:
            await interaction.followup.send(
                "Only the **Daimyo** may submit diplomacy actions.", ephemeral=True
            )
            return None
        if char.get("status", "").lower() in ("dead", "captured"):
            await interaction.followup.send(
                "Your Daimyo is **dead or captured** and cannot submit diplomacy actions.",
                ephemeral=True,
            )
            return None
        return char

    async def _log_diplo_event(
        self,
        *,
        clan: str,
        target: str,
        action_type: str,
        event: str,
        action_meta: str = "",
        discord_id: str = "",
    ) -> None:
        from bot.services.queries import game_state as gs_queries
        from bot.services.queries import logs as log_queries

        gs = await gs_queries.get_game_state(self.bot.db)
        turn = gs["current_turn"] if gs else 0
        year = gs["current_year"] if gs else 0
        await log_queries.append_diplo_log(
            self.bot.db,
            turn=turn,
            year=year,
            clan=clan,
            target=target,
            action_type=action_type,
            action_meta=action_meta,
            event=event,
            discord_id=discord_id,
        )

    @diplo_group.command(
        name="declare-war",
        description="Daimyo: Declare war on another clan. Takes effect this turn.",
    )
    @require_unlocked()
    @app_commands.describe(target_clan="The clan to declare war against.")
    @app_commands.autocomplete(target_clan=_other_clans_autocomplete)
    async def declare_war(
        self, interaction: discord.Interaction, target_clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            if faction.lower() == target_clan.lower():
                await interaction.followup.send(
                    "Cannot declare war on yourself.", ephemeral=True
                )
                return
            target_row = await clan_queries.get_clan(self.bot.db, target_clan)
            if not target_row:
                await interaction.followup.send(
                    f"Clan **{target_clan}** not found.", ephemeral=True
                )
                return
            await clan_queries.add_diplo_entry(
                self.bot.db,
                clan=faction,
                target=target_clan,
                change="declare_war",
                action_type="declare_war",
            )
            await self._log_diplo_event(
                clan=faction,
                target=target_clan,
                action_type="declare_war",
                event="submitted",
                discord_id=str(interaction.user.id),
            )
            await interaction.followup.send(
                f"War declaration against **{target_clan}** queued for end of turn.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @diplo_group.command(
        name="propose-alliance",
        description="Daimyo: Propose an alliance. Both clans must submit this targeting each other.",
    )
    @require_unlocked()
    @app_commands.describe(target_clan="The clan you wish to ally with.")
    @app_commands.autocomplete(target_clan=_other_clans_autocomplete)
    async def propose_alliance(
        self, interaction: discord.Interaction, target_clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            if faction.lower() == target_clan.lower():
                await interaction.followup.send(
                    "Cannot propose an alliance with yourself.", ephemeral=True
                )
                return
            target_row = await clan_queries.get_clan(self.bot.db, target_clan)
            if not target_row:
                await interaction.followup.send(
                    f"Clan **{target_clan}** not found.", ephemeral=True
                )
                return
            await clan_queries.add_diplo_entry(
                self.bot.db,
                clan=faction,
                target=target_clan,
                change="Ally",
                action_type="propose_alliance",
            )
            await self._log_diplo_event(
                clan=faction,
                target=target_clan,
                action_type="propose_alliance",
                event="submitted",
                discord_id=str(interaction.user.id),
            )
            await interaction.followup.send(
                f"Alliance proposal to **{target_clan}** queued. Their Daimyo must also submit this command targeting **{faction}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @diplo_group.command(
        name="declare-peace",
        description="Daimyo: Declare peace. Both clans must submit targeting each other.",
    )
    @require_unlocked()
    @app_commands.describe(target_clan="The clan to make peace with.")
    @app_commands.autocomplete(target_clan=_other_clans_autocomplete)
    async def declare_peace(
        self, interaction: discord.Interaction, target_clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            if faction.lower() == target_clan.lower():
                await interaction.followup.send(
                    "Cannot declare peace with yourself.", ephemeral=True
                )
                return
            await clan_queries.add_diplo_entry(
                self.bot.db,
                clan=faction,
                target=target_clan,
                change="declare_peace",
                action_type="declare_peace",
            )
            await self._log_diplo_event(
                clan=faction,
                target=target_clan,
                action_type="declare_peace",
                event="submitted",
                discord_id=str(interaction.user.id),
            )
            await interaction.followup.send(
                f"Peace declaration toward **{target_clan}** queued. They must also submit this command.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @diplo_group.command(
        name="break-alliance",
        description="Daimyo: Unilaterally break or downgrade an existing alliance.",
    )
    @require_unlocked()
    @app_commands.describe(
        target_clan="The clan to break the alliance with.",
        downgrade="Downgrade to defensive pact instead of breaking entirely.",
    )
    @app_commands.autocomplete(target_clan=_other_clans_autocomplete)
    async def break_alliance(
        self,
        interaction: discord.Interaction,
        target_clan: str,
        downgrade: bool = False,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            if faction.lower() == target_clan.lower():
                await interaction.followup.send(
                    "Cannot break an alliance with yourself.", ephemeral=True
                )
                return
            if downgrade:
                await clan_queries.add_diplo_entry(
                    self.bot.db,
                    clan=faction,
                    target=target_clan,
                    change="downgrade_alliance",
                    action_type="downgrade_alliance",
                )
                await self._log_diplo_event(
                    clan=faction,
                    target=target_clan,
                    action_type="downgrade_alliance",
                    event="submitted",
                    discord_id=str(interaction.user.id),
                )
                await interaction.followup.send(
                    f"Downgrade of alliance with **{target_clan}** to defensive pact queued."
                    + _reputation_note("downgrade_alliance"),
                    ephemeral=True,
                )
            else:
                await clan_queries.add_diplo_entry(
                    self.bot.db,
                    clan=faction,
                    target=target_clan,
                    change="break_alliance",
                    action_type="break_alliance",
                )
                await self._log_diplo_event(
                    clan=faction,
                    target=target_clan,
                    action_type="break_alliance",
                    event="submitted",
                    discord_id=str(interaction.user.id),
                )
                await interaction.followup.send(
                    f"Alliance break with **{target_clan}** queued."
                    + _reputation_note("break_alliance"),
                    ephemeral=True,
                )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _transferable_provinces_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import provinces as prov_queries

        all_provs = await prov_queries.get_all_provinces(self.bot.db)
        return [
            app_commands.Choice(name=p["province_name"], value=p["province_name"])
            for p in all_provs
            if p.get("controlled_by") != p.get("province_owner")
            and current.lower() in p.get("province_name", "").lower()
        ][:25]

    @diplo_group.command(
        name="transfer-province",
        description="Daimyo: Agree to transfer control of a captured province. Both clans must submit matching orders.",
    )
    @require_unlocked()
    @app_commands.describe(
        province="The province being transferred (must be captured, not owned by its controller).",
        target_clan="The other clan in the transfer.",
    )
    @app_commands.autocomplete(
        province=_transferable_provinces_autocomplete,
        target_clan=_other_clans_autocomplete,
    )
    async def transfer_province(
        self, interaction: discord.Interaction, province: str, target_clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import (
                clans as clan_queries,
                provinces as prov_queries,
            )

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            if faction.lower() == target_clan.lower():
                await interaction.followup.send(
                    "Cannot transfer a province to yourself.", ephemeral=True
                )
                return
            target_row = await clan_queries.get_clan(self.bot.db, target_clan)
            if not target_row:
                await interaction.followup.send(
                    f"Clan **{target_clan}** not found.", ephemeral=True
                )
                return
            prov_row = await prov_queries.get_province(self.bot.db, province)
            if not prov_row:
                await interaction.followup.send(
                    f"Province **{province}** not found.", ephemeral=True
                )
                return
            if (
                prov_row.get("controlled_by") == faction
                and prov_row.get("province_owner") == faction
            ):
                await interaction.followup.send(
                    f"You own **{province}** — only captured provinces (controlled but not owned) may be transferred.",
                    ephemeral=True,
                )
                return
            await clan_queries.add_diplo_entry(
                self.bot.db,
                clan=faction,
                target=target_clan,
                change=f"Transfer: {province}",
                action_type="transfer_province",
                action_meta=province,
            )
            await self._log_diplo_event(
                clan=faction,
                target=target_clan,
                action_type="transfer_province",
                action_meta=province,
                event="submitted",
                discord_id=str(interaction.user.id),
            )
            await interaction.followup.send(
                f"Transfer of **{province}** with **{target_clan}** queued. "
                f"**{target_clan}**'s Daimyo must also submit this command targeting **{faction}** for the transfer to resolve.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @diplo_group.command(
        name="propose-defensive-pact",
        description="Daimyo: Propose a defensive pact. Both clans must submit. Only triggers if you are attacked.",
    )
    @require_unlocked()
    @app_commands.describe(target_clan="The clan to form a defensive pact with.")
    @app_commands.autocomplete(target_clan=_other_clans_autocomplete)
    async def propose_defensive_pact(
        self, interaction: discord.Interaction, target_clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            if faction.lower() == target_clan.lower():
                await interaction.followup.send(
                    "Cannot form a pact with yourself.", ephemeral=True
                )
                return
            target_row = await clan_queries.get_clan(self.bot.db, target_clan)
            if not target_row:
                await interaction.followup.send(
                    f"Clan **{target_clan}** not found.", ephemeral=True
                )
                return
            await clan_queries.add_diplo_entry(
                self.bot.db,
                clan=faction,
                target=target_clan,
                change="defensive_pact",
                action_type="propose_defensive_pact",
            )
            await self._log_diplo_event(
                clan=faction,
                target=target_clan,
                action_type="propose_defensive_pact",
                event="submitted",
                discord_id=str(interaction.user.id),
            )
            await interaction.followup.send(
                f"Defensive pact proposal to **{target_clan}** queued. Their Daimyo must also submit this command targeting **{faction}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @diplo_group.command(
        name="cancel",
        description="Daimyo: Cancel a pending diplomacy action you submitted this turn.",
    )
    @require_unlocked()
    @app_commands.describe(
        action_type="The type of action to cancel.",
        target_clan="The target clan of the action to cancel.",
    )
    @app_commands.autocomplete(
        action_type=_action_type_autocomplete,
        target_clan=_other_clans_autocomplete,
    )
    async def cancel_diplo(
        self, interaction: discord.Interaction, action_type: str, target_clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            daimyo = await self._get_daimyo(interaction)
            if not daimyo:
                return
            faction = daimyo.get("faction", "")
            removed = await clan_queries.cancel_diplo_entry(
                self.bot.db, clan=faction, action_type=action_type, target=target_clan
            )
            if removed:
                await self._log_diplo_event(
                    clan=faction,
                    target=target_clan,
                    action_type=action_type,
                    event="retracted",
                    discord_id=str(interaction.user.id),
                )
                await interaction.followup.send(
                    f"Cancelled **{action_type}** action targeting **{target_clan}**.",
                    ephemeral=True,
                )
            else:
                await interaction.followup.send(
                    f"No pending **{action_type}** action found targeting **{target_clan}**.",
                    ephemeral=True,
                )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(DiploCog(bot))
