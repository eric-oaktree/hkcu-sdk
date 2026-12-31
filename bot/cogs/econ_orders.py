from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.checks import require_unlocked
from bot.cogs._jail import REVIVE_META_PREFIX
from bot.cogs._order_base import OrderBase

_BUILDING_SLOTS_COMMAND = (
    "building_slot_1",
    "building_slot_2",
    "building_slot_3",
    "building_slot_4",
    "building_slot_5",
)


# Command options are fixed when the bot starts.
_EXPERIMENT_RATE = game().order("conduct_experiments", "mon_per_knowledge")


class BuildingReplaceView(discord.ui.View):
    """A Select menu that asks the player which existing building to demolish."""

    def __init__(
        self,
        cog: "EconOrdersCog",
        discord_id: str,
        province: str,
        new_building: str,
        existing_buildings: list[str],
        character: dict,
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.discord_id = discord_id
        self.province = province
        self.new_building = new_building
        self.character = character
        self.existing_buildings = existing_buildings

        select = discord.ui.Select(
            placeholder="Choose a building to demolish…",
            options=[
                discord.SelectOption(label=b, value=str(i))
                for i, b in enumerate(existing_buildings)
            ],
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        building_to_remove = self.existing_buildings[int(interaction.data["values"][0])]
        warning = await self.cog._set_character_mission(
            self.discord_id,
            "oversee_construction",
            self.province,
            order_meta=f"{self.new_building};replace:{building_to_remove}",
            submitted_by=str(interaction.user.id),
            character=self.character,
        )
        await interaction.response.send_message(
            f"Action set: **Oversee Construction** of **{self.new_building}** at **{self.province}**, "
            f"demolishing **{building_to_remove}**.",
            ephemeral=True,
        )
        if warning:
            await interaction.followup.send(warning, ephemeral=True)
        self.stop()


class BuildingDualDemolishView(discord.ui.View):
    """A Select menu that requires the player to choose 2 buildings to demolish.

    Used when a clan without Development 3 acquires a province with all 5 slots occupied.
    They must demolish 2 to bring the province within their 4-slot cap, then build 1 new.
    """

    def __init__(
        self,
        cog: "EconOrdersCog",
        discord_id: str,
        province: str,
        new_building: str,
        existing_buildings: list[str],
        character: dict,
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.discord_id = discord_id
        self.province = province
        self.new_building = new_building
        self.character = character
        self.existing_buildings = existing_buildings

        select = discord.ui.Select(
            placeholder="Choose 2 buildings to demolish…",
            min_values=2,
            max_values=2,
            options=[
                discord.SelectOption(label=b, value=str(i))
                for i, b in enumerate(existing_buildings)
            ],
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        b1, b2 = (self.existing_buildings[int(v)] for v in interaction.data["values"])
        warning = await self.cog._set_character_mission(
            self.discord_id,
            "oversee_construction",
            self.province,
            order_meta=f"{self.new_building};replace:{b1},{b2}",
            submitted_by=str(interaction.user.id),
            character=self.character,
        )
        await interaction.response.send_message(
            f"Action set: **Oversee Construction** of **{self.new_building}** at **{self.province}**, "
            f"demolishing **{b1}** and **{b2}**.",
            ephemeral=True,
        )
        if warning:
            await interaction.followup.send(warning, ephemeral=True)
        self.stop()


class BuildingRemoveView(discord.ui.View):
    """Single-select dropdown for choosing a building to demolish."""

    def __init__(
        self,
        cog: "EconOrdersCog",
        discord_id: str,
        province: str,
        existing_buildings: list[str],
        character: dict,
    ) -> None:
        super().__init__(timeout=300)
        self.cog = cog
        self.discord_id = discord_id
        self.province = province
        self.character = character
        self.existing_buildings = existing_buildings

        select = discord.ui.Select(
            placeholder="Choose a building to demolish…",
            options=[
                discord.SelectOption(label=b, value=str(i))
                for i, b in enumerate(existing_buildings)
            ],
        )
        select.callback = self._on_select
        self.add_item(select)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        building_to_remove = self.existing_buildings[int(interaction.data["values"][0])]
        warning = await self.cog._set_character_mission(
            self.discord_id,
            "remove_building",
            self.province,
            order_meta=building_to_remove,
            submitted_by=str(interaction.user.id),
            character=self.character,
        )
        await interaction.response.send_message(
            f"Action set: **Remove Building** — demolishing **{building_to_remove}** at **{self.province}**.",
            ephemeral=True,
        )
        if warning:
            await interaction.followup.send(warning, ephemeral=True)
        self.stop()


class EconOrdersCog(OrderBase):
    """Economic action commands."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    econ_group = app_commands.Group(name="econ", description="Economic actions")

    @econ_group.command(
        name="tax-province",
        description="Converts a province's tax stockpile to Mon (spendable currency).",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        province=OrderBase._owned_controlled_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def tax_province(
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
                "tax_province",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already taxing **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "tax_province",
                province,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Tax Province** at **{province}**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="recruit-levies",
        description="Converts manpower stockpile to units. Buildings decide the unit type.",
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
    async def recruit_levies(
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
                "recruit_levies",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already recruiting levies in **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "recruit_levies",
                province,
                order_meta=attach or "",
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = f"Action set: **Recruit Levies** at **{province}**"
            if attach:
                msg += f", attached to **{attach}**."
            else:
                msg += "."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _trade_target_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        clans = await interaction.client.db.fetch("SELECT clan_name FROM clans")
        options = sorted(game().trade_partners) + sorted(r["clan_name"] for r in clans)
        return [
            app_commands.Choice(name=o, value=o)
            for o in options
            if current.lower() in o.lower()
        ][:25]

    @econ_group.command(
        name="lead-trade-mission",
        description="Lead a trade mission. Choose a trade partner (foreign power or player clan).",
    )
    @require_unlocked()
    @app_commands.describe(
        province="Coastal province to trade from (must be owned and controlled by your clan).",
        guns="Number of guns to purchase (gun-selling foreign routes only; requires tech).",
        army="Army to receive the Wharf levy; overrides /army set-levy-mode (optional).",
        trade_target="Foreign power or player clan to trade with.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._coastal_owned_provinces_autocomplete,
        army=OrderBase._province_armies_autocomplete,
        trade_target=_trade_target_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def lead_trade_mission(
        self,
        interaction: discord.Interaction,
        province: str,
        trade_target: str,
        guns: int = 0,
        army: str | None = None,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries

            province = (await self._canonical_province_name(province)) or province
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            faction = character.get("faction", "")

            is_foreign = trade_target in game().trade_partners
            if not is_foreign:
                if trade_target == faction:
                    await interaction.followup.send(
                        "You cannot trade with your own clan.", ephemeral=True
                    )
                    return
                target_clan_row = await clan_queries.get_clan(self.bot.db, trade_target)
                if not target_clan_row:
                    await interaction.followup.send(
                        f"**{trade_target}** is not a recognised foreign power or active clan. "
                        f"Foreign powers: {', '.join(game().trade_partners)}.",
                        ephemeral=True,
                    )
                    return

                from bot.services.queries import provinces as prov_queries
                from bot.services.queries import diplomacy as diplo_queries

                all_provinces = await prov_queries.get_all_provinces(self.bot.db)
                target_has_coastal = any(
                    p.get("province_owner") == trade_target and p.get("coastal")
                    for p in all_provinces
                )
                if not target_has_coastal:
                    await interaction.followup.send(
                        f"**{trade_target}** has no coastal province — cannot establish a trade route.",
                        ephemeral=True,
                    )
                    return

                all_relations = await diplo_queries.get_all_relations(self.bot.db)
                at_war = any(
                    r.get("state") == "at_war"
                    and {r.get("clan_a"), r.get("clan_b")} == {faction, trade_target}
                    for r in all_relations
                )
                if at_war:
                    await interaction.followup.send(
                        f"You cannot trade with **{trade_target}** — you are at war.",
                        ephemeral=True,
                    )
                    return

                from bot.services.queries import characters as char_queries

                all_chars = await char_queries.get_all_characters(self.bot.db)
                partner_already_queued = any(
                    c.get("faction") == faction
                    and c.get("mission") == "lead_trade_mission"
                    and c.get("discord_id") != character.get("discord_id")
                    and trade_target in (c.get("order_meta") or "").split(";")
                    for c in all_chars
                )
                if partner_already_queued:
                    await interaction.followup.send(
                        f"Your clan is already leading a trade mission to **{trade_target}** this turn.",
                        ephemeral=True,
                    )
                    return

            if guns > 0:
                if trade_target not in game().gun_traders():
                    await interaction.followup.send(
                        "Firearm purchases are only available on "
                        f"{' or '.join(f'**{n}**' for n in game().gun_traders())} trade routes.",
                        ephemeral=True,
                    )
                    return
                from bot.services.queries import knowledge

                clan_knowledge = await knowledge.get_clan_knowledge(
                    self.bot.db, faction
                )
                if not game().tech(clan_knowledge, "buy_guns"):
                    await interaction.followup.send(
                        f"Your clan requires **{game().requirement('buy_guns')}** to purchase Guns.",
                        ephemeral=True,
                    )
                    return

            if await self._check_faction_conflict(
                faction, "lead_trade_mission", province, character.get("discord_id")
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already leading a trade mission in **{province}**.",
                    ephemeral=True,
                )
                return

            army_part = army or ""
            meta = f"{guns};{army_part};{trade_target}"
            await self._set_character_mission(
                character.get("discord_id"),
                "lead_trade_mission",
                province,
                order_meta=meta,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = f"Action set: **Lead Trade Mission** at **{province}** with **{trade_target}**."
            if guns > 0:
                msg += f" Purchasing {guns} Gun(s)."
            if army:
                msg += f" Wharf units attached to **{army}**."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="facilitate-foreign-trade",
        description="Open ports to trade. Incoming domestic trade missions benefit your clan this turn.",
    )
    @require_unlocked()
    @app_commands.describe(
        province="Coastal province to facilitate from (must be owned and controlled by your clan).",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._coastal_owned_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def facilitate_foreign_trade(
        self,
        interaction: discord.Interaction,
        province: str,
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import provinces as prov_queries
            from bot.services.queries import characters as char_queries

            province = (await self._canonical_province_name(province)) or province
            character = await self._resolve_target(interaction, set_for)
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return

            faction = character.get("faction", "")

            all_provinces = await prov_queries.get_all_provinces(self.bot.db)
            prov_row = next(
                (p for p in all_provinces if p.get("province_name") == province), None
            )
            if (
                not prov_row
                or prov_row.get("province_owner") != faction
                or prov_row.get("controlled_by") != faction
            ):
                await interaction.followup.send(
                    f"**{province}** must be owned and controlled by your clan.",
                    ephemeral=True,
                )
                return

            all_chars = await char_queries.get_all_characters(self.bot.db)
            already_facilitating = any(
                c.get("faction") == faction
                and c.get("mission") == "facilitate_foreign_trade"
                and c.get("discord_id") != character.get("discord_id")
                for c in all_chars
            )
            if already_facilitating:
                await interaction.followup.send(
                    "Your clan is already facilitating foreign trade this turn.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "facilitate_foreign_trade",
                province,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Facilitate Foreign Trade** at **{province}**. Your clan's ports are open — incoming domestic trade will yield partner benefits this turn.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="oversee-construction",
        description="Build a building in a province, paying its construction cost.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        province=OrderBase._owned_controlled_provinces_autocomplete,
        building=OrderBase._buildings_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def oversee_construction(
        self,
        interaction: discord.Interaction,
        province: str,
        building: str,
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

            from bot.services.queries import provinces as prov_q, reference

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
            if not province_row:
                await interaction.followup.send(
                    f"Province **{province}** not found.", ephemeral=True
                )
                return
            if province_row.get("controlled_by") != character.get("faction", ""):
                await interaction.followup.send(
                    f"**{province}** is not controlled by your clan. You can only perform this action in provinces your clan both owns and controls.",
                    ephemeral=True,
                )
                return

            all_buildings = await reference.get_all_building_types(self.bot.db)
            building_row = next(
                (b for b in all_buildings if b.get("name") == building), None
            )
            if not building_row:
                await interaction.followup.send(
                    f"Building **{building}** not found.", ephemeral=True
                )
                return

            await self._require_presence(character, province, "oversee_construction")

            building_type = building_row.get("building_type", "")
            province_type = province_row.get("province_type", "")
            if building_type != "Universal":
                if building_type == "RGO":
                    if building_row.get("resource_locked", "") != province_row.get(
                        "rgo_type", ""
                    ):
                        await interaction.followup.send(
                            f"**{building}** requires a different resource type than **{province}** produces.",
                            ephemeral=True,
                        )
                        return
                elif building_type != province_type:
                    await interaction.followup.send(
                        f"**{building}** cannot be built in a {province_type} province.",
                        ephemeral=True,
                    )
                    return

            if await self._check_faction_conflict(
                character.get("faction", ""),
                "oversee_construction",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already overseeing construction in **{province}**.",
                    ephemeral=True,
                )
                return

            # Fortress has its own dedicated slot — it never competes with regular building slots.
            # Check slot cap based on the clan's tech, then dispatch the right selector.
            if not game().is_building(building, "fortress"):
                from bot.services.queries import knowledge as know_q

                faction = character.get("faction", "")
                knowledge_row = await know_q.get_clan_knowledge(self.bot.db, faction)
                slot_cap = game().building_slots(province_type, knowledge_row)

                all_occupied = [
                    province_row.get(slot, "")
                    for slot in _BUILDING_SLOTS_COMMAND
                    if province_row.get(slot, "")
                ]
                over_cap = [
                    province_row.get(slot, "")
                    for slot in _BUILDING_SLOTS_COMMAND[slot_cap:]
                    if province_row.get(slot, "")
                ]
                discord_id = str(character.get("discord_id", ""))

                if len(all_occupied) == len(_BUILDING_SLOTS_COMMAND) and slot_cap < len(
                    _BUILDING_SLOTS_COMMAND
                ):
                    # All 5 slots occupied but clan is below the 5-slot threshold → must demolish 2
                    view = BuildingDualDemolishView(
                        cog=self,
                        discord_id=discord_id,
                        province=province,
                        new_building=building,
                        existing_buildings=all_occupied,
                        character=character,
                    )
                    await interaction.followup.send(
                        f"**{province}** has 5 buildings but your clan has not unlocked the 5th building slot. "
                        f"Choose 2 buildings to demolish to make room for **{building}**:",
                        view=view,
                        ephemeral=True,
                    )
                    return
                elif over_cap:
                    # Slot 5 has a building but total < 5; clan is below cap — must demolish 1
                    view = BuildingReplaceView(
                        cog=self,
                        discord_id=discord_id,
                        province=province,
                        new_building=building,
                        existing_buildings=all_occupied,
                        character=character,
                    )
                    await interaction.followup.send(
                        f"**{province}** has a building in an over-limit slot. "
                        f"Choose which building to demolish to make room for **{building}**:",
                        view=view,
                        ephemeral=True,
                    )
                    return
                elif len(all_occupied) >= slot_cap:
                    # All valid slots full → standard single-select
                    occupied_in_cap = [
                        province_row.get(slot, "")
                        for slot in _BUILDING_SLOTS_COMMAND[:slot_cap]
                        if province_row.get(slot, "")
                    ]
                    view = BuildingReplaceView(
                        cog=self,
                        discord_id=discord_id,
                        province=province,
                        new_building=building,
                        existing_buildings=occupied_in_cap,
                        character=character,
                    )
                    await interaction.followup.send(
                        f"All building slots in **{province}** are occupied. "
                        f"Choose which building to demolish to make room for **{building}**:",
                        view=view,
                        ephemeral=True,
                    )
                    return

            await self._set_character_mission(
                character.get("discord_id"),
                "oversee_construction",
                province,
                order_meta=building,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Oversee Construction** of **{building}** at **{province}**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(name="research", description="Gain Knowledge.")
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        province=OrderBase._owned_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def research(
        self,
        interaction: discord.Interaction,
        province: str,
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
            if await self._check_faction_conflict(
                character.get("faction", ""),
                "research",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already researching in **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "research",
                province,
                submitted_by=str(interaction.user.id),
                character=character,
            )
            await interaction.followup.send(
                f"Action set: **Research** at **{province}**.", ephemeral=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="administrate-province",
        description=f"Requires {game().requirement('administrate_province')}. Collect a province's taxes and raise its levies in one order."[
            :100
        ],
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
    async def administrate_province(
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

            from bot.services.queries import provinces as prov_q, knowledge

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

            clan_knowledge = await knowledge.get_clan_knowledge(self.bot.db, faction)
            if not game().tech(clan_knowledge, "administrate_province"):
                await interaction.followup.send(
                    f"Your clan requires **{game().requirement('administrate_province')}** to administrate a province.",
                    ephemeral=True,
                )
                return

            if await self._check_faction_conflict(
                faction, "administrate_province", province, character.get("discord_id")
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already administrating **{province}**.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "administrate_province",
                province,
                order_meta=attach or "",
                submitted_by=str(interaction.user.id),
                character=character,
            )
            msg = f"Action set: **Administrate Province** at **{province}**"
            if attach:
                msg += f", attached to **{attach}**."
            else:
                msg += "."
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="conduct-experiments",
        description=f"Requires a Laboratory. Convert Mon to Knowledge ({_EXPERIMENT_RATE} Mon = 1 Knowledge).",
    )
    @require_unlocked()
    @app_commands.describe(
        mon=f"Mon to spend (must be a multiple of {_EXPERIMENT_RATE} — {_EXPERIMENT_RATE} Mon = 1 Knowledge).",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.autocomplete(
        province=OrderBase._laboratory_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def conduct_experiments(
        self,
        interaction: discord.Interaction,
        province: str,
        mon: app_commands.Range[int, _EXPERIMENT_RATE],
        set_for: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            rate = game().order("conduct_experiments", "mon_per_knowledge")
            if mon % rate != 0:
                await interaction.followup.send(
                    f"**{mon}** is not a multiple of {rate}. Enter an amount divisible by {rate} (e.g. {rate}, {rate * 2}, {rate * 3}…).",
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
                faction,
                "conduct_experiments",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already conducting experiments in **{province}**.",
                    ephemeral=True,
                )
                return
            await self._set_character_mission(
                character.get("discord_id"),
                "conduct_experiments",
                province,
                order_meta=str(mon),
                submitted_by=str(interaction.user.id),
                character=character,
            )
            knowledge_gained = mon // rate
            await interaction.followup.send(
                f"Action set: **Conduct Experiments** at **{province}** — spending **{mon} Mon** for **{knowledge_gained} Knowledge**.",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="recruit-character",
        description=f"Requires {game().requirement('recruit_character')}. Recruit a character in your capital for "
        f"{game().characters['recruit_cost']} Mon.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        set_for=OrderBase._clan_members_without_mission_autocomplete
    )
    async def recruit_character(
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

            faction = character.get("faction", "")

            from bot.services.queries import knowledge, game_state, characters

            clan_knowledge = await knowledge.get_clan_knowledge(self.bot.db, faction)
            if not game().tech(clan_knowledge, "recruit_character"):
                await interaction.followup.send(
                    f"Your clan requires **{game().requirement('recruit_character')}** to recruit a new character.",
                    ephemeral=True,
                )
                return

            gs = await game_state.get_game_state(self.bot.db)
            shogun_clan = (gs.get("shogun_clan") or "") if gs else ""
            from bot.cogs.resolvers import _reputation_tier

            from bot.services.queries import clans as clan_queries

            clan_rec = await clan_queries.get_clan(self.bot.db, faction)
            slot_limit = game().character_limit(
                clan_knowledge,
                supreme=shogun_clan == faction,
                pariah=_reputation_tier(
                    int((clan_rec or {}).get("reputation_score") or 0)
                )
                == "pariah",
            )

            all_characters = await characters.get_all_characters(self.bot.db)
            faction_count = sum(
                1
                for c in all_characters
                if c.get("faction") == faction
                and c.get("status", "").lower() not in ("dead", "captured")
            )
            if faction_count >= slot_limit:
                await interaction.followup.send(
                    f"Your clan is at its character limit ({slot_limit}).",
                    ephemeral=True,
                )
                return

            # Only one character per faction may recruit at a time
            capital = await self._get_own_capital(faction)
            await self._require_presence(character, capital, "recruit_character")
            if await self._check_faction_conflict(
                faction, "recruit_character", capital, character.get("discord_id")
            ):
                await interaction.followup.send(
                    "Another character in your faction is already recruiting a character.",
                    ephemeral=True,
                )
                return

            from bot.cogs.resolvers import is_npc_id

            dead_players = sorted(
                (
                    {
                        "id": c["discord_id"],
                        "name": c.get("character_name") or c["discord_id"],
                        "faction": c.get("faction") or "",
                    }
                    for c in all_characters
                    if (c.get("status") or "").lower() == "dead"
                    and not is_npc_id(str(c.get("discord_id", "")))
                ),
                key=lambda d: d["name"].lower(),
            )

            if not dead_players:
                await self._set_character_mission(
                    character.get("discord_id"),
                    "recruit_character",
                    capital,
                    submitted_by=str(interaction.user.id),
                    character=character,
                )
                await interaction.followup.send(
                    "Action set: **Recruit Character** at your clan capital.",
                    ephemeral=True,
                )
                return

            from bot.cogs._captivity_views import RecruitView, recruit_embed

            names = {d["id"]: d["name"] for d in dead_players}
            panel_owner = interaction.user  # who may press the buttons

            async def _choose(revive_id: str | None) -> str:
                # Re-check the one-recruiter rule: another member may have ordered since.
                if await self._check_faction_conflict(
                    faction,
                    "recruit_character",
                    capital,
                    character.get("discord_id"),
                ):
                    return "Another character in your faction is already recruiting a character."
                warning = await self._set_character_mission(
                    character.get("discord_id"),
                    "recruit_character",
                    capital,
                    order_meta=f"{REVIVE_META_PREFIX}{revive_id}" if revive_id else "",
                    submitted_by=str(panel_owner.id),
                    character=character,
                )
                if revive_id:
                    message = (
                        f"Action set: **Recruit Character**. **{names[revive_id]}** "
                        f"will be revived into **{faction}** at **{capital}** at end of turn."
                    )
                else:
                    message = (
                        f"Action set: **Recruit Character** (new NPC) at **{capital}**."
                    )
                return message + (f"\n{warning}" if warning else "")

            cost = (
                0
                if _reputation_tier(int((clan_rec or {}).get("reputation_score") or 0))
                == "honorable"
                else game().characters["recruit_cost"]
            )
            view = RecruitView(
                panel_owner.id, dead_players=dead_players, on_choice=_choose
            )
            view.message = await interaction.followup.send(
                embed=recruit_embed(
                    faction, capital, cost, faction_count, slot_limit, dead_players
                ),
                view=view,
                ephemeral=True,
                wait=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="remove-building",
        description="Demolish a building in an owned and controlled province. Free. Fortresses cannot be demolished.",
    )
    @require_unlocked()
    @app_commands.describe(
        set_for="Daimyo only: set this mission for a clan member who has not submitted one."
    )
    @app_commands.autocomplete(
        province=OrderBase._owned_controlled_provinces_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def remove_building(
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
            if not province_row or province_row.get("controlled_by") != character.get(
                "faction", ""
            ):
                await interaction.followup.send(
                    f"**{province}** is not controlled by your clan. You can only perform this action in provinces your clan both owns and controls.",
                    ephemeral=True,
                )
                return

            await self._require_presence(character, province, "remove_building")

            demolishable = [
                province_row.get(slot, "")
                for slot in _BUILDING_SLOTS_COMMAND
                if province_row.get(slot, "")
                and not game().is_building(province_row.get(slot), "fortress")
            ]
            if not demolishable:
                await interaction.followup.send(
                    f"**{province}** has no buildings that can be demolished.",
                    ephemeral=True,
                )
                return

            if await self._check_faction_conflict(
                character.get("faction", ""),
                "remove_building",
                province,
                character.get("discord_id"),
            ):
                await interaction.followup.send(
                    f"Another character in your faction is already demolishing a building in **{province}**.",
                    ephemeral=True,
                )
                return

            discord_id = str(character.get("discord_id", ""))
            view = BuildingRemoveView(
                cog=self,
                discord_id=discord_id,
                province=province,
                existing_buildings=demolishable,
                character=character,
            )
            await interaction.followup.send(
                f"Choose a building to demolish in **{province}**:",
                view=view,
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @econ_group.command(
        name="transfer",
        description="Transfer resources (Mon or Guns) from your clan to another clan's capital.",
    )
    @require_unlocked()
    @app_commands.describe(
        target_clan="The clan to receive the resources.",
        amount="Amount to transfer (minimum 1).",
        resource_type="Resource to transfer: 'mon' (default) or 'guns'.",
        set_for="Daimyo only: set this mission for a clan member who has not submitted one.",
    )
    @app_commands.choices(
        resource_type=[
            app_commands.Choice(name="Mon", value="mon"),
            app_commands.Choice(name="Guns", value="guns"),
        ]
    )
    @app_commands.autocomplete(
        target_clan=OrderBase._other_clans_autocomplete,
        set_for=OrderBase._clan_members_without_mission_autocomplete,
    )
    async def transfer(
        self,
        interaction: discord.Interaction,
        target_clan: str,
        amount: app_commands.Range[int, 1],
        resource_type: str = "mon",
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

            from bot.services.queries import clans

            # Look up target clan capital
            target_clan_row = await clans.get_clan(self.bot.db, target_clan)
            if not target_clan_row:
                await interaction.followup.send(
                    f"Clan **{target_clan}** not found.", ephemeral=True
                )
                return
            target_capital = target_clan_row.get("capital", "")

            # Check sender resource balance at command time
            sender_clan_row = await clans.get_clan(self.bot.db, faction)
            if resource_type == "guns":
                current_amount = int((sender_clan_row or {}).get("gun_stockpile") or 0)
                if current_amount < amount:
                    await interaction.followup.send(
                        f"Insufficient stockpile: **{faction}** has **{current_amount} Gun(s)** but transfer requires **{amount} Gun(s)**.",
                        ephemeral=True,
                    )
                    return
            else:
                current_amount = int((sender_clan_row or {}).get("treasury_mon") or 0)
                if current_amount < amount:
                    await interaction.followup.send(
                        f"Insufficient treasury: **{faction}** has **{current_amount} Mon** but transfer requires **{amount} Mon**.",
                        ephemeral=True,
                    )
                    return

            if await self._check_faction_conflict(
                faction, "transfer", target_capital, character.get("discord_id")
            ):
                resource_label = "Guns" if resource_type == "guns" else "Mon"
                await interaction.followup.send(
                    f"Another character in your faction is already transferring {resource_label} to **{target_clan}**.",
                    ephemeral=True,
                )
                return

            await self._set_character_mission(
                character.get("discord_id"),
                "transfer",
                character.get("current_location", ""),
                order_meta=f"{target_clan};{amount};{resource_type}",
                submitted_by=str(interaction.user.id),
                character=character,
            )
            if resource_type == "guns":
                await interaction.followup.send(
                    f"Action set: **Transfer** of **{amount} Gun(s)** to **{target_clan}**.",
                    ephemeral=True,
                )
            else:
                await interaction.followup.send(
                    f"Action set: **Transfer** of **{amount} Mon** to **{target_clan}**.",
                    ephemeral=True,
                )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(EconOrdersCog(bot))
