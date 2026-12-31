from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from bot.cogs._order_effects import OrderEffects
from bot.game import game
from bot.game.orders import signed
from bot.cogs._jail import REVIVE_META_PREFIX
from bot.services.namegen import generate_name

if TYPE_CHECKING:
    from bot.cogs.resolvers import GameState, ResolversCog

logger = logging.getLogger(__name__)


_DOMESTIC_BONUS: dict = {"mon": 0, "knowledge": 0, "rep": 0, "guns_allowed": False}


def _trade_target_bonuses(trade_target: str) -> dict:
    """Return the bonus dict for a given trade target string."""
    return _DOMESTIC_BONUS | game().trade_partners.get(trade_target, {})


def _compute_shogun_tribute(
    earned: dict[str, int],
    shogun_clan: str,
    clan_relations: list[dict],
) -> tuple[int, list[str]]:
    """Compute tribute owed to the Shogun from eligible trade Mon.

    earned: {faction: mon_earned_this_turn} — caller must exclude Mon from trades
            targeting the Shogun before passing this dict.
    Returns (tribute_amount, list_of_paying_factions).
    """
    if not shogun_clan:
        return 0, []

    shogun_allies: set[str] = set()
    for r in clan_relations:
        if r.get("state") not in ("allied", "defensive_pact"):
            continue
        a, b = r.get("clan_a", ""), r.get("clan_b", "")
        if a == shogun_clan:
            shogun_allies.add(b)
        elif b == shogun_clan:
            shogun_allies.add(a)

    at_war_with_shogun_network: set[str] = set()
    for r in clan_relations:
        if r.get("state") != "at_war":
            continue
        a, b = r.get("clan_a", ""), r.get("clan_b", "")
        relevant = {shogun_clan} | shogun_allies
        if a in relevant:
            at_war_with_shogun_network.add(b)
        elif b in relevant:
            at_war_with_shogun_network.add(a)

    pool = 0
    payers: list[str] = []
    for faction, mon in earned.items():
        if faction == shogun_clan:
            continue
        if faction in at_war_with_shogun_network:
            continue
        pool += mon
        payers.append(faction)

    tribute = pool * game().order("lead_trade_mission", "tribute_percent") // 100
    return tribute, payers


def _knowledge_row(state: "GameState", faction: str) -> dict | None:
    return next((k for k in state.knowledge if k.get("clan") == faction), None)


async def resolve_tax_province(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ tax-province."""
    from bot.cogs.resolvers import _movement_update, _season_for_turn
    from bot.services.queries import provinces as prov_queries
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "tax_province")
    province_updates: list[tuple[str, dict]] = []
    clan_tax_totals: dict[str, int] = {}
    clan_knowledge_gains: dict[str, int] = {}  # from titles with tax_knowledge

    season = _season_for_turn(state.current_turn)

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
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
                "resolve_tax_province: %r cannot tax %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        tax_stockpile = int(province_row.get("tax_stockpile_current") or 0)
        mon_bonus = int(province_row.get("mon_bonus") or 0)
        season_bonus = game().season_effect(season, "tax_yield")
        title_mon = game().officer(character.get("title"), "tax_yield")
        tax_amount = tax_stockpile + mon_bonus + season_bonus + title_mon

        province_updates.append((province_name, {"tax_stockpile_current": 0}))
        cog._tax_consumed_provinces.add(province_name)

        clan_tax_totals[faction] = clan_tax_totals.get(faction, 0) + tax_amount

        # Some titles earn knowledge when collecting taxes
        title_knowledge = game().officer(character.get("title"), "tax_knowledge")
        if title_knowledge:
            clan_knowledge_gains[faction] = (
                clan_knowledge_gains.get(faction, 0) + title_knowledge
            )

        fx.apply(updates, character)
        await cog._append_mission_log(character, state)
        await cog._append_character_log(character, state, **fx.log(mon=tax_amount))
        season_note = (
            f" ({season} harvest bonus: +{season_bonus} Mon.)" if season_bonus else ""
        )
        title_note = (
            f" ({character['title']}: +{title_knowledge} Knowledge.)"
            if title_knowledge
            else ""
        )
        if title_mon:
            title_note += f" ({character['title']}: +{title_mon} Mon.)"
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** taxed **{province_name}**, collecting **{tax_amount} Mon** for the clan treasury.{season_note}{title_note}",
        )
        updates.append((discord_id, _movement_update(character)))

    if province_updates:
        await prov_queries.update_provinces_bulk(cog.bot.db, province_updates)

    clan_updates: list[tuple[str, dict]] = []
    for faction, tax_total in clan_tax_totals.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + tax_total
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    # Knowledge from titles
    for faction, k_gain in clan_knowledge_gains.items():
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not k_row:
            continue
        current_knowledge = int(k_row.get("knowledge") or 0)
        new_knowledge = current_knowledge + k_gain
        await know_queries.update_clan_knowledge(
            cog.bot.db, faction, knowledge=new_knowledge
        )
        k_row["knowledge"] = new_knowledge

    await fx.settle()
    return updates, messages


async def resolve_lead_trade_mission(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ lead-trade-mission."""
    from bot.cogs.resolvers import (
        _movement_update,
        _update_rep_notify,
    )
    from bot.cogs.state import _largest_clan_army_in_province
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "lead_trade_mission")
    partner_mon = fx.value("partner_mon")
    partner_knowledge = fx.value("partner_knowledge")
    clan_mon_delta: dict[str, int] = {}
    clan_knowledge_delta: dict[str, int] = {}
    clan_gun_delta: dict[str, int] = {}
    clan_rep_delta: dict[str, int] = {}
    clan_rep_reasons: dict[str, list[tuple[str, int]]] = {}
    clan_trade_mon_gross: dict[str, int] = (
        {}
    )  # gross Mon earned per faction for Shogun tribute
    shogun_adjacent_mon: dict[str, int] = (
        {}
    )  # Mon from trades targeting the Shogun (excluded from tribute)

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        raw_meta = character.get("order_meta") or "0"
        meta_parts = raw_meta.split(";", 2)
        guns_purchased = int(meta_parts[0] or 0)
        target_army_name = meta_parts[1] if len(meta_parts) > 1 else None
        trade_target = meta_parts[2].strip() if len(meta_parts) > 2 else ""
        if trade_target not in game().gun_traders():
            guns_purchased = 0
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
                "resolve_lead_trade_mission: %r cannot trade at %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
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
        has_wharf = game().building(buildings, "trade_levies") > 0
        sources = {
            "knowledge": _knowledge_row(state, faction),
            "buildings": buildings,
            "title": character.get("title"),
            "turn": state.current_turn,
        }
        mon_earned = game().economy["trade_income"] + game().bonus(
            "trade_income", **sources
        )
        knowledge_earned = game().economy["trade_knowledge"] + game().bonus(
            "trade_knowledge", **sources
        )

        bonuses = _trade_target_bonuses(trade_target)
        mon_earned += bonuses["mon"]
        knowledge_earned += bonuses["knowledge"]
        if bonuses["rep"] != 0:
            clan_rep_delta[faction] = clan_rep_delta.get(faction, 0) + bonuses["rep"]
            clan_rep_reasons.setdefault(faction, []).append(
                (f"Trade with {trade_target}", bonuses["rep"])
            )

        # Track gross Mon for Shogun tribute calculation
        clan_trade_mon_gross[faction] = (
            clan_trade_mon_gross.get(faction, 0) + mon_earned
        )
        if trade_target == state.shogun_clan:
            shogun_adjacent_mon[faction] = (
                shogun_adjacent_mon.get(faction, 0) + mon_earned
            )

        if trade_target and trade_target not in game().trade_partners:
            target_clan_row = next(
                (c for c in state.clans if c.get("clan_name") == trade_target), None
            )
            # Partner benefit requires the target clan to have a facilitate_foreign_trade
            # character active this turn. One facilitate covers all incoming trades.
            target_facilitating = any(
                c.get("faction") == trade_target
                and c.get("mission") == "facilitate_foreign_trade"
                for c in state.roster
            )
            if (
                target_clan_row
                and not target_clan_row.get("eliminated")
                and target_facilitating
                and (partner_mon or partner_knowledge)
            ):
                new_target_mon = (
                    int(target_clan_row.get("treasury_mon") or 0) + partner_mon
                )
                target_clan_row["treasury_mon"] = new_target_mon
                await clan_queries.update_clan(
                    cog.bot.db, trade_target, treasury_mon=new_target_mon
                )
                target_k_row = next(
                    (k for k in state.knowledge if k.get("clan") == trade_target), None
                )
                if target_k_row:
                    new_target_k = (
                        int(target_k_row.get("knowledge") or 0) + partner_knowledge
                    )
                    target_k_row["knowledge"] = new_target_k
                    await know_queries.update_clan_knowledge(
                        cog.bot.db, trade_target, knowledge=new_target_k
                    )
                target_orders_channel = cog._get_named_channel(
                    f"{trade_target.lower()}_orders"
                )
                await cog._post_to_channel(
                    target_orders_channel,
                    f"**{trade_target}** received **{signed(partner_mon)} Mon** and **{signed(partner_knowledge)} Knowledge** as a trade partner benefit — **{faction}** conducted a trade mission at your ports.",
                )

        # Wharf: recruit 1 levy of the province's unit type as a trade bonus.
        if has_wharf and not state.winter:
            unit_type = province_row.get("unit_produced_type", "")
            wharf_levy_column = unit_type if unit_type in game().levies else None
            if wharf_levy_column:
                # An army named on the order wins; otherwise follow the clan levy mode.
                wharf_target = target_army_name or None
                if not wharf_target:
                    wharf_clan_row = next(
                        (c for c in state.clans if c.get("clan_name") == faction),
                        None,
                    )
                    if (wharf_clan_row or {}).get("levy_mode") == "largest_army":
                        wharf_target = _largest_clan_army_in_province(
                            state.armies, faction, province_name
                        )
                wharf_army = await cog._add_levies_to_province_army(
                    faction=faction,
                    province_name=province_name,
                    discord_id=discord_id,
                    state=state,
                    levy_column=wharf_levy_column,
                    units_recruited=1,
                    target_army_name=wharf_target,
                )
                # The levy helper returns the province name for a garrison.
                wharf_dest = (
                    "garrison"
                    if wharf_army == province_name
                    else f"army: **{wharf_army}**"
                )
                msg_wharf = (
                    f" (Wharf: 1 {game().unit_name(unit_type)} recruited in {province_name},"
                    f" {wharf_dest}.)"
                )
            else:
                msg_wharf = ""
        else:
            msg_wharf = ""

        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        current_clan_mon = int(clan_row.get("treasury_mon") or 0) if clan_row else 0
        effective_mon = current_clan_mon + clan_mon_delta.get(faction, 0) + mon_earned
        gun_cost = game().economy["gun_cost"]
        max_affordable = effective_mon // gun_cost
        actual_guns = min(guns_purchased, max_affordable)

        clan_mon_delta[faction] = (
            clan_mon_delta.get(faction, 0) + mon_earned - (actual_guns * gun_cost)
        )
        clan_knowledge_delta[faction] = (
            clan_knowledge_delta.get(faction, 0) + knowledge_earned
        )
        clan_gun_delta[faction] = clan_gun_delta.get(faction, 0) + actual_guns

        msg = f"**{name}** led a trade mission at **{province_name}**, earning **{mon_earned} Mon** and **{knowledge_earned} Knowledge** for the clan."
        notes = [
            game().bonus_note(effect, **sources)
            for effect in ("trade_income", "trade_knowledge")
        ]
        for source in dict.fromkeys(", ".join(filter(None, notes)).split(", ")):
            if source:
                msg += f" ({source} bonus applied.)"
        msg += msg_wharf
        if actual_guns:
            msg += f" Purchased **{actual_guns} Gun(s)**."
        if actual_guns < guns_purchased:
            shortfall = guns_purchased - actual_guns
            msg += f" Could not afford {shortfall} more Gun(s) — insufficient treasury (had {effective_mon} Mon, need {guns_purchased * gun_cost})."

        fx.apply(updates, character)
        await cog._append_mission_log(character, state)
        await cog._append_character_log(
            character,
            state,
            **fx.log(mon=mon_earned, knowledge=knowledge_earned),
        )
        await cog._post_to_channel(orders_channel, msg)
        updates.append((discord_id, _movement_update(character)))

    clan_updates: list[tuple[str, dict]] = []
    for faction, mon_delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + mon_delta
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    for faction, k_delta in clan_knowledge_delta.items():
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not k_row:
            continue
        current_knowledge = int(k_row.get("knowledge") or 0)
        new_knowledge = current_knowledge + k_delta
        await know_queries.update_clan_knowledge(
            cog.bot.db, faction, knowledge=new_knowledge
        )
        k_row["knowledge"] = new_knowledge

    # Apply gun deltas (gun_stockpile is on clans table)
    gun_clan_updates: list[tuple[str, dict]] = []
    for faction, gun_delta in clan_gun_delta.items():
        if not gun_delta:
            continue
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_guns = int(clan_row.get("gun_stockpile") or 0)
        gun_clan_updates.append((faction, {"gun_stockpile": current_guns + gun_delta}))
        clan_row["gun_stockpile"] = current_guns + gun_delta
    if gun_clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, gun_clan_updates)

    for faction, rep_delta in clan_rep_delta.items():
        await _update_rep_notify(
            cog,
            faction,
            rep_delta,
            state=state,
            reasons_breakdown=clan_rep_reasons.get(faction, []),
        )

    # Shogun tribute — a share of eligible trade Mon pooled across non-exempt factions
    if state.shogun_clan:
        eligible_earned = {
            faction: clan_trade_mon_gross.get(faction, 0)
            - shogun_adjacent_mon.get(faction, 0)
            for faction in clan_trade_mon_gross
            if clan_trade_mon_gross.get(faction, 0)
            - shogun_adjacent_mon.get(faction, 0)
            > 0
        }
        tribute, payers = _compute_shogun_tribute(
            eligible_earned, state.shogun_clan, state.clan_relations
        )
        if tribute > 0:
            shogun_row = next(
                (c for c in state.clans if c.get("clan_name") == state.shogun_clan),
                None,
            )
            if shogun_row:
                new_shogun_mon = int(shogun_row.get("treasury_mon") or 0) + tribute
                shogun_row["treasury_mon"] = new_shogun_mon
                await clan_queries.update_clan(
                    cog.bot.db, state.shogun_clan, treasury_mon=new_shogun_mon
                )
                shogun_channel = cog._get_named_channel(
                    f"{state.shogun_clan.lower()}_orders"
                )
                payer_list = ", ".join(sorted(payers))
                await cog._post_to_channel(
                    shogun_channel,
                    f"**Shogunate Trade Tribute:** {tribute} Mon collected from {len(payers)} trading clan(s) ({payer_list}).",
                )

    await fx.settle()
    return updates, messages


async def resolve_research(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ research."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "research")
    clan_knowledge_delta: dict[str, int] = {}
    clan_mon_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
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
                "resolve_research: %r cannot research at %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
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
        knowledge_earned = game().economy["research_knowledge"]
        sources = {
            "knowledge": _knowledge_row(state, faction),
            "buildings": buildings,
            "title": character.get("title"),
            "turn": state.current_turn,
        }
        knowledge_earned += game().bonus("research_knowledge", **sources)
        mon_earned = game().bonus("research_income", **sources)
        notes = [
            game().bonus_note(effect, **sources)
            for effect in ("research_knowledge", "research_income")
        ]
        bonuses = list(
            dict.fromkeys(filter(None, ", ".join(filter(None, notes)).split(", ")))
        )

        clan_knowledge_delta[faction] = (
            clan_knowledge_delta.get(faction, 0) + knowledge_earned
        )
        if mon_earned:
            clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) + mon_earned
        fx.apply(updates, character)

        msg = f"**{name}** conducted research at **{province_name}**, gaining **{knowledge_earned} Knowledge**"
        if mon_earned:
            msg += f" and **{mon_earned} Mon**"
        msg += "."
        if bonuses:
            msg += f" ({', '.join(bonuses)} bonus applied.)"

        await cog._append_mission_log(character, state)
        await cog._append_character_log(
            character,
            state,
            **fx.log(mon=mon_earned, knowledge=knowledge_earned),
        )
        await cog._post_to_channel(orders_channel, msg)
        updates.append((discord_id, _movement_update(character)))

    for faction, k_delta in clan_knowledge_delta.items():
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not k_row:
            continue
        current_knowledge = int(k_row.get("knowledge") or 0)
        new_knowledge = current_knowledge + k_delta
        await know_queries.update_clan_knowledge(
            cog.bot.db, faction, knowledge=new_knowledge
        )
        k_row["knowledge"] = new_knowledge

    clan_updates: list[tuple[str, dict]] = []
    for faction, mon_delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + mon_delta
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_administrate_province(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ administrate-province — combines Tax Province + Recruit Levies."""
    from bot.cogs.resolvers import (
        _movement_update,
        _season_for_turn,
    )
    from bot.services.queries import provinces as prov_queries
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "administrate_province")
    province_updates: list[tuple[str, dict]] = []
    clan_mon_delta: dict[str, int] = {}
    clan_knowledge_delta: dict[str, int] = {}

    season = _season_for_turn(state.current_turn)

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        target_army_name = character.get("order_meta") or None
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
                "resolve_administrate_province: %r cannot administrate %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # --- Tax collection ---
        tax_stockpile = int(province_row.get("tax_stockpile_current") or 0)
        mon_bonus = int(province_row.get("mon_bonus") or 0)
        season_bonus = game().season_effect(season, "tax_yield")
        title_mon = game().officer(character.get("title"), "tax_yield")
        tax_amount = tax_stockpile + mon_bonus + season_bonus + title_mon

        # Some titles earn knowledge when collecting taxes
        title_knowledge = game().officer(character.get("title"), "tax_knowledge")
        if title_knowledge:
            clan_knowledge_delta[faction] = (
                clan_knowledge_delta.get(faction, 0) + title_knowledge
            )

        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) + tax_amount

        # --- Levy recruitment ---
        unit_type = province_row.get("unit_produced_type", "")
        levy_column = unit_type if unit_type in game().levies else None
        if not levy_column:
            logger.warning(
                "resolve_administrate_province: unknown unit_produced_type %r in province %r",
                unit_type,
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        manpower = int(province_row.get("manpower_stockpile_current") or 0)
        levy_bonus = int(province_row.get("levy_bonus") or 0)
        spring_bonus = game().season_effect(season, "levy_bonus")
        title_levies = game().officer(character.get("title"), "levy_bonus")
        units_recruited = manpower + levy_bonus + spring_bonus + title_levies

        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        elite_threshold = (
            game().province_type(province_row.get("province_type")).free_elite_at
            if game().tech(k_row, "free_elite_on_recruit")
            else None
        )
        from bot.cogs.resolvers import _reputation_tier

        clan_row_ap = next(
            (c for c in state.clans if c.get("clan_name") == faction), None
        )
        is_pariah = (
            _reputation_tier(int((clan_row_ap or {}).get("reputation_score") or 0))
            == "pariah"
        )
        bonus_elites = (
            1
            if (
                elite_threshold is not None
                and units_recruited >= elite_threshold
                and not is_pariah
            )
            else 0
        )

        if not state.winter:
            await cog._add_levies_to_province_army(
                faction=faction,
                province_name=province_name,
                discord_id=discord_id,
                state=state,
                levy_column=levy_column,
                units_recruited=units_recruited,
                bonus_elites=bonus_elites,
                target_army_name=target_army_name,
            )

        # Clear both stockpiles
        province_updates.append(
            (
                province_name,
                {
                    "tax_stockpile_current": 0,
                    "manpower_stockpile_current": 0,
                },
            )
        )
        cog._tax_consumed_provinces.add(province_name)
        cog._mp_consumed_provinces.add(province_name)

        fx.apply(updates, character, reason=f"Administrate province — piety ({name})")

        if state.winter:
            msg = (
                f"**{name}** administered **{province_name}**, collecting **{tax_amount} Mon**."
                " (No levies raised — winter turn.)"
            )
        else:
            msg = (
                f"**{name}** administered **{province_name}**, collecting **{tax_amount} Mon** "
                f"and recruiting **{units_recruited} {game().unit_name(unit_type)}**."
            )
        if season_bonus:
            msg += f" ({season} harvest bonus: +{season_bonus} Mon.)"
        if title_knowledge:
            msg += f" ({character['title']}: +{title_knowledge} Knowledge.)"
        if title_mon:
            msg += f" ({character['title']}: +{title_mon} Mon.)"
        if not state.winter and spring_bonus:
            msg += f" ({season} bonus: +{spring_bonus} levy.)"
        if not state.winter and title_levies:
            msg += f" ({character['title']}: +{title_levies} levy.)"
        if not state.winter and bonus_elites:
            msg += (
                f" One unit of {game().unit_name(game().default_elite)} joined their "
                "ranks, drawn by the clan's piety."
            )

        await cog._append_mission_log(character, state)
        await cog._append_character_log(character, state, **fx.log(mon=tax_amount))
        await cog._post_to_channel(orders_channel, msg)
        updates.append((discord_id, _movement_update(character)))

    if province_updates:
        await prov_queries.update_provinces_bulk(cog.bot.db, province_updates)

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

    for faction, k_gain in clan_knowledge_delta.items():
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not k_row:
            continue
        current_knowledge = int(k_row.get("knowledge") or 0)
        new_knowledge = current_knowledge + k_gain
        await know_queries.update_clan_knowledge(
            cog.bot.db, faction, knowledge=new_knowledge
        )
        k_row["knowledge"] = new_knowledge

    await fx.settle()
    return updates, messages


async def resolve_conduct_experiments(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ conduct-experiments."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "conduct_experiments")
    rate = fx.value("mon_per_knowledge")
    clan_mon_delta: dict[str, int] = {}
    clan_knowledge_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        mon_spent = int(character.get("order_meta") or 0)
        knowledge_gained = mon_spent // rate
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        if mon_spent <= 0 or mon_spent % rate != 0:
            logger.warning(
                "resolve_conduct_experiments: %r has invalid order_meta %r, skipping",
                name,
                character.get("order_meta"),
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        current_clan_mon = int(clan_row.get("treasury_mon") or 0) if clan_row else 0
        effective_mon = current_clan_mon + clan_mon_delta.get(faction, 0)
        if mon_spent > effective_mon:
            affordable = (effective_mon // rate) * rate
            logger.warning(
                "resolve_conduct_experiments: %r cannot afford %d Mon (has %d), capping at %d",
                name,
                mon_spent,
                effective_mon,
                affordable,
            )
            mon_spent = affordable
            knowledge_gained = mon_spent // rate

        if mon_spent == 0:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to conduct experiments but the clan treasury cannot cover the minimum cost of {rate} Mon (have {effective_mon}).",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - mon_spent
        clan_knowledge_delta[faction] = (
            clan_knowledge_delta.get(faction, 0) + knowledge_gained
        )

        await cog._append_mission_log(character, state)
        fx.apply(updates, character)
        await cog._append_character_log(
            character, state, **fx.log(knowledge=knowledge_gained)
        )
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** conducted experiments at **{province_name}**, spending **{mon_spent} Mon** for **{knowledge_gained} Knowledge**.",
        )
        updates.append((discord_id, _movement_update(character)))

    clan_updates: list[tuple[str, dict]] = []
    for faction, mon_delta in clan_mon_delta.items():
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + mon_delta
        clan_updates.append((faction, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    for faction, k_delta in clan_knowledge_delta.items():
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not k_row:
            continue
        current_knowledge = int(k_row.get("knowledge") or 0)
        new_knowledge = current_knowledge + k_delta
        await know_queries.update_clan_knowledge(
            cog.bot.db, faction, knowledge=new_knowledge
        )
        k_row["knowledge"] = new_knowledge

    await fx.settle()
    return updates, messages


async def resolve_recruit_levies(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ recruit-levies."""
    from bot.cogs.resolvers import _movement_update, _season_for_turn
    from bot.services.queries import provinces as prov_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "recruit_levies")
    province_updates: list[tuple[str, dict]] = []

    if state.winter:
        for character in characters:
            discord_id = character.get("discord_id", "")
            if not discord_id:
                continue
            name = character.get("character_name", "Unknown")
            faction = character.get("faction", "")
            orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** cannot recruit during winter — armies suffer attrition and no new levies can be raised this turn.",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
        return updates, messages

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        target_army_name = character.get("order_meta") or None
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
                "resolve_recruit_levies: %r cannot recruit at %r (not owned and controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        unit_type = province_row.get("unit_produced_type", "")
        levy_column = unit_type if unit_type in game().levies else None
        if not levy_column:
            logger.warning(
                "resolve_recruit_levies: unknown unit_produced_type %r in province %r",
                unit_type,
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        manpower = int(province_row.get("manpower_stockpile_current") or 0)
        levy_bonus = int(province_row.get("levy_bonus") or 0)
        season = _season_for_turn(state.current_turn)
        spring_bonus = game().season_effect(season, "levy_bonus")
        title_levies = game().officer(character.get("title"), "levy_bonus")
        units_recruited = manpower + levy_bonus + spring_bonus + title_levies

        province_updates.append((province_name, {"manpower_stockpile_current": 0}))
        cog._mp_consumed_provinces.add(province_name)

        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        elite_threshold = (
            game().province_type(province_row.get("province_type")).free_elite_at
            if game().tech(k_row, "free_elite_on_recruit")
            else None
        )

        from bot.cogs.resolvers import _reputation_tier

        clan_row_rl = next(
            (c for c in state.clans if c.get("clan_name") == faction), None
        )
        rep_score_rl = int((clan_row_rl or {}).get("reputation_score") or 0)
        is_pariah = _reputation_tier(rep_score_rl) == "pariah"
        bonus_elites = (
            1
            if (
                elite_threshold is not None
                and units_recruited >= elite_threshold
                and not is_pariah
            )
            else 0
        )

        await cog._add_levies_to_province_army(
            faction=faction,
            province_name=province_name,
            discord_id=discord_id,
            state=state,
            levy_column=levy_column,
            units_recruited=units_recruited,
            bonus_elites=bonus_elites,
            target_army_name=target_army_name,
        )

        msg = (
            f"**{name}** recruited **{units_recruited} {game().unit_name(unit_type)}** "
            f"in **{province_name}**."
        )
        if spring_bonus:
            msg += f" ({season} bonus: +{spring_bonus} levy.)"
        if title_levies:
            msg += f" ({character['title']}: +{title_levies} levy.)"
        if bonus_elites:
            msg += (
                f" One unit of {game().unit_name(game().default_elite)} joined their "
                "ranks, drawn by the clan's piety."
            )

        fx.apply(updates, character)
        await cog._append_mission_log(character, state)
        await cog._append_character_log(character, state, **fx.log())
        await cog._post_to_channel(orders_channel, msg)
        updates.append((discord_id, _movement_update(character)))

    if province_updates:
        await prov_queries.update_provinces_bulk(cog.bot.db, province_updates)

    await fx.settle()
    return updates, messages


async def _revive_player(
    cog: "ResolversCog",
    state: "GameState",
    target_id: str,
    faction: str,
    capital: str,
) -> str | None:
    """Bring a dead player back as a fresh member of ``faction`` at ``capital``.

    Returns their name, or None if they can't be revived (not dead any more,
    e.g. another clan revived them first this turn, or no longer in the server).
    Swaps their Discord clan role, which the role sync treats as authoritative.
    """
    from bot.cogs.resolvers import is_npc_id
    from bot.services.queries import characters as char_queries

    target = next(
        (r for r in state.roster if str(r.get("discord_id")) == target_id), None
    )
    if (
        not target
        or is_npc_id(target_id)
        or (target.get("status") or "").lower() != "dead"
    ):
        return None

    guild = cog.bot.get_guild(cog.bot.config.guild_id)
    member = None
    if guild:
        member = await cog._resolve_guild_member(guild, target_id, "revive")
        if member is None:
            return None

    fields = {
        "status": "active",
        "faction": faction,
        "title": "",
        "authority": 0,
        "location": "",
        "mission": "",
        "order_meta": "",
        "current_location": capital,
        "capturing_clan": None,
        "jail_thread_id": None,
        "captured_resolves": 0,
    }
    await char_queries.update_character(cog.bot.db, target_id, **fields)
    target.update(fields)

    if member is not None:
        clan_names = {c.get("clan_name") for c in state.clans if c.get("clan_name")}
        stale = [r for r in member.roles if r.name in clan_names and r.name != faction]
        new_role = discord.utils.get(guild.roles, name=faction)
        try:
            if stale:
                await member.remove_roles(*stale, reason="Revived into another clan")
            if new_role and new_role not in member.roles:
                await member.add_roles(new_role, reason="Revived")
        except discord.HTTPException:
            logger.warning("revive: could not swap roles for %s", target_id)
            await cog._post_to_channel(
                cog._get_named_channel("umpire"),
                f"⚠️ Revived <@{target_id}> into **{faction}** but could not swap "
                "their clan role. Please fix it by hand.",
            )
        else:
            # A player who died a prisoner keeps read-only overwrites on their old
            # clan's channels; drop them and join the new clan's letter thread.
            try:
                await cog._sync_clan_change_access(member, "", faction)
            except Exception:
                logger.warning(
                    "revive: could not move channel access for %s",
                    target_id,
                    exc_info=True,
                )
    return target.get("character_name") or target_id


async def resolve_recruit_character(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ recruit-character.

    Character must be in their clan capital. Clan member cap is 5 (6 for Shogun).
    Creates a new NPC roster entry with a unique synthetic discord_id.
    """
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import characters as char_queries
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "recruit_character")
    clan_mon_updates: list[tuple[str, dict]] = []

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        location = character.get("location", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        # Must be in the clan capital
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        capital = clan_row.get("capital", "") if clan_row else ""
        if location != capital:
            logger.warning(
                "resolve_recruit_character: %r is not in clan capital %r (at %r), skipping",
                name,
                capital,
                location,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Count non-dead clan members
        living_members = [
            r
            for r in state.roster
            if r.get("faction") == faction
            and r.get("status", "").lower() not in ("dead", "captured")
        ]
        k_row_rc = next((k for k in state.knowledge if k.get("clan") == faction), None)
        from bot.cogs.resolvers import _reputation_tier

        rep_score = int((clan_row or {}).get("reputation_score") or 0)
        member_cap = game().character_limit(
            k_row_rc,
            supreme=state.shogun_clan == faction,
            pariah=_reputation_tier(rep_score) == "pariah",
        )
        if len(living_members) >= member_cap:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to recruit a character but **{faction}** is at the member cap ({member_cap}).",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        recruit_cost = game().recruit_cost(_reputation_tier(rep_score))

        meta = character.get("order_meta") or ""
        if meta.startswith(REVIVE_META_PREFIX):
            revived = await _revive_player(
                cog,
                state,
                meta[len(REVIVE_META_PREFIX) :],
                faction,
                capital,
            )
            if revived is None:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** could not revive the chosen player: they have "
                    "already returned or left the server. No Mon was spent.",
                )
            else:
                fx.apply(updates, character)
                new_mon = int(clan_row.get("treasury_mon") or 0) - recruit_cost
                clan_row["treasury_mon"] = new_mon
                clan_mon_updates.append((faction, {"treasury_mon": new_mon}))
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** revived **{revived}** to serve **{faction}** in "
                    f"**{capital}** (−{recruit_cost} Mon).",
                )
                await cog._post_to_channel(
                    cog._get_named_channel("world_decs"),
                    f"**{revived}** has returned to serve **{faction}**.",
                )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        fx.apply(updates, character)
        # Deduct recruitment cost (free for Honorable tier)
        new_mon = int(clan_row.get("treasury_mon") or 0) - recruit_cost
        clan_row["treasury_mon"] = new_mon
        clan_mon_updates.append((faction, {"treasury_mon": new_mon}))

        # Create the NPC. Each NPC needs a unique discord_id (it's the primary
        # key) — otherwise every recruit after the first collides on "" and
        # overwrites the previous NPC instead of adding a new one.
        import uuid

        from bot.cogs.resolvers import NPC_ID_PREFIX

        npc_name = f"{faction} {generate_name(parts=1)}"
        npc_discord_id = f"{NPC_ID_PREFIX}{uuid.uuid4().hex}"
        new_npc: dict = {
            "discord_id": npc_discord_id,
            "character_name": npc_name,
            "faction": faction,
            "location": capital,
            "current_location": capital,
        }
        await char_queries.upsert_character(
            cog.bot.db,
            npc_discord_id,
            **{k: v for k, v in new_npc.items() if k != "discord_id"},
        )
        state.roster.append(new_npc)

        await cog._post_to_channel(
            orders_channel,
            f"**{name}** recruited **{npc_name}** to serve **{faction}** in **{capital}** (−{recruit_cost} Mon).",
        )
        await cog._append_mission_log(character, state)
        updates.append((discord_id, _movement_update(character)))

    if clan_mon_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_mon_updates)

    await fx.settle()
    return updates, messages


_BUILDING_SLOTS = (
    "building_slot_1",
    "building_slot_2",
    "building_slot_3",
    "building_slot_4",
    "building_slot_5",
)


async def resolve_oversee_construction(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ oversee-construction.

    order_meta = building name. Province ownership required.
    Building cap: 4 slots; 5 if clan Development knowledge >= 3.
    Costs Mon from clan treasury.
    """
    from bot.cogs.resolvers import _movement_update, _season_for_turn
    from bot.services.queries import provinces as prov_queries
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries
    from bot.services.queries import provinces as fortress_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "oversee_construction")
    clan_mon_delta: dict[str, int] = {}
    clan_knowledge_delta: dict[str, int] = {}  # Piety 2: +2 knowledge per building
    fortress_fp_delta: dict[str, int] = {}  # net FP changes during this resolution
    clan_new_capital: dict[str, str] = (
        {}
    )  # faction → new capital province (Court construction)
    province_updates: list[tuple[str, dict]] = []

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        raw_meta = character.get("order_meta", "")
        # Parse optional replacement: "NewBuilding;replace:OldBuilding"
        if ";replace:" in raw_meta:
            building_name, building_to_replace = raw_meta.split(";replace:", 1)
        else:
            building_name = raw_meta
            building_to_replace = ""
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
                "resolve_oversee_construction: %r cannot build at %r (not owned/controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Slot cap (needed by both upgrade path and normal build path)
        knowledge_row = next(
            (k for k in state.knowledge if k.get("clan") == faction), None
        )
        slot_cap = game().building_slots(
            province_row.get("province_type"), knowledge_row
        )
        is_fortress = game().is_building(building_name, "fortress")
        fortress_fp = game().economy["fortress_points_per_level"]
        max_fortress_level = max(game().fortress_levels)

        # Fortress upgrade path: if building "Fortress" and province already has an active one, upgrade it
        # A destroyed fortress (fortress_level == 0) is treated as no fortress — rebuild via initial path.
        if is_fortress:
            existing_fortress = any(
                f.get("province_name") == province_name
                and int(f.get("fortress_level") or 0) > 0
                for f in state.fortress_status
            )
            if existing_fortress:
                fortress_row = next(
                    (
                        f
                        for f in state.fortress_status
                        if f.get("province_name") == province_name
                        and int(f.get("fortress_level") or 0) > 0
                    ),
                    None,
                )
                current_level = int((fortress_row or {}).get("fortress_level") or 0)
                if current_level >= max_fortress_level:
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{name}** cannot upgrade the Fortress in **{province_name}** — already at maximum level ({max_fortress_level}).",
                    )
                    await cog._append_mission_log(character, state)
                    updates.append((discord_id, _movement_update(character)))
                    continue
                fp_cost = fortress_fp
                clan_fp_row = next(
                    (c for c in state.clans if c.get("clan_name") == faction), None
                )
                available_fp = int((clan_fp_row or {}).get("fortress_points") or 0)
                available_fp += fortress_fp_delta.get(faction, 0)
                if available_fp < fp_cost:
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{name}** cannot upgrade the Fortress in **{province_name}** — "
                        f"requires {fp_cost} Fortress Points (clan has {available_fp}).",
                    )
                    await cog._append_mission_log(character, state)
                    updates.append((discord_id, _movement_update(character)))
                    continue
                # Apply upgrade
                fortress_fp_delta[faction] = fortress_fp_delta.get(faction, 0) - fp_cost
                new_level = current_level + 1
                await fortress_queries.update_fortress(
                    cog.bot.db, province_name, fortress_level=new_level
                )
                if fortress_row:
                    fortress_row["fortress_level"] = new_level
                piety_knowledge_fp = game().tech(
                    knowledge_row, "construction_knowledge"
                )
                construction_tech = game().tech_note(
                    knowledge_row, "construction_knowledge"
                )
                if piety_knowledge_fp:
                    clan_knowledge_delta[faction] = (
                        clan_knowledge_delta.get(faction, 0) + piety_knowledge_fp
                    )
                fx.apply(updates, character)
                piety_note_fp = (
                    f" ({construction_tech}: +{piety_knowledge_fp} Knowledge.)"
                    if piety_knowledge_fp
                    else ""
                )
                _fortress_upgrade_msg = (
                    f"**{name}** upgraded the Fortress in **{province_name}** to Level {new_level} "
                    f"(cost: {fp_cost} Fortress Points).{piety_note_fp}"
                )
                await cog._post_to_channel(orders_channel, _fortress_upgrade_msg)
                await cog._post_to_channel(
                    cog._get_named_channel("umpire"), _fortress_upgrade_msg
                )
                await cog._append_mission_log(character, state)
                await cog._append_character_log(
                    character, state, buildings_built=1, **fx.log()
                )
                updates.append((discord_id, _movement_update(character)))
                continue  # skip normal build path

        # Look up building cost
        building_row = next(
            (b for b in state.buildings if b.get("name") == building_name),
            None,
        )
        if not building_row:
            logger.warning(
                "resolve_oversee_construction: %r building %r not found in buildings table",
                name,
                building_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Tech lock check: certain buildings require a minimum tech level
        building_rules = game().buildings.get(building_name)
        tech_req = next(
            (
                (slot, level)
                for slot, level in (
                    building_rules.requires if building_rules else {}
                ).items()
                if int((knowledge_row or {}).get(slot) or 0) < level
            ),
            None,
        )
        if tech_req is not None:
            tech_col, min_level = tech_req
            clan_tech_level = int((knowledge_row or {}).get(tech_col) or 0)
            if clan_tech_level < min_level:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** cannot build **{building_name}** in **{province_name}** — "
                    f"requires {tech_col} {min_level} (clan has {tech_col} {clan_tech_level}).",
                )
                await cog._append_mission_log(character, state)
                updates.append((discord_id, _movement_update(character)))
                continue

        cost = int(building_row.get("cost") or 0)
        province_buildings = [province_row.get(slot, "") for slot in _BUILDING_SLOTS]
        season = _season_for_turn(state.current_turn)
        # (source, money off) — from tech, buildings here, then the season
        discounts = [
            (
                game().tech_note(knowledge_row, "building_discount"),
                game().tech(knowledge_row, "building_discount"),
            ),
            *(
                (b, game().building((b,), "building_discount"))
                for b in dict.fromkeys(province_buildings)
            ),
            (
                (character.get("title") or "").strip(),
                game().officer(character.get("title"), "building_discount"),
            ),
            (f"{season} discount", game().season_effect(season, "building_discount")),
        ]
        cost = max(0, cost - sum(off for _, off in discounts))

        # Affordability check
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        current_mon = int(clan_row.get("treasury_mon") or 0) if clan_row else 0
        effective_mon = current_mon + clan_mon_delta.get(faction, 0)
        if effective_mon < cost:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to build **{building_name}** in **{province_name}** "
                f"but the clan treasury has insufficient Mon (have {effective_mon}, need {cost}).",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Fortresses have their own dedicated slot and never occupy a regular building slot.
        # For all other buildings, find an available slot or the slot holding the replacement target.
        available_slot: str | None = None
        if is_fortress:
            available_slot = (
                "_fortress"  # sentinel: skips slot-full check and slot write below
            )
        elif building_to_replace:
            # Replacement path: building_to_replace is "OldBuilding" (single) or "B1,B2" (dual demolish).
            # Search all slots — targets may include over-cap slot 5 buildings.
            replace_targets = [
                b.strip() for b in building_to_replace.split(",") if b.strip()
            ]
            found_slots: list[str | None] = []
            for target in replace_targets:
                already_claimed = [s for s in found_slots if s is not None]
                slot_found = next(
                    (
                        s
                        for s in _BUILDING_SLOTS
                        if province_row.get(s, "") == target
                        and s not in already_claimed
                    ),
                    None,
                )
                found_slots.append(slot_found)

            if any(s is None for s in found_slots):
                missing = [t for t, s in zip(replace_targets, found_slots) if s is None]
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** attempted to demolish {missing} to build **{building_name}** "
                    f"in **{province_name}**, but those buildings were not found in that province.",
                )
                await cog._append_mission_log(character, state)
                updates.append((discord_id, _movement_update(character)))
                continue

            available_slot = found_slots[0]
            # For dual demolish, clear the extra slot immediately so it appears empty.
            for extra_slot in found_slots[1:]:
                province_updates.append((province_name, {extra_slot: ""}))
                province_row[extra_slot] = ""
        else:
            for slot in _BUILDING_SLOTS[:slot_cap]:
                if not province_row.get(slot, ""):
                    available_slot = slot
                    break

        if available_slot is None:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to build **{building_name}** in **{province_name}** "
                f"but all {slot_cap} building slot(s) are occupied.",
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Apply: deduct mon; write building to its slot (Fortress skips — it has its own slot)
        clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - cost
        if not is_fortress:
            province_updates.append((province_name, {available_slot: building_name}))
            # Update in-memory so subsequent builders in this province see the slot as taken.
            province_row[available_slot] = building_name

        # Levy building exclusivity: only one unit building allowed per province
        _LEVY_BUILDINGS = game().unit_buildings
        if building_name in _LEVY_BUILDINGS:
            for slot in _BUILDING_SLOTS:
                if slot == available_slot:
                    continue
                if province_row.get(slot) in _LEVY_BUILDINGS:
                    province_updates.append((province_name, {slot: ""}))
                    province_row[slot] = ""
                    break

        # Initial Fortress construction: create a fortress_status entry at Level 1.
        # Also handles rebuild after destruction (destroyed row has fortress_level == 0).
        if is_fortress:
            existing_fs = next(
                (
                    f
                    for f in state.fortress_status
                    if f.get("province_name") == province_name
                    and int(f.get("fortress_level") or 0) > 0
                ),
                None,
            )
            if not existing_fs:
                fp_build_cost = fortress_fp
                clan_fp_row_build = next(
                    (c for c in state.clans if c.get("clan_name") == faction), None
                )
                available_fp_build = int(
                    (clan_fp_row_build or {}).get("fortress_points") or 0
                )
                available_fp_build += fortress_fp_delta.get(faction, 0)
                if available_fp_build < fp_build_cost:
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{name}** cannot build a Fortress in **{province_name}** — "
                        f"requires {fp_build_cost} Fortress Points (clan has {available_fp_build}).",
                    )
                    await cog._append_mission_log(character, state)
                    updates.append((discord_id, _movement_update(character)))
                    continue
                fortress_fp_delta[faction] = (
                    fortress_fp_delta.get(faction, 0) - fp_build_cost
                )
                await fortress_queries.upsert_fortress(
                    cog.bot.db,
                    province_name,
                    fortress_level=1,
                    siege_timer=0,
                    siege_status="",
                    **dict.fromkeys(game().fighters, 0),
                )
                new_fs_state = {
                    "province_name": province_name,
                    "fortress_level": 1,
                    "siege_status": "",
                    "siege_timer": 0,
                    **dict.fromkeys(game().fighters, 0),
                }
                destroyed_row = next(
                    (
                        f
                        for f in state.fortress_status
                        if f.get("province_name") == province_name
                    ),
                    None,
                )
                if destroyed_row:
                    destroyed_row.update(new_fs_state)
                else:
                    state.fortress_status.append(new_fs_state)

        # Some techs grant knowledge for construction
        piety_knowledge = game().tech(knowledge_row, "construction_knowledge")
        construction_tech = game().tech_note(knowledge_row, "construction_knowledge")
        if piety_knowledge:
            clan_knowledge_delta[faction] = (
                clan_knowledge_delta.get(faction, 0) + piety_knowledge
            )

        fx.apply(updates, character)
        discount_note = "".join(
            f" ({source}: -{off} Mon.)" for source, off in discounts if off
        )
        piety_note = (
            f" ({construction_tech}: +{piety_knowledge} Knowledge.)"
            if piety_knowledge
            else ""
        )
        fp_note = f" (cost: {fortress_fp} Fortress Points)" if is_fortress else ""
        _construction_msg = f"**{name}** constructed **{building_name}** in **{province_name}** for **{cost} Mon**.{fp_note}{discount_note}{piety_note}"
        await cog._post_to_channel(orders_channel, _construction_msg)
        if is_fortress:
            await cog._post_to_channel(
                cog._get_named_channel("umpire"), _construction_msg
            )
        if game().is_building(building_name, "seat"):
            world_decs = cog._get_named_channel("world_decs")
            await cog._post_to_channel(
                world_decs,
                f"**{faction}** has constructed a **{building_name}** in **{province_name}**!",
            )
            # Remove any existing seat building from other owned+controlled provinces
            for other_prov in state.provinces:
                if other_prov.get("province_name") == province_name:
                    continue
                if other_prov.get("province_owner") != faction:
                    continue
                if other_prov.get("controlled_by") != faction:
                    continue
                for slot in _BUILDING_SLOTS:
                    if game().is_building(other_prov.get(slot), "seat"):
                        other_prov[slot] = ""
                        province_updates.append(
                            (other_prov["province_name"], {slot: ""})
                        )
                        break
            # Move clan capital to this province
            clan_row = next(
                (c for c in state.clans if c.get("clan_name") == faction), None
            )
            if clan_row:
                clan_row["capital"] = province_name
                clan_new_capital[faction] = province_name
        if gained := int(game().building((building_name,), "construction_reputation")):
            from bot.cogs.resolvers import _update_rep_notify

            await _update_rep_notify(
                cog,
                faction,
                gained,
                state=state,
                reason=f"Built piety building ({building_name})",
            )
        await cog._append_mission_log(character, state)
        await cog._append_character_log(character, state, buildings_built=1, **fx.log())
        updates.append((discord_id, _movement_update(character)))

    if province_updates:
        await prov_queries.update_provinces_bulk(cog.bot.db, province_updates)

    clan_updates: list[tuple[str, dict]] = []
    all_factions = set(clan_mon_delta) | set(clan_new_capital)
    for faction in all_factions:
        clan_row = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if not clan_row:
            continue
        fields: dict = {}
        if faction in clan_mon_delta:
            current_mon = int(clan_row.get("treasury_mon") or 0)
            new_mon = current_mon + clan_mon_delta[faction]
            fields["treasury_mon"] = new_mon
            clan_row["treasury_mon"] = new_mon
        if faction in clan_new_capital:
            fields["capital"] = clan_new_capital[faction]
        if fields:
            clan_updates.append((faction, fields))
    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    # Piety 2: knowledge grants from construction
    for faction, k_delta in clan_knowledge_delta.items():
        k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
        if not k_row:
            continue
        current_knowledge = int(k_row.get("knowledge") or 0)
        new_knowledge = current_knowledge + k_delta
        await know_queries.update_clan_knowledge(
            cog.bot.db, faction, knowledge=new_knowledge
        )
        k_row["knowledge"] = new_knowledge

    # Fortress Point deductions from upgrades
    if fortress_fp_delta:
        fp_clan_updates: list[tuple[str, dict]] = []
        for faction, fp_delta in fortress_fp_delta.items():
            if fp_delta == 0:
                continue
            clan_row = next(
                (c for c in state.clans if c.get("clan_name") == faction), None
            )
            if not clan_row:
                continue
            current_fp = int(clan_row.get("fortress_points") or 0)
            new_fp = current_fp + fp_delta
            fp_clan_updates.append((faction, {"fortress_points": new_fp}))
            clan_row["fortress_points"] = new_fp
        if fp_clan_updates:
            await clan_queries.update_clans_bulk(cog.bot.db, fp_clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_transfer(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ transfer.

    order_meta format: "{target_clan};{amount};{resource_type}"
    resource_type is "mon" (default) or "guns".
    Legacy 2-part format "{target_clan};{amount}" is treated as "mon".
    Character Location = character's current_location (does not move).
    On success: deduct resource from sender, add to receiver, post to both orders channels.
    On failure (insufficient resources): post to sender channel only, character does not move.
    """
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import clans as clan_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "transfer")
    clan_mon_delta: dict[str, int] = {}
    clan_gun_delta: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        original_location = character.get("current_location", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        # Parse order_meta — support 2-part legacy (mon) and 3-part with resource_type
        meta = character.get("order_meta", "")
        parts = meta.split(";")
        if len(parts) < 2:
            logger.warning(
                "resolve_transfer: %r has invalid order_meta %r, skipping",
                name,
                meta,
            )
            await cog._append_mission_log(character, state)
            updates.append(
                (
                    discord_id,
                    {
                        "location": character.get("current_location", ""),
                        "current_location": character.get("current_location", ""),
                        "mission": "",
                        "order_meta": "",
                    },
                )
            )
            continue

        target_clan = parts[0]
        amount_str = parts[1]
        resource_type = parts[2] if len(parts) >= 3 else "mon"

        try:
            amount = int(amount_str)
        except ValueError:
            logger.warning(
                "resolve_transfer: %r has non-integer amount in order_meta %r, skipping",
                name,
                meta,
            )
            await cog._append_mission_log(character, state)
            updates.append(
                (
                    discord_id,
                    {
                        "location": character.get("current_location", ""),
                        "current_location": character.get("current_location", ""),
                        "mission": "",
                        "order_meta": "",
                    },
                )
            )
            continue

        target_clan_row = next(
            (c for c in state.clans if c.get("clan_name") == target_clan), None
        )
        target_capital = (target_clan_row or {}).get("capital", target_clan)

        sender_clan_row = next(
            (c for c in state.clans if c.get("clan_name") == faction), None
        )

        if resource_type == "guns":
            current_sender = int((sender_clan_row or {}).get("gun_stockpile") or 0)
            effective_sender = current_sender + clan_gun_delta.get(faction, 0)
            if effective_sender < amount:
                logger.warning(
                    "resolve_transfer: %r cannot afford %d Gun(s) (effective stockpile: %d)",
                    name,
                    amount,
                    effective_sender,
                )
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** attempted to transfer **{amount} Gun(s)** to **{target_clan}** "
                    f"but the clan stockpile is insufficient (have {effective_sender} Gun(s)).",
                )
                await cog._append_mission_log(character, state)
                updates.append(
                    (
                        discord_id,
                        {
                            "location": original_location,
                            "current_location": original_location,
                            "mission": "",
                            "order_meta": "",
                        },
                    )
                )
                continue

            clan_gun_delta[faction] = clan_gun_delta.get(faction, 0) - amount
            clan_gun_delta[target_clan] = clan_gun_delta.get(target_clan, 0) + amount
            receiver_orders_channel = cog._get_named_channel(
                f"{target_clan.lower()}_orders"
            )
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** transferred **{amount} Gun(s)** from **{faction}** to **{target_clan}**.",
            )
            await cog._post_to_channel(
                receiver_orders_channel,
                f"**{faction}** has transferred **{amount} Gun(s)** to your clan stockpile (delivered by **{name}** to **{target_capital}**).",
            )
        else:
            # Mon transfer
            current_sender_mon = int((sender_clan_row or {}).get("treasury_mon") or 0)
            effective_sender_mon = current_sender_mon + clan_mon_delta.get(faction, 0)

            if effective_sender_mon < amount:
                logger.warning(
                    "resolve_transfer: %r cannot afford %d Mon (effective balance: %d)",
                    name,
                    amount,
                    effective_sender_mon,
                )
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** attempted to transfer **{amount} Mon** to **{target_clan}** "
                    f"but the clan treasury is insufficient (have {effective_sender_mon} Mon).",
                )
                await cog._append_mission_log(character, state)
                updates.append(
                    (
                        discord_id,
                        {
                            "location": original_location,
                            "current_location": original_location,
                            "mission": "",
                            "order_meta": "",
                        },
                    )
                )
                continue

            clan_mon_delta[faction] = clan_mon_delta.get(faction, 0) - amount
            clan_mon_delta[target_clan] = clan_mon_delta.get(target_clan, 0) + amount
            receiver_orders_channel = cog._get_named_channel(
                f"{target_clan.lower()}_orders"
            )
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** transferred **{amount} Mon** from **{faction}** to **{target_clan}**.",
            )
            await cog._post_to_channel(
                receiver_orders_channel,
                f"**{faction}** has transferred **{amount} Mon** to your clan treasury (delivered by **{name}** to **{target_capital}**).",
            )

        await cog._append_mission_log(character, state)
        fx.apply(updates, character)
        await cog._append_character_log(character, state, **fx.log())
        updates.append((discord_id, _movement_update(character)))

    # Apply all resource changes in a single batch per clan
    clan_updates: list[tuple[str, dict]] = []

    for faction_key, delta in clan_mon_delta.items():
        clan_row = next(
            (c for c in state.clans if c.get("clan_name") == faction_key), None
        )
        if not clan_row:
            logger.warning(
                "resolve_transfer: clan %r not found in state.clans (delta=%d) — Mon not applied",
                faction_key,
                delta,
            )
            continue
        current_mon = int(clan_row.get("treasury_mon") or 0)
        new_mon = current_mon + delta
        clan_updates.append((faction_key, {"treasury_mon": new_mon}))
        clan_row["treasury_mon"] = new_mon

    for faction_key, delta in clan_gun_delta.items():
        clan_row = next(
            (c for c in state.clans if c.get("clan_name") == faction_key), None
        )
        if not clan_row:
            logger.warning(
                "resolve_transfer: clan %r not found in state.clans (delta=%d) — Guns not applied",
                faction_key,
                delta,
            )
            continue
        current_guns = int(clan_row.get("gun_stockpile") or 0)
        new_guns = current_guns + delta
        clan_updates.append((faction_key, {"gun_stockpile": new_guns}))
        clan_row["gun_stockpile"] = new_guns

    if clan_updates:
        await clan_queries.update_clans_bulk(cog.bot.db, clan_updates)

    await fx.settle()
    return updates, messages


async def resolve_remove_building(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ remove-building. Clears one building slot. No Mon cost."""
    from bot.cogs.resolvers import _movement_update
    from bot.services.queries import provinces as prov_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "remove_building")
    province_updates: list[tuple[str, dict]] = []

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        building_name = character.get("order_meta", "")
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
                "resolve_remove_building: %r cannot demolish at %r (not owned/controlled by %r)",
                name,
                province_name,
                faction,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        slot_with_building = next(
            (s for s in _BUILDING_SLOTS if province_row.get(s) == building_name),
            None,
        )
        if not slot_with_building:
            logger.warning(
                "resolve_remove_building: %r building %r not found in %r",
                name,
                building_name,
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        province_updates.append((province_name, {slot_with_building: ""}))
        province_row[slot_with_building] = ""
        fx.apply(updates, character)

        await cog._post_to_channel(
            orders_channel,
            f"**{name}** demolished **{building_name}** in **{province_name}**.",
        )
        await cog._append_mission_log(character, state)
        updates.append((discord_id, _movement_update(character)))

    if province_updates:
        await prov_queries.update_provinces_bulk(cog.bot.db, province_updates)

    await fx.settle()
    return updates, messages


async def resolve_facilitate_foreign_trade(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /econ facilitate-foreign-trade.

    Character opens clan ports to incoming domestic trade.
    Costs Authority and earns Reputation, as the pack sets.
    The partner-benefit gate for incoming trade is handled in resolve_lead_trade_mission.
    """
    from bot.cogs.resolvers import _movement_update

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "facilitate_foreign_trade")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        orders_channel = cog._get_named_channel(f"{faction.lower()}_orders")

        fx.apply(
            updates,
            character,
            reason=f"Facilitated foreign trade in {province_name}",
        )

        await cog._append_mission_log(character, state)
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** opened **{province_name}**'s ports to foreign traders ({signed(fx.value('authority'))} Authority), earning the clan {signed(fx.value('reputation'))} Reputation.",
        )
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages
