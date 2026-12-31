from __future__ import annotations

import asyncio
import io
import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.checks import require_unlocked
from bot.cogs._order_base import OrderBase, reachable_provinces
from bot.cogs._mapping import render_army_map_png

logger = logging.getLogger(__name__)

_EMBED_MAX_FIELDS = 25
_EMBED_MAX_COUNT = 10


def _paginate_embeds(
    title: str, color: discord.Color, fields: list[tuple[str, str, bool]]
) -> list[discord.Embed]:
    """Split (name, value, inline) fields across embeds respecting Discord's 25-field cap.

    Discord returns 400 (error 50035) if a single embed exceeds 25 fields, which
    the Vision expansion's larger sight range made easy to hit here.
    """
    embeds: list[discord.Embed] = []
    chunk: list[tuple[str, str, bool]] = []
    for field in fields:
        if len(chunk) >= _EMBED_MAX_FIELDS:
            embeds.append(chunk)
            chunk = []
        chunk.append(field)
    if chunk or not embeds:
        embeds.append(chunk)

    result: list[discord.Embed] = []
    for i, field_chunk in enumerate(embeds[:_EMBED_MAX_COUNT]):
        embed_title = title if i == 0 else f"{title} (cont.)"
        embed = discord.Embed(title=embed_title, color=color)
        for name, value, inline in field_chunk:
            embed.add_field(name=name, value=value, inline=inline)
        result.append(embed)
    return result


class ArmyOrdersCog(OrderBase):
    """Army and military action commands."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    army_group = app_commands.Group(name="army", description="Army actions")

    @army_group.command(
        name="lead-army",
        description=f"Move an army up to {game().combat['move_range']} provinces. Some techs extend this.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        army=OrderBase._clan_armies_autocomplete,
        province=OrderBase._army_connected_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def lead_army(
        self,
        interaction: discord.Interaction,
        army: str,
        province: str,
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

            faction = character.get("faction", "")

            from bot.services.queries import (
                armies,
                provinces,
                characters,
                knowledge,
                clans,
            )

            # Verify the army belongs to this faction
            all_armies = await armies.get_all_armies(self.bot.db)
            army_row = next((a for a in all_armies if a.get("army_name") == army), None)
            if not army_row or army_row.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return

            # Verify the target province is actually connected to the army's location
            army_location = army_row.get("location", "")
            all_provinces, connections, all_knowledge, all_alliances = (
                await asyncio.gather(
                    provinces.get_all_provinces(self.bot.db),
                    provinces.get_all_connections(self.bot.db),
                    knowledge.get_all_knowledge(self.bot.db),
                    clans.get_all_allied_and_pacts(self.bot.db),
                )
            )
            province = next(
                (
                    p["province_name"]
                    for p in all_provinces
                    if p.get("province_name", "").lower() == province.strip().lower()
                ),
                province,
            )

            k_row = next((k for k in all_knowledge if k.get("clan") == faction), None)
            max_hops = game().move_range(k_row)
            cross_mountains = game().tech(k_row, "cross_mountains")

            def get_adjacent(prov: str) -> set[str]:
                adj = set()
                for edge in connections:
                    a, b = edge["province_a"], edge["province_b"]
                    if edge.get("mountain", False) and not cross_mountains:
                        continue
                    if a == prov:
                        adj.add(b)
                    elif b == prov:
                        adj.add(a)
                return adj

            mutual_allies = {
                (a["target"] if a["clan"] == faction else a["clan"])
                for a in all_alliances
                if faction in (a["clan"], a["target"])
            }
            owned = {
                p["province_name"]
                for p in all_provinces
                if p.get("controlled_by") == faction
            }
            ally_controlled = {
                p["province_name"]
                for p in all_provinces
                if p.get("controlled_by") in mutual_allies
            }
            friendly = owned | ally_controlled

            connected = reachable_provinces(
                get_adjacent, army_location, friendly, max_hops
            )

            if province not in connected:
                await interaction.followup.send(
                    f"**{province}** is not connected to **{army_location}**.",
                    ephemeral=True,
                )
                return

            # Siege-lock (mirrors resolve_move_army): an army in a besieged province
            # may only move to a province controlled by its clan or an ally, or hold
            # position. Defensive-pact partners do not count here.
            if province != army_location:
                fortress_row = await provinces.get_fortress(self.bot.db, army_location)
                if fortress_row and fortress_row.get("siege_status") == "Besieged":
                    allies = {
                        (a["target"] if a["clan"] == faction else a["clan"])
                        for a in await clans.get_all_alliances(self.bot.db)
                        if faction in (a["clan"], a["target"])
                    }
                    target_controlled_by = next(
                        (
                            p.get("controlled_by", "")
                            for p in all_provinces
                            if p.get("province_name") == province
                        ),
                        "",
                    )
                    if (
                        target_controlled_by != faction
                        and target_controlled_by not in allies
                    ):
                        await interaction.followup.send(
                            f"**{army}** is locked in a siege at **{army_location}** and "
                            f"can only move to a province controlled by your clan or an ally "
                            f"(or hold position).",
                            ephemeral=True,
                        )
                        return

            # Check no one else in the faction is already moving or assaulting with this army
            all_characters = await characters.get_all_characters(self.bot.db)
            conflict = any(
                c.get("faction") == faction
                and c.get("discord_id") != character.get("discord_id")
                and (
                    (c.get("mission") == "move_army" and c.get("order_meta") == army)
                    or (
                        c.get("mission") == "assault"
                        and (c.get("order_meta") or "").startswith(f"{army};")
                    )
                )
                for c in all_characters
            )
            if conflict:
                await interaction.followup.send(
                    f"Another character in your faction is already commanding army **{army}**.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "move_army",
                province,
                order_meta=army,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            if province == army_location:
                await interaction.followup.send(
                    f"Action set: **Lead Army** — holding position at **{province}** with **{army}**.",
                    ephemeral=True,
                )
            else:
                await interaction.followup.send(
                    f"Action set: **Lead Army** — moving **{army}** to **{province}**.",
                    ephemeral=True,
                )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="hire-samurai",
        description=f"Recruit up to 3 Samurai for {game().economy['elite_cost']} Mon each.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
        attach="Optional: attach new units to an existing army in this province.",
    )
    @app_commands.autocomplete(
        province=OrderBase._owned_controlled_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
        attach=OrderBase._province_armies_autocomplete,
    )
    async def hire_samurai(
        self,
        interaction: discord.Interaction,
        province: str,
        count: app_commands.Range[int, 1, 3],
        set_for: str | None = None,
        attach: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            faction = character.get("faction", "")

            from bot.services.queries import provinces as prov_q

            all_provinces = await prov_q.get_all_provinces(self.bot.db)
            province = next(
                (
                    p["province_name"]
                    for p in all_provinces
                    if p.get("province_name", "").lower() == province.strip().lower()
                ),
                province,
            )
            province_row = next(
                (p for p in all_provinces if p.get("province_name") == province), None
            )
            if not province_row or province_row.get("controlled_by") != faction:
                await interaction.followup.send(
                    f"**{province}** is not controlled by your clan. You can only perform this action in provinces your clan both owns and controls.",
                    ephemeral=True,
                )
                return
            if await self._check_faction_conflict(
                character.get("faction", ""),
                "hire_samurai",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already hiring samurai in **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "hire_samurai",
                province,
                order_meta=f"{count};{attach}" if attach else str(count),
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = f"Action set: **Hire Samurai** ×{count} at **{province}**"
            if attach:
                msg += f", attached to **{attach}**."
            else:
                msg += "."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="produce-siege-weapons",
        description="Requires a Siege Works building. Recruit a Siege Weapon for "
        f"{game().economy['siege_weapon_cost']} Mon.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
        attach="Optional: attach new units to an existing army in this province.",
    )
    @app_commands.autocomplete(
        province=OrderBase._siege_works_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
        attach=OrderBase._province_armies_autocomplete,
    )
    async def produce_siege_weapons(
        self,
        interaction: discord.Interaction,
        province: str,
        set_for: str | None = None,
        attach: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            faction = character.get("faction", "")

            from bot.services.queries import provinces as prov_q

            all_provinces = await prov_q.get_all_provinces(self.bot.db)
            province = next(
                (
                    p["province_name"]
                    for p in all_provinces
                    if p.get("province_name", "").lower() == province.strip().lower()
                ),
                province,
            )
            province_row = next(
                (p for p in all_provinces if p.get("province_name") == province), None
            )
            if not province_row or province_row.get("controlled_by") != faction:
                await interaction.followup.send(
                    f"**{province}** is not controlled by your clan. You can only perform this action in provinces your clan both owns and controls.",
                    ephemeral=True,
                )
                return
            if await self._check_faction_conflict(
                character.get("faction", ""),
                "produce_siege_weapons",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already producing siege weapons in **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "produce_siege_weapons",
                province,
                order_meta=attach or "",
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = f"Action set: **Produce Siege Weapons** at **{province}**"
            if attach:
                msg += f", attached to **{attach}**."
            else:
                msg += "."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="firearm-drill",
        description="Converts levies in the assigned army to firearm levies, consuming guns from your Clan's stockpile.",
    )
    @require_unlocked()
    @app_commands.describe(
        spear_count="Number of Spear Levies to convert.",
        sword_count="Number of Sword Levies to convert.",
        archer_count="Number of Archer Levies to convert.",
        cavalry_count="Number of Cavalry to convert.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        army=OrderBase._clan_armies_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def firearm_drill(
        self,
        interaction: discord.Interaction,
        army: str,
        spear_count: app_commands.Range[int, 0] = 0,
        sword_count: app_commands.Range[int, 0] = 0,
        archer_count: app_commands.Range[int, 0] = 0,
        cavalry_count: app_commands.Range[int, 0] = 0,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            if spear_count + sword_count + archer_count + cavalry_count == 0:
                await interaction.followup.send(
                    "You must specify at least one levy type to convert.",
                    ephemeral=True,
                )
                return

            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            faction = character.get("faction", "")

            from bot.services.queries import armies, characters

            # Verify the army belongs to this faction and get its location
            all_armies = await armies.get_all_armies(self.bot.db)
            army_row = next((a for a in all_armies if a.get("army_name") == army), None)
            if not army_row or army_row.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return

            # Check no other faction member is already targeting this army
            all_characters = await characters.get_all_characters(self.bot.db)
            conflict = any(
                c.get("faction") == faction
                and c.get("mission") == "firearm_drill"
                and c.get("order_meta", "").split(";")[0] == army
                and c.get("discord_id") != character.get("discord_id")
                for c in all_characters
            )
            if conflict:
                await interaction.followup.send(
                    f"Another character in your faction already has an order targeting army **{army}**.",
                    ephemeral=True,
                )
                return

            army_location = army_row.get("location", "")
            order_meta = (
                f"{army};{spear_count};{sword_count};{archer_count};{cavalry_count}"
            )
            await self._set_character_mission(
                character.get("discord_id"),
                "firearm_drill",
                army_location,
                order_meta=order_meta,
                submitted_by=str(interaction.user.id),
                character=character,
            )

            parts = []
            if spear_count:
                parts.append(f"{spear_count} Spear Levies")
            if sword_count:
                parts.append(f"{sword_count} Sword Levies")
            if archer_count:
                parts.append(f"{archer_count} Archer Levies")
            if cavalry_count:
                parts.append(f"{cavalry_count} Cavalry")
            converting_str = ", ".join(parts)
            await interaction.followup.send(
                f"Action set: **Firearm Drill** — converting {converting_str} in army **{army}** to Firearm Levies.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="bribe-hostile-army",
        description=f"Requires {game().requirement('bribe_army')}. Bid Mon against total army strength; on success armies join you."[
            :100
        ],
    )
    @require_unlocked()
    @app_commands.describe(
        province="Province to target — all hostile armies there are bribed as one.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._all_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def bribe_hostile_army(
        self,
        interaction: discord.Interaction,
        province: str,
        bribe_amount: app_commands.Range[int, 1],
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

            await self._set_character_mission(
                character.get("discord_id"),
                "bribe_army",
                province,
                order_meta=f"{province};{bribe_amount}",
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Bribe Hostile Army** — targeting **{province}** with a bid of **{bribe_amount}** Mon.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="rally-samurai",
        description="Must be the Shogun. Recruit up to 5 Samurai for "
        f"{game().economy['elite_cost_supreme']} Mon each.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
        attach="Optional: attach new units to an existing army in this province.",
    )
    @app_commands.autocomplete(
        province=OrderBase._owned_controlled_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
        attach=OrderBase._province_armies_autocomplete,
    )
    async def rally_samurai(
        self,
        interaction: discord.Interaction,
        province: str,
        count: app_commands.Range[int, 1, 5],
        set_for: str | None = None,
        attach: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            faction = character.get("faction", "")

            from bot.services.queries import game_state, provinces as prov_q

            gs = await game_state.get_game_state(self.bot.db)
            shogun_clan = (gs.get("shogun_clan") or "") if gs else ""
            if shogun_clan != faction:
                await interaction.followup.send(
                    "Only the **Shogunate** clan may rally samurai.", ephemeral=True
                )
                return

            all_provinces = await prov_q.get_all_provinces(self.bot.db)
            province = next(
                (
                    p["province_name"]
                    for p in all_provinces
                    if p.get("province_name", "").lower() == province.strip().lower()
                ),
                province,
            )
            province_row = next(
                (p for p in all_provinces if p.get("province_name") == province), None
            )
            if not province_row or province_row.get("controlled_by") != faction:
                await interaction.followup.send(
                    f"**{province}** is not controlled by your clan. You can only perform this action in provinces your clan both owns and controls.",
                    ephemeral=True,
                )
                return
            if await self._check_faction_conflict(
                faction,
                "rally_samurai",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already hiring samurai in **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "rally_samurai",
                province,
                order_meta=f"{count};{attach}" if attach else str(count),
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = f"Action set: **Rally Samurai** ×{count} at **{province}**"
            if attach:
                msg += f", attached to **{attach}**."
            else:
                msg += "."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="set-levy-mode",
        description="Daimyo only: choose where bonus levies (from buildings/development) go each turn.",
    )
    @require_unlocked()
    @app_commands.describe(
        mode="'largest_army' adds bonus levies to the largest army in the province; 'new_army' always creates a new army."
    )
    @app_commands.choices(
        mode=[
            app_commands.Choice(
                name="Add to largest army in province", value="largest_army"
            ),
            app_commands.Choice(name="Create a new army", value="new_army"),
        ]
    )
    async def set_levy_mode(
        self,
        interaction: discord.Interaction,
        mode: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._get_character(interaction)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            if character.get("title", "").strip() != game().leader_title:
                await interaction.followup.send(
                    "Only the **Daimyo** may change the clan levy mode.",
                    ephemeral=True,
                )
                return

            faction = character.get("faction", "")

            from bot.services.queries import clans as clan_queries

            await clan_queries.update_clan(self.bot.db, faction, levy_mode=mode)

            label = (
                "the largest army in the province"
                if mode == "largest_army"
                else "a new army"
            )
            await interaction.followup.send(
                f"Levy mode updated: bonus levies will now be added to **{label}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    _ARMY_UNIT_COLS = (
        "spear_levies",
        "sword_levies",
        "archer_levies",
        "cavalry",
        "firearm_levies",
        "samurai",
        "siege_weapons",
    )

    _ARMY_UNIT_LABELS = {
        "spear_levies": "Spear Levies",
        "sword_levies": "Sword Levies",
        "archer_levies": "Archer Levies",
        "cavalry": "Cavalry",
        "firearm_levies": "Firearm Levies",
        "samurai": "Samurai",
        "siege_weapons": "Siege Weapons",
    }

    @army_group.command(
        name="known-armies",
        description="List your clan's armies and any foreign armies within 2 provinces of your territory.",
    )
    @require_unlocked()
    async def known_armies(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._get_character(interaction)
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

            faction = character.get("faction", "")

            from bot.services.queries import provinces as prov_q, armies, characters

            all_provinces, all_armies, all_characters, connections, all_fortresses = (
                await asyncio.gather(
                    prov_q.get_all_provinces(self.bot.db),
                    armies.get_all_armies(self.bot.db),
                    characters.get_all_characters(self.bot.db),
                    prov_q.get_all_connections(self.bot.db),
                    prov_q.get_all_fortress_status(self.bot.db),
                )
            )

            # Map discord_id -> character name for leader display
            leader_name_map = {
                str(c.get("discord_id", "")): c.get("character_name", "")
                for c in all_characters
                if c.get("discord_id")
            }

            # Build the visible province set: owned + provinces within 2 hops + user's current location
            current_location = character.get("current_location", "")

            owned = {
                p["province_name"]
                for p in all_provinces
                if p.get("province_name")
                and faction in (p.get("province_owner"), p.get("controlled_by"))
            }

            # Build adjacency from province_connections table
            def get_adjacent(province_name: str) -> set[str]:
                adj = set()
                for edge in connections:
                    a, b = edge["province_a"], edge["province_b"]
                    if a == province_name:
                        adj.add(b)
                    elif b == province_name:
                        adj.add(a)
                return adj

            visible = set(owned)
            frontier = set(owned)
            for _ in range(2):
                next_frontier: set[str] = set()
                for name in frontier:
                    next_frontier |= get_adjacent(name)
                next_frontier -= visible
                visible |= next_frontier
                frontier = next_frontier

            if current_location:
                visible.add(current_location)

            # The garrison belongs to whoever controls the province (an occupier
            # holds the castle), falling back to the owner when uncontrolled.
            province_holder_map = {
                p["province_name"]: p.get("controlled_by")
                or p.get("province_owner", "")
                for p in all_provinces
                if p.get("province_name")
            }

            # Split armies into clan-owned, co-located foreign, and other visible foreign
            clan_armies = [a for a in all_armies if a.get("clan") == faction]
            foreign_same_province = [
                a
                for a in all_armies
                if a.get("clan") != faction
                and current_location
                and a.get("location") == current_location
            ]
            same_province_set = {id(a) for a in foreign_same_province}
            foreign_in_range = [
                a
                for a in all_armies
                if a.get("clan") != faction
                and a.get("location") in visible
                and id(a) not in same_province_set
            ]

            fields: list[tuple[str, str, bool]] = []

            # --- Clan armies (full detail) ---
            if clan_armies:
                fields.append(("── Your Armies ──", "\u200b", False))
                for a in clan_armies:
                    leader_raw = a.get("leader_id") or ""
                    leader = leader_name_map.get(str(leader_raw), leader_raw)
                    location = a.get("location", "")
                    header_parts = [s for s in [location, leader] if s]
                    units = ", ".join(
                        f"{a[col]} {self._ARMY_UNIT_LABELS[col]}"
                        for col in self._ARMY_UNIT_COLS
                        if a.get(col) not in (None, "", "0", 0)
                    )
                    value = " — ".join(header_parts)
                    if units:
                        value += "\n" + units
                    fields.append((a.get("army_name", "Unknown"), value, False))
            else:
                fields.append(("── Your Armies ──", "No armies.", False))

            # --- Besieged fortresses (visible to province owner and besieging faction) ---
            besieged_fortresses = [
                f
                for f in all_fortresses
                if f.get("siege_status") == "Besieged" and f.get("province_name")
            ]
            from bot.cogs._resolvers_battles import _army_unit_total

            visible_besieged = []
            for f in besieged_fortresses:
                prov_name = f["province_name"]
                holder = province_holder_map.get(prov_name, "")
                besieging_clans = {
                    a.get("clan")
                    for a in all_armies
                    if a.get("location") == prov_name
                    and a.get("clan") != holder
                    and _army_unit_total(a) > 0  # siege weapons alone don't besiege
                }
                if holder == faction or faction in besieging_clans:
                    visible_besieged.append((f, holder, besieging_clans))

            if visible_besieged:
                fields.append(("── Besieged Fortresses ──", "\u200b", False))
                for f, owner, besieging_clans in visible_besieged:
                    prov_name = f["province_name"]
                    level = f.get("fortress_level", 0)
                    timer = f.get("siege_timer", 0)
                    garrison_units = ", ".join(
                        f"{f[col]} {self._ARMY_UNIT_LABELS[col]}"
                        for col in self._ARMY_UNIT_COLS
                        if col != "siege_weapons"
                        and f.get(col) not in (None, "", "0", 0)
                    )
                    besieger_str = (
                        ", ".join(sorted(besieging_clans))
                        if besieging_clans
                        else "Unknown"
                    )
                    value_lines = [
                        f"Held by: {owner} — Besieged by: {besieger_str}",
                        f"Fortress Level {level}, {timer} turn(s) remaining",
                    ]
                    if garrison_units:
                        value_lines.append(f"Garrison: {garrison_units}")
                    fields.append((prov_name, "\n".join(value_lines), False))

            # --- Foreign armies in same province (unit counts per clan) ---
            if foreign_same_province:
                clan_totals_same: dict[str, int] = {}
                for a in foreign_same_province:
                    clan = a.get("clan", "Unknown")
                    total = sum(int(a.get(col, 0) or 0) for col in self._ARMY_UNIT_COLS)
                    clan_totals_same[clan] = clan_totals_same.get(clan, 0) + total
                value = "\n".join(
                    f"{clan}: {total} units"
                    for clan, total in sorted(clan_totals_same.items())
                )
                fields.append(
                    (f"── Armies in {current_location} ──", value or "\u200b", False)
                )

            # --- Other foreign armies in visible provinces (unit counts per province) ---
            if foreign_in_range:
                prov_clan_totals: dict[str, dict[str, int]] = {}
                for a in foreign_in_range:
                    loc = a.get("location", "") or "Unknown"
                    clan = a.get("clan", "Unknown")
                    total = sum(int(a.get(col, 0) or 0) for col in self._ARMY_UNIT_COLS)
                    prov_clan_totals.setdefault(loc, {})
                    prov_clan_totals[loc][clan] = (
                        prov_clan_totals[loc].get(clan, 0) + total
                    )
                fields.append(("── Armies in Range ──", "\u200b", False))
                for province in sorted(prov_clan_totals):
                    value = "\n".join(
                        f"{clan}: {total} units"
                        for clan, total in sorted(prov_clan_totals[province].items())
                    )
                    fields.append((province, value, False))

            embeds = _paginate_embeds(
                f"{faction} — Army Intelligence", discord.Color.red(), fields
            )

            try:
                png_bytes = await render_army_map_png(
                    all_provinces,
                    connections,
                    visible,
                    clan_armies,
                    foreign_same_province + foreign_in_range,
                    all_fortresses,
                )
                await interaction.followup.send(
                    embeds=embeds,
                    file=discord.File(io.BytesIO(png_bytes), "army_intel.png"),
                    ephemeral=True,
                )
            except Exception:
                logger.exception("Army intel map render failed")
                await interaction.followup.send(embeds=embeds, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _post_to_orders_channel(self, faction: str, content: str) -> None:
        """Post a message to the faction's orders channel."""
        channel_id = self.bot.config.channels.get(f"{faction.lower()}_orders")
        if channel_id:
            channel = self.bot.get_channel(int(channel_id))
            if channel:
                await channel.send(content)

    @army_group.command(
        name="split",
        description="Instantly split units from an army into a new army in the same province.",
    )
    @require_unlocked()
    @app_commands.describe(
        army="The army to split units from.",
        spear_levies="Spear Levies to transfer to the new army.",
        sword_levies="Sword Levies to transfer to the new army.",
        archer_levies="Archer Levies to transfer to the new army.",
        cavalry="Cavalry to transfer to the new army.",
        firearm_levies="Firearm Levies to transfer to the new army.",
        samurai="Samurai to transfer to the new army.",
        siege_weapons="Siege Weapons to transfer to the new army.",
    )
    @app_commands.autocomplete(army=OrderBase._clan_armies_autocomplete)
    async def split_army(
        self,
        interaction: discord.Interaction,
        army: str,
        spear_levies: app_commands.Range[int, 0] = 0,
        sword_levies: app_commands.Range[int, 0] = 0,
        archer_levies: app_commands.Range[int, 0] = 0,
        cavalry: app_commands.Range[int, 0] = 0,
        firearm_levies: app_commands.Range[int, 0] = 0,
        samurai: app_commands.Range[int, 0] = 0,
        siege_weapons: app_commands.Range[int, 0] = 0,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._get_character(interaction)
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
            unit_checksum = (
                spear_levies
                + sword_levies
                + archer_levies
                + cavalry
                + firearm_levies
                + samurai
                + siege_weapons
            )
            if unit_checksum < 1:
                await interaction.followup.send(
                    "You can't create nothing", ephemeral=True
                )
                return

            faction = character.get("faction", "")

            from bot.services.queries import armies as army_queries
            from bot.services.namegen import generate_name

            all_armies = await army_queries.get_all_armies(self.bot.db)
            army_row = next((a for a in all_armies if a.get("army_name") == army), None)
            if not army_row or army_row.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return
            if army_row.get("retreated"):
                await interaction.followup.send(
                    f"**{army}** is in retreat and cannot be split until it recovers.",
                    ephemeral=True,
                )
                return

            transfer = {
                "spear_levies": spear_levies,
                "sword_levies": sword_levies,
                "archer_levies": archer_levies,
                "cavalry": cavalry,
                "firearm_levies": firearm_levies,
                "samurai": samurai,
                "siege_weapons": siege_weapons,
            }

            if sum(transfer.values()) < 1:
                await interaction.followup.send(
                    "You must transfer at least 1 unit to create a new army.",
                    ephemeral=True,
                )
                return

            for col, amount in transfer.items():
                current_count = int(army_row.get(col) or 0)
                if amount > current_count:
                    label = self._ARMY_UNIT_LABELS[col]
                    await interaction.followup.send(
                        f"Cannot transfer {amount} **{label}** — army only has {current_count}.",
                        ephemeral=True,
                    )
                    return

            updated_source = {
                col: int(army_row.get(col) or 0) - amt for col, amt in transfer.items()
            }

            location = army_row.get("location", "")
            new_army_name = generate_name()
            new_army_data: dict = {
                "army_name": new_army_name,
                "location": location,
                "clan": faction,
                **{col: 0 for col in self._ARMY_UNIT_COLS},
                **{col: amt for col, amt in transfer.items() if amt > 0},
            }

            await army_queries.update_army(self.bot.db, army, **updated_source)
            await army_queries.create_army(self.bot.db, new_army_data)

            def _unit_summary(counts: dict) -> str:
                parts = [
                    f"{v} {self._ARMY_UNIT_LABELS[k]}"
                    for k, v in counts.items()
                    if v and v > 0
                ]
                return ", ".join(parts) if parts else "no units"

            transferred_str = _unit_summary(transfer)
            remaining_str = _unit_summary(updated_source)

            msg = (
                f"**Army Split** — {interaction.user.display_name}\n"
                f"**{army}** split at **{location}**\n"
                f"New army **{new_army_name}** created with: {transferred_str}\n"
                f"**{army}** now has: {remaining_str}"
            )

            await interaction.followup.send(msg, ephemeral=True)
            await self._post_to_orders_channel(faction, msg)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="merge",
        description="Instantly merge two of your clan's armies in the same province.",
    )
    @require_unlocked()
    @app_commands.describe(
        army="First army to merge.",
        target_army="Second army to merge with (must be in the same province).",
    )
    @app_commands.autocomplete(
        army=OrderBase._clan_armies_autocomplete,
        target_army=OrderBase._clan_armies_same_province_autocomplete,
    )
    async def merge_armies(
        self,
        interaction: discord.Interaction,
        army: str,
        target_army: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._get_character(interaction)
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

            faction = character.get("faction", "")

            from bot.services.queries import armies as army_queries

            all_armies = await army_queries.get_all_armies(self.bot.db)
            army_a = next((a for a in all_armies if a.get("army_name") == army), None)
            army_b = next(
                (a for a in all_armies if a.get("army_name") == target_army), None
            )

            if not army_a or army_a.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return
            if not army_b or army_b.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{target_army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return
            if army == target_army:
                await interaction.followup.send(
                    "Cannot merge an army with itself.", ephemeral=True
                )
                return
            if army_a.get("retreated"):
                await interaction.followup.send(
                    f"**{army}** is in retreat and cannot merge until it recovers.",
                    ephemeral=True,
                )
                return
            if army_b.get("retreated"):
                await interaction.followup.send(
                    f"**{target_army}** is in retreat and cannot merge until it recovers.",
                    ephemeral=True,
                )
                return
            if army_a.get("location") != army_b.get("location"):
                await interaction.followup.send(
                    f"**{army}** and **{target_army}** are not in the same province.",
                    ephemeral=True,
                )
                return

            total_a = sum(int(army_a.get(col, 0) or 0) for col in self._ARMY_UNIT_COLS)
            total_b = sum(int(army_b.get(col, 0) or 0) for col in self._ARMY_UNIT_COLS)
            keep, absorb = (army_a, army_b) if total_a >= total_b else (army_b, army_a)

            merged = {
                col: int(keep.get(col, 0) or 0) + int(absorb.get(col, 0) or 0)
                for col in self._ARMY_UNIT_COLS
            }
            keep_name = keep.get("army_name", "")
            absorb_name = absorb.get("army_name", "")
            location = keep.get("location", "")

            await army_queries.update_army(self.bot.db, keep_name, **merged)
            await army_queries.delete_army(self.bot.db, absorb_name)

            def _unit_summary(counts: dict) -> str:
                parts = [
                    f"{v} {self._ARMY_UNIT_LABELS[k]}"
                    for k, v in counts.items()
                    if v and v > 0
                ]
                return ", ".join(parts) if parts else "no units"

            combined_str = _unit_summary(merged)

            msg = (
                f"**Army Merge** — {interaction.user.display_name}\n"
                f"**{absorb_name}** merged into **{keep_name}** at **{location}**\n"
                f"**{keep_name}** now has: {combined_str}"
            )

            await interaction.followup.send(msg, ephemeral=True)
            await self._post_to_orders_channel(faction, msg)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="rename",
        description="Instantly rename one of your clan's armies.",
    )
    @require_unlocked()
    @app_commands.describe(
        army="The army to rename.",
        new_name="The new name for the army.",
    )
    @app_commands.autocomplete(army=OrderBase._clan_armies_autocomplete)
    async def rename_army(
        self,
        interaction: discord.Interaction,
        army: str,
        new_name: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._get_character(interaction)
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

            faction = character.get("faction", "")
            new_name = new_name.strip()
            if not new_name:
                await interaction.followup.send(
                    "New name cannot be empty.", ephemeral=True
                )
                return
            if len(new_name) > 50:
                await interaction.followup.send(
                    "Army name cannot exceed 50 characters.", ephemeral=True
                )
                return

            from bot.services.queries import armies as army_queries

            all_armies = await army_queries.get_all_armies(self.bot.db)
            army_row = next((a for a in all_armies if a.get("army_name") == army), None)
            if not army_row or army_row.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return

            if any(
                a.get("army_name", "").lower() == new_name.lower()
                for a in all_armies
                if a.get("army_name") != army
            ):
                await interaction.followup.send(
                    f"An army named **{new_name}** already exists.",
                    ephemeral=True,
                )
                return

            async with self.bot.db.acquire() as conn:
                await conn.execute(
                    "UPDATE armies SET army_name = $1 WHERE army_name = $2",
                    new_name,
                    army,
                )

            location = army_row.get("location", "")
            msg = (
                f"**Army Renamed** — {interaction.user.display_name}\n"
                f"**{army}** renamed to **{new_name}** at **{location}**"
            )

            await interaction.followup.send(msg, ephemeral=True)
            await self._post_to_orders_channel(faction, msg)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="count-guns", description="Check your clan's current gun stockpile."
    )
    @require_unlocked()
    async def count_guns(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            character = await self._get_character(interaction)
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

            faction = character.get("faction", "")

            from bot.services.queries import clans

            clan_row = await clans.get_clan(self.bot.db, faction)
            stockpile = clan_row.get("gun_stockpile", 0) if clan_row else 0
            await interaction.followup.send(
                f"**{faction}** gun stockpile: **{stockpile}**", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="sally-out",
        description="Order your besieged garrison to leave the fortress and fight as a field army.",
    )
    @require_unlocked()
    @app_commands.describe(
        province="The province whose besieged fortress will sally out.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._besieged_owned_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def sally_out(
        self,
        interaction: discord.Interaction,
        province: str,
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

            faction = character.get("faction", "")

            from bot.services.queries import provinces as prov_queries

            all_provinces, all_fortresses = await asyncio.gather(
                prov_queries.get_all_provinces(self.bot.db),
                prov_queries.get_all_fortress_status(self.bot.db),
            )

            province = next(
                (
                    p["province_name"]
                    for p in all_provinces
                    if p.get("province_name", "").lower() == province.strip().lower()
                ),
                province,
            )

            province_row = next(
                (p for p in all_provinces if p.get("province_name") == province), None
            )
            holder = (province_row or {}).get("controlled_by") or (
                province_row or {}
            ).get("province_owner")
            if not province_row or holder != faction:
                await interaction.followup.send(
                    f"Your clan does not hold the fortress at **{province}**.",
                    ephemeral=True,
                )
                return

            fortress_row = next(
                (f for f in all_fortresses if f.get("province_name") == province), None
            )
            if not fortress_row or fortress_row.get("siege_status") != "Besieged":
                await interaction.followup.send(
                    f"**{province}** is not under active siege.", ephemeral=True
                )
                return

            _GARRISON_UNIT_COLS = (
                "spear_levies",
                "sword_levies",
                "archer_levies",
                "cavalry",
                "firearm_levies",
                "samurai",
            )
            garrison_total = sum(
                int(fortress_row.get(col) or 0) for col in _GARRISON_UNIT_COLS
            )
            if garrison_total == 0:
                await interaction.followup.send(
                    f"The garrison at **{province}** has no units to sally with.",
                    ephemeral=True,
                )
                return

            if await self._check_faction_conflict(
                faction, "sally_out", province, character.get("discord_id")
            ):
                await interaction.followup.send(
                    f"Another character in your faction has already ordered a sally at **{province}**.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "sally_out",
                province,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = (
                f"Action set: **Sally Out** — garrison at **{province}** will form a field army "
                f"({garrison_total} units). The fortress will be abandoned; no retreat possible."
            )
            await interaction.followup.send(msg, ephemeral=True)
            await self._post_to_orders_channel(faction, msg)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @army_group.command(
        name="assault-management",
        description="Order an assault on a besieged fortress, or manage siege weapon fire.",
    )
    @require_unlocked()
    @app_commands.describe(
        army="Your army currently besieging a fortress.",
        assault="True to assault the fortress this turn; False to maintain siege without assaulting.",
        siege_weapons="Number of siege weapons to fire this turn (0–4).",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        army=OrderBase._besieging_armies_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def assault_management(
        self,
        interaction: discord.Interaction,
        army: str,
        assault: bool,
        siege_weapons: app_commands.Range[int, 0, 4] = 0,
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

            faction = character.get("faction", "")

            from bot.services.queries import (
                armies,
                provinces,
                characters as char_queries,
            )

            all_armies, all_fortresses = await asyncio.gather(
                armies.get_all_armies(self.bot.db),
                provinces.get_all_fortress_status(self.bot.db),
            )

            army_row = next((a for a in all_armies if a.get("army_name") == army), None)
            if not army_row or army_row.get("clan") != faction:
                await interaction.followup.send(
                    f"Army **{army}** not found or does not belong to your faction.",
                    ephemeral=True,
                )
                return

            province = army_row.get("location", "")
            fortress_row = next(
                (f for f in all_fortresses if f.get("province_name") == province),
                None,
            )
            if not fortress_row or fortress_row.get("siege_status") != "Besieged":
                await interaction.followup.send(
                    f"**{province}** has no active siege — assault orders are only valid for besieged fortresses.",
                    ephemeral=True,
                )
                return

            from bot.cogs._resolvers_battles import _army_unit_total

            if assault and _army_unit_total(army_row) <= 0:
                await interaction.followup.send(
                    f"Army **{army}** has no combat troops (siege weapons alone cannot assault a fortress).",
                    ephemeral=True,
                )
                return

            actual_weapons = int(army_row.get("siege_weapons") or 0)
            if siege_weapons > actual_weapons:
                await interaction.followup.send(
                    f"Army **{army}** only has **{actual_weapons}** siege weapon(s); cannot fire {siege_weapons}.",
                    ephemeral=True,
                )
                return

            all_characters = await char_queries.get_all_characters(self.bot.db)
            conflict = any(
                c.get("faction") == faction
                and c.get("discord_id") != character.get("discord_id")
                and (
                    (
                        c.get("mission") == "assault"
                        and (c.get("order_meta") or "").startswith(f"{army};")
                    )
                    or (c.get("mission") == "move_army" and c.get("order_meta") == army)
                )
                for c in all_characters
            )
            if conflict:
                await interaction.followup.send(
                    f"Another character in your faction is already commanding army **{army}**.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "assault",
                province,
                order_meta=f"{army};{assault};{siege_weapons}",
                submitted_by=str(interaction.user.id),
                character=character,
            )

            if assault:
                msg = f"Action set: **Assault** — **{army}** will storm the fortress at **{province}**"
            else:
                msg = f"Action set: **Maintain Siege** — **{army}** holds position at **{province}**"
            if siege_weapons > 0:
                msg += f", firing **{siege_weapons}** siege weapon(s)."
            else:
                msg += "."
            await interaction.followup.send(msg, ephemeral=True)

        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ArmyOrdersCog(bot))
