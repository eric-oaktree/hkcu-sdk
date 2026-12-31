from __future__ import annotations

import logging
import random
from typing import TYPE_CHECKING
from bot.cogs._order_effects import OrderEffects
from bot.game import game

if TYPE_CHECKING:
    from bot.cogs.resolvers import GameState, ResolversCog

logger = logging.getLogger(__name__)


def _split_hire_order(meta: str) -> tuple[int, str | None, str]:
    """(count, army to join, unit) from "{count};{army};{unit}". The last two are
    optional: without a unit, or with one the pack lacks, it is the default elite."""
    count, army, unit = (meta.split(";") + ["", ""])[:3]
    return (
        int(count) if count.isdigit() else 0,
        army or None,
        unit if unit in game().elites else game().default_elite,
    )


def _target_army_in_friendly_province(
    army: dict, faction: str, state: "GameState"
) -> bool:
    """Return True if the army's province is controlled by faction or by an
    allied/defensive-pact partner of faction."""
    from bot.cogs._resolvers_battles import _both_allied

    loc = (army.get("location") or "").strip()
    prov = next((p for p in state.provinces if p.get("province_name") == loc), None)
    if not prov:
        return False
    controller = prov.get("controlled_by", "")
    if controller == faction:
        return True
    return _both_allied(faction, controller, state.diplo_grid)


async def _create_shogun_aggression_opportunity(
    cog: "ResolversCog",
    state: "GameState",
    victim: str,
) -> None:
    """Grant `victim` a 1-turn war opportunity against the Shogun, following a
    confirmed aggression trigger.

    Allies/defensive-pact partners are NOT cascaded here — they only get their
    own opportunity once `victim` actually declares war on the Shogun (see the
    shogun-specific cascade in resolvers.py's declare_war handling), so a
    bystander ally can't declare against the Shogun before the actual victim
    has acted.
    """
    from bot.services.queries import diplomacy as diplo_queries
    from bot.cogs.resolvers import _absolute_turn, no_rep_cost, opportunity_deadline

    shogun_clan = state.shogun_clan
    current_abs_turn = _absolute_turn(state.current_year, state.current_turn)
    expires_turn = current_abs_turn + game().diplomacy["war_opportunity_turns"]

    await diplo_queries.create_war_opportunity(
        cog.bot.db,
        victim,
        victim,
        shogun_clan,
        "shogun_aggression",
        created_turn=current_abs_turn,
        expires_turn=expires_turn,
    )
    orders_channel = cog._get_named_channel(f"{victim.lower()}_orders")
    await cog._post_to_channel(
        orders_channel,
        f"The Shogunate (**{shogun_clan}**) has committed aggression against your "
        "clan. You may declare war on the Shogunate "
        f"{opportunity_deadline()}{no_rep_cost()}.",
    )


def _elite_price(
    price: int, state: "GameState", character: dict, buildings: list[str]
) -> int:
    """Price of an elite after every discount, never below 1."""
    faction = character.get("faction", "")
    discount = game().bonus(
        "elite_discount",
        knowledge=next((k for k in state.knowledge if k.get("clan") == faction), None),
        buildings=buildings,
        title=character.get("title"),
        turn=state.current_turn,
    )
    return max(1, price - discount)


async def resolve_hire_samurai(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army hire-samurai."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "hire_samurai")
    clan_mon_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        count_requested, target_army_name, unit = _split_hire_order(
            character.get("order_meta", "")
        )
        unit_name = game().unit_name(unit)
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if (
            not province_row
            or province_row.get("province_owner") != faction
            or province_row.get("controlled_by") != faction
        ):
            logger.warning(
                "resolve_hire_samurai: %r cannot hire at %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to hire {unit_name} in **{province_name}** but the province is not owned and controlled by {faction}.",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        if target_army_name:
            _tgt = next(
                (a for a in state.armies if a.get("army_name") == target_army_name),
                None,
            )
            if _tgt and not _target_army_in_friendly_province(_tgt, faction, state):
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** cannot reinforce **{target_army_name}** — the army is in **{_tgt.get('location', 'unknown')}**, which is not controlled by {faction} or an ally.",
                )
                await cog._append_mission_log(character, state)
                updates.append((discord_id, _movement_update(character)))
                continue

        buildings = [
            province_row.get(slot, "")
            for slot in (
                "building_slot_1",
                "building_slot_2",
                "building_slot_3",
                "building_slot_4",
                "building_slot_5",
            )
        ]
        elite_cost = _elite_price(game().units[unit].cost, state, character, buildings)

        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)

        from bot.cogs.resolvers import _reputation_tier

        rep_score = int((clan_row or {}).get("reputation_score") or 0)
        if _reputation_tier(rep_score) == "pariah":
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** cannot recruit samurai — **{faction}** is a **Pariah** clan.",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        current_mon = int(clan_row.get("treasury_mon") or 0) if clan_row else 0
        effective_mon = current_mon + clan_mon_delta.get(faction, 0)
        max_affordable = effective_mon // elite_cost
        actual_count = min(count_requested, max_affordable)

        if actual_count == 0:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to hire {unit_name} in **{province_name}** but the clan treasury has insufficient Mon (have {effective_mon}, need {elite_cost}).",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        cost = actual_count * elite_cost
        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - cost

        army_name = await cog._add_levies_to_province_army(
            faction=faction,
            province_name=province_name,
            discord_id=discord_id,
            state=state,
            levy_column=unit,
            units_recruited=actual_count,
            target_army_name=target_army_name,
        )

        fx.apply(updates, character)
        await cog._append_mission_log(character, state)
        await cog._append_character_log(character, state, **fx.log())
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** hired {actual_count} {unit_name} in **{province_name}**, added to army **{army_name}**.",
        )
        updates.append((discord_id, _movement_update(character)))

    clan_updates: list[tuple[str, dict]] = []
    for faction, delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + delta
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_rally_samurai(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army rally-samurai. Shogun only; up to 5 at the supreme price."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "rally_samurai")
    clan_mon_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        count_requested, target_army_name, unit = _split_hire_order(
            character.get("order_meta", "")
        )
        unit_name = game().unit_name(unit)
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        # Shogun check — order-setter validates this too, but re-check at resolution time.
        if state.shogun_clan != faction:
            logger.warning(
                "resolve_rally_samurai: %r (faction %r) is not the Shogun clan (%r), skipping",
                name,
                faction,
                state.shogun_clan,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Province ownership check
        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if (
            not province_row
            or province_row.get("province_owner") != faction
            or province_row.get("controlled_by") != faction
        ):
            logger.warning(
                "resolve_rally_samurai: %r cannot rally at %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        if target_army_name:
            _tgt = next(
                (a for a in state.armies if a.get("army_name") == target_army_name),
                None,
            )
            if _tgt and not _target_army_in_friendly_province(_tgt, faction, state):
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** cannot reinforce **{target_army_name}** — the army is in **{_tgt.get('location', 'unknown')}**, which is not controlled by {faction} or an ally.",
                )
                await cog._append_mission_log(character, state)
                updates.append((discord_id, _movement_update(character)))
                continue

        buildings = [
            province_row.get(slot, "")
            for slot in (
                "building_slot_1",
                "building_slot_2",
                "building_slot_3",
                "building_slot_4",
                "building_slot_5",
            )
        ]
        elite_cost = _elite_price(
            game().units[unit].cost_supreme, state, character, buildings
        )

        # Affordability check using running delta
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        current_mon = int(clan_row.get("treasury_mon") or 0) if clan_row else 0
        effective_mon = current_mon + clan_mon_delta.get(faction, 0)
        max_affordable = effective_mon // elite_cost
        actual_count = min(count_requested, max_affordable)

        if actual_count == 0:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to rally {unit_name} in **{province_name}** but the clan treasury has insufficient Mon (have {effective_mon}, need {elite_cost}).",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        cost = actual_count * elite_cost
        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - cost

        await cog._add_levies_to_province_army(
            faction=faction,
            province_name=province_name,
            discord_id=discord_id,
            state=state,
            levy_column=unit,
            units_recruited=actual_count,
            target_army_name=target_army_name,
        )

        await cog._append_mission_log(character, state)
        fx.apply(updates, character)
        await cog._append_character_log(character, state, **fx.log())
        army_suffix = f" for army **{target_army_name}**" if target_army_name else ""
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** rallied **{actual_count} {unit_name}** in **{province_name}**{army_suffix} (cost: {cost} Mon).",
        )
        updates.append((discord_id, _movement_update(character)))

    # Deduct rally costs from clan treasury
    clan_updates: list[tuple[str, dict]] = []
    for faction, delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + delta
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_produce_siege_weapons(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army produce-siege-weapons. Requires a building with siege_works."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "produce_siege_weapons")
    clan_mon_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        # Province ownership check
        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if (
            not province_row
            or province_row.get("province_owner") != faction
            or province_row.get("controlled_by") != faction
        ):
            logger.warning(
                "resolve_produce_siege_weapons: %r cannot produce at %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Siege Works building check
        buildings = [
            province_row.get(slot, "")
            for slot in (
                "building_slot_1",
                "building_slot_2",
                "building_slot_3",
                "building_slot_4",
                "building_slot_5",
            )
        ]
        if not (game().siege_units and game().building(buildings, "siege_works")):
            logger.warning(
                "resolve_produce_siege_weapons: %r province %r has no Siege Works",
                name,
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # order_meta: "{army};{unit}", both optional
        target_army_name, _, unit = character.get("order_meta", "").partition(";")
        if unit not in game().siege_units:
            unit = game().siege_units[0]
        unit_name, siege_cost = game().unit_name(unit), game().units[unit].cost

        if target_army_name:
            _tgt = next(
                (a for a in state.armies if a.get("army_name") == target_army_name),
                None,
            )
            if _tgt and not _target_army_in_friendly_province(_tgt, faction, state):
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** cannot reinforce **{target_army_name}** — the army is in **{_tgt.get('location', 'unknown')}**, which is not controlled by {faction} or an ally.",
                )
                await cog._append_mission_log(character, state)
                updates.append((discord_id, _movement_update(character)))
                continue

        # Affordability check using running delta
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        current_mon = int(clan_row.get("treasury_mon") or 0) if clan_row else 0
        effective_mon = current_mon + clan_mon_delta.get(faction, 0)

        if effective_mon < siege_cost:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to produce {unit_name} in **{province_name}** but the clan treasury has insufficient Mon (have {effective_mon}, need {siege_cost}).",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - siege_cost

        await cog._add_levies_to_province_army(
            faction=faction,
            province_name=province_name,
            discord_id=discord_id,
            state=state,
            levy_column=unit,
            units_recruited=1,
            target_army_name=target_army_name or None,
        )

        await cog._append_mission_log(character, state)
        fx.apply(updates, character)
        await cog._append_character_log(character, state, **fx.log())
        army_suffix = f" for army **{target_army_name}**" if target_army_name else ""
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** produced {unit_name} in **{province_name}**{army_suffix} (cost: {siege_cost} Mon).",
        )
        updates.append((discord_id, _movement_update(character)))

    # Deduct costs from clan treasury
    clan_updates: list[tuple[str, dict]] = []
    for faction, delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + delta
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_firearm_drill(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army firearm-drill.

    Converts levies in the named army to a unit that uses guns, consuming 1 gun per
    levy converted from the clan's gun stockpile.
    order_meta format: "{army_name};{gun unit};{levy}={count},{levy}={count}..."
    """
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import armies as army_queries
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "firearm_drill")
    clan_gun_delta: dict[str, int] = {}
    gun_units = game().gun_units

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        meta_parts = character.get("order_meta", "").split(";")
        if len(meta_parts) != 3 or meta_parts[1] not in game().gun_units:
            logger.warning(
                "resolve_firearm_drill: %r has malformed order_meta %r, skipping",
                name,
                character.get("order_meta"),
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        army_name, gun_unit, wanted = meta_parts
        requested = {
            levy: int(count)
            for levy, _, count in (part.partition("=") for part in wanted.split(","))
            if count.isdigit() and levy in game().levies and levy not in gun_units
        }

        if not any(requested.values()):
            logger.warning(
                "resolve_firearm_drill: %r all counts zero in order_meta %r, skipping",
                name,
                character.get("order_meta"),
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Find the army in state
        army_row: dict | None = None
        for a in state.armies:
            if a.get("army_name") == army_name and a.get("clan") == faction:
                army_row = a
                break

        if army_row is None:
            logger.warning(
                "resolve_firearm_drill: %r army %r not found for faction %r",
                name,
                army_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Cap each type by army availability
        converted = {
            levy: min(count, int(army_row.get(levy) or 0))
            for levy, count in requested.items()
        }
        total_requested = sum(converted.values())
        if total_requested == 0:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted Firearm Drill on **{army_name}** but it has no matching levies to convert.",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Check gun stockpile; fill in the pack's order if guns are scarce
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        current_guns = int(clan_row.get("gun_stockpile") or 0) if clan_row else 0
        effective_guns = current_guns + clan_gun_delta.get(faction, 0)

        if effective_guns <= 0:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted Firearm Drill on **{army_name}** but the clan has no guns in stockpile.",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        gun_limited = effective_guns < total_requested
        remaining = effective_guns
        for levy in game().levies:
            if levy in converted:
                converted[levy] = min(converted[levy], remaining)
                remaining -= converted[levy]

        total_converted = sum(converted.values())
        clan_gun_delta[faction] = clan_gun_delta.get(faction, 0) - total_converted

        # Update army
        update = {
            levy: int(army_row.get(levy) or 0) - count
            for levy, count in converted.items()
        }
        update[gun_unit] = int(army_row.get(gun_unit) or 0) + total_converted
        update["leader_id"] = discord_id
        await army_queries.update_army(cog.bot.db, army_name, **update)
        army_row.update(update)

        if hasattr(cog, "_drilled_armies"):
            cog._drilled_armies.add(army_name)

        await cog._append_mission_log(character, state)
        fx.apply(updates, character)
        await cog._append_character_log(character, state, **fx.log())

        converted_str = game().unit_list(converted)
        msg = (
            f"**{name}** converted **{converted_str}** → "
            f"**{total_converted} {game().unit_name(gun_unit)}**"
            f" in **{army_name}** (consumed {total_converted} gun(s))."
        )
        if gun_limited:
            msg += " (Some conversions were skipped due to insufficient guns.)"
        await cog._post_to_channel(orders_channel, msg)

        updates.append((discord_id, _movement_update(character)))

    # Deduct guns from clan stockpile
    gun_clan_updates: list[tuple[str, dict]] = []
    for faction, delta in clan_gun_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_guns = int(clan_row.get("gun_stockpile") or 0)
        gun_clan_updates.append((faction, {"gun_stockpile": current_guns + delta}))
        clan_row["gun_stockpile"] = current_guns + delta
    if gun_clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, gun_clan_updates)

    await fx.settle()
    return updates, messages


def _excluded_note(excluded: list[str]) -> str:
    """Bribe message suffix listing the armies left out of the bribe pool, and why."""
    if not excluded:
        return ""
    return "\nNot eligible:\n" + "\n".join(f"- {line}" for line in excluded)


async def resolve_bribe_army(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army bribe-hostile-army (province-wide)."""
    from bot.cogs.resolvers import _movement_update
    from bot.cogs._resolvers_battles import _calculate_army_cs
    from bot.services.queries import armies as army_queries
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "bribe_hostile_army")
    reach = fx.value("range")
    clan_mon_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        # Parse order_meta: "{province};{bribe_amount}"
        meta = character.get("order_meta") or ""
        parts = meta.split(";", 1)
        if len(parts) != 2:
            updates.append((discord_id, _movement_update(character)))
            continue
        province = parts[0]
        try:
            bribe_amount = int(parts[1])
        except ValueError:
            updates.append((discord_id, _movement_update(character)))
            continue

        # Step 2: tech check
        know = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not game().tech(know, "bribe_army"):
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to bribe armies in **{province}** — FAILED: "
                f"Bribe Hostile Army requires {game().requirement_gap(know, 'bribe_army')}. "
                f"No Mon spent.",
            )
            await cog._append_mission_log(character, state)
            fx.apply(updates, character, only=("authority",))
            updates.append((discord_id, _movement_update(character)))
            continue

        # Step 3: Collect eligible hostile armies in the province.
        # Excluded: own faction armies, and led armies of a clan with bribe_immunity.
        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province), None
        )

        eligible: list[dict] = []
        # Human-readable reasons for each hostile army left out of the bribe pool.
        excluded: list[str] = []
        for a in state.armies:
            if a.get("location") != province:
                continue
            if a.get("clan") == faction:
                continue
            army_clan = a.get("clan", "")
            leader_id = (a.get("leader_id") or "").strip()
            if leader_id:
                target_know = next(
                    (k for k in state.knowledge if k.get("clan") == army_clan), None
                )
                if game().tech(target_know, "bribe_immunity"):
                    excluded.append(
                        f"**{a.get('army_name')}** ({army_clan}) — immune: led army "
                        f"of a {game().requirement('bribe_immunity')}+ clan"
                    )
                    continue
            eligible.append(a)

        # Step 5: Mon always spent
        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - bribe_amount

        await cog._append_mission_log(character, state)

        # Collect distinct target clans from eligible armies (for notifications)
        target_clans = list(
            dict.fromkeys(
                a.get("clan", "")
                for a in eligible
                if a.get("clan") and a.get("clan") != faction
            )
        )

        # Proximity check: target province must be near a controlled province or friendly army
        controlled_provinces = {
            p.get("province_name", "")
            for p in state.provinces
            if p.get("controlled_by", "") == faction
        }
        friendly_army_provinces = {
            a.get("location", "") for a in state.armies if a.get("clan", "") == faction
        }
        anchor_provinces = controlled_provinces | friendly_army_provinces
        in_range_provinces = set(anchor_provinces)
        frontier = set(anchor_provinces)
        for _ in range(reach):
            next_frontier: set[str] = set()
            for anchor in frontier:
                for edge in state.province_connections:
                    a, b = edge.get("province_a"), edge.get("province_b")
                    if a == anchor and b:
                        next_frontier.add(b)
                    elif b == anchor and a:
                        next_frontier.add(a)
            next_frontier -= in_range_provinces
            in_range_provinces |= next_frontier
            frontier = next_frontier
        in_range = province in in_range_provinces
        if not in_range:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to bribe armies in **{province}** — OUT OF RANGE. "
                f"Must be within {reach} province(s) of a controlled province or friendly army. {bribe_amount} Mon spent.",
            )
            fx.apply(updates, character, only=("authority",))
            updates.append((discord_id, _movement_update(character)))
            continue

        # A Fortress protects only the armies of the clan holding it (the province's
        # controller) — never the armies besieging it. Mon is still spent.
        # Exception: Pariah clans bypass fortress protection entirely.
        has_fortress = any(
            f.get("province_name", "") == province
            and int(f.get("fortress_level") or 0) >= 1
            for f in state.fortress_status
        )
        fortress_holder = (province_row or {}).get("controlled_by", "")
        if has_fortress and fortress_holder and fortress_holder != faction:
            from bot.cogs.resolvers import _reputation_tier as _rep_tier

            bribing_clan_row = next(
                (c for c in state.clans if c.get("clan_name") == faction), None
            )
            bribing_rep = int((bribing_clan_row or {}).get("reputation_score") or 0)
            bribing_is_pariah = _rep_tier(bribing_rep) == "pariah"

            protected = [a for a in eligible if a.get("clan") == fortress_holder]
            if protected and not bribing_is_pariah:
                eligible = [a for a in eligible if a.get("clan") != fortress_holder]
                excluded.extend(
                    f"**{a.get('army_name')}** ({fortress_holder}) — protected by "
                    f"{fortress_holder}'s Fortress"
                    for a in protected
                )
                holder_ch = cog._get_named_channel(f"{fortress_holder.lower()}_orders")
                await cog._post_to_channel(
                    holder_ch,
                    f"An enemy bribe attempt on your armies in **{province}** was thwarted by the Fortress.",
                )
                if not eligible:
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{name}** attempted to bribe armies in **{province}** — BLOCKED by a Fortress: "
                        f"every hostile army there belongs to the clan holding the Fortress. "
                        f"{bribe_amount} Mon spent.{_excluded_note(excluded)}",
                    )
                    fx.apply(updates, character, only=("authority",))
                    updates.append((discord_id, _movement_update(character)))
                    continue
                target_clans = [c for c in target_clans if c != fortress_holder]

        # Court in the province blocks the bribe (Mon still spent)
        has_court = province_row and any(
            game().is_building(province_row.get(slot), "seat")
            for slot in (
                "building_slot_1",
                "building_slot_2",
                "building_slot_3",
                "building_slot_4",
                "building_slot_5",
            )
        )
        if has_court:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to bribe armies in **{province}** — BLOCKED by a Court: "
                f"armies in a province with a Court cannot be bribed. {bribe_amount} Mon spent.",
            )
            for target_clan in target_clans:
                target_ch = cog._get_named_channel(f"{target_clan.lower()}_orders")
                await cog._post_to_channel(
                    target_ch,
                    f"An enemy bribe attempt on your armies in **{province}** was thwarted by your Court.",
                )
            fx.apply(updates, character, only=("authority",))
            updates.append((discord_id, _movement_update(character)))
            continue

        # Sum CS of eligible armies (base unit CS only, no leader CS bonus).
        total_cs = sum(
            _calculate_army_cs(
                {**a, "leader_id": ""}, "", state.roster, state.knowledge
            )
            for a in eligible
        )

        if not eligible:
            await cog._post_to_channel(
                orders_channel,
                (
                    (
                        f"**{name}** attempted to bribe armies in **{province}** — FAILED: "
                        f"every hostile army there is immune. {bribe_amount} Mon spent."
                        f"{_excluded_note(excluded)}"
                    )
                    if excluded
                    else (
                        f"**{name}** attempted to bribe armies in **{province}** — FAILED: "
                        f"no hostile armies were in the province at resolution. "
                        f"{bribe_amount} Mon spent."
                    )
                ),
            )
        elif bribe_amount > total_cs:
            # Success: flip all eligible armies
            umpire = cog._get_named_channel("umpire")
            flipped_summary = ", ".join(
                f"**{a['army_name']}** ({a['clan']})" for a in eligible
            )
            # Group flipped armies by original clan for target notifications
            flipped_by_clan: dict[str, list[str]] = {}
            for a in eligible:
                orig_clan = a["clan"]
                flipped_by_clan.setdefault(orig_clan, []).append(
                    f"**{a['army_name']}**"
                )
                await army_queries.update_army(
                    cog.bot.db, a["army_name"], clan=faction, leader_id=""
                )
                a["clan"] = faction
                a["leader_id"] = ""
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** bribed hostile armies in **{province}** — SUCCESS. "
                f"Armies captured: {flipped_summary}. Cost: {bribe_amount} Mon."
                f"{_excluded_note(excluded)}",
            )
            await cog._post_to_channel(
                umpire,
                f"BRIBE: **{name}** ({faction}) captured armies in **{province}** "
                f"({flipped_summary}) with a bid of {bribe_amount} Mon (total CS was {total_cs}).",
            )
            fx.apply(
                updates,
                character,
                reason="Bribed enemy armies",
                only=("reputation", "knowledge", "mon"),
            )
            for orig_clan, army_names in flipped_by_clan.items():
                target_ch = cog._get_named_channel(f"{orig_clan.lower()}_orders")
                armies_str = ", ".join(army_names)
                await cog._post_to_channel(
                    target_ch,
                    f"Your armies in **{province}** have been bribed by **{faction}** and have defected: {armies_str}.",
                )
        else:
            # Failure: bid did not exceed total CS
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to bribe armies in **{province}** — FAILED. "
                f"Bid of {bribe_amount} Mon did not exceed the eligible armies' total strength ({total_cs} CS). "
                f"Mon still spent.{_excluded_note(excluded)}",
            )
            for target_clan in target_clans:
                target_ch = cog._get_named_channel(f"{target_clan.lower()}_orders")
                await cog._post_to_channel(
                    target_ch,
                    f"An enemy bribe attempt on your armies in **{province}** failed.",
                )

        fx.apply(updates, character, only=("authority",))
        updates.append((discord_id, _movement_update(character)))

    # Apply Mon deltas to clan treasuries
    clan_updates: list[tuple[str, dict]] = []
    for cln, delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == cln), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + delta
        clan_updates.append((cln, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_sally_out(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army sally-out: convert a besieged garrison into a field army."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import armies as army_queries
    from bot.services.queries import provinces as prov_queries
    from bot.services.namegen import generate_name

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "sally_out")

    for character in characters:
        discord_id = character.get("discord_id", "")
        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
        umpire_channel = cog._get_named_channel("umpire")

        fortress_row = next(
            (
                f
                for f in state.fortress_status
                if f.get("province_name") == province_name
            ),
            None,
        )

        if not fortress_row or fortress_row.get("siege_status") != "Besieged":
            logger.warning(
                "resolve_sally_out: %r at %r — fortress not besieged, skipping",
                name,
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        garrison_total = game().unit_total(fortress_row, game().fighters)
        if garrison_total == 0:
            logger.warning(
                "resolve_sally_out: %r at %r — garrison is empty, skipping",
                name,
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        army_name = generate_name()
        army_data: dict = {
            "army_name": army_name,
            "clan": faction,
            "location": province_name,
            "leader_id": discord_id,
            **{col: int(fortress_row.get(col) or 0) for col in game().fighters},
        }
        await army_queries.create_army(cog.bot.db, army_data)
        state.armies.append(army_data)

        fortress_clear = dict.fromkeys(game().fighters, 0)
        fortress_clear["siege_status"] = ""
        await prov_queries.update_fortress(cog.bot.db, province_name, **fortress_clear)
        fortress_row.update(fortress_clear)

        await prov_queries.update_province(
            cog.bot.db, province_name, fortress_no_retreat=True
        )
        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if province_row is not None:
            province_row["fortress_no_retreat"] = True

        msg = (
            f"**Sally Out** — **{name}** ({faction}) led the garrison at **{province_name}** "
            f"out of the fortress. **{army_name}** formed ({garrison_total} units). "
            f"The fortress is abandoned; retreat is not possible."
        )
        await cog._post_to_channel(orders_channel, msg)
        await cog._post_to_channel(umpire_channel, msg)
        messages.append(msg)
        fx.apply(updates, character)

        await cog._append_mission_log(character, state)
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


def _army_total(army_row: dict) -> int:
    return game().unit_total(army_row, game().units)


def _are_mutual_allies(faction_a: str, faction_b: str, diplo_grid: list[dict]) -> bool:
    """Return True only if BOTH clans have declared each other as allies."""
    row_a = next((r for r in diplo_grid if r.get("Clan") == faction_a), None)
    row_b = next((r for r in diplo_grid if r.get("Clan") == faction_b), None)
    return bool(
        (row_a and row_a.get(faction_b, "")) and (row_b and row_b.get(faction_a, ""))
    )


def _strictly_allied(
    faction_a: str, faction_b: str, clan_relations: list[dict]
) -> bool:
    """True only for an 'allied' relation — unlike diplo_grid, excludes defensive pacts."""
    return any(
        r.get("state") == "allied"
        and {r.get("clan_a"), r.get("clan_b")} == {faction_a, faction_b}
        for r in clan_relations
    )


def _hops_from_origin(
    get_adjacent, origin: str, friendly: set[str], max_hops: int
) -> dict[str, int]:
    """BFS hop-count map from origin, mirroring reachable_provinces' hop rules.

    Hops beyond combat.move_range go through friendly territory only.
    """
    base_hops = game().combat["move_range"]
    hops: dict[str, int] = {origin: 0}
    frontier = {origin}
    for hop in range(1, max_hops + 1):
        requires_friendly = hop > base_hops
        next_frontier: set[str] = set()
        for prov in frontier:
            if requires_friendly and prov not in friendly:
                continue
            for neighbor in get_adjacent(prov):
                if neighbor in hops:
                    continue
                if requires_friendly and neighbor not in friendly:
                    continue
                next_frontier.add(neighbor)
        for n in next_frontier:
            hops[n] = hop
        frontier = next_frontier
    return hops


def _crossing_previous_location(
    origin: str,
    target: str,
    connections: list[dict],
    get_adjacent,
    friendly: set[str],
    max_hops: int,
) -> str:
    """Return the province to treat as the "previous location" for river/sea
    crossing penalty purposes.

    Base movement lets an army cross several provinces
    in a single order, but only the final hop into the target province should
    incur a crossing penalty. Since only the order's origin and final target
    are recorded, multi-hop moves reconstruct the last hop here: if any
    reachable neighbor of the target connects in without a crossing, that
    route is assumed (benefit of the doubt — no penalty). Only when every
    reachable route into the target requires a crossing is the least severe
    crossing type applied.
    """
    from bot.cogs._resolvers_battles import _get_river_mod

    if origin == target:
        return origin

    hops = _hops_from_origin(get_adjacent, origin, friendly, max_hops)
    target_hop = hops.get(target)
    if target_hop is None or target_hop <= 1:
        # Direct adjacency (or unreachable, which shouldn't happen for a
        # validated order) — existing origin→target edge lookup applies.
        return origin

    candidates = [n for n in get_adjacent(target) if hops.get(n) == target_hop - 1]
    if not candidates:
        return origin

    non_crossing = [
        n for n in candidates if _get_river_mod(n, target, connections) == 0
    ]
    if non_crossing:
        return non_crossing[0]

    return min(candidates, key=lambda n: abs(_get_river_mod(n, target, connections)))


def _legal_paths(
    get_adjacent, origin: str, target: str, friendly: set[str], max_hops: int
):
    """Yield every legal route origin→target (same hop rules as
    reachable_provinces), as province lists including both ends, in
    alphabetical depth-first order."""
    base_hops = game().combat["move_range"]

    def walk(path: list[str]):
        prov = path[-1]
        hop = len(path)
        if hop > max_hops:
            return
        requires_friendly = hop > base_hops
        if requires_friendly and prov not in friendly:
            return
        for neighbor in sorted(get_adjacent(prov)):
            if neighbor in path:
                continue
            if requires_friendly and neighbor not in friendly:
                continue
            if neighbor == target:
                yield path + [neighbor]
                continue
            yield from walk(path + [neighbor])

    if origin != target:
        yield from walk([origin])


def _passage_stop(
    get_adjacent,
    origin: str,
    target: str,
    friendly: set[str],
    max_hops: int,
    hostile: set[str],
) -> str | None:
    """Return the province where a multi-hop move is halted by hostile armies,
    or None if the army may complete its move.

    Hostile-army provinces may be entered but not passed through. Every legal
    route (same hop rules as reachable_provinces) is considered: if any route
    reaches the target without passing through a hostile province, the move
    completes. Otherwise the army stops at the earliest hostile province on
    any route (alphabetical tiebreak). If no legal route exists at all, None.
    """
    stops: list[tuple[int, str]] = []
    for path in _legal_paths(get_adjacent, origin, target, friendly, max_hops):
        blocker = next((p for p in path[1:-1] if p in hostile), None)
        if blocker is None:
            return None
        stops.append((path.index(blocker), blocker))
    return min(stops)[1] if stops else None


def _movement_route(
    get_adjacent,
    origin: str,
    target: str,
    friendly: set[str],
    max_hops: int,
    hostile: set[str],
) -> list[str]:
    """The concrete route an army marches, one province per step: the shortest
    legal route whose intermediate provinces hold no hostile army
    (alphabetical tiebreak). Falls back to a direct step if none exists."""
    if origin == target:
        return [origin]
    best: list[str] | None = None
    for path in _legal_paths(get_adjacent, origin, target, friendly, max_hops):
        if any(p in hostile for p in path[1:-1]):
            continue
        if best is None or len(path) < len(best):
            best = path
    return best or [origin, target]


async def _crossing_loser(cog: "ResolversCog", a: dict, b: dict, edge: str) -> dict:
    """Two hostile armies meet head-on along a border: the larger army (by total
    units) wins, then the one with more breaks_ties units, then a coin flip.
    Returns the loser."""
    army_a, army_b = a["army_row"], b["army_row"]
    total_a, total_b = _army_total(army_a), _army_total(army_b)
    if total_a != total_b:
        return b if total_a > total_b else a
    fast_a, fast_b = game().ties_broken_by(army_a), game().ties_broken_by(army_b)
    if fast_a != fast_b:
        return b if fast_a > fast_b else a
    winner, loser = (a, b) if random.random() < 0.5 else (b, a)
    await cog._post_to_channel(
        cog._get_named_channel("umpire"),
        f"🎲 **Army Move — Coin Flip** |"
        f" **{winner['army_name']}** ({winner['faction']})"
        f" vs **{loser['army_name']}** ({loser['faction']})"
        f" crossing **{edge}**"
        f" | **{loser['army_name']}** blocked",
    )
    return loser


async def _resolve_path_conflicts(
    cog: "ResolversCog", pending: list[dict], diplo_grid: list[dict]
) -> None:
    """Simulate all moves simultaneously, one province per step, so hostile
    armies cannot pass through each other.

    - Two hostile armies crossing the same border in opposite directions on
      the same step: the loser of _crossing_loser stops short, the winner
      enters the loser's province, and both halt there.
    - Two hostile armies in the same province on the same step (either still
      marching): both halt there.

    Truncates each move's ``route`` in place; mutual allies never conflict.
    """
    n = len(pending)
    routes = [m["route"] for m in pending]

    def pos(i: int, t: int) -> str:
        r = routes[i]
        return r[min(t, len(r) - 1)]

    hostile_pairs = [
        (i, j)
        for i in range(n)
        for j in range(i + 1, n)
        if pending[i]["faction"] != pending[j]["faction"]
        and not _are_mutual_allies(
            pending[i]["faction"], pending[j]["faction"], diplo_grid
        )
    ]
    max_t = max((len(r) for r in routes), default=1) - 1
    for t in range(max_t):
        changed = True
        while changed:
            changed = False
            for i, j in hostile_pairs:
                a0, a1, b0, b1 = pos(i, t), pos(i, t + 1), pos(j, t), pos(j, t + 1)
                if a0 != a1 and a0 == b1 and b0 == a1:
                    loser = await _crossing_loser(
                        cog, pending[i], pending[j], f"{a0}** ↔ **{b0}"
                    )
                    k = i if loser is pending[i] else j
                    routes[k] = routes[k][: t + 1]
                    changed = True
                elif a1 == b1:
                    for k in (i, j):
                        if len(routes[k]) > t + 2:
                            routes[k] = routes[k][: t + 2]
                            changed = True
    for move, route in zip(pending, routes):
        move["route"] = route


def _hostile_army_locations(
    state: "GameState", army_row: dict, faction: str
) -> set[str]:
    """Start-of-resolution provinces holding a non-mutual-ally army."""
    return {
        a.get("location", "")
        for a in state.armies
        if a is not army_row
        and a.get("clan") != faction
        and not _are_mutual_allies(faction, a.get("clan", ""), state.diplo_grid)
    }


def _end_beside_army(character: dict, army_row: dict | None) -> dict:
    """Clear a lead-army order whose army didn't march.

    The character goes on to the ordered province alone, unless the pack makes
    characters travel by order: then they stay with the army.
    """
    from bot.cogs.resolvers import _movement_update

    update = _movement_update(character)
    if game().require_presence:
        stay = army_row.get("location") if army_row else None
        update["current_location"] = stay or character.get("current_location", "")
    return update


async def resolve_move_army(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army lead-army (stored mission name: move_army).

    order_meta = army name; character Location = target province.
    Crossing-path conflict: larger army wins, then breaks_ties units, then coin flip.
    Blocked armies stay at origin; winners have their army Location updated.
    """
    from bot.cogs.resolvers import _movement_update
    from bot.cogs._resolvers_battles import _are_cooperating
    from bot.services.queries import armies as army_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "lead_army")
    army_updates: list[tuple[str, dict]] = []

    # Winter: armies cannot move
    if state.winter:
        for character in characters:
            char_id = character.get("discord_id", "")
            if not char_id:
                continue
            name = character.get("character_name", "Unknown")
            faction = character.get("faction", "")
            orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
            army_name = character.get("order_meta", "")
            army_row = next(
                (
                    a
                    for a in state.armies
                    if a.get("army_name") == army_name and a.get("clan") == faction
                ),
                None,
            )
            update = _end_beside_army(character, army_row)
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** completed a mission in **{update['current_location'] or 'Unknown'}**.",
            )
            await cog._append_mission_log(character, state)
            updates.append((char_id, update))
            # Still assign as leader even though the move is canceled
            if army_row is not None:
                army_row["leader_id"] = char_id
                army_updates.append((army_name, {"leader_id": char_id}))
        if army_updates:
            await army_queries.update_armies_bulk(cog.bot.db, army_updates)
        return updates, messages

    # ---------------------------------------------------------------------------
    # Pre-pass: resolve each character → pending move entry
    # ---------------------------------------------------------------------------
    pending: list[dict] = []
    armies_in_pending: set[str] = (
        set()
    )  # guard against two characters leading the same army

    _faction_movement_ctx: dict[str, tuple] = {}

    def _movement_ctx(faction: str) -> tuple:
        """Per-faction (get_adjacent, friendly, max_hops) for crossing-penalty lookup."""
        cached = _faction_movement_ctx.get(faction)
        if cached is not None:
            return cached
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        max_hops = game().move_range(k_row)
        cross_mountains = game().tech(k_row, "cross_mountains")

        def get_adjacent(prov: str) -> set[str]:
            adj = set()
            for edge in state.province_connections:
                a, b = edge.get("province_a"), edge.get("province_b")
                if edge.get("mountain", False) and not cross_mountains:
                    continue
                if a == prov:
                    adj.add(b)
                elif b == prov:
                    adj.add(a)
            return adj

        friendly = {
            p.get("province_name")
            for p in state.provinces
            if p.get("controlled_by") == faction
            or _are_mutual_allies(faction, p.get("controlled_by", ""), state.diplo_grid)
        }
        ctx = (get_adjacent, friendly, max_hops)
        _faction_movement_ctx[faction] = ctx
        return ctx

    for character in characters:
        char_id = character.get("discord_id", "")
        if not char_id:
            continue

        name = character.get("character_name", "Unknown")
        army_name = character.get("order_meta", "")
        target = character.get("location", "")
        faction = character.get("faction", "")

        army_row: dict | None = None
        for a in state.armies:
            if a.get("army_name") == army_name and a.get("clan") == faction:
                army_row = a
                break

        if army_row is None:
            # Distinguish: army exists under a different clan (captured) vs. truly gone
            captured = next(
                (a for a in state.armies if a.get("army_name") == army_name), None
            )
            if captured is not None:
                # Army exists under a different clan — it was captured mid-resolution
                army_current_location = captured.get("location", "")
                orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** completed a mission in **{character.get('location', 'Unknown')}**.",
                )
                await cog._append_mission_log(character, state)
                updates.append(
                    (
                        char_id,
                        {
                            "current_location": army_current_location,
                            "location": "",
                            "mission": "",
                            "order_meta": "",
                        },
                    )
                )
            else:
                logger.warning(
                    "resolve_move_army: %r army %r not found for faction %r",
                    name,
                    army_name,
                    faction,
                )
                await cog._append_mission_log(character, state)
                updates.append((char_id, _end_beside_army(character, None)))
            continue

        # Passage check: hostile armies may be engaged but not marched past.
        # If every legal route runs through a hostile-army province, the move
        # stops in the first such province (where the battle will be fought).
        # Done before siege-lock/pinning so those rules judge the halt province.
        halted_from = ""
        if target != army_row.get("location", ""):
            hostile = _hostile_army_locations(state, army_row, faction)
            get_adjacent, friendly, max_hops = _movement_ctx(faction)
            stop = _passage_stop(
                get_adjacent,
                army_row.get("location", ""),
                target,
                friendly,
                max_hops,
                hostile,
            )
            if stop is not None:
                halted_from, target = target, stop

        # Siege-lock: if the army is currently besieging a fortress, it may only move
        # to a province controlled by its clan or an ally (defensive-pact partners
        # do not count). Hold-position (target == origin) bypasses this.
        if target != army_row.get("location", ""):
            fortress_row = next(
                (
                    f
                    for f in state.fortress_status
                    if f.get("province_name") == army_row.get("location", "")
                ),
                None,
            )
            if fortress_row and fortress_row.get("siege_status") == "Besieged":
                target_province = next(
                    (p for p in state.provinces if p.get("province_name") == target),
                    None,
                )
                target_controlled_by = (target_province or {}).get("controlled_by", "")
                if target_controlled_by != faction and not _strictly_allied(
                    faction, target_controlled_by, state.clan_relations
                ):
                    await cog._append_mission_log(character, state)
                    orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{name}**'s army **{army_name}** is locked in a siege at **{army_row.get('location', '')}** "
                        f"and cannot move to **{target}**.",
                    )
                    army_row["leader_id"] = char_id
                    army_updates.append((army_name, {"leader_id": char_id}))
                    updates.append(
                        (
                            char_id,
                            {
                                "current_location": army_row.get("location", ""),
                                "location": "",
                                "mission": "",
                                "order_meta": "",
                            },
                        )
                    )
                    continue

        if army_name in armies_in_pending:
            orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
            update = _end_beside_army(character, army_row)
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** completed a mission in **{update['current_location'] or 'Unknown'}**.",
            )
            await cog._append_mission_log(character, state)
            updates.append((char_id, update))
            continue

        drilled = getattr(cog, "_drilled_armies", set())
        if army_name in drilled:
            orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
            await cog._post_to_channel(
                orders_channel,
                f"**{name}**'s army **{army_name}** was drilled this turn and cannot move.",
            )
            await cog._append_mission_log(character, state)
            army_row["leader_id"] = char_id
            army_updates.append((army_name, {"leader_id": char_id}))
            updates.append(
                (
                    char_id,
                    {
                        "current_location": army_row.get("location", ""),
                        "location": "",
                        "mission": "",
                        "order_meta": "",
                    },
                )
            )
            continue

        # Pinning check: an army cannot move to non-own-controlled territory if
        # its origin province has hostile forces (non-allied enemy armies present)
        # or is a province not controlled by the faction that has a fortress.
        # Moving to own-controlled or mutual-ally-controlled territory is always permitted.
        if target != army_row.get("location", ""):
            target_prov = next(
                (p for p in state.provinces if p.get("province_name") == target),
                None,
            )
            target_controller = (target_prov or {}).get("controlled_by", "")
            target_is_controlled = target_controller == faction or (
                target_controller
                and _are_mutual_allies(faction, target_controller, state.diplo_grid)
            )

            if not target_is_controlled:
                origin = army_row.get("location", "")
                origin_prov = next(
                    (p for p in state.provinces if p.get("province_name") == origin),
                    None,
                )
                origin_controller = (origin_prov or {}).get("controlled_by", "")
                origin_is_hostile = (
                    origin_controller != faction
                    and not _are_mutual_allies(
                        faction, origin_controller, state.diplo_grid
                    )
                )

                other_armies_at_origin = [
                    a
                    for a in state.armies
                    if a is not army_row and a.get("location") == origin
                ]
                has_hostile_army = any(
                    a.get("clan") != faction
                    and not _are_mutual_allies(
                        faction, a.get("clan", ""), state.diplo_grid
                    )
                    for a in other_armies_at_origin
                )
                origin_fortress = next(
                    (
                        f
                        for f in state.fortress_status
                        if f.get("province_name") == origin
                    ),
                    None,
                )
                fortress_pins = (
                    origin_is_hostile
                    and origin_fortress is not None
                    and int(origin_fortress.get("fortress_level") or 0) >= 1
                )

                if has_hostile_army or fortress_pins:
                    orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{name}**'s army **{army_name}** is pinned in **{origin}** "
                        f"by hostile forces and cannot move to **{target}**.",
                    )
                    await cog._append_mission_log(character, state)
                    army_row["leader_id"] = char_id
                    army_updates.append((army_name, {"leader_id": char_id}))
                    updates.append(
                        (
                            char_id,
                            {
                                "current_location": origin,
                                "location": "",
                                "mission": "",
                                "order_meta": "",
                            },
                        )
                    )
                    continue

        origin = army_row.get("location", "")
        get_adjacent, friendly, max_hops = _movement_ctx(faction)
        armies_in_pending.add(army_name)
        pending.append(
            {
                "army_name": army_name,
                "origin": origin,
                "target": target,
                "ordered_target": halted_from or target,
                "route": _movement_route(
                    get_adjacent,
                    origin,
                    target,
                    friendly,
                    max_hops,
                    _hostile_army_locations(state, army_row, faction),
                ),
                "faction": faction,
                "army_row": army_row,
                "character": character,
                "char_id": char_id,
            }
        )

    # ---------------------------------------------------------------------------
    # Simultaneous movement: hostile armies cannot pass through each other
    # ---------------------------------------------------------------------------
    await _resolve_path_conflicts(cog, pending, state.diplo_grid)
    blocked: set[int] = set()  # indices into pending
    for idx, move in enumerate(pending):
        move["target"] = move["route"][-1]
        if move["target"] == move["origin"] != move["ordered_target"]:
            blocked.add(idx)

    # ---------------------------------------------------------------------------
    # Apply moves / blocks
    # ---------------------------------------------------------------------------
    for idx, move in enumerate(pending):
        character = move["character"]
        char_id = move["char_id"]
        faction = move["faction"]
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
        name = character.get("character_name", "Unknown")
        army_row = move["army_row"]
        army_name = move["army_name"]

        if idx in blocked:
            # Character stays at origin with the army; still assign as leader
            army_row["leader_id"] = char_id
            army_updates.append((army_name, {"leader_id": char_id}))
            updates.append(
                (
                    char_id,
                    {
                        "current_location": move["origin"],
                        "location": "",
                        "mission": "",
                        "order_meta": "",
                    },
                )
            )
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** completed a mission in **{move['origin']}**.",
            )
            await cog._append_mission_log(character, state)
        else:
            is_hold = move["origin"] == move["target"]
            if move["target"] != move["ordered_target"]:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}**'s army **{army_name}** was halted in **{move['target']}** "
                    f"by hostile forces on the way to **{move['ordered_target']}**.",
                )
                character["location"] = move["target"]
            # Update leader_id so battle resolver sees the correct leader for CS calculation
            army_row["leader_id"] = char_id
            if not is_hold:
                # Army Location updated; clear Retreated flag (moving counts as recovering)
                move_update: dict = {"location": move["target"], "leader_id": char_id}
                if army_row.get("retreated"):
                    move_update["retreated"] = False
                army_updates.append((army_name, move_update))
                # Record previous location for battle retreat routing
                if hasattr(cog, "_army_previous_locations"):
                    cog._army_previous_locations[army_name] = move["origin"]
                if hasattr(cog, "_army_crossing_origins"):
                    get_adjacent, friendly, max_hops = _movement_ctx(faction)
                    cog._army_crossing_origins[army_name] = _crossing_previous_location(
                        move["origin"],
                        move["target"],
                        state.province_connections,
                        get_adjacent,
                        friendly,
                        max_hops,
                    )
            else:
                army_updates.append((army_name, {"leader_id": char_id}))

            fx.apply(updates, character)
            updates.append((char_id, _movement_update(character)))

            if is_hold:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** held position at **{move['origin']}** with army **{army_name}**.",
                )
            else:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** led army **{army_name}** from **{move['origin']}** "
                    f"to **{move['target']}**.",
                )

            await cog._append_mission_log(character, state)

    if army_updates:
        await army_queries.update_armies_bulk(cog.bot.db, army_updates)

    # ---------------------------------------------------------------------------
    # Shogun aggression → war opportunity: granted when the shogun faction moves
    # into territory that is owned, controlled, or occupied by another faction
    # that has not cooperated with the shogun (no mutual alliance).
    # ---------------------------------------------------------------------------

    if state.shogun_clan:
        shogun_clan = state.shogun_clan
        opportunity_granted: set[str] = set()

        # Precompute province control
        province_control = {
            p.get("province_name"): p.get("controlled_by") for p in state.provinces
        }

        # -----------------------------------------------------------------------
        # Case A: Shogun enters non-cooperating controlled territory
        # -----------------------------------------------------------------------
        victims: set[str] = set()
        for idx, move in enumerate(pending):
            if move["faction"] != shogun_clan:
                continue
            if idx in blocked:
                continue

            origin = move["origin"]
            target = move["target"]

            # Ignore holds
            if target == origin:
                continue

            controller = province_control.get(target)

            # Must be controlled by someone else and not cooperating
            if controller and controller != shogun_clan:
                if not _are_cooperating(
                    shogun_clan,
                    controller,
                    state.diplo_grid,
                ):
                    victims.add(controller)

            # Any non-cooperating factions with armies in the territory also count
            for army in state.armies:
                army_faction = army.get("clan", "")
                if army.get("location") == target and army_faction != shogun_clan:
                    if not _are_cooperating(
                        shogun_clan,
                        army_faction,
                        state.diplo_grid,
                    ):
                        victims.add(army_faction)

        for victim in victims:
            if victim in opportunity_granted:
                continue
            opportunity_granted.add(victim)
            await _create_shogun_aggression_opportunity(cog, state, victim)

        # Passive check: Shogun armies present in non-cooperating territory
        for province in state.provinces:
            controlling_clan = province["controlled_by"]
            if controlling_clan == state.shogun_clan:
                continue

            shogun_armies_in_province = [
                a
                for a in state.armies
                if a["clan"] == state.shogun_clan
                and a["location"] == province["province_name"]
            ]
            if not shogun_armies_in_province:
                continue

            if _are_cooperating(
                shogun_clan,
                controlling_clan,
                state.diplo_grid,
            ):
                continue

            if controlling_clan in opportunity_granted:
                continue
            opportunity_granted.add(controlling_clan)
            await _create_shogun_aggression_opportunity(cog, state, controlling_clan)

    await fx.settle()
    return updates, messages


async def resolve_assault(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /army assault-management: set assault flag and siege weapon orders."""
    from bot.cogs.resolvers import _movement_update
    from bot.cogs._resolvers_battles import _army_unit_total
    from bot.services.queries import armies as army_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "assault_management")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
        province = character.get("location", "")

        meta = character.get("order_meta", "")
        parts = meta.split(";", 2)
        if len(parts) < 3:
            updates.append((discord_id, _movement_update(character)))
            continue

        army_name, assault_str, siege_weapons_str = parts
        assault = assault_str.strip().lower() == "true"
        try:
            siege_weapon_count = int(siege_weapons_str.strip())
        except ValueError:
            siege_weapon_count = 0

        army_row = next(
            (a for a in state.armies if a.get("army_name") == army_name), None
        )
        if not army_row:
            updates.append((discord_id, _movement_update(character)))
            continue

        fortress_here = next(
            (f for f in state.fortress_status if f.get("province_name") == province),
            None,
        )
        if not fortress_here or fortress_here.get("siege_status") != "Besieged":
            updates.append((discord_id, _movement_update(character)))
            continue

        if (
            assault
            and hasattr(cog, "_assaulting_armies")
            and _army_unit_total(army_row) > 0
        ):
            cog._assaulting_armies.add(army_name)

        if siege_weapon_count > 0 and hasattr(cog, "_siege_weapon_orders"):
            actual = game().unit_total(army_row, game().siege_units)
            capped = min(siege_weapon_count, actual)
            if capped > 0:
                cog._siege_weapon_orders[province] = (
                    cog._siege_weapon_orders.get(province, 0) + capped
                )

        army_row["leader_id"] = discord_id
        await army_queries.update_army(cog.bot.db, army_name, leader_id=discord_id)

        fx.apply(updates, character)
        updates.append((discord_id, _movement_update(character)))

        action = "assaulting" if assault else "maintaining siege at"
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** is {action} **{province}** with army **{army_name}**.",
        )
        await cog._append_mission_log(character, state)

    await fx.settle()
    return updates, messages
