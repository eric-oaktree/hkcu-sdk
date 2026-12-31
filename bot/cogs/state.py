from __future__ import annotations

import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.checks import require_admin

logger = logging.getLogger(__name__)

_BUILDING_SLOTS = (
    "building_slot_1",
    "building_slot_2",
    "building_slot_3",
    "building_slot_4",
    "building_slot_5",
)

_ARMY_UNIT_COLS = (
    "spear_levies",
    "sword_levies",
    "archer_levies",
    "cavalry",
    "firearm_levies",
    "samurai",
    "siege_weapons",
)


# ---------------------------------------------------------------------------
# Pure computation helpers — no I/O, fully deterministic
# ---------------------------------------------------------------------------


def _season_for_turn(turn: int) -> str:
    """Return the season name for a given turn number."""
    return game().season(turn).name


def _buildings_in_province(province: dict) -> list[str]:
    return [province.get(slot, "") for slot in _BUILDING_SLOTS]


def _largest_clan_army_in_province(
    armies: list[dict], faction: str, province_name: str
) -> str | None:
    """Name of the clan's largest army in the province, or None if it has none."""
    clan_armies = [
        a
        for a in armies
        if a.get("location") == province_name and a.get("clan") == faction
    ]
    if not clan_armies:
        return None
    return max(
        clan_armies,
        key=lambda a: sum(int(a.get(col) or 0) for col in _ARMY_UNIT_COLS),
    )["army_name"]


def _compute_unit_type(buildings: list[str]) -> str:
    return game().unit_from(buildings)


def _compute_mon_bonus(buildings: list[str]) -> int:
    return game().building(buildings, "tax_yield")


def _compute_tax_regen(
    province_type: str, knowledge: dict, is_capital: bool, buildings: list[str]
) -> int:
    kind = game().province_type(province_type)
    regen = kind.regen + game().building(buildings, "regen")
    if kind.urban:
        regen += game().tech(knowledge, "urban_regen")
    if is_capital:
        regen += game().tech(knowledge, "capital_regen")
    return regen


# Manpower regenerates by the same rules as tax.
_compute_mp_regen = _compute_tax_regen


def _stockpile_cap(province_type: str, knowledge: dict, is_capital: bool) -> int:
    cap = game().province_type(province_type).cap
    cap += game().tech(knowledge, "stockpile_cap")
    if is_capital:
        cap += game().tech(knowledge, "capital_stockpile_cap")
    return cap


def _compute_tax_cap(
    province_type: str, knowledge: dict, is_capital: bool, buildings: list[str]
) -> int:
    return _stockpile_cap(province_type, knowledge, is_capital) + game().building(
        buildings, "tax_cap"
    )


def _compute_mp_cap(
    province_type: str, knowledge: dict, is_capital: bool, buildings: list[str]
) -> int:
    return _stockpile_cap(province_type, knowledge, is_capital) + game().building(
        buildings, "manpower_cap"
    )


def _compute_levy_bonus(buildings: list[str]) -> int:
    return game().building(buildings, "levy_bonus")


def _compute_building_cost_reduction(knowledge: dict, buildings: list[str]) -> int:
    return game().tech(knowledge, "building_discount") + game().building(
        buildings, "building_discount"
    )


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class StateCog(commands.Cog):
    """Deterministic state setters that sync derived DB columns from source data.

    Each setter is idempotent — running any setter multiple times produces the
    same result. They may be invoked via the /state command group or called
    programmatically from a turn-resolution pipeline via run_all_setters().
    """

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ------------------------------------------------------------------
    # Public setters — safe to call from a pipeline
    # ------------------------------------------------------------------

    async def set_province_stats(self) -> None:
        """Recompute all derived Province columns for every province row."""
        from bot.services.queries import (
            provinces as prov_queries,
            clans as clan_queries,
            knowledge as know_queries,
        )

        provinces, clans, knowledge_rows = await asyncio.gather(
            prov_queries.get_all_provinces(self.bot.db),
            clan_queries.get_all_clans(self.bot.db),
            know_queries.get_all_knowledge(self.bot.db),
        )

        capital_by_clan: dict[str, str] = {
            c["clan_name"]: c.get("capital", "") for c in clans
        }
        knowledge_by_clan: dict[str, dict] = {k["clan"]: k for k in knowledge_rows}
        updates: list[tuple[str, dict]] = []
        for province in provinces:
            province_name = province.get("province_name", "")
            if not province_name:
                continue

            owner = province.get("province_owner", "")
            province_type = province.get("province_type", "")
            capital = capital_by_clan.get(owner, "")
            is_capital = bool(province_name and province_name == capital)

            clan_k = knowledge_by_clan.get(owner, {})

            # The fifth slot only exists in urban provinces — clear it elsewhere.
            slot5_building = province.get("building_slot_5", "")
            if slot5_building and not game().province_type(province_type).urban:
                province["building_slot_5"] = ""
                updates.append((province_name, {"building_slot_5": ""}))

            buildings = _buildings_in_province(province)

            updates.append(
                (
                    province_name,
                    {
                        "unit_produced_type": _compute_unit_type(buildings),
                        "mon_bonus": _compute_mon_bonus(buildings),
                        "tax_regen_per_turn": _compute_tax_regen(
                            province_type, clan_k, is_capital, buildings
                        ),
                        "tax_stockpile_cap": _compute_tax_cap(
                            province_type, clan_k, is_capital, buildings
                        ),
                        "levy_bonus": _compute_levy_bonus(buildings),
                        "manpower_regen_per_turn": _compute_mp_regen(
                            province_type, clan_k, is_capital, buildings
                        ),
                        "manpower_stockpile_cap": _compute_mp_cap(
                            province_type, clan_k, is_capital, buildings
                        ),
                        "building_cost_reduction": _compute_building_cost_reduction(
                            clan_k, buildings
                        ),
                    },
                )
            )

        await prov_queries.update_provinces_bulk(self.bot.db, updates)
        logger.info("set_province_stats: updated %d province rows", len(updates))

    async def run_all_setters(self) -> None:
        """Run all state setters in dependency order."""
        await self.set_province_stats()

    async def release_garrisons(self) -> None:
        """Release garrisons with no hostile armies present into field armies."""
        from bot.cogs._resolvers_battles import release_unbesieged_garrisons

        resolvers_cog = self.bot.cogs.get("ResolversCog")
        if not resolvers_cog:
            logger.warning("release_garrisons: ResolversCog not loaded, skipping")
            return
        state = await resolvers_cog._fetch_game_state()
        await release_unbesieged_garrisons(resolvers_cog, state)

    # ------------------------------------------------------------------
    # Admin commands
    # ------------------------------------------------------------------

    state_group = app_commands.Group(
        name="state", description="State management commands"
    )

    @state_group.command(
        name="recalculate",
        description="Recalculate all derived values from source data.",
    )
    @require_admin()
    async def recalculate(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            await self.run_all_setters()
            await self.release_garrisons()
            await interaction.followup.send("State recalculated.", ephemeral=True)
        except Exception as e:
            logger.exception("state recalculate failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @state_group.command(name="lock", description="Lock or unlock the game.")
    @require_admin()
    async def lock(self, interaction: discord.Interaction, locked: bool) -> None:
        await interaction.response.defer(ephemeral=True)
        from bot.services.queries import game_state as gs_queries

        try:
            await gs_queries.set_locked(self.bot.db, locked)
            self.bot.game_locked = locked
            if not locked:
                # An open turn must never carry a pending auto-resolve.
                await gs_queries.clear_res_scheduled_ts(self.bot.db)
            msg = "Game locked." if locked else "Game unlocked."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            logger.exception("lock command failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)
            return

        await self._announce_lock_change(locked)

    async def _announce_lock_change(self, locked: bool) -> None:
        """Post a lock/unlock notice to the deadlines (announcements) channel.

        Failures are logged, never raised — the lock itself already succeeded.
        """
        from bot.services.queries import game_state as gs_queries

        channel_id = self.bot.config.channels.get("deadlines")
        if not channel_id:
            return
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            logger.warning("lock: deadlines channel %s not in cache", channel_id)
            return
        try:
            state = await gs_queries.get_game_state(self.bot.db)
            turn = state.get("current_turn", "?") if state else "?"
            if locked:
                text = f"Turn {turn} orders are now closed — Game Locked"
            else:
                text = f"Turn {turn} orders are now open — Game Unlocked"
            await channel.send(text)
        except Exception:
            logger.exception("lock: failed to post announcement")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(StateCog(bot))
