from __future__ import annotations

import asyncio
import contextvars
import discord
from discord import app_commands
from discord.ext import commands
from bot.game import game


def buildings_in(province: dict | None) -> list[str]:
    """What stands in a province row's building slots, "" for an empty one."""
    return [(province or {}).get(f"building_slot_{i}") or "" for i in range(1, 6)]


def reachable_provinces(
    get_adjacent, origin: str, friendly: set[str], max_hops: int
) -> set[str]:
    """Provinces an army can move to in max_hops (GamePack.move_range). Hops
    beyond combat.move_range go through friendly territory only."""
    base_hops = game().combat["move_range"]
    reachable = {origin}
    frontier = {origin}
    for hop in range(1, max_hops + 1):
        requires_friendly = hop > base_hops
        next_frontier: set[str] = set()
        for prov in frontier:
            if requires_friendly and prov not in friendly:
                continue
            for neighbor in get_adjacent(prov):
                if neighbor in reachable:
                    continue
                if requires_friendly and neighbor not in friendly:
                    continue
                next_frontier.add(neighbor)
        reachable |= next_frontier
        frontier = next_frontier
    return reachable


# The interaction currently being handled by an OrderBase app command. Set in
# interaction_check, which discord.py awaits in the same task as the command
# callback, so _set_character_mission can reach it without threading it through.
_current_interaction: contextvars.ContextVar[discord.Interaction | None] = (
    contextvars.ContextVar("order_base_current_interaction", default=None)
)

REPLACE_WARNING_KEY = "order_replace_warning"


def describe_order(mission: str, location: str, order_meta: str = "") -> str:
    """Human-readable one-line summary of a stored order."""
    own = game().custom_orders.get(mission)
    text = f"**{own.name if own else mission.replace('_', ' ').title()}**"
    if location:
        text += f" at **{location}**"
    if own and own.target == "character" and order_meta.isdigit():
        return f"{text} (<@{order_meta}>)"
    if order_meta.startswith("revive:"):
        text += " (reviving a fallen player)"
    elif order_meta:
        text += f" ({order_meta})"
    return text


def replace_warning(
    character: dict | None, mission: str, location: str, order_meta: str
) -> str | None:
    """Return a warning if writing this order overwrites a different existing one."""
    if not character:
        return None
    old_mission = (character.get("mission") or "").strip()
    if not old_mission or old_mission == "idle":
        return None
    old_location = character.get("location") or ""
    old_meta = character.get("order_meta") or ""
    if (old_mission, old_location, old_meta) == (mission, location, order_meta):
        return None
    name = character.get("character_name") or "This character"
    return (
        f"⚠️ This **replaced** {name}'s previous order for this turn: "
        f"{describe_order(old_mission, old_location, old_meta)}. "
        "Each character can only hold one order per turn."
    )


def missing_from(
    character: dict, province: str, mission: str, connections: list[dict]
) -> bool:
    """True if the pack makes characters be where they act, and this one isn't.

    Packs that allow letters accept anyone within range of the province, for the
    orders that can be given that way.
    """
    pack = game()
    if not pack.require_presence:
        return False
    here = (character.get("current_location") or "").strip()
    if here.lower() == (province or "").strip().lower():
        return False
    if not pack.by_letter(mission) or not province:
        return True
    if pack.letter_range is None:
        return False
    from bot.cogs._resolvers_social import within_reach

    return not here or not within_reach(here, province, connections, pack.letter_range)


def absence(mission: str, province: str) -> str:
    """What missing_from found, to follow "they are"."""
    place = f"**{province or 'the clan capital'}**"
    reach = game().letter_range
    if game().by_letter(mission) and reach is not None:
        return f"more than {reach} province(s) from {place}, too far for a letter"
    return f"not in {place}"


def order_site(character: dict, armies: list[dict]) -> str | None:
    """Where a character must be to carry out their stored order. None: anywhere.

    Leading an army starts from the army, not from the province it is sent to.
    """
    mission = character.get("mission") or ""
    if not mission or mission == "move":
        return None
    if mission == "move_army":
        name = character.get("order_meta") or ""
        army = next((a for a in armies if a.get("army_name") == name), None)
        return army.get("location", "") if army else None
    return character.get("location") or ""


class OrderBase(commands.Cog):
    """Shared helpers for order cogs. Not loaded directly as a cog."""

    _BUILDING_SLOTS = (
        "building_slot_1",
        "building_slot_2",
        "building_slot_3",
        "building_slot_4",
        "building_slot_5",
    )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        _current_interaction.set(interaction)
        return True

    @commands.Cog.listener()
    async def on_app_command_completion(
        self, interaction: discord.Interaction, command: app_commands.Command
    ) -> None:
        """Post any order-replace warning after the command's own confirmation."""
        if getattr(command, "binding", None) is not self:
            return
        warning = interaction.extras.pop(REPLACE_WARNING_KEY, None)
        if warning:
            try:
                await interaction.followup.send(warning, ephemeral=True)
            except discord.HTTPException:
                pass

    # ------------------------------------------------------------------
    # DB helpers
    # ------------------------------------------------------------------

    async def _get_character(self, interaction: discord.Interaction) -> dict | None:
        """Return the character row for the invoking user, or None if not found."""
        from bot.services.queries import characters

        return await characters.get_character(self.bot.db, str(interaction.user.id))

    async def _check_faction_conflict(
        self, faction: str, mission: str, location: str, exclude_discord_id: str
    ) -> bool:
        """Return True if another faction member already has this mission at location."""
        from bot.services.queries import characters

        all_chars = await characters.get_all_characters(self.bot.db)
        return any(
            c.get("faction") == faction
            and c.get("mission") == mission
            and c.get("location") == location
            and c.get("discord_id") != exclude_discord_id
            for c in all_chars
        )

    async def _require_presence(
        self, character: dict, province: str, mission: str
    ) -> None:
        """Refuse an order the character is in the wrong place for, if the pack says so.

        Call it before opening a panel. _set_character_mission checks the rest.
        """
        connections = []
        if game().by_letter(mission) and game().letter_range is not None:
            from bot.services.queries import provinces

            connections = await provinces.get_all_connections(self.bot.db)
        if not missing_from(character, province, mission, connections):
            return
        name = character.get("character_name") or "This character"
        here = character.get("current_location")
        reach = game().letter_range if game().by_letter(mission) else None
        near = f"within {reach} province(s) of" if reach else "in"
        raise RuntimeError(
            f"**{name}** must be {near} **{province or 'the clan capital'}** to do this, "
            + (f"but is in **{here}**. " if here else "but isn't in any province yet. ")
            + "Use `/social move` to travel there first. Travelling takes the turn."
        )

    async def _set_character_mission(
        self,
        discord_id: str,
        mission: str,
        location: str,
        order_meta: str = "",
        submitted_by: str | None = None,
        character: dict | None = None,
    ) -> str | None:
        """Write mission, location, and optionally order_meta to the user's character row.

        When submitted_by and character are provided, also writes an audit row to pit_order_log.

        Returns a warning string when this overwrites a different existing order
        (else None). Inside an OrderBase app command the warning is also queued on
        the interaction and posted after the command's confirmation; callers outside
        one (e.g. View callbacks) must show the returned warning themselves.
        """
        from bot.services.queries import characters, game_state, logs

        # lead_army checks against the army's location; location is its destination.
        if character is not None and mission not in ("move", "move_army"):
            await self._require_presence(character, location, mission)

        warning = replace_warning(character, mission, location, order_meta)
        if warning:
            interaction = _current_interaction.get()
            if interaction is not None:
                interaction.extras[REPLACE_WARNING_KEY] = warning

        await characters.update_character(
            self.bot.db,
            discord_id,
            mission=mission,
            location=location,
            order_meta=order_meta,
        )

        if submitted_by is not None and character is not None:
            try:
                gs = await game_state.get_game_state(self.bot.db)
                turn = gs["current_turn"] if gs else 0
                year = gs["current_year"] if gs else 0
                await logs.append_order_log(
                    self.bot.db,
                    turn=turn,
                    year=year,
                    submitter_discord_id=submitted_by,
                    target_discord_id=discord_id,
                    target_character_name=character.get("character_name", ""),
                    target_faction=character.get("faction", ""),
                    is_proxy=submitted_by != discord_id,
                    order_data={
                        "mission": mission,
                        "location": location,
                        "order_meta": order_meta,
                    },
                )
            except Exception:
                pass

        return warning

    async def _get_own_capital(self, faction: str) -> str:
        """Return the clan capital for the given faction, or empty string if not found."""
        from bot.services.queries import clans

        clan_row = await clans.get_clan(self.bot.db, faction)
        return clan_row.get("capital", "") if clan_row else ""

    async def _canonical_province_name(self, province: str) -> str | None:
        """Return the canonical (DB-exact) province name matching case-insensitively, or None."""
        from bot.services.queries import provinces

        all_provinces = await provinces.get_all_provinces(self.bot.db)
        lower = province.strip().lower()
        return next(
            (
                p["province_name"]
                for p in all_provinces
                if p.get("province_name", "").lower() == lower
            ),
            None,
        )

    async def _resolve_target(
        self,
        interaction: discord.Interaction,
        set_for_id: str | None,
    ) -> dict | None:
        """Return the effective character row for a mission command.

        If set_for_id is None, returns the invoking user's row (None if not on roster).
        If set_for_id is provided, validates Daimyo access and returns the target's row.
        Raises RuntimeError with a user-facing message on validation failure.
        """
        from bot.services.queries import characters

        all_rows = await characters.get_all_characters(self.bot.db)

        invoker_id = str(interaction.user.id)
        invoker_row = next(
            (r for r in all_rows if r.get("discord_id") == invoker_id), None
        )

        if invoker_row is None:
            return None

        if invoker_row.get("status", "").lower() in ("dead", "captured"):
            raise RuntimeError(
                "Your character is dead or captured and cannot take actions."
            )

        if set_for_id is not None:
            set_for_id = set_for_id.strip()
        if not set_for_id:
            return invoker_row

        # Autocomplete sends the discord_id, but Discord lets the user submit
        # free text without picking a suggestion — fall back to a name match
        # within the invoker's clan so the order still lands on the right row.
        target_row = next(
            (r for r in all_rows if r.get("discord_id") == set_for_id), None
        )
        if target_row is None:
            name_matches = [
                r
                for r in all_rows
                if r.get("faction") == invoker_row.get("faction")
                and (r.get("character_name") or "").strip().lower()
                == set_for_id.lower()
            ]
            if len(name_matches) > 1:
                raise RuntimeError(
                    f"More than one clan member is named **{set_for_id}** — "
                    "pick them from the autocomplete list."
                )
            if name_matches:
                target_row = name_matches[0]

        if set_for_id == invoker_id or target_row is invoker_row:
            raise RuntimeError("Use the command directly to set your own mission.")

        if invoker_row.get("title") != game().leader_title:
            raise RuntimeError(
                "Only the **Daimyo** may set missions for other clan members."
            )

        if target_row is None:
            raise RuntimeError("Target character not found on the roster.")

        if target_row.get("status", "").lower() in ("dead", "captured"):
            raise RuntimeError(
                "That character is dead or captured and cannot take actions."
            )

        if target_row.get("faction") != invoker_row.get("faction"):
            raise RuntimeError("That character is not a member of your clan.")

        if target_row.get("mission"):
            raise RuntimeError(
                "That character already has a mission set for this turn."
            )

        return target_row

    # ------------------------------------------------------------------
    # Autocomplete helpers
    # ------------------------------------------------------------------

    async def _owned_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        owned = [
            p["province_name"]
            for p in all_provinces
            if p.get("province_owner") == faction and p.get("province_name")
        ]
        return [
            app_commands.Choice(name=p, value=p)
            for p in owned
            if current.lower() in p.lower()
        ][:25]

    async def _owned_controlled_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        owned_controlled = [
            p["province_name"]
            for p in all_provinces
            if p.get("province_owner") == faction
            and p.get("controlled_by") == faction
            and p.get("province_name")
        ]
        return [
            app_commands.Choice(name=p, value=p)
            for p in owned_controlled
            if current.lower() in p.lower()
        ][:25]

    async def _controlled_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        controlled = [
            p["province_name"]
            for p in all_provinces
            if p.get("controlled_by") == faction and p.get("province_name")
        ]
        return [
            app_commands.Choice(name=p, value=p)
            for p in controlled
            if current.lower() in p.lower()
        ][:25]

    async def _controlled_not_owned_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        controlled_not_owned = [
            p["province_name"]
            for p in all_provinces
            if p.get("controlled_by") == faction
            and p.get("province_owner") != faction
            and p.get("province_name")
        ]
        return [
            app_commands.Choice(name=p, value=p)
            for p in controlled_not_owned
            if current.lower() in p.lower()
        ][:25]

    async def _coastal_owned_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        owned_coastal = [
            p["province_name"]
            for p in all_provinces
            if p.get("province_owner") == faction
            and p.get("province_name")
            and p.get("coastal")  # boolean in DB
        ]
        return [
            app_commands.Choice(name=p, value=p)
            for p in owned_coastal
            if current.lower() in p.lower()
        ][:25]

    async def _levy_types_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import provinces

        all_provinces = await provinces.get_all_provinces(self.bot.db)
        levy_types = sorted(
            {
                p["unit_produced_type"]
                for p in all_provinces
                if p.get("unit_produced_type")
            }
        )
        return [
            app_commands.Choice(name=game().unit_name(t), value=t)
            for t in levy_types
            if current.lower() in t.lower()
            or current.lower() in game().unit_name(t).lower()
        ][:25]

    async def _clan_armies_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, armies

        character, all_armies = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            armies.get_all_armies(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        return [
            app_commands.Choice(name=a["army_name"], value=a["army_name"])
            for a in all_armies
            if a.get("clan") == faction
            and a.get("army_name")
            and current.lower() in a["army_name"].lower()
        ][:25]

    async def _besieging_armies_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, armies, provinces
        from bot.cogs._resolvers_battles import _army_unit_total

        character, all_armies, all_fortresses, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            armies.get_all_armies(self.bot.db),
            provinces.get_all_fortress_status(self.bot.db),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        besieged = {
            f["province_name"]
            for f in all_fortresses
            if f.get("siege_status") == "Besieged" and f.get("province_name")
        }
        controlled_by = {
            p["province_name"]: p.get("controlled_by", "")
            for p in all_provinces
            if p.get("province_name")
        }
        return [
            app_commands.Choice(name=a["army_name"], value=a["army_name"])
            for a in all_armies
            if a.get("clan") == faction
            and a.get("army_name")
            and a.get("location") in besieged
            and controlled_by.get(a.get("location", ""), "") != faction
            and _army_unit_total(a) > 0  # siege-weapon-only armies can't assault
            and current.lower() in a["army_name"].lower()
        ][:25]

    async def _besieged_owned_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces, all_fortresses = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
            provinces.get_all_fortress_status(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        besieged_provinces = {
            f["province_name"]
            for f in all_fortresses
            if f.get("siege_status") == "Besieged" and f.get("province_name")
        }
        # The garrison belongs to the controller (an occupier holds the castle),
        # falling back to the owner when the province is uncontrolled.
        held = {
            p["province_name"]
            for p in all_provinces
            if p.get("province_name")
            and (p.get("controlled_by") or p.get("province_owner")) == faction
        }
        candidates = sorted(besieged_provinces & held)
        return [
            app_commands.Choice(name=p, value=p)
            for p in candidates
            if current.lower() in p.lower()
        ][:25]

    async def _province_armies_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        """Return clan armies in the province, plus 'Garrison' if a fortress exists."""
        province = getattr(interaction.namespace, "province", None)
        if not province:
            return []

        from bot.services.queries import characters, armies
        from bot.services.queries import provinces as prov_q

        character, all_armies, fortress = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            armies.get_all_armies(self.bot.db),
            prov_q.get_fortress(self.bot.db, province),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        choices: list[app_commands.Choice[str]] = []
        if (
            fortress
            and int(fortress.get("fortress_level") or 0) > 0
            and current.lower() in "garrison"
        ):
            choices.append(app_commands.Choice(name="Garrison", value="Garrison"))

        choices += [
            app_commands.Choice(name=a["army_name"], value=a["army_name"])
            for a in all_armies
            if a.get("clan") == faction
            and a.get("location") == province
            and a.get("army_name")
            and current.lower() in a["army_name"].lower()
        ]
        return choices[:25]

    async def _army_connected_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        army_id = getattr(interaction.namespace, "army", None)
        if not army_id:
            return []

        from bot.services.queries import characters, armies, provinces, knowledge, clans

        (
            character,
            all_armies,
            all_provinces,
            connections,
            all_knowledge,
            all_alliances,
        ) = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            armies.get_all_armies(self.bot.db),
            provinces.get_all_provinces(self.bot.db),
            provinces.get_all_connections(self.bot.db),
            knowledge.get_all_knowledge(self.bot.db),
            clans.get_all_allied_and_pacts(self.bot.db),
        )

        army_row = next((a for a in all_armies if a.get("army_name") == army_id), None)
        if not army_row:
            return []

        army_location = army_row.get("location", "")
        if not army_location:
            return []

        faction = character.get("faction", "") if character else ""
        k_row = (
            next((k for k in all_knowledge if k.get("clan") == faction), None)
            if faction
            else None
        )
        max_hops = game().move_range(k_row)
        cross_mountains = game().tech(k_row, "cross_mountains")

        # Build adjacency from province_connections table
        def get_adjacent(province_name: str) -> set[str]:
            adjacent = set()
            for edge in connections:
                a, b = edge["province_a"], edge["province_b"]
                is_mountain = edge.get("mountain", False)
                if is_mountain and not cross_mountains:
                    continue
                if a == province_name:
                    adjacent.add(b)
                elif b == province_name:
                    adjacent.add(a)
            return adjacent

        owned = (
            {
                p["province_name"]
                for p in all_provinces
                if p.get("controlled_by") == faction and p.get("province_name")
            }
            if faction
            else set()
        )

        if faction:
            mutual_allies = {
                (a["target"] if a["clan"] == faction else a["clan"])
                for a in all_alliances
                if faction in (a["clan"], a["target"])
            }
            ally_controlled = {
                p["province_name"]
                for p in all_provinces
                if p.get("controlled_by") in mutual_allies and p.get("province_name")
            }
        else:
            ally_controlled = set()

        friendly = owned | ally_controlled

        reachable = reachable_provinces(get_adjacent, army_location, friendly, max_hops)

        return [
            app_commands.Choice(name=p, value=p)
            for p in sorted(reachable)
            if current.lower() in p.lower()
        ][:25]

    async def _all_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import provinces

        all_provinces = await provinces.get_all_provinces(self.bot.db)
        return [
            app_commands.Choice(name=p["province_name"], value=p["province_name"])
            for p in all_provinces
            if p.get("province_name") and current.lower() in p["province_name"].lower()
        ][:25]

    async def _travel_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        """Provinces the travelling character can reach this turn."""
        reach = game().order("travel", "range")
        if reach is None:
            return await self._all_provinces_autocomplete(interaction, current)
        from bot.cogs._resolvers_social import within_reach
        from bot.services.queries import characters, provinces

        who = getattr(interaction.namespace, "set_for", None) or interaction.user.id
        character, all_provinces, connections = await asyncio.gather(
            characters.get_character(self.bot.db, str(who)),
            provinces.get_all_provinces(self.bot.db),
            provinces.get_all_connections(self.bot.db),
        )
        start = (character or {}).get("current_location") or ""
        return [
            app_commands.Choice(name=p["province_name"], value=p["province_name"])
            for p in all_provinces
            if p.get("province_name")
            and current.lower() in p["province_name"].lower()
            and within_reach(start, p["province_name"], connections, reach)
        ][:25]

    async def _buildings_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import reference

        all_buildings = await reference.get_all_building_types(self.bot.db)
        return [
            app_commands.Choice(name=b["name"], value=b["name"])
            for b in all_buildings
            if b.get("name") and current.lower() in b["name"].lower()
        ][:25]

    async def _provinces_with_building_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
        effect: str,
        require_controlled: bool = False,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, provinces

        character, all_provinces = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            provinces.get_all_provinces(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []
        eligible = [
            p["province_name"]
            for p in all_provinces
            if p.get("province_owner") == faction
            and p.get("province_name")
            and any(
                game().is_building(p.get(slot), effect) for slot in self._BUILDING_SLOTS
            )
            and (not require_controlled or p.get("controlled_by") == faction)
        ]
        return [
            app_commands.Choice(name=p, value=p)
            for p in eligible
            if current.lower() in p.lower()
        ][:25]

    async def _siege_works_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        return await self._provinces_with_building_autocomplete(
            interaction, current, "siege_works", require_controlled=True
        )

    async def _laboratory_provinces_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        return await self._provinces_with_building_autocomplete(
            interaction, current, "laboratory", require_controlled=True
        )

    async def _other_clans_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import characters, clans

        character, all_clans = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            clans.get_all_clans(self.bot.db),
        )
        faction = character.get("faction", "") if character else ""
        return [
            app_commands.Choice(name=c["clan_name"], value=c["clan_name"])
            for c in all_clans
            if c.get("clan_name")
            and c["clan_name"] != faction
            and current.lower() in c["clan_name"].lower()
        ][:25]

    async def _foreign_visible_armies_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import armies, characters, knowledge, provinces

        all_characters, all_provinces, all_armies, connections = await asyncio.gather(
            characters.get_all_characters(self.bot.db),
            provinces.get_all_provinces(self.bot.db),
            armies.get_all_armies(self.bot.db),
            provinces.get_all_connections(self.bot.db),
        )
        character = next(
            (
                r
                for r in all_characters
                if r.get("discord_id") == str(interaction.user.id)
            ),
            None,
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        current_location = character.get("current_location", "")
        owned = {
            p["province_name"]
            for p in all_provinces
            if p.get("province_owner") == faction and p.get("province_name")
        }

        # Find all provinces in sight of owned provinces using province_connections
        visible = set(owned)
        frontier = set(owned)
        know = await knowledge.get_clan_knowledge(self.bot.db, faction)
        for _ in range(game().vision_range(know)):
            next_frontier: set[str] = set()
            for name in frontier:
                for edge in connections:
                    a, b = edge["province_a"], edge["province_b"]
                    if a == name:
                        next_frontier.add(b)
                    elif b == name:
                        next_frontier.add(a)
            next_frontier -= visible
            visible |= next_frontier
            frontier = next_frontier

        if current_location:
            visible.add(current_location)

        return [
            app_commands.Choice(name=a["army_name"], value=a["army_name"])
            for a in all_armies
            if a.get("army_name")
            and a.get("clan") != faction
            and a.get("location") in visible
            and current.lower() in a["army_name"].lower()
        ][:25]

    async def _clan_capital_characters_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        """Return clan members (excluding self) whose current_location is the clan capital."""
        from bot.services.queries import characters, clans
        from bot.cogs.resolvers import is_npc_id

        all_clans, all_characters = await asyncio.gather(
            clans.get_all_clans(self.bot.db),
            characters.get_all_characters(self.bot.db),
        )
        character = next(
            (
                r
                for r in all_characters
                if r.get("discord_id") == str(interaction.user.id)
            ),
            None,
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []
        clan_row = next((c for c in all_clans if c.get("clan_name") == faction), None)
        capital = clan_row.get("capital", "") if clan_row else ""
        if not capital:
            return []

        return [
            app_commands.Choice(name=c["character_name"], value=c["discord_id"])
            for c in all_characters
            if c.get("faction") == faction
            and c.get("discord_id") != str(interaction.user.id)
            and c.get("current_location") == capital
            and c.get("character_name")
            and not is_npc_id(c.get("discord_id", ""))
            and current.lower() in c["character_name"].lower()
        ][:25]

    async def _clan_members_without_mission_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        """Return clan members who have not yet submitted a mission (for set_for param).

        Includes NPCs — the Daimyo directs their orders too, since NPCs have no
        player of their own to submit one.
        """
        from bot.services.queries import characters

        all_rows = await characters.get_all_characters(self.bot.db)

        invoker_id = str(interaction.user.id)
        invoker_row = next(
            (r for r in all_rows if r.get("discord_id") == invoker_id), None
        )
        if not invoker_row:
            return []

        faction = invoker_row.get("faction", "")
        if not faction:
            return []

        return [
            app_commands.Choice(name=r["character_name"], value=r["discord_id"])
            for r in all_rows
            if r.get("faction") == faction
            and r.get("discord_id") != invoker_id
            and not r.get("mission")
            and r.get("character_name")
            and r.get("discord_id")
            and r.get("status", "").lower() not in ("dead", "captured")
            and current.lower() in r["character_name"].lower()
        ][:25]

    async def _characters_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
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
            and current.lower() in c["character_name"].lower()
        ][:25]

    async def _clan_armies_same_province_autocomplete(
        self,
        interaction: discord.Interaction,
        current: str,
    ) -> list[app_commands.Choice[str]]:
        """Return clan armies in the same province as the army selected in the 'army' parameter."""
        first_army_name = getattr(interaction.namespace, "army", None)
        if not first_army_name:
            return []

        from bot.services.queries import characters, armies

        character, all_armies = await asyncio.gather(
            characters.get_character(self.bot.db, str(interaction.user.id)),
            armies.get_all_armies(self.bot.db),
        )
        if not character:
            return []
        faction = character.get("faction", "")
        if not faction:
            return []

        first_army = next(
            (a for a in all_armies if a.get("army_name") == first_army_name), None
        )
        if not first_army or first_army.get("clan") != faction:
            return []

        location = first_army.get("location", "")
        return [
            app_commands.Choice(name=a["army_name"], value=a["army_name"])
            for a in all_armies
            if a.get("clan") == faction
            and a.get("army_name") != first_army_name
            and a.get("location") == location
            and a.get("army_name")
            and current.lower() in a["army_name"].lower()
        ][:25]
