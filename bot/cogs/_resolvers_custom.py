"""Carries out the orders a pack makes up itself (bot/game/custom.py)."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING

from bot.cogs._order_base import buildings_in
from bot.cogs.resolvers import _ends_turn_at, _movement_update, _update_rep_notify
from bot.game import game
from bot.game.custom import WHERE, CustomOrder, described

if TYPE_CHECKING:
    from bot.cogs.resolvers import GameState, ResolversCog


# Cost or effect → its column, for what a clan holds.
_CLAN_COLUMNS = {
    "mon": "treasury_mon",
    "guns": "gun_stockpile",
    "fortress_points": "fortress_points",
}
_STOCKPILES = ("tax", "manpower")


def find_target(
    order: CustomOrder, wanted: str, faction: str, roster: list[dict], clans: list[dict]
) -> dict | None:
    """The character or clan an order is aimed at, by ID or name."""
    wanted = (wanted or "").strip().lower()
    if not wanted:
        return None
    if order.target == "faction":
        return next(
            (
                c
                for c in clans
                if c.get("clan_name", "").lower() == wanted
                and c["clan_name"] != faction
                and not c.get("eliminated")
            ),
            None,
        )
    living = [
        r
        for r in roster
        if (r.get("status") or "").lower() != "dead"
        and r.get("faction") not in game().npc_factions
    ]
    by_id = [r for r in living if str(r.get("discord_id", "")).lower() == wanted]
    named = [r for r in living if (r.get("character_name") or "").lower() == wanted]
    if by_id:
        return by_id[0]
    return named[0] if len(named) == 1 else None


def problem(
    order: CustomOrder,
    character: dict,
    *,
    province: dict | None,
    clan: dict | None,
    knowledge: dict | None,
    turn: int,
) -> str | None:
    """Why this character can't carry out an order now. None if they can."""
    pack, faction = game(), character.get("faction") or ""
    if not faction or clan is None:
        return "only members of a clan can do this"
    if province is None:
        return "there is no such province"
    place = province.get("province_name", "")
    owner, controller = province.get("province_owner"), province.get("controlled_by")
    held = owner == controller == faction
    if (order.where == "owned" and not held) or (
        order.where == "foreign" and faction in (owner, controller)
    ):
        return f"it takes {WHERE[order.where]}"
    if order.where == "capital" and (place != clan.get("capital") or not held):
        return "it takes your clan's capital, under your control"

    needs = order.requires
    building = needs.get("building")
    if building and building not in buildings_in(province):
        return f"**{place}** has no **{building}**"
    if not pack.meets(needs.get("tech") or {}, knowledge):
        levels = [f"{pack.tree_name(s)} {n}" for s, n in needs["tech"].items()]
        return f"it takes {' and '.join(levels)}"
    title = needs.get("title")
    if title and (character.get("title") or "").strip() != title:
        return f"only a **{title}** can do this"
    season = pack.season(turn)
    if needs.get("season") and season.name != needs["season"]:
        return f"it can only be done in {needs['season']}"
    if order.raises_levies and season.effects.get("winter"):
        return f"no levies can be raised in {season.name}"
    for key, column in (
        ("province_type", "province_type"),
        ("resource", "rgo_type"),
    ):
        if needs.get(key) and province.get(column) != needs[key]:
            return f"**{place}** is not a {needs[key]} province"
    if int(character.get("authority") or 0) < int(needs.get("authority") or 0):
        return f"it takes {needs['authority']} Authority"
    if needs.get("reputation"):
        tiers = [tier for tier, _ in pack.reputation_tiers]  # best first
        now = pack.reputation_tier(int(clan.get("reputation_score") or 0))
        if tiers.index(now) > tiers.index(needs["reputation"]):
            return f"your clan's Reputation must be {needs['reputation'].title()} or better"

    has = {key: clan.get(column) for key, column in _CLAN_COLUMNS.items()}
    has |= {key: province.get(f"{key}_stockpile_current") for key in _STOCKPILES}
    has["authority"] = character.get("authority")
    has["knowledge"] = (knowledge or {}).get("knowledge")
    short = {k: v for k, v in order.cost.items() if int(has[k] or 0) < v}
    if short:
        return f"it costs {described(short, cost=True)}, more than there is"
    return None


async def _change_clan(
    cog: "ResolversCog", state: "GameState", clan: dict, changes: dict, reason: str
) -> None:
    """Add to a clan's Mon, guns, Fortress Points, Knowledge and Reputation."""
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import knowledge as know_queries

    name = clan["clan_name"]
    totals = {
        column: max(0, int(clan.get(column) or 0) + changes[key])
        for key, column in _CLAN_COLUMNS.items()
        if changes.get(key)
    }
    if totals:
        clan.update(totals)
        await clan_queries.update_clan(cog.bot.db, name, **totals)
    know = next((k for k in state.knowledge if k.get("clan") == name), None)
    if changes.get("knowledge") and know is not None:
        know["knowledge"] = max(
            0, int(know.get("knowledge") or 0) + changes["knowledge"]
        )
        await know_queries.update_clan_knowledge(
            cog.bot.db, name, knowledge=know["knowledge"]
        )
    if changes.get("reputation"):
        await _update_rep_notify(
            cog, name, changes["reputation"], state=state, reason=reason
        )


async def _change_province(cog: "ResolversCog", province: dict, changes: dict) -> None:
    """Add to a province's stockpiles, up to their caps."""
    from bot.services.queries import provinces as province_queries

    totals = {}
    for key in _STOCKPILES:
        if not changes.get(key):
            continue
        column = f"{key}_stockpile_current"
        now = int(province.get(column) or 0)
        cap = max(now, int(province.get(f"{key}_stockpile_cap") or 0))
        totals[column] = max(0, min(cap, now + changes[key]))
    if totals:
        province.update(totals)
        await province_queries.update_province(
            cog.bot.db, province["province_name"], **totals
        )


async def _raise_units(
    cog: "ResolversCog",
    state: "GameState",
    character: dict,
    province: dict,
    changes: dict,
) -> None:
    levies, elites = changes.get("levies", 0), changes.get("elites", 0)
    if not levies and not elites:
        return
    place = province["province_name"]
    # Someone who gave the order by letter isn't there to lead the new army.
    leads = _ends_turn_at(character) == place
    await cog._add_levies_to_province_army(
        faction=character["faction"],
        province_name=place,
        discord_id=character.get("discord_id", "") if leads else "",
        state=state,
        levy_column=game().unit_from(buildings_in(province)),
        units_recruited=levies,
        bonus_elites=elites,
    )


async def resolve_custom(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
    *,
    order: CustomOrder,
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve one of the pack's own orders for everyone who gave it."""
    updates: list[tuple[str, dict]] = []
    done: dict[str, list[str]] = {}  # faction → places it was carried out in

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue
        name = character.get("character_name", "Unknown")
        faction = character.get("faction") or ""
        place = character.get("location") or ""
        channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )
        clan = next((c for c in state.clans if c.get("clan_name") == faction), None)
        province = next(
            (p for p in state.provinces if p.get("province_name") == place), None
        )
        target = find_target(
            order,
            character.get("order_meta", ""),
            faction,
            state.roster,
            state.clans,
        )
        places = done.setdefault(faction, [])
        wrong = problem(
            order,
            character,
            province=province,
            clan=clan,
            knowledge=next(
                (k for k in state.knowledge if k.get("clan") == faction), None
            ),
            turn=state.current_turn,
        )
        if not wrong and order.target and (target is None or target is character):
            wrong = "its target is gone"
        if not wrong and order.per_turn and len(places) >= order.per_turn:
            wrong = f"your clan can only do this {order.per_turn} time(s) a turn"
        if not wrong and not order.target and place in places:
            wrong = "a clanmate already did this there"

        await cog._append_mission_log(character, state)
        if wrong or clan is None or province is None:
            await cog._post_to_channel(
                channel,
                f"**{name}** could not carry out **{order.name}**"
                f"{f' in **{place}**' if place else ''}: {wrong}.",
            )
            updates.append((discord_id, _movement_update(character)))
            continue
        places.append(place)

        price = {key: -value for key, value in order.cost.items()}
        succeeded = random.randint(1, 100) <= order.chance
        changes = order.gains if succeeded else order.failure
        before = int(character.get("authority") or 0)
        for step in (price, changes):
            await _change_clan(cog, state, clan, step, f"{order.name} ({name})")
            await _change_province(cog, province, step)
            character["authority"] = max(
                0, int(character.get("authority") or 0) + step.get("authority", 0)
            )
        await _raise_units(cog, state, character, province, changes)

        aim = ""
        if order.target == "character" and target:
            aim = f" on **{target.get('character_name', 'Unknown')}**"
            if changes.get("target_authority"):
                target["authority"] = max(
                    0, int(target.get("authority") or 0) + changes["target_authority"]
                )
                updates.append(
                    (target["discord_id"], {"authority": target["authority"]})
                )
        elif target:
            aim = f" against **{target['clan_name']}**"
            theirs = {
                key.removeprefix("target_"): value
                for key, value in changes.items()
                if key.startswith("target_") and value
            }
            await _change_clan(cog, state, target, theirs, order.name)
            told = {k: v for k, v in theirs.items() if k != "reputation"}
            if told:
                await cog._post_to_channel(
                    cog._get_named_channel(f"{target['clan_name'].lower()}_orders"),
                    f"**{order.name}** by another clan: **{described(told)}**.",
                )

        if character["authority"] != before:
            updates.append((discord_id, {"authority": character["authority"]}))
        paid = described(order.cost, cost=True)
        verb = "carried out" if succeeded else "tried but failed at"
        await cog._post_to_channel(
            channel,
            f"**{name}** {verb} **{order.name}**{aim} in **{place}**: "
            f"{described(changes) or 'nothing changed'}."
            + (f" It cost {paid}." if paid else ""),
        )
        await cog._append_character_log(
            character,
            state,
            authority_delta=character["authority"] - before,
            mon_earned=max(0, changes.get("mon", 0)),
            knowledge_gained=max(0, changes.get("knowledge", 0)),
        )
        updates.append((discord_id, _movement_update(character)))

    return updates, []
