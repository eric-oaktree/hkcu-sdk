from __future__ import annotations

import logging
import math
import random
from collections import deque
from typing import TYPE_CHECKING

import discord
from bot.cogs._order_base import buildings_in
from bot.game import game
from bot.services.queries import characters as char_queries
from bot.services.queries import armies as army_queries
from bot.services.queries import provinces as prov_queries
from bot.services.queries import clans as clan_queries
from bot.services.queries import diplomacy as diplo_queries
from bot.services.namegen import generate_name

from bot.cogs.resolvers import (
    _create_jail_thread,
    _update_rep_notify,
    _reputation_tier,
    _absolute_turn,
    is_npc_id,
)

if TYPE_CHECKING:
    from bot.cogs.resolvers import GameState, ResolversCog

logger = logging.getLogger(__name__)

# Stands in for "no limit" where a garrison capacity is needed.
_UNLIMITED = 10000


def _roll() -> int:
    return random.randint(1, game().combat["die"])


def _knowledge_of(knowledge: list[dict], clan: str) -> dict | None:
    return next((k for k in knowledge if k.get("clan") == clan), None)


def _garrison_capacity(level: int, defender_know: dict | None) -> int:
    """Garrison capacity of a fortress held by the clan with this knowledge row."""
    if game().tech(defender_know, "unlimited_garrison"):
        return _UNLIMITED
    return _get_fortress_capacity(level)


def _siege_turns(defender_know: dict | None, province_row: dict | None = None) -> int:
    return game().combat["siege_turns"] + game().bonus(
        "siege_turns", knowledge=defender_know, buildings=buildings_in(province_row)
    )


def _pillage_proof(holder_know: dict | None, province_row: dict) -> bool:
    """Is a province safe from pillage, by its holder's tech or its own buildings?"""
    return bool(
        game().bonus(
            "no_pillage", knowledge=holder_know, buildings=buildings_in(province_row)
        )
    )


def _defense(side: set[str], province_row: dict) -> int:
    """What buildings add to the modifier of a side defending the province."""
    controller = province_row.get("controlled_by")
    if not controller or controller not in side:
        return 0
    return int(game().building(buildings_in(province_row), "defense"))


def _both_allied(faction_a: str, faction_b: str, diplo_grid: list[dict]) -> bool:
    """True only if both clans have declared each other (strict mutual alliance
    or defensive pact — diplo_grid is built from both relation states)."""
    row_a = next((r for r in diplo_grid if r.get("Clan") == faction_a), None)
    row_b = next((r for r in diplo_grid if r.get("Clan") == faction_b), None)
    return bool(row_a and row_a.get(faction_b)) and bool(row_b and row_b.get(faction_a))


def _are_cooperating(
    clan_x: str,
    clan_y: str,
    diplo_grid: list[dict],
) -> bool:
    """Two clans cooperate only when mutually allied or in a defensive pact."""
    return _both_allied(clan_x, clan_y, diplo_grid)


def _are_cooperating_ctx(
    clan_x: str,
    clan_y: str,
    controller: str,
    diplo_grid: list[dict],
) -> bool:
    """Cooperation between clan_x and clan_y — alliance/defensive-pact only.
    `controller` is accepted for call-site compatibility but no longer
    changes the result (it only mattered for one-way military-access grants)."""
    return _both_allied(clan_x, clan_y, diplo_grid)


def _compute_observer_clans(
    clans_here: list[str],
    battle_controller: str,
    diplo_grid: list[dict],
) -> set[str]:
    """Clans that stand aside: mutually allied/pacted with every other clan
    present. They have no enemy in the province and do not fight."""
    return {
        clan
        for clan in clans_here
        if all(
            _are_cooperating_ctx(clan, other, battle_controller, diplo_grid)
            for other in clans_here
            if other != clan
        )
    }


def _group_battle_sides(
    combatants: set[str],
    battle_controller: str,
    diplo_grid: list[dict],
    clan_relations: list[dict] | None = None,
) -> list[set[str]]:
    """Partition combatant clans into cooperating sides for an open battle.

    Each side is a clique in the cooperation graph — every member is mutually
    allied/pacted with every other member — so a side can never contain two
    mutually-hostile clans. Sides are deliberately formed non-transitively: a
    naive transitive flood would let a clan allied to both belligerents bridge
    two hostile blocs into a single side and silently suppress the battle (the
    Miyoshi—Yamana—Saito chain that produced "no field battle" at Yamashiro).

    Deterministic and order-independent: seeds are chosen highest-cooperation-
    degree first, then by oldest bond held in the battle, and candidates are
    added highest-degree first, then by age of their bond with the seed — so a
    clan allied to both belligerents sides with its older ally. Clan name is
    the final tie-break (and the only one when no relations are supplied).
    """

    def coop(a: str, b: str) -> bool:
        return _are_cooperating_ctx(a, b, battle_controller, diplo_grid)

    def degree(clan: str, pool: set[str]) -> int:
        return sum(1 for other in pool if other != clan and coop(clan, other))

    bond_turn: dict[frozenset[str], int] = {}
    for r in clan_relations or []:
        if r.get("state") in ("allied", "defensive_pact"):
            pair = frozenset({r.get("clan_a", ""), r.get("clan_b", "")})
            bond_turn[pair] = int(r.get("established_turn") or 0)

    def bond_age_key(a: str, b: str) -> float:
        # Lower = older bond. Unknown bonds sort after every known one.
        return bond_turn.get(frozenset({a, b}), float("inf"))

    def oldest_bond(clan: str, pool: set[str]) -> float:
        return min(
            (bond_age_key(clan, o) for o in pool if o != clan and coop(clan, o)),
            default=float("inf"),
        )

    remaining = set(combatants)
    sides: list[set[str]] = []
    while remaining:
        seed = min(
            remaining,
            key=lambda c: (-degree(c, remaining), oldest_bond(c, remaining), c),
        )
        side: set[str] = {seed}
        for candidate in sorted(
            (other for other in remaining if other != seed),
            key=lambda c: (-degree(c, remaining), bond_age_key(seed, c), c),
        ):
            if all(coop(candidate, member) for member in side):
                side.add(candidate)
        sides.append(side)
        remaining -= side
    return sides


def _siege_total(army: dict) -> int:
    return game().unit_total(army, game().siege_units)


def _siege_gained(captor: dict, loser: dict) -> dict[str, int]:
    """The captor's new siege unit counts after taking all of the loser's."""
    return {
        unit: int(captor.get(unit) or 0) + int(loser[unit])
        for unit in game().siege_units
        if int(loser.get(unit) or 0) > 0
    }


def _guns_in(army: dict) -> int:
    """Guns carried by an army: one per levy that uses them."""
    return game().unit_total(army, game().gun_units)


def _guns_lost(before: dict, update: dict) -> int:
    """Guns dropped when an army with these counts takes these casualties."""
    return sum(
        before.get(unit, 0) - update[unit]
        for unit in game().gun_units
        if unit in update
    )


def _army_unit_total(army: dict) -> int:
    """Total non-siege combat units."""
    return game().unit_total(army, game().fighters)


def _has_clanless_defenders(armies: list[dict]) -> bool:
    """True if any army with combat units belongs to no clan."""
    return any(not a.get("clan") and _army_unit_total(a) > 0 for a in armies)


def _plan_retreat_recovery(armies: list[dict], diplo_grid: list[dict]) -> list[str]:
    """Return names of retreated armies whose reinforcements clear the flag.

    Each retreated army needs reinforcements >= 30% of its pre-reinforcement size.
    Support is a finite pool — every unit is spent at most once:

    1. Units hired/rallied directly into a retreated army apply to that army first.
       Anything beyond its own 30% is surplus that can cover allied needs.
    2. Remaining shortfalls draw on same-province support from the same clan or a
       mutual ally: other retreated armies' surplus, plus non-retreated armies'
       full strength. A retreated army's existing units never count as support.

    Shortfalls are filled smallest first (own clan's sources before allies') so the
    pool clears as many armies as possible; an army is only charged if fully covered.
    """
    # source: [army_name, clan, location, remaining capacity]
    sources: list[list] = []
    needy: list[tuple[float, str, str, str]] = []  # (deficit, name, clan, loc)
    recovered: list[str] = []

    for army in armies:
        total = _army_unit_total(army)
        if total <= 0:
            continue
        name = army.get("army_name", "")
        clan = army.get("clan", "")
        loc = (army.get("location") or "").strip()
        if not army.get("retreated"):
            sources.append([name, clan, loc, float(total)])
            continue
        added = army.get("_retreat_reinforcements", 0)
        pre_size = total - added
        if pre_size <= 0:
            continue
        need = game().combat["retreat_recovery"] * pre_size
        if added >= need:
            recovered.append(name)
            if added > need:
                sources.append([name, clan, loc, added - need])
        else:
            needy.append((need - added, name, clan, loc))

    for deficit, name, clan, loc in sorted(needy):
        eligible = sorted(
            (
                s
                for s in sources
                if s[0] != name
                and s[2] == loc
                and s[3] > 0
                and (s[1] == clan or _both_allied(clan, s[1], diplo_grid))
            ),
            key=lambda s: (s[1] != clan, s[0]),
        )
        if sum(s[3] for s in eligible) < deficit:
            continue
        for s in eligible:
            spent = min(s[3], deficit)
            s[3] -= spent
            deficit -= spent
            if deficit <= 0:
                break
        recovered.append(name)

    return recovered


def _mark_province_captured(cog: "ResolversCog", province: str) -> None:
    """Record that ``province`` changed hands during the current battle pass.

    Assaults and the surrounding field battles resolve simultaneously, so a clan
    can take a fortress before the field battle is evaluated. Tracking captures
    lets the fortress step refuse a same-cycle retreat into a fortress that was
    just seized (see ``_was_captured_this_cycle``). The set is reset at the top
    of ``resolve_battles`` and never persists past a single resolution pass.
    """
    tracked = getattr(cog, "_provinces_captured_this_cycle", None)
    if not isinstance(tracked, set):
        tracked = set()
        cog._provinces_captured_this_cycle = tracked
    tracked.add(province)


def _was_captured_this_cycle(cog: "ResolversCog", province: str) -> bool:
    """True if ``province`` changed hands earlier in this battle pass."""
    tracked = getattr(cog, "_provinces_captured_this_cycle", None)
    return isinstance(tracked, set) and province in tracked


def _leader_checked_armies(cog: "ResolversCog") -> set[str]:
    """Armies whose leader already took a death/capture roll this battle pass.

    Reset at the top of ``resolve_battles``; consulted by the siege-train capture
    pass so a leader whose army was wiped out in battle is not rolled twice.
    """
    tracked = getattr(cog, "_leader_checked_army_names", None)
    if not isinstance(tracked, set):
        tracked = set()
        cog._leader_checked_army_names = tracked
    return tracked


def _get_fortress_capacity(level: int) -> int:
    """Garrison capacity for a fortress at the given level. 0 if destroyed."""
    fortress = game().fortress_levels.get(level)
    return fortress.capacity if fortress else 0


def _sample_firearm_recovery(guns_available: int, rate: float) -> int:
    """Return guns actually recovered from the battlefield via a normal distribution.

    Mean = rate * guns_available, where rate is the gun_recovery tech effect.
    Sigma = combat.gun_recovery_spread * guns_available (pool-relative luck, independent of tech).
    Result is clamped to [0, guns_available] and rounded to the nearest integer.
    """
    if not guns_available:
        return 0
    mean = rate * guns_available
    sigma = game().combat["gun_recovery_spread"] * guns_available
    return max(0, min(guns_available, round(random.gauss(mean, sigma))))


def _calc_leader_cs(leader_char: dict, knowledge: list[dict]) -> int:
    """Return the CS bonus for a battle leader character."""
    name = leader_char.get("character_name", "?")
    faction = leader_char.get("faction", "")
    raw_title = leader_char.get("title", "")
    title = raw_title.strip()

    lk = next((k for k in knowledge if k.get("clan") == faction), None)
    base = game().combat["leader_strength"]
    tech_bonus = game().tech(lk, "leader_strength")
    title_bonus = game().officer(title, "leader_strength")
    cs = base + tech_bonus + title_bonus
    logger.debug(
        "battle_cs: leader=%r faction=%r title=%r (raw bytes=%r) "
        "base=%s tech_bonus=%s title_bonus=%s leader_cs=%s",
        name,
        faction,
        title,
        raw_title.encode(),
        base,
        tech_bonus,
        title_bonus,
        cs,
    )
    return cs


def _pick_battle_leader(armies: list[dict], roster: list[dict]) -> dict | None:
    """Select the battle leader for a combined side.

    Collects all active leaders (non-dead, non-captured) via leader_id across
    all armies on the side. Prefers titles with a leader bonus (by authority), then
    falls back to highest authority among remaining leaders.
    """
    leaders: list[dict] = []
    for army in armies:
        army_name = army.get("army_name", "?")
        leader_id = (army.get("leader_id") or "").strip()
        if not leader_id:
            logger.debug("battle_cs: army=%r has no leader_id — skipping", army_name)
            continue
        lc = next((r for r in roster if r.get("discord_id") == leader_id), None)
        if lc is None:
            logger.warning(
                "battle_cs: army=%r leader_id=%r not found in roster (%d entries)",
                army_name,
                leader_id,
                len(roster),
            )
            continue
        status = lc.get("status", "").lower()
        if status in ("dead", "captured"):
            logger.debug(
                "battle_cs: army=%r leader=%r excluded (status=%r)",
                army_name,
                lc.get("character_name"),
                status,
            )
            continue
        leaders.append(lc)

    if not leaders:
        army_names = [a.get("army_name", "?") for a in armies]
        logger.debug("battle_cs: no eligible leaders for armies=%r", army_names)
        return None

    commanders = [
        lc for lc in leaders if game().officer(lc.get("title"), "leader_strength")
    ]
    pool = commanders if commanders else leaders
    selected = max(pool, key=lambda lc: int(lc.get("authority") or 0))
    logger.debug(
        "battle_cs: selected leader=%r title=%r authority=%d from %d candidate(s)",
        selected.get("character_name"),
        selected.get("title"),
        int(selected.get("authority") or 0),
        len(leaders),
    )
    return selected


def _calculate_army_cs(
    army: dict,
    terrain: str,
    roster: list[dict],
    knowledge: list[dict],
    *,
    include_leader: bool = True,
    clans: list[dict] = (),
) -> int:
    """Calculate total combat strength for one army."""
    pack = game()
    counts = {slot: int(army.get(slot) or 0) for slot in pack.fighters}
    elites = sum(counts[slot] for slot in pack.elites)
    basic_units = sum(counts.values()) - elites

    units_cs: float = 0
    for slot, count in counts.items():
        unit = pack.units[slot]
        units_cs += count * unit.terrain_strength.get(terrain, unit.strength)
        if unit.paired_with:
            units_cs += min(count, counts.get(unit.paired_with, 0))

    # Elites fight better with basic units around them.
    faction = army.get("clan", "")
    clan_k = _knowledge_of(knowledge, faction)
    rate = pack.combat["elite_support_rate"] + pack.tech(clan_k, "elite_support_rate")
    cap = pack.combat["elite_support_cap"] + pack.tech(clan_k, "elite_support_cap")
    groups = basic_units // pack.combat["levies_per_support"]
    support = min(groups * rate, elites * cap)

    clan_row_rep = next((c for c in clans if c.get("clan_name") == faction), None)
    rep_tier = _reputation_tier(int((clan_row_rep or {}).get("reputation_score") or 0))
    rep_mod = elites * pack.reputation.get(f"elite_strength_{rep_tier}", 0)
    if rep_tier == "honorable":
        # Every levy except the default type.
        others = basic_units - counts[pack.default_levy]
        rep_mod += round(others * pack.reputation["levy_strength_honorable"])

    units_cs = round(units_cs + support + rep_mod)

    leader_cs = 0
    if include_leader:
        leader_id = (army.get("leader_id") or "").strip()
        if leader_id:
            lc = next((r for r in roster if r.get("discord_id") == leader_id), None)
            if lc and lc.get("status", "").lower() not in ("dead", "captured"):
                leader_cs = _calc_leader_cs(lc, knowledge)

    logger.debug(
        "battle_cs: army=%r terrain=%r units=%s support=%s rep_mod=%s "
        "units_cs=%d leader_cs=%d total=%d",
        army.get("army_name"),
        terrain,
        counts,
        support,
        rep_mod,
        units_cs,
        leader_cs,
        units_cs + leader_cs,
    )
    return units_cs + leader_cs


def _calc_combined_side_cs(
    armies: list[dict],
    terrain: str,
    roster: list[dict],
    knowledge: list[dict],
    clans: list[dict] = (),
) -> int:
    """Calculate CS for a combined side: sum unit CS across all armies, add one leader bonus."""
    per_army_cs = [
        (
            a.get("army_name", "?"),
            _calculate_army_cs(
                a, terrain, roster, knowledge, include_leader=False, clans=clans
            ),
        )
        for a in armies
    ]
    units_cs = sum(cs for _, cs in per_army_cs)
    leader = _pick_battle_leader(armies, roster)
    leader_cs = _calc_leader_cs(leader, knowledge) if leader else 0
    total = units_cs + leader_cs
    logger.debug(
        "battle_cs: combined side armies=%r units_cs=%d leader=%r leader_cs=%d total_cs=%d",
        [name for name, _ in per_army_cs],
        units_cs,
        leader.get("character_name") if leader else None,
        leader_cs,
        total,
    )
    return total


def _get_river_mod(
    from_province: str, to_province: str, connections: list[dict]
) -> int:
    """Return the crossing penalty for moving from_province → to_province.

    Set by the pack's combat.crossing_penalty and combat.river_penalty.
    """
    edge = next(
        (
            e
            for e in connections
            if {e["province_a"], e["province_b"]} == {from_province, to_province}
        ),
        None,
    )
    if edge is None:
        logger.debug(
            "battle_crossing: %r→%r no connection found — penalty 0",
            from_province,
            to_province,
        )
        return 0
    if edge.get("has_crossing"):
        logger.debug(
            "battle_crossing: %r→%r ocean crossing", from_province, to_province
        )
        return game().combat["crossing_penalty"]
    if edge.get("has_river"):
        logger.debug(
            "battle_crossing: %r→%r river crossing", from_province, to_province
        )
        return game().combat["river_penalty"]
    logger.debug(
        "battle_crossing: %r→%r no river/crossing — penalty 0",
        from_province,
        to_province,
    )
    return 0


def _side_river_mod(
    side_armies: list[dict],
    province: str,
    army_previous_locations: dict[str, str],
    connections: list[dict],
) -> int:
    """Return the river crossing penalty for a combined side.

    Only applies if a strict majority (>50%) of the side's total troops crossed
    a river or ocean to reach the province. The penalty value reflects whichever
    crossing type (river or ocean) carried the most crossing troops.
    """
    crossing_troops: dict[int, int] = {}  # river_mod → troop count
    non_crossing_troops = 0

    for army in side_armies:
        units = _army_unit_total(army)
        if units == 0:
            continue
        prev = army_previous_locations.get(army.get("army_name", ""))
        if not prev:
            non_crossing_troops += units
            continue
        mod = _get_river_mod(prev, province, connections)
        if mod != 0:
            crossing_troops[mod] = crossing_troops.get(mod, 0) + units
        else:
            non_crossing_troops += units

    total_crossing = sum(crossing_troops.values())
    total_troops = total_crossing + non_crossing_troops
    if total_troops == 0 or total_crossing <= total_troops / 2:
        return 0

    # Majority crossed — pick the penalty type used by the most crossing troops
    return max(crossing_troops, key=lambda m: crossing_troops[m])


def _calculate_damage(cs: int, roll: int, terrain_mod: int, river_mod: int = 0) -> int:
    """Damage = ROUND((terrain + roll + river) / 100 * cs)."""
    return round((terrain_mod + roll + river_mod) / 100 * cs)


def _apply_casualties(army: dict, damage: int) -> dict[str, int]:
    """Apply damage proportionally. Returns {col: new_count} for changed columns only."""
    order = game().casualty_order
    counts = {col: int(army.get(col) or 0) for col in order}
    total = sum(counts.values())
    if total == 0 or damage <= 0:
        return {}
    damage = min(damage, total)

    new_counts = dict(counts)
    total_removed = 0
    for col in order:
        if counts[col] == 0:
            continue
        lost = math.floor(damage * counts[col] / total)
        new_counts[col] = counts[col] - lost
        total_removed += lost

    remainder = damage - total_removed
    for col in order:
        if remainder <= 0:
            break
        if new_counts[col] > 0:
            take = min(remainder, new_counts[col])
            new_counts[col] -= take
            remainder -= take

    return {col: new_counts[col] for col in order if new_counts[col] != counts[col]}


def _distribute_side_damage(
    side_armies: list[dict], damage: int
) -> tuple[dict[str, int], list[tuple[str, dict]]]:
    """Distribute `damage` across allied armies proportionally by unit count.

    Returns (army_casualties, army_updates) where:
      - army_casualties: {army_name: actual_casualties} for logging/checks
      - army_updates: [(army_name, cas_updates)] for bulk DB write

    Uses a remainder loop (mirroring _apply_casualties) so math.floor rounding
    never silently drops damage points when a side has multiple allied armies.
    Mutates each army dict in-place with the applied casualty updates.
    """
    side_total = sum(_army_unit_total(a) for a in side_armies)
    if side_total == 0 or damage <= 0:
        return {a.get("army_name", ""): 0 for a in side_armies}, []
    damage = min(damage, side_total)

    allotments: dict[str, int] = {}
    total_allotted = 0
    for army in side_armies:
        name = army.get("army_name", "")
        army_total = _army_unit_total(army)
        allotted = math.floor(damage * army_total / side_total)
        allotments[name] = allotted
        total_allotted += allotted

    remainder = damage - total_allotted
    for army in side_armies:
        if remainder <= 0:
            break
        name = army.get("army_name", "")
        available = _army_unit_total(army) - allotments[name]
        if available > 0:
            take = min(remainder, available)
            allotments[name] += take
            remainder -= take

    army_casualties: dict[str, int] = {}
    army_updates: list[tuple[str, dict]] = []
    for army in side_armies:
        name = army.get("army_name", "")
        if not name or _army_unit_total(army) == 0:
            continue
        army_damage = allotments.get(name, 0)
        cas_updates = _apply_casualties(army, army_damage)
        actual = sum(
            int(army.get(col) or 0) - cas_updates.get(col, int(army.get(col) or 0))
            for col in game().fighters
        )
        army_casualties[name] = actual
        if cas_updates:
            army_updates.append((name, cas_updates))
            army.update(cas_updates)

    return army_casualties, army_updates


def _leader_death_chance(pct: float) -> float:
    """Chance of a leader's death, rising with the share of their army lost.

    None below combat.leader_risk_from, leader_death_min there, leader_death_max at 100%.
    """
    rules = game().combat
    start, low = rules["leader_risk_from"], rules["leader_death_min"]
    if pct < start:
        return 0.0
    if start >= 1:
        return low
    return low + (rules["leader_death_max"] - low) * ((pct - start) / (1 - start)) ** 2


def _bfs_retreat(
    start_province: str,
    clan: str,
    provinces: list[dict],
    connections: list[dict],
    armies: list[dict],
    diplo_grid: list[dict],
    winter: bool = False,
) -> str | None:
    """BFS from start_province. Returns the nearest own or allied province.

    The search passes through any province free of hostile armies (including
    neutral ones) but never through a province holding a hostile army. Among
    candidates at the same distance, own territory beats allied territory.

    Returns None immediately if winter=True — armies cannot retreat in winter.
    """
    if winter:
        return None
    adjacency: dict[str, list[str]] = {}
    for edge in connections:
        a, b = edge.get("province_a", ""), edge.get("province_b", "")
        if a and b:
            adjacency.setdefault(a, []).append(b)
            adjacency.setdefault(b, []).append(a)

    province_owner: dict[str, str] = {
        p.get("province_name", ""): p.get("controlled_by", "") for p in provinces
    }

    visited = {start_province}
    frontier = deque([start_province])

    # Expand one distance ring at a time so own territory is preferred over
    # allied territory at the same distance, regardless of discovery order.
    while frontier:
        next_frontier: deque[str] = deque()
        candidates: list[tuple[int, str]] = []
        for current in frontier:
            for neighbor in adjacency.get(current, []):
                if neighbor in visited:
                    continue
                visited.add(neighbor)
                armies_here = [
                    a
                    for a in armies
                    if a.get("location", "").strip() == neighbor
                    and _army_unit_total(a) > 0
                ]
                all_friendly = all(
                    a.get("clan") == clan
                    or _both_allied(clan, a.get("clan", ""), diplo_grid)
                    for a in armies_here
                )
                if not all_friendly:
                    continue  # hostile army present — do not traverse through it
                owner = province_owner.get(neighbor, "")
                if owner == clan:
                    candidates.append((2, neighbor))
                elif owner and _both_allied(clan, owner, diplo_grid):
                    candidates.append((1, neighbor))
                # neutral province — not a valid retreat target, but passable
                next_frontier.append(neighbor)
        if candidates:
            candidates.sort(key=lambda x: -x[0])
            return candidates[0][1]
        frontier = next_frontier
    return None


def _battle_captor(
    state: "GameState", armies: list[dict], province: str, loser_clan: str
) -> str:
    """Return the clan that takes a routed leader prisoner, or "" if none.

    That is the strongest enemy army still holding the field. Assaults only pass
    the besieging armies here, so fall back to the clan controlling the province.
    """
    victors = [
        a
        for a in armies
        if a.get("clan") not in (loser_clan, "", None, "NPC")
        and not a.get("retreated")
        and _army_unit_total(a) > 0
    ]
    if victors:
        return max(victors, key=_army_unit_total)["clan"]
    province_row = next(
        (p for p in state.provinces if p.get("province_name") == province), {}
    )
    controller = province_row.get("controlled_by") or ""
    return "" if controller in (loser_clan, "NPC") else controller


async def _leader_death_check(
    cog: "ResolversCog",
    state: "GameState",
    province_armies: list[dict],
    army_casualties: dict[str, int],
    army_original_totals: dict[str, int],
    province: str,
) -> set[str]:
    """Apply leader death/capture checks for all armies in a province.

    Returns the set of discord_ids that were captured or killed, so callers
    can suppress retreat location updates for those characters.
    """
    guild = cog.bot.get_guild(cog.bot.config.guild_id)
    graveyard = cog._get_named_channel("graveyard")
    world_decs = cog._get_named_channel("world_decs")
    affected: set[str] = set()
    checked = _leader_checked_armies(cog)

    for army in province_armies:
        army_name = army.get("army_name", "")
        original = army_original_totals.get(army_name, 0)
        casualties = army_casualties.get(army_name, 0)
        if original == 0:
            continue
        checked.add(army_name)
        if casualties / original < game().combat["leader_risk_from"]:
            continue

        leader_id = (army.get("leader_id") or "").strip()
        if not leader_id:
            continue

        pct = casualties / original
        p = _leader_death_chance(pct)
        r = random.random()

        band = game().combat["leader_capture_band"]
        lower = max(p - band, 0.0)
        in_capture_zone = lower <= r < p + band
        dies = r < lower

        if not dies and not in_capture_zone:
            continue

        leader_char = next(
            (rc for rc in state.roster if rc.get("discord_id") == leader_id), None
        )
        if not leader_char:
            continue

        if in_capture_zone:
            if not game().has("captivity"):
                continue
            # Victorious armies (those that held the field) cannot be captured —
            # the opposing side already fled.  Treat the roll as a pass.
            if not army.get("retreated"):
                continue
            affected.add(leader_id)
            name = leader_char.get("character_name", "Unknown")
            faction = leader_char.get("faction", "Unknown")
            captor = _battle_captor(state, province_armies, province, faction)
            await char_queries.update_character(
                cog.bot.db,
                leader_id,
                status="captured",
                capturing_clan=captor or None,
            )
            await army_queries.update_army(cog.bot.db, army_name, leader_id="")
            if captor:
                # Held at the captor's capital, like every other capture path.
                jail_capital = await _create_jail_thread(
                    cog.bot,
                    guild,
                    leader_id,
                    name,
                    captor,
                    getattr(cog, "_absent_member_ids", None),
                )
                if jail_capital:
                    await char_queries.update_character(
                        cog.bot.db, leader_id, current_location=jail_capital
                    )
                    leader_char["current_location"] = jail_capital
            await cog._append_character_log(
                leader_char, state, units_lost=casualties, battles_lost=1
            )
            await cog._post_to_channel(
                world_decs,
                f"**{name}** of **{faction}** was captured in battle at **{province}**.",
            )
        else:
            # dies
            affected.add(leader_id)
            await char_queries.update_character(
                cog.bot.db, leader_id, status="dead", title="", faction=""
            )
            await army_queries.update_army(cog.bot.db, army_name, leader_id="")
            # Remove Discord title/Daimyo roles (faction role is kept on death)
            if guild and leader_id and not is_npc_id(leader_id):
                member = guild.get_member(int(leader_id))
                if member:
                    role_names = [game().leader_title]
                    title = leader_char.get("title", "").strip()
                    if title and title.lower() != "daimyo":
                        role_names.append(title)
                    roles_to_remove = [
                        rr
                        for rname in role_names
                        if rname
                        and (rr := discord.utils.get(guild.roles, name=rname))
                        and rr in member.roles
                    ]
                    if roles_to_remove:
                        try:
                            await member.remove_roles(*roles_to_remove)
                        except Exception:
                            logger.warning(
                                "resolve_battles: could not remove roles from %r",
                                leader_id,
                            )
            await cog._append_character_log(
                leader_char, state, units_lost=casualties, battles_lost=1
            )
            name = leader_char.get("character_name", "Unknown")
            faction = leader_char.get("faction", "Unknown")
            await cog._post_to_channel(
                graveyard,
                f"**{name}** of **{faction}** was killed in battle at **{province}**.",
            )

    return affected


async def _apply_capture_reputation(
    cog: "ResolversCog",
    state: "GameState",
    province: str,
    winner_clan: str,
    controller: str,
    mon_seized: int,
) -> None:
    """Reputation consequences of a province changing control (battle or occupation).

    - undeclared_capture to the captor if no ``at_war`` relation exists with the previous controller.
    - pillage_per_money × Mon seized to the previous controller when the capture pillaged the
      tax stockpile (same "Province Pillaged" rule as ``_check_pillage``).
    - Counts the capture toward the captor's pending war-declaration reputation
      tally. A declarer who loses a province is not penalized for it.
    """
    if not controller or controller == "NPC" or controller == winner_clan:
        return

    at_war_capture = any(
        {r.get("clan_a"), r.get("clan_b")} == {winner_clan, controller}
        for r in state.clan_relations
        if r.get("state") == "at_war"
    )
    if not at_war_capture:
        await _update_rep_notify(
            cog,
            winner_clan,
            game().rep("undeclared_capture"),
            state=state,
            reason=f"Captured {province} without declaration of war",
        )

    if mon_seized > 0:
        await _update_rep_notify(
            cog,
            controller,
            mon_seized * game().rep("pillage_per_money"),
            state=state,
            reason=f"Province pillaged (−{mon_seized} Mon seized from {province})",
        )

    if not isinstance(getattr(cog, "_war_declared_pending_rep", None), dict):
        cog._war_declared_pending_rep = {}
    _pending = cog._war_declared_pending_rep.get((winner_clan, controller))
    if _pending is not None:
        _pending["count"] += 1


async def _handle_uncontested_occupation(
    cog: "ResolversCog",
    province: str,
    province_row: dict,
    province_armies: list[dict],
    occupying_clans: set[str],
    state: "GameState",
    umpire_channel,
) -> None:
    """Capture a province when occupying armies are uncontested and hostile to the controller.

    A province is captured when:
    - The controller is not part of the occupying side.
    - At least one occupying clan is not mutually allied with the controller
      (_both_allied requires both sides to have declared; a one-sided declaration
      by the controller does not protect it).

    A province with no controller is captured too, unless a clanless army still
    holds it: those armies are not grouped into battle sides, so without this
    check they would be bypassed rather than fought. NPC armies are fought
    normally, but only hold an uncontrolled province; they never claim it.

    Control is awarded to the clan with the most total units on the occupying side.
    """
    controller = province_row.get("controlled_by") or ""
    if controller in occupying_clans:
        return  # already controlled by occupying side
    if not controller and (
        occupying_clans == {"NPC"} or _has_clanless_defenders(province_armies)
    ):
        return

    any_hostile = not controller or any(
        not _are_cooperating(clan, controller, state.diplo_grid)
        for clan in occupying_clans
    )
    if not any_hostile:
        return  # every occupying clan is cooperating with the controller

    province_owner = province_row.get("province_owner", "")
    if province_owner and province_owner in occupying_clans:
        winner_clan = province_owner
    else:
        winner_army = max(
            (a for a in province_armies if a.get("clan", "") in occupying_clans),
            key=_army_unit_total,
            default=None,
        )
        if not winner_army:
            return
        winner_clan = winner_army.get("clan", "")

    # Pillage tax stockpile on uncontested capture (mirrors battle capture path).
    # Piety 5 on the losing controller blocks pillage.
    tax = int(province_row.get("tax_stockpile_current") or 0)
    controller_know = next(
        (k for k in state.knowledge if k.get("clan") == controller), None
    )
    can_pillage = tax > 0 and not _pillage_proof(controller_know, province_row)

    if can_pillage:
        await prov_queries.update_province(
            cog.bot.db, province, controlled_by=winner_clan, tax_stockpile_current=0
        )
        cog._tax_consumed_provinces.add(province)
        province_row["tax_stockpile_current"] = 0
        clan_row = next(
            (c for c in state.clans if c.get("clan_name") == winner_clan), None
        )
        if clan_row:
            current_treasury = int(clan_row.get("treasury_mon") or 0)
            await clan_queries.update_clan(
                cog.bot.db, winner_clan, treasury_mon=current_treasury + tax
            )
            clan_row["treasury_mon"] = current_treasury + tax
    else:
        await prov_queries.update_province(
            cog.bot.db, province, controlled_by=winner_clan
        )

    province_row["controlled_by"] = winner_clan
    _mark_province_captured(cog, province)

    await _apply_capture_reputation(
        cog,
        state,
        province,
        winner_clan,
        controller,
        tax if can_pillage else 0,
    )

    pillage_note = (
        f", seizing **{tax} Mon** from the tax stockpile" if can_pillage else ""
    )
    await cog._post_to_channel(
        umpire_channel,
        f"**{province}** was occupied uncontested and captured by **{winner_clan}**{pillage_note}.",
    )
    for clan in occupying_clans:
        ch = cog._get_named_channel(f"{clan.lower()}_orders")
        clan_armies = [
            a.get("army_name", "?") for a in province_armies if a.get("clan") == clan
        ]
        if clan == winner_clan and can_pillage:
            await cog._post_to_channel(
                ch,
                f"**{', '.join(clan_armies)}** occupied **{province}** uncontested — province captured by **{winner_clan}**, seizing **{tax} Mon** from the tax stockpile.",
            )
        else:
            await cog._post_to_channel(
                ch,
                f"**{', '.join(clan_armies)}** occupied **{province}** uncontested — province captured by **{winner_clan}**.",
            )


async def _award_battle_authority(
    db,
    winning_armies: list[dict],
    affected_leaders: set[str],
    roster: list[dict],
) -> None:
    """Award authority for winning a battle.

    How much the battle leader and each winning faction's daimyo get is in the pack's
    `authority` settings.
    Characters in affected_leaders (dead/captured this battle) are skipped.
    """
    updates: dict[str, int] = {}

    leader = _pick_battle_leader(winning_armies, roster)
    if leader:
        leader_id = leader.get("discord_id", "")
        if leader_id and leader_id not in affected_leaders:
            updates[leader_id] = (
                updates.get(leader_id, int(leader.get("authority") or 0))
                + game().authority["battle_leader"]
            )

    winning_factions = {a.get("clan", "") for a in winning_armies if a.get("clan")}
    for faction in winning_factions:
        daimyo = next(
            (
                r
                for r in roster
                if r.get("faction") == faction
                and r.get("title", "").strip().lower() == "daimyo"
                and r.get("status", "").lower() not in ("dead", "captured")
            ),
            None,
        )
        if daimyo:
            did = daimyo.get("discord_id", "")
            if did and did not in affected_leaders:
                base = int(daimyo.get("authority") or 0)
                updates[did] = (
                    updates.get(did, base) + game().authority["battle_faction_leader"]
                )

    for char_id, new_authority in updates.items():
        await char_queries.update_character(db, char_id, authority=new_authority)


async def _capture_undefended_siege_trains(
    cog: "ResolversCog", state: "GameState"
) -> None:
    """Capture armies made up only of siege weapons that share a province with
    a hostile combat army and have no friendly/allied combat army to protect them.

    The capture counts as 100% casualties: the strongest hostile army in the
    province seizes the siege weapons, the army is deleted, and its leader goes
    through the normal battle death/capture check at 100% losses.

    Runs after battles, so it also covers armies whose combat units were wiped
    out or disbanded this pass (they stay in ``state.armies`` with their siege
    weapons). Their leader already rolled in that battle, so they are not
    rolled again.
    """
    umpire = cog._get_named_channel("umpire")
    already_rolled = _leader_checked_armies(cog)

    for army in state.armies:
        army_name = army.get("army_name", "")
        weapons = _siege_total(army)
        province = (army.get("location") or "").strip()
        clan = army.get("clan", "")
        if weapons <= 0 or not province or _army_unit_total(army) > 0:
            continue

        combat_here = [
            a
            for a in state.armies
            if a is not army
            and (a.get("location") or "").strip() == province
            and _army_unit_total(a) > 0
            and a.get("clan")
        ]
        protected = any(
            a.get("clan") == clan or _are_cooperating(clan, a["clan"], state.diplo_grid)
            for a in combat_here
        )
        hostile = [
            a
            for a in combat_here
            if a.get("clan") != clan
            and not _are_cooperating(clan, a["clan"], state.diplo_grid)
        ]
        if protected or not hostile:
            continue

        captor_army = max(hostile, key=_army_unit_total)
        captor_clan = captor_army.get("clan", "")
        captor_name = captor_army.get("army_name", "")

        # Leader check at 100% casualties; retreated=True makes capture possible.
        # Skipped when the leader already rolled for this army in a battle.
        army["retreated"] = True
        if army_name not in already_rolled:
            await _leader_death_check(
                cog,
                state,
                [army, *hostile],
                {army_name: weapons},
                {army_name: weapons},
                province,
            )

        train = game().unit_list(army, game().siege_units)
        gained = _siege_gained(captor_army, army)
        captor_army.update(gained)
        await army_queries.update_army(cog.bot.db, captor_name, **gained)
        army.update(dict.fromkeys(game().siege_units, 0))
        await army_queries.delete_army(cog.bot.db, army_name)

        await cog._post_to_channel(
            cog._get_named_channel(f"{clan.lower()}_orders"),
            f"**{army_name}** — an undefended siege train of "
            f"**{train}** — was captured by **{captor_clan}** at **{province}**.",
        )
        await cog._post_to_channel(
            cog._get_named_channel(f"{captor_clan.lower()}_orders"),
            f"**{captor_name}** captured **{train}** from "
            f"**{clan}**'s undefended army **{army_name}** at **{province}**.",
        )
        await cog._post_to_channel(
            umpire,
            f"**{province}**: siege-only army **{army_name}** ({clan}, {train}) "
            f"captured by **{captor_name}** ({captor_clan}).",
        )


async def resolve_battles(cog: "ResolversCog", state: "GameState") -> None:
    """Resolve all army battles after turn resolution."""
    # Provinces whose control changes during THIS pass (assault surrenders, open
    # battle captures, uncontested occupations). Assaults and field battles are
    # simultaneous, so a side may not retreat into / garrison a fortress it just
    # captured in the same pass.
    cog._provinces_captured_this_cycle: set[str] = set()
    cog._leader_checked_army_names = set()

    # Clear retreat flag for armies that received sufficient reinforcements this turn.
    # Reinforcements are a shared, finite pool — see _plan_retreat_recovery. A recovered
    # army has its disbanding penalty waived.
    retreat_recovered: list[tuple[str, dict]] = []
    umpire_ch = cog._get_named_channel("umpire")
    recovered_names = set(_plan_retreat_recovery(state.armies, state.diplo_grid))
    for army in state.armies:
        army_name = army.get("army_name", "")
        if army_name not in recovered_names:
            continue
        army["retreated"] = False
        retreat_recovered.append((army_name, {"retreated": False}))
        await cog._post_to_channel(
            umpire_ch,
            f"**{army_name}** ({army.get('clan', '')}) recovered from retreat — reinforcements restored combat readiness.",
        )

    if retreat_recovered:
        await army_queries.update_armies_bulk(cog.bot.db, retreat_recovered)

    # Collect armies that retreated last turn — these will be disbanded if attacked again
    previously_retreated: set[str] = {
        a.get("army_name", "")
        for a in state.armies
        if a.get("retreated") and _army_unit_total(a) > 0
    }
    disbanded_this_turn: set[str] = set()

    # Pre-battle: trim any overfilled garrison down to fortress capacity and
    # spill the excess into a new field army for the controlling clan.
    for _frow in state.fortress_status:
        _level = int(_frow.get("fortress_level") or 0)
        if _level <= 0:
            continue
        _province = (_frow.get("province_name") or "").strip()
        _controller = next(
            (
                p.get("controlled_by", "")
                for p in state.provinces
                if p.get("province_name") == _province
            ),
            "",
        )
        _def_know = next(
            (k for k in state.knowledge if k.get("clan") == _controller),
            None,
        )
        _capacity = _garrison_capacity(_level, _def_know)
        _total = _army_unit_total(_frow)
        _excess = _total - _capacity
        if _excess <= 0:
            continue
        # Compute per-column trimmed values and how much was removed (least-valuable first).
        _trim_to: dict[str, int] = {}
        _spilled: dict[str, int] = dict.fromkeys(game().fighters, 0)
        _rem = _excess
        for _col in game().casualty_order:
            if _rem <= 0:
                break
            _have = int(_frow.get(_col) or 0)
            _take = min(_rem, _have)
            if _take:
                _trim_to[_col] = _have - _take
                _spilled[_col] = _take
                _rem -= _take
        await prov_queries.update_fortress(cog.bot.db, _province, **_trim_to)
        _frow.update(_trim_to)

        if _controller and any(v > 0 for v in _spilled.values()):
            _overflow_army: dict = {
                "army_name": generate_name(),
                "location": _province,
                "clan": _controller,
                "leader_id": "",
            }
            _overflow_army.update(_spilled)
            await army_queries.create_army(cog.bot.db, _overflow_army)
            state.armies.append(_overflow_army)

    # Group non-empty armies by province
    by_province: dict[str, list[dict]] = {}
    for army in state.armies:
        loc = (army.get("location") or "").strip()
        if loc and _army_unit_total(army) > 0:
            by_province.setdefault(loc, []).append(army)

    # Also collect all provinces with active sieges (garrison is inside fortress, not a field army)
    siege_provinces = {
        f.get("province_name", "").strip()
        for f in state.fortress_status
        if f.get("siege_status") == "Besieged"
    }
    all_contested_provinces = set(by_province.keys()) | siege_provinces

    shogun_opportunity_granted: set[str] = set()

    for province in all_contested_provinces:
        province_armies = by_province.get(province, [])
        clans_here = list({a.get("clan", "") for a in province_armies if a.get("clan")})

        fortress_row = next(
            (f for f in state.fortress_status if f.get("province_name") == province),
            None,
        )

        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province), None
        )
        if not province_row:
            continue
        terrain = province_row.get("province_terrain", "")
        umpire = cog._get_named_channel("umpire")

        # Active siege path: garrison is inside fortress (not a field army), so
        # we only need the besieger(s) present as field armies.
        if fortress_row and fortress_row.get("siege_status") == "Besieged":
            current_controller = province_row.get("controlled_by", "")
            besieger_armies_here = [
                a
                for a in province_armies
                if a.get("clan", "") != current_controller
                and a.get("clan")
                and not _are_cooperating(
                    a.get("clan", ""),
                    current_controller,
                    state.diplo_grid,
                )
            ]
            if not besieger_armies_here:
                # Siege abandoned — no besieging field army remains; auto-lift
                await prov_queries.update_fortress(
                    cog.bot.db, province, siege_status=""
                )
                fortress_row["siege_status"] = ""
                if current_controller:
                    controller_ch = cog._get_named_channel(
                        f"{current_controller.lower()}_orders"
                    )
                    await cog._post_to_channel(
                        controller_ch,
                        f"The siege of **{province}** has been lifted — no besieging forces remain.",
                    )
                continue

            assaulting = getattr(cog, "_assaulting_armies", set())
            siege_weapon_count = getattr(cog, "_siege_weapon_orders", {}).get(
                province, 0
            )

            assaulting_clans = {
                a.get("clan", "")
                for a in besieger_armies_here
                if a.get("army_name", "") in assaulting and a.get("clan")
            }
            fortress_destroyed = False
            if assaulting_clans and siege_weapon_count > 0:
                # Ordered siege weapons fire before the assault goes in. If they
                # destroy the fortress, the garrison has already fought in the
                # open field and there are no walls left to assault.
                fortress_destroyed = await _bombard_fortress(
                    cog,
                    province,
                    fortress_row,
                    {current_controller}
                    | {a.get("clan", "") for a in besieger_armies_here},
                    province_armies,
                    province_row,
                    state,
                    umpire,
                    siege_weapon_count,
                )
            if assaulting_clans and not fortress_destroyed:
                # Build assault force: ordering clans + their mutual allies
                assault_participant_clans: set[str] = set()
                for clan in assaulting_clans:
                    assault_participant_clans.add(clan)
                    for other in besieger_armies_here:
                        other_clan = other.get("clan", "")
                        if (
                            other_clan
                            and other_clan != clan
                            and _are_cooperating_ctx(
                                clan,
                                other_clan,
                                current_controller,
                                state.diplo_grid,
                            )
                        ):
                            assault_participant_clans.add(other_clan)
                assault_armies = [
                    a
                    for a in besieger_armies_here
                    if a.get("clan", "") in assault_participant_clans
                ]
                await _handle_assault(
                    cog,
                    province,
                    fortress_row,
                    province_row,
                    assault_armies,
                    state,
                    umpire,
                )
                # Re-filter after assault: retreated armies moved out in-memory
                province_armies = [
                    a
                    for a in province_armies
                    if (a.get("location") or "").strip() == province
                    and _army_unit_total(a) > 0
                ]
                clans_here = list(
                    {a.get("clan", "") for a in province_armies if a.get("clan")}
                )
            elif not fortress_destroyed:
                besieger_clans = {a.get("clan", "") for a in besieger_armies_here}
                sides: list[set[str]] = [{current_controller}, besieger_clans]
                await _handle_active_siege(
                    cog,
                    province,
                    fortress_row,
                    sides,
                    province_armies,
                    province_row,
                    state,
                    umpire,
                    siege_weapon_count=siege_weapon_count,
                )

            # Fall through to open field battle if multiple hostile field-army clans present.
            # Garrison is in fortress_status (not province_armies) so it never appears here.
            if len(clans_here) < 2:
                continue
            # else: fall through to the BFS grouping + _resolve_open_battle below

        # Open battle: need 2+ clans in the field
        if len(clans_here) < 2:
            if clans_here:
                await _handle_uncontested_occupation(
                    cog,
                    province,
                    province_row,
                    province_armies,
                    set(clans_here),
                    state,
                    umpire,
                )
            continue

        battle_controller = province_row.get("controlled_by", "")

        # Observer clans stand aside: mutually allied with every other clan present.
        observer_clans: set[str] = _compute_observer_clans(
            clans_here,
            battle_controller,
            state.diplo_grid,
        )

        # Non-transitive cooperation grouping — exclude observers. Each side is
        # a clique, so a clan allied to both belligerents cannot bridge two
        # hostile blocs into one side and suppress the battle.
        sides = _group_battle_sides(
            set(clans_here) - observer_clans,
            battle_controller,
            state.diplo_grid,
            state.clan_relations,
        )

        # Armies that will actually participate — observer armies stand aside
        battle_armies = [
            a for a in province_armies if a.get("clan", "") not in observer_clans
        ]

        if len(sides) < 2:
            # Don't grant uncontested control while a garrison is still holding the
            # fortress — control can only change once the garrison surrenders.
            siege_active = (
                fortress_row is not None
                and fortress_row.get("siege_status") == "Besieged"
            )
            if not siege_active:
                if sides:
                    occupying = sides[0]
                    armies_for_cap = battle_armies
                else:
                    # All present clans are mutual allies — no battle, but they still
                    # collectively occupy the province (one-sided betrayal scenario).
                    occupying = set(clans_here)
                    armies_for_cap = province_armies
                await _handle_uncontested_occupation(
                    cog,
                    province,
                    province_row,
                    armies_for_cap,
                    occupying,
                    state,
                    umpire,
                )
            continue

        # Notify observer clans and umpire that they are standing aside
        if observer_clans:
            combatants = " and ".join(sorted({c for side in sides for c in side}))
            for clan in observer_clans:
                ch = cog._get_named_channel(f"{clan.lower()}_orders")
                await cog._post_to_channel(
                    ch,
                    f"A battle is occurring in **{province}** between **{combatants}**. "
                    f"Your forces stand aside — you are allied with clans on every side.",
                )
            await cog._post_to_channel(
                umpire,
                f"**{province}**: {', '.join(sorted(observer_clans))} stand(s) aside as observer(s) — allied across the battle lines.",
            )

        # Shogun aggression → war opportunity: if the shogun is involved in a
        # battle in a province NOT owned or controlled by the shogun, all
        # opposing clans that haven't cooperated with the shogun (no mutual
        # alliance) get a war opportunity.
        if state.shogun_clan:
            from bot.cogs._resolvers_army import _create_shogun_aggression_opportunity

            prov_owner = province_row.get("province_owner", "")
            prov_controller = province_row.get("controlled_by", "")
            shogun_in_neutral = (
                prov_owner != state.shogun_clan and prov_controller != state.shogun_clan
            )
            if shogun_in_neutral:
                shogun_side = next((s for s in sides if state.shogun_clan in s), None)
                if shogun_side is not None:
                    for side in sides:
                        if side is shogun_side:
                            continue
                        for faction in side:
                            if _are_cooperating(
                                state.shogun_clan,
                                faction,
                                state.diplo_grid,
                            ):
                                continue
                            if faction in shogun_opportunity_granted:
                                continue
                            shogun_opportunity_granted.add(faction)
                            await _create_shogun_aggression_opportunity(
                                cog, state, faction
                            )

        # Increment combats_fought for each at_war pair in this battle
        for i, side_a in enumerate(sides):
            for side_b in sides[i + 1 :]:
                for clan_a in side_a:
                    for clan_b in side_b:
                        at_war = any(
                            r.get("state") == "at_war"
                            and {r.get("clan_a"), r.get("clan_b")} == {clan_a, clan_b}
                            for r in state.clan_relations
                        )
                        if at_war:
                            await diplo_queries.increment_war_combats(
                                cog.bot.db, clan_a, clan_b
                            )

        # Steps 3-12: Open battle (observer armies excluded)
        await _resolve_open_battle(
            cog,
            province,
            terrain,
            sides,
            battle_armies,
            fortress_row,
            province_row,
            state,
            umpire,
            previously_retreated,
            disbanded_this_turn,
        )

    # Siege-weapon-only armies never fight (no combat units), so check them after
    # battles — against post-retreat positions — for capture by hostile armies.
    # This also catches armies wiped out this pass, seizing their weapons at once.
    await _capture_undefended_siege_trains(cog, state)

    # Clear Retreated flag for armies that survived without being attacked this turn
    stale_retreated = previously_retreated - disbanded_this_turn
    if stale_retreated:
        cleanup_updates: list[tuple[str, dict]] = []
        for army_name in stale_retreated:
            army = next(
                (a for a in state.armies if a.get("army_name") == army_name), None
            )
            if army and _army_unit_total(army) > 0:
                cleanup_updates.append((army_name, {"retreated": False}))
        if cleanup_updates:
            await army_queries.update_armies_bulk(cog.bot.db, cleanup_updates)

    # Apply proportional war-declaration reputation penalties now that all
    # battle/capture instances for the turn have been counted.
    if isinstance(getattr(cog, "_war_declared_pending_rep", None), dict):
        for (faction, target), pending in cog._war_declared_pending_rep.items():
            count = pending.get("count", 0)
            if count <= 0:
                continue
            await _update_rep_notify(
                cog,
                faction,
                pending["rate"] * count,
                state=state,
                reason=f"Declared war on {target}: {count} instance(s) of battle/capture",
            )


async def _apply_siege_surrender(
    cog: "ResolversCog",
    province: str,
    province_row: dict,
    state: "GameState",
    besieger_armies: list[dict],
    umpire_channel,
) -> None:
    """Clear the fortress and transfer province control to the winning besieger."""
    current_controller = province_row.get("controlled_by", "")
    field_clan_set = {a.get("clan", "") for a in besieger_armies if a.get("clan")}
    all_clans = field_clan_set | ({current_controller} if current_controller else set())

    clear: dict = {
        "siege_status": "",
        "siege_timer": 0,
        **dict.fromkeys(game().fighters, 0),
    }
    await prov_queries.update_fortress(cog.bot.db, province, **clear)

    besieger_clan = (
        max(
            field_clan_set,
            key=lambda c: sum(
                _army_unit_total(a) for a in besieger_armies if a.get("clan") == c
            ),
        )
        if field_clan_set
        else None
    )
    tax_seized = 0
    if besieger_clan:
        # Pillage tax stockpile on fortress capture (mirrors the open-battle and
        # uncontested-occupation capture paths). Piety 5 on the losing controller
        # blocks pillage.
        tax = int(province_row.get("tax_stockpile_current") or 0)
        controller_know = next(
            (k for k in state.knowledge if k.get("clan") == current_controller),
            None,
        )
        can_pillage = (
            tax > 0
            and bool(current_controller)
            and current_controller != besieger_clan
            and not _pillage_proof(controller_know, province_row)
        )
        if can_pillage:
            await prov_queries.update_province(
                cog.bot.db,
                province,
                controlled_by=besieger_clan,
                tax_stockpile_current=0,
            )
            province_row["tax_stockpile_current"] = 0
            if hasattr(cog, "_tax_consumed_provinces"):
                cog._tax_consumed_provinces.add(province)
            clan_row = next(
                (c for c in state.clans if c.get("clan_name") == besieger_clan), None
            )
            if clan_row:
                current_treasury = int(clan_row.get("treasury_mon") or 0)
                await clan_queries.update_clan(
                    cog.bot.db, besieger_clan, treasury_mon=current_treasury + tax
                )
                clan_row["treasury_mon"] = current_treasury + tax
            tax_seized = tax
        else:
            await prov_queries.update_province(
                cog.bot.db, province, controlled_by=besieger_clan
            )
        province_row["controlled_by"] = besieger_clan
        _mark_province_captured(cog, province)
        await _apply_capture_reputation(
            cog, state, province, besieger_clan, current_controller, tax_seized
        )

    # Sync fortress_row in memory so later processing in the same turn sees cleared state.
    fortress_row_mem = next(
        (f for f in state.fortress_status if f.get("province_name") == province), None
    )
    if fortress_row_mem is not None:
        for col in game().fighters:
            fortress_row_mem[col] = 0
        fortress_row_mem["siege_status"] = ""
        fortress_row_mem["siege_timer"] = 0

    msg = f"Garrison in **{province}** has surrendered. **{besieger_clan}** takes control."
    if tax_seized:
        msg += f" **{tax_seized} Mon** seized from the tax stockpile."
    await cog._post_to_channel(umpire_channel, msg)
    for clan in all_clans:
        ch = cog._get_named_channel(f"{clan.lower()}_orders")
        await cog._post_to_channel(ch, msg)


async def _handle_assault(
    cog: "ResolversCog",
    province: str,
    fortress_row: dict,
    province_row: dict,
    besieger_armies: list[dict],
    state: "GameState",
    umpire_channel,
) -> None:
    """Resolve an assault: immediate battle between besiegers and fortress garrison.

    Uses the same CS/damage/casualty helpers as _resolve_open_battle with fortress
    terrain modifiers. Garrison is a virtual in-memory army; never written via army_queries.
    The siege timer is NOT decremented regardless of outcome.
    """
    current_controller = province_row.get("controlled_by", "")
    province_terrain = province_row.get("province_terrain", "")
    fortress_level = int(fortress_row.get("fortress_level") or 1)
    terrain_key = "Fortress" if fortress_level == 1 else f"Fortress {fortress_level}"
    levels = game().fortress_levels
    fortress = levels.get(fortress_level) or levels[min(levels)]
    atk_mod, def_mod = fortress.attack, fortress.defend

    # Build garrison virtual army dict (in-memory only, never passed to army_queries)
    garrison_dict: dict = {"clan": current_controller}
    for col in game().fighters:
        garrison_dict[col] = int(fortress_row.get(col) or 0)

    # CS calculation
    attacker_cs = _calc_combined_side_cs(
        besieger_armies,
        province_terrain,
        state.roster,
        state.knowledge,
        clans=state.clans,
    )
    garrison_cs = _calculate_army_cs(
        garrison_dict,
        province_terrain,
        state.roster,
        state.knowledge,
        clans=state.clans,
    )

    # Separate d10 rolls per side
    attacker_roll = _roll()
    garrison_roll = _roll()

    dmg_to_garrison = _calculate_damage(attacker_cs, attacker_roll, atk_mod, 0)
    dmg_to_attackers = _calculate_damage(garrison_cs, garrison_roll, def_mod, 0)
    logger.debug(
        "assault: province=%r terrain=%r attacker_cs=%d attacker_roll=%d atk_mod=%d dmg_to_garrison=%d "
        "garrison_cs=%d garrison_roll=%d def_mod=%d dmg_to_attackers=%d",
        province,
        terrain_key,
        attacker_cs,
        attacker_roll,
        atk_mod,
        dmg_to_garrison,
        garrison_cs,
        garrison_roll,
        def_mod,
        dmg_to_attackers,
    )

    # Apply casualties to garrison (in-memory only)
    garrison_cas_updates = _apply_casualties(garrison_dict, dmg_to_garrison)
    garrison_actual_cas = sum(
        int(garrison_dict.get(col) or 0)
        - garrison_cas_updates.get(col, int(garrison_dict.get(col) or 0))
        for col in game().fighters
    )
    garrison_dict.update(garrison_cas_updates)
    garrison_new_total = _army_unit_total(garrison_dict)

    # Apply casualties to attacking armies (proportional, write to DB)
    attacker_total_units = sum(_army_unit_total(a) for a in besieger_armies)
    army_updates: list[tuple[str, dict]] = []
    army_casualties: dict[str, int] = {}
    army_original_totals: dict[str, int] = {
        a.get("army_name", ""): _army_unit_total(a) for a in besieger_armies
    }

    for army in besieger_armies:
        army_total = _army_unit_total(army)
        if attacker_total_units == 0 or army_total == 0:
            continue
        army_damage = math.floor(dmg_to_attackers * army_total / attacker_total_units)
        cas_updates = _apply_casualties(army, army_damage)
        actual_cas = sum(
            int(army.get(col) or 0) - cas_updates.get(col, int(army.get(col) or 0))
            for col in game().fighters
        )
        army_name_a = army.get("army_name", "")
        army_casualties[army_name_a] = actual_cas
        if cas_updates and army_name_a:
            army_updates.append((army_name_a, cas_updates))
            army.update(cas_updates)

    if army_updates:
        await army_queries.update_armies_bulk(cog.bot.db, army_updates)

    # Outcomes (non-mutually exclusive)
    garrison_routed = garrison_new_total == 0

    _attacker_original = sum(
        army_original_totals.get(a.get("army_name", ""), 0) for a in besieger_armies
    )
    _attacker_casualties = sum(
        army_casualties.get(a.get("army_name", ""), 0) for a in besieger_armies
    )
    attacker_routed = (
        bool(besieger_armies)
        and _attacker_original > 0
        and _attacker_casualties / _attacker_original >= game().combat["rout_share"]
    )

    if garrison_routed:
        await _apply_siege_surrender(
            cog, province, province_row, state, besieger_armies, umpire_channel
        )
    else:
        garrison_update = {
            col: int(garrison_dict.get(col) or 0) for col in game().fighters
        }
        # Inconclusive assault (neither side routed): timer decrements
        if not attacker_routed:
            timer = int(fortress_row.get("siege_timer") or 0)
            new_timer = timer - 1
            if new_timer <= 0:
                await _apply_siege_surrender(
                    cog, province, province_row, state, besieger_armies, umpire_channel
                )
                return
            garrison_update["siege_timer"] = new_timer
            fortress_row["siege_timer"] = new_timer
        await prov_queries.update_fortress(cog.bot.db, province, **garrison_update)

    # Process retreats before the leader death check so army["retreated"] reflects
    # this assault's outcome when the capture-zone check fires.
    leader_retreat_updates: list[tuple[str, dict]] = []
    if attacker_routed and not garrison_routed:
        retreat_updates: list[tuple[str, dict]] = []
        npc_armies_to_delete: list[str] = []
        armies_to_delete: list[str] = []
        rout = game().combat["rout_share"]
        for army in besieger_armies:
            army_name_a = army.get("army_name", "")
            original = army_original_totals.get(army_name_a, 0)
            casualties = army_casualties.get(army_name_a, 0)
            if original == 0 or (casualties / original) < rout:
                continue
            clan = army.get("clan", "")
            if clan == "NPC":
                npc_armies_to_delete.append(army_name_a)
                army.update(dict.fromkeys(game().fighters, 0))
                continue
            retreat_location = _bfs_retreat(
                province,
                clan,
                state.provinces,
                state.province_connections,
                state.armies,
                state.diplo_grid,
                winter=state.winter,
            )
            if retreat_location:
                retreat_updates.append(
                    (army_name_a, {"location": retreat_location, "retreated": True})
                )
                army["location"] = retreat_location
                army["retreated"] = True
                leader_id = (army.get("leader_id") or "").strip()
                if leader_id:
                    leader_retreat_updates.append(
                        (leader_id, {"current_location": retreat_location})
                    )
                    for rc in state.roster:
                        if rc.get("discord_id") == leader_id:
                            rc["current_location"] = retreat_location
                            break
            else:
                # Destroyed — no valid retreat province; delete the army record
                army["retreated"] = (
                    True  # destroyed armies treated as having fled for leader capture purposes
                )
                armies_to_delete.append(army_name_a)
                army.update(dict.fromkeys(game().fighters, 0))
        if retreat_updates:
            await army_queries.update_armies_bulk(cog.bot.db, retreat_updates)
        for npc_name in npc_armies_to_delete:
            await army_queries.delete_army(cog.bot.db, npc_name)
        for army_name in armies_to_delete:
            await army_queries.delete_army(cog.bot.db, army_name)

    # Leader death check runs after retreats so army["retreated"] correctly reflects
    # this assault's outcome (routed leaders become capturable, victorious ones do not).
    affected_leaders = await _leader_death_check(
        cog, state, besieger_armies, army_casualties, army_original_totals, province
    )

    # Exclude captured/killed leaders from retreat location update
    filtered_leader_retreats = [
        (lid, upd) for lid, upd in leader_retreat_updates if lid not in affected_leaders
    ]
    if filtered_leader_retreats:
        await char_queries.update_characters_bulk(cog.bot.db, filtered_leader_retreats)

    # C5: if all attacking armies have left the province, lift the siege
    if attacker_routed and not garrison_routed:
        still_present = [
            a
            for a in besieger_armies
            if (a.get("location") or "").strip() == province and _army_unit_total(a) > 0
        ]
        if not still_present:
            await prov_queries.update_fortress(cog.bot.db, province, siege_status="")
            fortress_row["siege_status"] = ""
            if current_controller:
                defender_ch = cog._get_named_channel(
                    f"{current_controller.lower()}_orders"
                )
                garrison_rem = _army_unit_total(fortress_row)
                await cog._post_to_channel(
                    defender_ch,
                    f"The assault on **{province}** was repelled and all enemy forces have fled. "
                    f"Siege lifted. Garrison strength: **{garrison_rem}** units.",
                )

    # Post assault debug breakdown (mirrors field battle Step 12 log)
    attacker_clans: set[str] = {
        a.get("clan", "") for a in besieger_armies if a.get("clan")
    }
    attacker_side_label = " & ".join(sorted(attacker_clans))
    defender_side_label = current_controller or "Garrison"
    assault_log_line = (
        f"🏯 **Assault at {province}** | Terrain: {terrain_key}\n"
        f"  **{attacker_side_label}** (Attacker) — "
        f"CS {attacker_cs} | Roll {attacker_roll}/{game().combat['die']} | Terrain +{atk_mod} → **{dmg_to_garrison} casualties dealt**\n"
        f"  **{defender_side_label}** (Defender/Garrison) — "
        f"CS {garrison_cs} | Roll {garrison_roll}/{game().combat['die']} | Terrain +{def_mod} → **{dmg_to_attackers} casualties dealt**"
    )
    await cog._post_to_channel(umpire_channel, assault_log_line)
    involved_clans_assault = attacker_clans.copy()
    if current_controller:
        involved_clans_assault.add(current_controller)
    for _clan in involved_clans_assault:
        _ch = cog._get_named_channel(f"{_clan.lower()}_orders")
        await cog._post_to_channel(_ch, assault_log_line)

    # Post battle summary
    result_parts = []
    if garrison_routed:
        result_parts.append(f"garrison routed — **{province}** captured")
    if attacker_routed:
        result_parts.append("attackers repelled")
    if not result_parts:
        result_parts.append("assault inconclusive — siege continues")

    summary = f"**Assault** at **{province}**: {'; '.join(result_parts)}."
    await cog._post_to_channel(umpire_channel, summary)
    for army in besieger_armies:
        clan = army.get("clan", "")
        if clan:
            ch = cog._get_named_channel(f"{clan.lower()}_orders")
            await cog._post_to_channel(ch, summary)

    # Detailed outcome message for the garrison controller
    if current_controller and not garrison_routed:
        defender_ch = cog._get_named_channel(f"{current_controller.lower()}_orders")
        garrison_cas_note = f"Your garrison took **{garrison_actual_cas}** casualties and now has **{garrison_new_total}** units remaining."
        attacker_fates: list[str] = []
        for army in besieger_armies:
            aname = army.get("army_name", "?")
            acas = army_casualties.get(aname, 0)
            acas_note = f", taking {acas} casualties" if acas > 0 else ""
            if _army_unit_total(army) == 0:
                attacker_fates.append(f"**{aname}** was destroyed ({acas} casualties)")
            else:
                aloc = army.get("location", "")
                if aloc and aloc != province:
                    attacker_fates.append(
                        f"**{aname}** retreated to **{aloc}**{acas_note}"
                    )
                else:
                    attacker_fates.append(f"**{aname}** was repelled{acas_note}")
        fates_str = (
            "; ".join(attacker_fates)
            if attacker_fates
            else "the assault was driven off"
        )
        if attacker_routed:
            await cog._post_to_channel(
                defender_ch,
                f"The assault on **{province}** was repelled. {fates_str}. {garrison_cas_note}",
            )
        else:
            await cog._post_to_channel(
                defender_ch,
                f"The assault on **{province}** was inconclusive, siege continues. Attackers: {fates_str}. {garrison_cas_note}",
            )

    # Per-army outcome messages for assaulting armies
    garrison_remains = (
        f" The garrison has **{garrison_new_total}** units remaining."
        if not garrison_routed and garrison_new_total > 0
        else ""
    )
    for army in besieger_armies:
        army_name_a = army.get("army_name", "")
        clan = army.get("clan", "")
        if not clan:
            continue
        ch = cog._get_named_channel(f"{clan.lower()}_orders")
        casualties = army_casualties.get(army_name_a, 0)
        new_loc = army.get("location", "")
        is_destroyed = _army_unit_total(army) == 0

        cas_str = f", taking {casualties} casualties" if casualties > 0 else ""
        if garrison_routed:
            await cog._post_to_channel(
                ch,
                f"**{army_name_a}** captured **{province}**{cas_str}. The garrison was broken.",
            )
        elif attacker_routed:
            if is_destroyed:
                await cog._post_to_channel(
                    ch,
                    f"**{army_name_a}** was destroyed during the assault on **{province}**, taking {casualties} casualties.{garrison_remains}",
                )
            elif new_loc and new_loc != province:
                await cog._post_to_channel(
                    ch,
                    f"**{army_name_a}** took {casualties} casualties and retreated to **{new_loc}**.{garrison_remains}",
                )
            else:
                await cog._post_to_channel(
                    ch,
                    f"**{army_name_a}** was repelled at **{province}**, taking {casualties} casualties.{garrison_remains}",
                )
        else:
            await cog._post_to_channel(
                ch,
                f"**{army_name_a}** — assault on **{province}** was inconclusive, siege continues{cas_str}.{garrison_remains}",
            )


async def _expend_siege_weapons(
    cog: "ResolversCog",
    province: str,
    fortress_row: dict,
    count: int,
    besieger_armies: list[dict],
    siege_clans: set[str],
    umpire_channel,
    defender_know: dict | None = None,
) -> bool:
    """Fire up to `count` siege weapons from besieger armies, reducing the fortress level by
    each one's siege_power.

    Returns True if the fortress was destroyed (level reached 0).
    """
    # Strongest first, so a limited number of shots does the most.
    shots = sorted(
        (
            (army, unit)
            for army in besieger_armies
            for unit in game().siege_units
            for _ in range(int(army.get(unit) or 0))
        ),
        key=lambda shot: -game().units[shot[1]].siege_power,
    )[:count]
    fired: dict[str, dict[str, int]] = {}  # army -> its new siege unit counts

    async def save_fired() -> None:
        for name, counts in fired.items():
            await army_queries.update_army(cog.bot.db, name, **counts)

    for army, unit in shots:
        army[unit] = int(army[unit]) - 1
        fired.setdefault(army.get("army_name", ""), {})[unit] = army[unit]

        level = int(fortress_row.get("fortress_level") or 1)
        new_level = max(0, level - game().units[unit].siege_power)
        fortress_row["fortress_level"] = new_level

        if new_level <= 0:
            # Fortress destroyed: clear siege_status (no "Destroyed" sentinel)
            await save_fired()
            await prov_queries.update_fortress(
                cog.bot.db, province, siege_status="", fortress_level=0
            )
            fortress_row["siege_status"] = ""
            fortress_row["fortress_level"] = 0
            await cog._post_to_channel(
                umpire_channel,
                f"Fortress in **{province}** destroyed by {game().unit_name(unit)}.",
            )
            for _clan in siege_clans:
                _clan_ch = cog._get_named_channel(f"{_clan.lower()}_orders")
                await cog._post_to_channel(
                    _clan_ch,
                    f"Fortress in **{province}** destroyed by {game().unit_name(unit)}.",
                )
            return True

        new_capacity = _garrison_capacity(new_level, defender_know)
        current_garrison_total = _army_unit_total(fortress_row)
        excess = max(0, current_garrison_total - new_capacity)
        overflow_updates: dict[str, int] = {}
        temp = {col: int(fortress_row.get(col) or 0) for col in game().fighters}
        for col in game().casualty_order:
            if excess <= 0:
                break
            remove = min(excess, temp[col])
            temp[col] -= remove
            overflow_updates[col] = temp[col]
            excess -= remove
        update_dict: dict = {"fortress_level": new_level}
        update_dict.update(overflow_updates)
        await prov_queries.update_fortress(cog.bot.db, province, **update_dict)
        fortress_row.update(overflow_updates)

    await save_fired()
    return False


async def _settle_virtual_garrison(
    cog: "ResolversCog",
    province: str,
    fortress_row: dict,
    garrison_army: dict,
    controller: str,
    state: "GameState",
) -> None:
    """Write the outcome of a garrison's open-field battle back to the DB.

    The garrison fights as an in-memory army with no DB record, so the battle's
    casualties and retreat never reach ``fortress_status`` on their own. Without
    this, the fortress keeps its full pre-battle garrison and
    ``release_unbesieged_garrisons`` later resurrects it as a field army.

    Survivors that held the province stay as the garrison; survivors that
    retreated become a leaderless field army at their retreat province.
    """
    survivors = {col: int(garrison_army.get(col) or 0) for col in game().fighters}
    held = (garrison_army.get("location") or "").strip() == province
    fortress_update = survivors if held else dict.fromkeys(game().fighters, 0)
    await prov_queries.update_fortress(cog.bot.db, province, **fortress_update)
    fortress_row.update(fortress_update)

    if not held and sum(survivors.values()) > 0 and controller:
        army_data: dict = {
            "army_name": generate_name(),
            "clan": controller,
            "location": (garrison_army.get("location") or "").strip(),
            "leader_id": "",
            "retreated": bool(garrison_army.get("retreated")),
            **survivors,
        }
        await army_queries.create_army(cog.bot.db, army_data)
        state.armies.append(army_data)


async def _bombard_fortress(
    cog: "ResolversCog",
    province: str,
    fortress_row: dict,
    siege_clans: set[str],
    province_armies: list[dict],
    province_row: dict,
    state: "GameState",
    umpire_channel,
    siege_weapon_count: int,
) -> bool:
    """Fire ordered siege weapons at a besieged fortress.

    Used both for a plain siege and before an assault. Returns True if the
    fortress was destroyed — in that case the garrison has already fought the
    besiegers in an open-field battle and the caller must not assault or tick
    the siege timer.
    """
    if siege_weapon_count <= 0:
        return False
    current_controller = province_row.get("controlled_by", "")
    besieger_armies = [
        a
        for a in province_armies
        if a.get("clan", "") != current_controller
        and a.get("clan")
        and not _are_cooperating(
            a.get("clan", ""),
            current_controller,
            state.diplo_grid,
        )
    ]
    level_before = int(fortress_row.get("fortress_level") or 1)

    _def_know = next(
        (k for k in state.knowledge if k.get("clan") == current_controller),
        None,
    )
    fortress_destroyed = await _expend_siege_weapons(
        cog,
        province,
        fortress_row,
        siege_weapon_count,
        besieger_armies,
        siege_clans,
        umpire_channel,
        _def_know,
    )
    if fortress_destroyed:
        # C3: Cap garrison at level 1 capacity, then trigger open-field battle
        def_know_c3 = next(
            (k for k in state.knowledge if k.get("clan") == current_controller),
            None,
        )
        cap_c3 = _garrison_capacity(1, def_know_c3)
        garrison_total_c3 = _army_unit_total(fortress_row)
        if garrison_total_c3 > cap_c3:
            excess_c3 = garrison_total_c3 - cap_c3
            temp_c3 = {col: int(fortress_row.get(col) or 0) for col in game().fighters}
            cap_update_c3: dict = {}
            for col in game().casualty_order:
                if excess_c3 <= 0:
                    break
                remove = min(excess_c3, temp_c3[col])
                temp_c3[col] -= remove
                cap_update_c3[col] = temp_c3[col]
                excess_c3 -= remove
            await prov_queries.update_fortress(cog.bot.db, province, **cap_update_c3)
            fortress_row.update(cap_update_c3)
        # Notify the controlling clan their fortress fell and a battle is imminent
        _ctrl_ch_c3 = cog._get_named_channel(f"{current_controller.lower()}_orders")
        garrison_total_c3_after = _army_unit_total(fortress_row)
        await cog._post_to_channel(
            _ctrl_ch_c3,
            f"The fortress in **{province}** has been **destroyed** by siege weapons. "
            f"Your garrison ({garrison_total_c3_after} unit(s)) now fights in the open field — "
            f"no fortress walls remain to protect them.",
        )
        # Build virtual garrison army for the open-field battle
        garrison_virtual_c3: dict = {
            col: int(fortress_row.get(col) or 0) for col in game().fighters
        }
        garrison_virtual_c3.update(
            {
                "army_name": f"{current_controller} Garrison",
                "clan": current_controller,
                "location": province,
                "retreated": False,
                "leader_id": "",
            }
        )
        all_field_c3 = list(besieger_armies) + [garrison_virtual_c3]
        battle_sides_c3 = [
            {current_controller},
            {a.get("clan", "") for a in besieger_armies if a.get("clan")},
        ]
        terrain_c3 = province_row.get("province_terrain", "")
        await _resolve_open_battle(
            cog,
            province,
            terrain_c3,
            battle_sides_c3,
            all_field_c3,
            None,
            province_row,
            state,
            umpire_channel,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )
        await _settle_virtual_garrison(
            cog, province, fortress_row, garrison_virtual_c3, current_controller, state
        )
        return True

    level_after = int(fortress_row.get("fortress_level") or 0)
    if level_after < level_before:
        _msg = (
            f"Siege weapons bombarded the fortress in **{province}**: "
            f"level {level_before} → {level_after}."
        )
        await cog._post_to_channel(umpire_channel, _msg)
        for _clan in siege_clans:
            await cog._post_to_channel(
                cog._get_named_channel(f"{_clan.lower()}_orders"), _msg
            )
    return False


async def _handle_active_siege(
    cog: "ResolversCog",
    province: str,
    fortress_row: dict,
    sides: list[set[str]],
    province_armies: list[dict],
    province_row: dict,
    state: "GameState",
    umpire_channel,
    siege_weapon_count: int = 0,
) -> None:
    """Decrement siege timer; expend siege weapons if ordered; handle surrender."""
    timer = int(fortress_row.get("siege_timer") or 0)
    siege_clans = {c for side in sides for c in side}

    current_controller = province_row.get("controlled_by", "")
    besieger_armies = [
        a
        for a in province_armies
        if a.get("clan", "") != current_controller
        and a.get("clan")
        and not _are_cooperating(
            a.get("clan", ""),
            current_controller,
            state.diplo_grid,
        )
    ]

    if await _bombard_fortress(
        cog,
        province,
        fortress_row,
        siege_clans,
        province_armies,
        province_row,
        state,
        umpire_channel,
        siege_weapon_count,
    ):
        return

    new_timer = timer - 1
    garrison_total = _army_unit_total(fortress_row)
    if new_timer > 0:
        await prov_queries.update_fortress(cog.bot.db, province, siege_timer=new_timer)
        await cog._post_to_channel(
            umpire_channel,
            f"Siege continues in **{province}**. Timer: {new_timer} turn(s) remaining. Garrison: {garrison_total} units.",
        )
        for _clan in siege_clans:
            _clan_ch = cog._get_named_channel(f"{_clan.lower()}_orders")
            if _clan == current_controller:
                await cog._post_to_channel(
                    _clan_ch,
                    f"The siege of **{province}** continues. Your garrison must hold for **{new_timer}** more turn(s) before your garrison is wiped out. Garrison strength: **{garrison_total}** units.",
                )
            else:
                await cog._post_to_channel(
                    _clan_ch,
                    f"The siege of **{province}** continues. **{new_timer}** turn(s) until the garrison is forced to surrender. Garrison strength: **{garrison_total}** units.",
                )
    else:
        await _apply_siege_surrender(
            cog, province, province_row, state, besieger_armies, umpire_channel
        )


async def _resolve_open_battle(
    cog: "ResolversCog",
    province: str,
    terrain: str,
    sides: list[set[str]],
    province_armies: list[dict],
    fortress_row: dict | None,
    province_row: dict,
    state: "GameState",
    umpire_channel,
    previously_retreated: set[str],
    disbanded_this_turn: set[str],
) -> None:
    """Steps 3-12: Open-field battle resolution."""

    # The high fortress defensive bonus (def_mod 20+) is only for the garrison inside the
    # fortress during an assault — see _handle_assault. Units fighting in the open outside
    # a fortress do not benefit from the walls, even in a "Fortress" terrain province.
    terrain_mods = game().terrain_mods(terrain)

    # --- Step 3: Disband retreated armies that are attacked again ---
    disband_updates: list[tuple[str, dict]] = []
    firearm_spoils: dict[str, int] = {}  # disbanded_clan → firearm count captured
    for army in list(province_armies):
        army_name = army.get("army_name", "")
        if army_name in previously_retreated and _army_unit_total(army) > 0:
            captured_firearms = _guns_in(army)
            if captured_firearms:
                firearm_spoils[army.get("clan", "")] = (
                    firearm_spoils.get(army.get("clan", ""), 0) + captured_firearms
                )
            zero_dict = dict.fromkeys(game().fighters, 0)
            disband_updates.append((army_name, {**zero_dict, "retreated": False}))
            army.update(zero_dict)
            army["retreated"] = False
            disbanded_this_turn.add(army_name)
            await cog._post_to_channel(
                umpire_channel,
                f"**{army_name}** was disbanded — routed last turn and engaged again without recovering.",
            )
    if disband_updates:
        await army_queries.update_armies_bulk(cog.bot.db, disband_updates)

    # Transfer captured firearms to the largest surviving enemy army
    if firearm_spoils:
        disbanded_clans = set(firearm_spoils)
        enemy_armies = [
            a for a in province_armies if a.get("clan") not in disbanded_clans
        ]
        if enemy_armies:
            recipient = max(enemy_armies, key=_army_unit_total)
            total_spoils = sum(firearm_spoils.values())
            recipient_clan = recipient.get("clan", "")
            know_d = next(
                (k for k in state.knowledge if k.get("clan") == recipient_clan), None
            )
            rate_d = game().tech(know_d, "gun_recovery")
            actual_spoils = _sample_firearm_recovery(total_spoils, rate_d)
            if actual_spoils:
                clan_row_d = next(
                    (c for c in state.clans if c.get("clan_name") == recipient_clan),
                    None,
                )
                if clan_row_d:
                    new_stockpile_d = (
                        int(clan_row_d.get("gun_stockpile") or 0) + actual_spoils
                    )
                    clan_row_d["gun_stockpile"] = new_stockpile_d
                    await clan_queries.update_clan(
                        cog.bot.db, recipient_clan, gun_stockpile=new_stockpile_d
                    )
                    ch_d = cog._get_named_channel(f"{recipient_clan.lower()}_orders")
                    await cog._post_to_channel(
                        ch_d,
                        f"**{actual_spoils} gun(s)** recovered from the battlefield at **{province}** and added to your stockpile.",
                    )

    # Re-filter province_armies and sides after disbandment
    province_armies = [a for a in province_armies if _army_unit_total(a) > 0]
    clans_remaining = {a.get("clan", "") for a in province_armies}
    sides = [side & clans_remaining for side in sides]
    sides = [s for s in sides if s]
    if len(sides) < 2:
        # One side was entirely disbanded (retreated army routed on re-engagement).
        # The surviving side now occupies uncontested — award control if appropriate.
        if sides and province_armies:
            await _handle_uncontested_occupation(
                cog,
                province,
                province_row,
                province_armies,
                sides[0],
                state,
                umpire_channel,
            )
        return

    # --- Steps 5-6: Calculate CS per side; roll d10; compute pairwise damage ---
    side_armies: list[list[dict]] = [
        [a for a in province_armies if a.get("clan", "") in side] for side in sides
    ]
    side_cs_values = [
        _calc_combined_side_cs(
            armies, terrain, state.roster, state.knowledge, clans=state.clans
        )
        for armies in side_armies
    ]
    rolls = [_roll() for _ in sides]

    # Determine attacker/defender per pairing; compute total damage received by each side
    total_damage_received: list[int] = [0] * len(sides)
    # Track damage dealt by each side and total opposing units for winner determination
    total_damage_dealt: list[int] = [0] * len(sides)
    total_opposing_units: list[int] = [0] * len(sides)
    battle_log_lines: list[str] = []
    # (source_side_idx, target_side_idx) → (damage, source_atk_mod, source_river_mod)
    # Stored so we can recalculate reduced damage when a side retreats to fortress.
    pairwise_damage_info: dict[tuple[int, int], tuple[int, int, int]] = {}
    # True if side i is the attacker in the (i, j) pair — used by Step 6.7 log rebuild.
    pair_attacker: dict[tuple[int, int], bool] = {}

    for i in range(len(sides)):
        for j in range(i + 1, len(sides)):
            i_moved = any(
                a.get("army_name", "") in cog._army_previous_locations
                for a in side_armies[i]
            )
            j_moved = any(
                a.get("army_name", "") in cog._army_previous_locations
                for a in side_armies[j]
            )
            current_controller = province_row.get("controlled_by", "")
            if i_moved and not j_moved:
                i_is_attacker = True
            elif j_moved and not i_moved:
                i_is_attacker = False
            elif current_controller in sides[i] and current_controller not in sides[j]:
                i_is_attacker = False  # i controls the province — i is the defender
            elif current_controller in sides[j] and current_controller not in sides[i]:
                i_is_attacker = True  # j controls the province — j is the defender
            elif side_cs_values[i] > side_cs_values[j]:
                i_is_attacker = True
            elif side_cs_values[j] > side_cs_values[i]:
                i_is_attacker = False
            else:
                i_is_attacker = random.random() < 0.5

            atk_mod_i = terrain_mods[0] if i_is_attacker else terrain_mods[1]
            atk_mod_j = terrain_mods[1] if i_is_attacker else terrain_mods[0]
            if i_is_attacker:
                atk_mod_j += _defense(sides[j], province_row)
            else:
                atk_mod_i += _defense(sides[i], province_row)

            # River crossing penalty: only apply if majority of attacking troops crossed
            # the last hop into this province (multi-hop moves resolve to the true
            # origin here when no last-hop override was computed for the army).
            crossing_origins = {
                **cog._army_previous_locations,
                **getattr(cog, "_army_crossing_origins", {}),
            }
            if i_is_attacker:
                i_river_mod = _side_river_mod(
                    side_armies[i],
                    province,
                    crossing_origins,
                    state.province_connections,
                )
                j_river_mod = 0
            else:
                i_river_mod = 0
                j_river_mod = _side_river_mod(
                    side_armies[j],
                    province,
                    crossing_origins,
                    state.province_connections,
                )

            dmg_i_to_j = _calculate_damage(
                side_cs_values[i], rolls[i], atk_mod_i, i_river_mod
            )
            dmg_j_to_i = _calculate_damage(
                side_cs_values[j], rolls[j], atk_mod_j, j_river_mod
            )

            total_damage_received[j] += dmg_i_to_j
            total_damage_received[i] += dmg_j_to_i

            total_damage_dealt[i] += dmg_i_to_j
            total_damage_dealt[j] += dmg_j_to_i

            pairwise_damage_info[(i, j)] = (dmg_i_to_j, atk_mod_i, i_river_mod)
            pairwise_damage_info[(j, i)] = (dmg_j_to_i, atk_mod_j, j_river_mod)
            pair_attacker[(i, j)] = i_is_attacker
            total_opposing_units[i] += sum(_army_unit_total(a) for a in side_armies[j])
            total_opposing_units[j] += sum(_army_unit_total(a) for a in side_armies[i])

    # --- Determine winner by damage-percentage metric ---
    # The side that deals the most damage as a fraction of the opposing armies'
    # combined unit count is the winner and is immune from retreat (step 8).
    # On a tie the defending side (the one that did NOT move into this province) wins.
    damage_pcts: list[float] = [
        (
            total_damage_dealt[i] / total_opposing_units[i]
            if total_opposing_units[i] > 0
            else 0.0
        )
        for i in range(len(sides))
    ]
    max_pct = max(damage_pcts) if damage_pcts else 0.0
    tied_winners = [i for i, pct in enumerate(damage_pcts) if pct == max_pct]

    if len(tied_winners) == 1:
        battle_winner_idx: int = tied_winners[0]
    else:
        # Tie → the side that did NOT move into this province is immune
        battle_winner_idx = next(
            (
                i
                for i in tied_winners
                if not any(
                    a.get("army_name", "") in cog._army_previous_locations
                    for a in side_armies[i]
                )
            ),
            tied_winners[0],  # fallback: all sides moved; first tied side wins
        )

    # --- Step 6.5: Retroactive garrison fill for losing sides ---
    # Fill garrison from each non-winning side's units BEFORE casualties are applied.
    # Those troops never fought in the field — the battle is recalculated at reduced CS.
    sides_fully_garrisoned: set[int] = set()
    for side_idx in range(len(sides)):
        if side_idx == battle_winner_idx:
            continue
        current_controller_g = province_row.get("controlled_by", "")
        can_use_fortress_g = (
            fortress_row is not None
            and int(fortress_row.get("fortress_level") or 0) > 0
            and current_controller_g in sides[side_idx]
            and not province_row.get("fortress_no_retreat")
            and fortress_row.get("siege_status") == ""
            and not state.winter
            # Simultaneous resolution: a side that captured this fortress earlier
            # in the same pass cannot immediately hole up in it.
            and not _was_captured_this_cycle(cog, province)
        )
        if not can_use_fortress_g:
            continue
        def_know_g = next(
            (k for k in state.knowledge if k.get("clan") == current_controller_g),
            None,
        )
        capacity_g = _garrison_capacity(
            int(fortress_row.get("fortress_level") or 1), def_know_g
        )
        garrison_current_g = _army_unit_total(fortress_row)
        available_g = capacity_g - garrison_current_g
        if available_g <= 0:
            continue
        garrison_fill_g: dict = {}
        for army in side_armies[side_idx]:
            for col in reversed(game().casualty_order):
                if available_g <= 0:
                    break
                count = int(army.get(col) or 0)
                if count == 0:
                    continue
                move = min(count, available_g)
                garrison_fill_g[col] = (
                    garrison_fill_g.get(col, int(fortress_row.get(col) or 0)) + move
                )
                army[col] = count - move
                available_g -= move
        if not garrison_fill_g:
            continue
        await prov_queries.update_fortress(cog.bot.db, province, **garrison_fill_g)
        fortress_row.update(garrison_fill_g)
        # Recalculate CS and damage for this side with remaining field units only
        new_cs_g = _calc_combined_side_cs(
            side_armies[side_idx],
            terrain,
            state.roster,
            state.knowledge,
            clans=state.clans,
        )
        side_cs_values[side_idx] = new_cs_g
        for other_idx in range(len(sides)):
            if other_idx == side_idx:
                continue
            old_dmg_g, atk_mod_g, river_mod_g = pairwise_damage_info[
                (side_idx, other_idx)
            ]
            new_dmg_g = _calculate_damage(
                new_cs_g, rolls[side_idx], atk_mod_g, river_mod_g
            )
            total_damage_received[other_idx] = (
                total_damage_received[other_idx] - old_dmg_g + new_dmg_g
            )
            total_damage_dealt[side_idx] = (
                total_damage_dealt[side_idx] - old_dmg_g + new_dmg_g
            )
            pairwise_damage_info[(side_idx, other_idx)] = (
                new_dmg_g,
                atk_mod_g,
                river_mod_g,
            )
        # Start siege immediately — garrison troops are inside, attacker is at the gates
        siege_timer_g = _siege_turns(def_know_g, province_row)
        await prov_queries.update_fortress(
            cog.bot.db,
            province,
            siege_status="Besieged",
            siege_timer=siege_timer_g,
        )
        fortress_row["siege_status"] = "Besieged"
        fortress_row["siege_timer"] = siege_timer_g
        msg_g = (
            f"Siege begins in **{province}** — **{current_controller_g}** retreated into fortress. "
            f"Timer: {siege_timer_g} turn(s)."
        )
        await cog._post_to_channel(umpire_channel, msg_g)
        for _clan_g in {c for s in sides for c in s}:
            _ch_g = cog._get_named_channel(f"{_clan_g.lower()}_orders")
            await cog._post_to_channel(_ch_g, msg_g)
        remaining_g = sum(_army_unit_total(a) for a in side_armies[side_idx])
        if remaining_g == 0:
            sides_fully_garrisoned.add(side_idx)

    # --- Step 6.6: Snapshot post-garrison field army sizes ---
    # army_original_totals reflects only the units that stayed in the field after garrison fill.
    army_original_totals: dict[str, int] = {
        a.get("army_name", ""): _army_unit_total(a) for a in province_armies
    }

    # --- Step 6.7: Build battle log with post-garrison CS and damage values ---
    # Skipped entirely when all non-winner sides fully retreated into fortress
    # (no field battle to report — the "Siege begins" message in 6.5 is sufficient).
    battle_log_lines: list[str] = []
    all_losers_garrisoned = sides_fully_garrisoned == {
        i for i in range(len(sides)) if i != battle_winner_idx
    }
    if not all_losers_garrisoned:
        for i in range(len(sides)):
            for j in range(i + 1, len(sides)):
                i_is_attacker_log = pair_attacker[(i, j)]
                atk_mod_i_log = pairwise_damage_info[(i, j)][1]
                i_river_mod_log = pairwise_damage_info[(i, j)][2]
                atk_mod_j_log = pairwise_damage_info[(j, i)][1]
                j_river_mod_log = pairwise_damage_info[(j, i)][2]
                dmg_i_to_j_log = pairwise_damage_info[(i, j)][0]
                dmg_j_to_i_log = pairwise_damage_info[(j, i)][0]
                side_i_label = " & ".join(sorted(sides[i]))
                side_j_label = " & ".join(sorted(sides[j]))
                i_river_str = f", River {i_river_mod_log}" if i_river_mod_log else ""
                j_river_str = f", River {j_river_mod_log}" if j_river_mod_log else ""
                battle_log_lines.append(
                    f"⚔️ **Battle at {province}** | Terrain: {terrain}\n"
                    f"  **{side_i_label}** ({'Attacker' if i_is_attacker_log else 'Defender'}) — "
                    f"CS {side_cs_values[i]} | Roll {rolls[i]}/{game().combat['die']} | Terrain +{atk_mod_i_log}{i_river_str} → **{dmg_i_to_j_log} casualties dealt**\n"
                    f"  **{side_j_label}** ({'Defender' if i_is_attacker_log else 'Attacker'}) — "
                    f"CS {side_cs_values[j]} | Roll {rolls[j]}/{game().combat['die']} | Terrain +{atk_mod_j_log}{j_river_str} → **{dmg_j_to_i_log} casualties dealt**"
                )

    # --- Step 7: Apply casualties proportionally per side ---

    # Snapshot pre-casualty gun units: non-winners' losses become spoils in step 8,
    # winners' go back to their own stockpile.
    non_winner_army_names: set[str] = {
        a["army_name"]
        for side_idx, armies_list in enumerate(side_armies)
        if side_idx != battle_winner_idx
        for a in armies_list
    }
    pre_casualty_guns: dict[str, dict[str, int]] = {
        a["army_name"]: {u: int(a.get(u) or 0) for u in game().gun_units}
        for a in province_armies
    }

    army_casualties: dict[str, int] = {}
    army_updates: list[tuple[str, dict]] = []

    for side_idx, side in enumerate(sides):
        side_damage = total_damage_received[side_idx]
        if side_damage == 0:
            continue
        side_cas, side_updates = _distribute_side_damage(
            side_armies[side_idx], side_damage
        )
        army_casualties.update(side_cas)
        army_updates.extend(side_updates)

    if army_updates:
        await army_queries.update_armies_bulk(cog.bot.db, army_updates)

    # Compute per-army firearm casualties for non-winner armies (for gun spoils)
    firearm_casualties_step7: dict[str, int] = {}
    for army_name_up, upd in army_updates:
        if army_name_up not in non_winner_army_names:
            continue
        casualties = _guns_lost(pre_casualty_guns.get(army_name_up, {}), upd)
        if casualties > 0:
            firearm_casualties_step7[army_name_up] = casualties

    # Compute per-army firearm casualties for winner armies (guns returned to own stockpile)
    winner_army_names: set[str] = {
        a["army_name"] for a in side_armies[battle_winner_idx]
    }
    winner_firearm_reclaim_by_army: dict[str, int] = {}
    for army_name_up, upd in army_updates:
        if army_name_up not in winner_army_names:
            continue
        reclaimed = _guns_lost(pre_casualty_guns.get(army_name_up, {}), upd)
        if reclaimed > 0:
            winner_firearm_reclaim_by_army[army_name_up] = reclaimed
    winner_firearm_reclaim_by_clan: dict[str, int] = {}
    for army_name_r, count_r in winner_firearm_reclaim_by_army.items():
        army_clan_r = next(
            (
                a.get("clan", "")
                for a in province_armies
                if a["army_name"] == army_name_r
            ),
            "",
        )
        winner_firearm_reclaim_by_clan[army_clan_r] = (
            winner_firearm_reclaim_by_clan.get(army_clan_r, 0) + count_r
        )

    total_firearm_spoils = 0

    # --- Step 8: Retreats / destruction ---
    retreat_updates: list[tuple[str, dict]] = []
    leader_retreat_updates: list[tuple[str, dict]] = []
    npc_armies_to_delete: list[str] = []
    armies_to_delete: list[str] = []
    sides_retreated: list[bool] = [True] * len(
        sides
    )  # assume all retreat; cleared if side holds

    for side_idx, side in enumerate(sides):
        # Winner by damage-% is immune from retreat regardless of own casualties
        if side_idx == battle_winner_idx:
            sides_retreated[side_idx] = False
            continue

        if side_idx in sides_fully_garrisoned:
            # All units already in fortress; siege set in step 6.5 — skip BFS.
            # Delete the now-empty field army records (unit reductions were only written
            # to memory in step 6.5, never flushed to the army table).
            for _army_g in side_armies[side_idx]:
                _aname_g = _army_g.get("army_name", "")
                if _aname_g:
                    armies_to_delete.append(_aname_g)
            continue

        side_total_units = sum(
            army_original_totals.get(a.get("army_name", ""), 0)
            for a in side_armies[side_idx]
        )
        side_total_casualties = sum(
            army_casualties.get(a.get("army_name", ""), 0)
            for a in side_armies[side_idx]
        )
        side_pct = (
            side_total_casualties / side_total_units if side_total_units > 0 else 0.0
        )

        if side_pct < game().combat["rout_share"]:
            sides_retreated[side_idx] = False
            continue  # side holds — no retreats

        for army in side_armies[side_idx]:
            army_name = army.get("army_name", "")
            if army_original_totals.get(army_name, 0) == 0:
                continue

            # Army was wiped out in the field — delete it rather than retreating 0 units.
            # Firearm casualties still become spoils for the winner.
            if _army_unit_total(army) == 0:
                army["retreated"] = (
                    True  # wiped armies treated as having fled for leader capture purposes
                )
                total_firearm_spoils += firearm_casualties_step7.get(army_name, 0)
                armies_to_delete.append(army_name)
                continue

            # NPC armies are deleted on rout rather than retreating
            clan = army.get("clan", "")
            if clan == "NPC":
                total_firearm_spoils += firearm_casualties_step7.get(
                    army_name, 0
                ) + _guns_in(army)
                npc_armies_to_delete.append(army_name)
                army.update(dict.fromkeys(game().fighters, 0))
                continue

            # Forced retreat — no retreat possible in winter
            if state.winter:
                retreat_location = None
            else:
                prev_loc = cog._army_previous_locations.get(army_name)
                if prev_loc:
                    # Validate prev_loc is still friendly — it may have been captured
                    # earlier in the same battle pass before this retreat runs.
                    prev_prov_row = next(
                        (
                            p
                            for p in state.provinces
                            if p.get("province_name") == prev_loc
                        ),
                        None,
                    )
                    prev_owner = (prev_prov_row or {}).get("controlled_by", "")
                    prev_friendly = prev_owner == clan or _both_allied(
                        clan, prev_owner, state.diplo_grid
                    )
                    prev_armies = [
                        a
                        for a in state.armies
                        if (a.get("location") or "").strip() == prev_loc
                        and _army_unit_total(a) > 0
                    ]
                    prev_armies_friendly = all(
                        a.get("clan") == clan
                        or _both_allied(clan, a.get("clan", ""), state.diplo_grid)
                        for a in prev_armies
                    )
                    if prev_friendly and (not prev_armies or prev_armies_friendly):
                        retreat_location = prev_loc
                    else:
                        retreat_location = _bfs_retreat(
                            province,
                            clan,
                            state.provinces,
                            state.province_connections,
                            state.armies,
                            state.diplo_grid,
                        )
                else:
                    # BFS from battle province to nearest valid retreat province
                    retreat_location = _bfs_retreat(
                        province,
                        clan,
                        state.provinces,
                        state.province_connections,
                        state.armies,
                        state.diplo_grid,
                    )

            if retreat_location:
                total_firearm_spoils += firearm_casualties_step7.get(army_name, 0)
                retreat_updates.append(
                    (army_name, {"location": retreat_location, "retreated": True})
                )
                army["location"] = retreat_location
                army["retreated"] = True
                leader_id = (army.get("leader_id") or "").strip()
                if leader_id:
                    leader_retreat_updates.append(
                        (leader_id, {"current_location": retreat_location})
                    )
                    for rc in state.roster:
                        if rc.get("discord_id") == leader_id:
                            rc["current_location"] = retreat_location
                            break
            else:
                # Destroyed — no valid retreat province; delete the army record
                army["retreated"] = (
                    True  # destroyed armies treated as having fled for leader capture purposes
                )
                total_firearm_spoils += firearm_casualties_step7.get(
                    army_name, 0
                ) + _guns_in(army)
                armies_to_delete.append(army_name)
                army.update(dict.fromkeys(game().fighters, 0))

    if retreat_updates:
        await army_queries.update_armies_bulk(cog.bot.db, retreat_updates)
    for npc_name in npc_armies_to_delete:
        await army_queries.delete_army(cog.bot.db, npc_name)
    for army_name in armies_to_delete:
        await army_queries.delete_army(cog.bot.db, army_name)

    # Award any captured firearms to the largest winning army
    firearm_captures: dict[str, int] = {}
    if total_firearm_spoils > 0:
        winner_armies_list = side_armies[battle_winner_idx]
        if winner_armies_list:
            # Single pass: compute sizes, find max, filter tied armies
            army_sizes = {id(a): _army_unit_total(a) for a in winner_armies_list}
            largest_size = max(army_sizes.values())
            top_armies = [
                a for a in winner_armies_list if army_sizes[id(a)] == largest_size
            ]

            # Split spoils evenly; award remainder to a random tied army
            split_amount = total_firearm_spoils // len(top_armies)
            remainder = total_firearm_spoils % len(top_armies)
            remainder_recipient = random.choice(top_armies) if remainder else None

            for army in top_armies:
                bonus = 1 if army is remainder_recipient else 0
                gained = split_amount + bonus
                if not gained:
                    continue

                clan_name = army.get("clan", "")
                know = next(
                    (k for k in state.knowledge if k.get("clan") == clan_name), None
                )
                rate = game().tech(know, "gun_recovery")
                actual_gained = _sample_firearm_recovery(gained, rate)
                if not actual_gained:
                    continue

                firearm_captures[army.get("army_name", "")] = actual_gained

                clan_row = next(
                    (c for c in state.clans if c.get("clan_name") == clan_name), None
                )
                if clan_row:
                    new_stockpile = (
                        int(clan_row.get("gun_stockpile") or 0) + actual_gained
                    )
                    clan_row["gun_stockpile"] = new_stockpile
                    await clan_queries.update_clan(
                        cog.bot.db, clan_name, gun_stockpile=new_stockpile
                    )

    # --- Step 8.5: Return winner's own firearm casualties to their stockpile ---
    for clan_name_r, reclaimed_r in winner_firearm_reclaim_by_clan.items():
        if not reclaimed_r or not clan_name_r:
            continue
        know_r = next(
            (k for k in state.knowledge if k.get("clan") == clan_name_r), None
        )
        rate_r = game().tech(know_r, "gun_recovery")
        actual_reclaimed = _sample_firearm_recovery(reclaimed_r, rate_r)
        if not actual_reclaimed:
            continue
        clan_row_r = next(
            (c for c in state.clans if c.get("clan_name") == clan_name_r), None
        )
        if clan_row_r:
            new_stockpile_r = (
                int(clan_row_r.get("gun_stockpile") or 0) + actual_reclaimed
            )
            clan_row_r["gun_stockpile"] = new_stockpile_r
            await clan_queries.update_clan(
                cog.bot.db, clan_name_r, gun_stockpile=new_stockpile_r
            )
            ch_r = cog._get_named_channel(f"{clan_name_r.lower()}_orders")
            await cog._post_to_channel(
                ch_r,
                f"**{actual_reclaimed} gun(s)** recovered from fallen soldiers at **{province}** and returned to your stockpile.",
            )

    # leader_retreat_updates applied after step 11 so captured/killed leaders are excluded

    # If a siege was active and all hostile (besieger) field armies have now left the
    # province, lift the siege — the defender drove them off in the field battle.
    if fortress_row is not None and fortress_row.get("siege_status") == "Besieged":
        current_controller_siege = province_row.get("controlled_by", "")
        if current_controller_siege:
            remaining_besiegers = [
                a
                for a in province_armies
                if (a.get("location") or "").strip() == province
                and _army_unit_total(a) > 0
                and a.get("clan", "") != current_controller_siege
                and not _are_cooperating(
                    a.get("clan", ""),
                    current_controller_siege,
                    state.diplo_grid,
                )
            ]
            if not remaining_besiegers:
                await prov_queries.update_fortress(
                    cog.bot.db, province, siege_status=""
                )
                fortress_row["siege_status"] = ""
                defender_ch = cog._get_named_channel(
                    f"{current_controller_siege.lower()}_orders"
                )
                await cog._post_to_channel(
                    defender_ch,
                    f"The besieging forces at **{province}** have been driven off. Siege lifted.",
                )

    province_captured_by_winner = False
    capture_winner_side_idx: int | None = None

    # --- B3: Full garrison + attacker wins field battle → siege at timer-1 ---
    if fortress_row and int(fortress_row.get("fortress_level") or 0) > 0:
        if fortress_row.get("siege_status") == "":
            garrison_total_b3 = _army_unit_total(fortress_row)
            if garrison_total_b3 > 0:
                sides_holding_b3 = [i for i, r in enumerate(sides_retreated) if not r]
                if len(sides_holding_b3) == 1:
                    winner_clan_b3 = next(iter(sides[sides_holding_b3[0]]))
                    current_ctrl_b3 = province_row.get("controlled_by", "")
                    if current_ctrl_b3 and current_ctrl_b3 != winner_clan_b3:
                        def_know_b3 = next(
                            (
                                k
                                for k in state.knowledge
                                if k.get("clan") == current_ctrl_b3
                            ),
                            None,
                        )
                        capacity_b3 = _garrison_capacity(
                            int(fortress_row.get("fortress_level") or 1), def_know_b3
                        )
                        if garrison_total_b3 >= capacity_b3:
                            siege_timer_b3 = max(
                                1, _siege_turns(def_know_b3, province_row) - 1
                            )
                            await prov_queries.update_fortress(
                                cog.bot.db,
                                province,
                                siege_status="Besieged",
                                siege_timer=siege_timer_b3,
                            )
                            fortress_row["siege_status"] = "Besieged"
                            fortress_row["siege_timer"] = siege_timer_b3
                            msg_b3 = (
                                f"**{province}**: the garrison held firm while the field army was routed. "
                                f"Siege begins. Timer: {siege_timer_b3} turn(s)."
                            )
                            await cog._post_to_channel(umpire_channel, msg_b3)
                            for _clan_b3 in {c for side in sides for c in side}:
                                _ch_b3 = cog._get_named_channel(
                                    f"{_clan_b3.lower()}_orders"
                                )
                                await cog._post_to_channel(_ch_b3, msg_b3)

    # --- Step 9: Province capture + pillage ---
    # Capture only if ALL hostile sides are fully routed AND no garrison holds the fortress.
    # A siege started this turn (Step 6.5 or B3) means the garrison is still inside —
    # province control stays with the defender until the siege resolves.
    siege_active = (
        fortress_row is not None and fortress_row.get("siege_status") == "Besieged"
    )
    sides_holding_field = [i for i, r in enumerate(sides_retreated) if not r]
    if len(sides_holding_field) == 1:
        winner_side_idx = sides_holding_field[0]
        winner_side = sides[winner_side_idx]
        cs_by_clan: dict[str, int] = {clan: 0 for clan in winner_side}
        for a in side_armies[winner_side_idx]:
            a_clan = a.get("clan", "")
            if a_clan in cs_by_clan:
                cs_by_clan[a_clan] += _calculate_army_cs(
                    a,
                    terrain,
                    state.roster,
                    state.knowledge,
                    include_leader=False,
                    clans=state.clans,
                )
        winner_clan = max(sorted(winner_side), key=lambda c: cs_by_clan.get(c, 0))
        current_controlled_by = province_row.get("controlled_by", "")
        # Don't capture if every clan on the winning side is mutually allied with the controller
        # (e.g. an ally defending a friendly province should not take ownership of it)
        winner_side_hostile = (not current_controlled_by) or any(
            not _are_cooperating(c, current_controlled_by, state.diplo_grid)
            for c in winner_side
        )
        if (
            current_controlled_by != winner_clan
            and not siege_active
            and winner_side_hostile
            # NPC armies hold an uncontrolled province without claiming it
            and (current_controlled_by or winner_clan != "NPC")
        ):
            province_captured_by_winner = True
            capture_winner_side_idx = sides_holding_field[0]
            _mark_province_captured(cog, province)
            tax = int(province_row.get("tax_stockpile_current") or 0)
            # Piety 5: province cannot be pillaged — control changes but tax stays
            loser_know = next(
                (k for k in state.knowledge if k.get("clan") == current_controlled_by),
                None,
            )
            pillage_proof = _pillage_proof(loser_know, province_row)
            loser_orders_ch = (
                cog._get_named_channel(f"{current_controlled_by.lower()}_orders")
                if current_controlled_by
                else None
            )
            if pillage_proof:
                await prov_queries.update_province(
                    cog.bot.db, province, controlled_by=winner_clan
                )
                await cog._post_to_channel(
                    umpire_channel,
                    f"**{province}** was captured by **{winner_clan}** but could not be pillaged "
                    f"({game().bonus_note('no_pillage', knowledge=loser_know, buildings=buildings_in(province_row))}).",
                )
                if loser_orders_ch:
                    await cog._post_to_channel(
                        loser_orders_ch,
                        f"**{province}** has been captured by **{winner_clan}**.",
                    )
            else:
                await prov_queries.update_province(
                    cog.bot.db,
                    province,
                    controlled_by=winner_clan,
                    tax_stockpile_current=0,
                )
                pillage_note = f", pillaging **{tax} Mon**" if tax > 0 else ""
                await cog._post_to_channel(
                    umpire_channel,
                    f"**{province}** control changed to **{winner_clan}** (was **{current_controlled_by}**){pillage_note}.",
                )
                cog._tax_consumed_provinces.add(
                    province
                )  # suppress regen after battle-capture pillage
                winner_orders_ch = cog._get_named_channel(
                    f"{winner_clan.lower()}_orders"
                )
                winner_armies = [
                    a.get("army_name", "?") for a in side_armies[sides_holding_field[0]]
                ]
                if tax > 0:
                    clan_row = next(
                        (c for c in state.clans if c.get("clan_name") == winner_clan),
                        None,
                    )
                    if clan_row:
                        current_treasury = int(clan_row.get("treasury_mon") or 0)
                        await clan_queries.update_clan(
                            cog.bot.db, winner_clan, treasury_mon=current_treasury + tax
                        )
                    await cog._post_to_channel(
                        winner_orders_ch,
                        f"**{', '.join(winner_armies)}** captured **{province}**, "
                        f"seizing **{tax} Mon** from the tax stockpile.",
                    )
                    if loser_orders_ch:
                        await cog._post_to_channel(
                            loser_orders_ch,
                            f"**{province}** has been captured by **{winner_clan}**, who seized **{tax} Mon** from the tax stockpile.",
                        )
                else:
                    await cog._post_to_channel(
                        winner_orders_ch,
                        f"**{', '.join(winner_armies)}** captured **{province}** "
                        f"(tax stockpile was empty).",
                    )
                    if loser_orders_ch:
                        await cog._post_to_channel(
                            loser_orders_ch,
                            f"**{province}** has been captured by **{winner_clan}**.",
                        )
            await _apply_capture_reputation(
                cog,
                state,
                province,
                winner_clan,
                current_controlled_by,
                0 if pillage_proof else tax,
            )

    # --- Step 10: Siege Weapons capture ---
    for side_idx, side in enumerate(sides):
        if not sides_retreated[side_idx]:
            continue  # this side is not routed
        for army in side_armies[side_idx]:
            siege_count = _siege_total(army)
            if siege_count == 0:
                continue
            # Find a winning army to receive them
            winning_side_idx = next(
                (i for i, r in enumerate(sides_retreated) if not r), None
            )
            if winning_side_idx is None:
                break
            winning_army = next(
                (a for a in side_armies[winning_side_idx] if _army_unit_total(a) > 0),
                None,
            )
            if winning_army:
                win_name = winning_army.get("army_name", "")
                win_clan = winning_army.get("clan", "")
                if win_name:
                    await army_queries.update_army(
                        cog.bot.db, win_name, **_siege_gained(winning_army, army)
                    )
                    if win_clan:
                        winner_sw_ch = cog._get_named_channel(
                            f"{win_clan.lower()}_orders"
                        )
                        await cog._post_to_channel(
                            winner_sw_ch,
                            f"**{win_name}** captured **{game().unit_list(army, game().siege_units)}** from the enemy retreat at **{province}**.",
                        )
            # Clear from loser
            lose_name = army.get("army_name", "")
            lose_clan = army.get("clan", "")
            if lose_name:
                await army_queries.update_army(
                    cog.bot.db, lose_name, **dict.fromkeys(game().siege_units, 0)
                )
            if lose_name and lose_clan and lose_clan != "NPC":
                loser_sw_ch = cog._get_named_channel(f"{lose_clan.lower()}_orders")
                await cog._post_to_channel(
                    loser_sw_ch,
                    f"**{lose_name}** lost **{game().unit_list(army, game().siege_units)}** during the retreat from **{province}**.",
                )

    # --- Step 11: Leader death checks ---
    affected_leaders = await _leader_death_check(
        cog, state, province_armies, army_casualties, army_original_totals, province
    )

    # Apply leader retreat updates now, excluding captured/killed leaders so they
    # stay at the battle province rather than retreating with their army.
    pending_leader_retreats = [
        (lid, upd) for lid, upd in leader_retreat_updates if lid not in affected_leaders
    ]
    if pending_leader_retreats:
        await char_queries.update_characters_bulk(cog.bot.db, pending_leader_retreats)

    # --- Step 11b: Award battle authority ---
    if len(sides_holding_field) == 1:
        winning_armies_for_auth = side_armies[sides_holding_field[0]]
        await _award_battle_authority(
            cog.bot.db, winning_armies_for_auth, affected_leaders, state.roster
        )

    # --- Step 11c: Surprise-attack reputation penalty ---
    # Applies when attacker fights THIS defender on the turn their war began. If
    # only the defender declared, the attacker pays the flat undeclared-attack
    # rate instead: the defender's declaration must not make the attack cost more.
    if not isinstance(getattr(cog, "_surprise_attack_applied", None), set):
        cog._surprise_attack_applied = set()
    current_abs_turn = _absolute_turn(state.current_year, state.current_turn)
    for (i, j), i_is_attacker in pair_attacker.items():
        attacker_idx = i if i_is_attacker else j
        defender_idx = j if i_is_attacker else i
        for attacker_clan in sides[attacker_idx]:
            if not attacker_clan:
                continue
            defender_clans = sides[defender_idx]
            for defender_clan in defender_clans:
                if not defender_clan:
                    continue
                pair_key = (attacker_clan, defender_clan)
                if pair_key in cog._surprise_attack_applied:
                    continue
                if pair_key in getattr(cog, "_opportunity_exempt_pairs", set()):
                    cog._surprise_attack_applied.add(pair_key)
                    continue
                war_relation = next(
                    (
                        r
                        for r in state.clan_relations
                        if r.get("state") == "at_war"
                        and (
                            (
                                r.get("clan_a") == attacker_clan
                                and r.get("clan_b") == defender_clan
                            )
                            or (
                                r.get("clan_a") == defender_clan
                                and r.get("clan_b") == attacker_clan
                            )
                        )
                    ),
                    None,
                )
                just_declared_war = war_relation is not None and (
                    int((war_relation or {}).get("established_turn") or -1)
                    == current_abs_turn
                )
                if just_declared_war:
                    cog._surprise_attack_applied.add(pair_key)
                    defender_clan_row = next(
                        (c for c in state.clans if c.get("clan_name") == defender_clan),
                        None,
                    )
                    defender_rep = int(
                        (defender_clan_row or {}).get("reputation_score") or 0
                    )
                    defender_tier = _reputation_tier(defender_rep)
                    if defender_tier == "pariah":
                        continue
                    only_defender_declared = war_relation.get(
                        "declared_by"
                    ) == defender_clan and pair_key not in getattr(
                        cog, "_mutual_war_declarers", set()
                    )
                    if only_defender_declared:
                        surprise_penalty = game().rep("undeclared_battle")
                        reason = (
                            f"Attacked {defender_clan} without declaration of war "
                            "(they declared war this turn)"
                        )
                    else:
                        known = defender_tier in ("honorable", "respected")
                        surprise_penalty = game().rep(
                            f"surprise_{defender_tier if known else 'other'}"
                        )
                        reason = (
                            f"Surprise attack on {defender_tier} clan ({defender_clan})"
                        )
                    await _update_rep_notify(
                        cog,
                        attacker_clan,
                        surprise_penalty,
                        state=state,
                        reason=reason,
                    )

    # --- Step 11d: Undeclared war reputation penalty ---
    # Applies when attacker fights defender with no at_war relation.
    # NPC armies are exempt: nobody can declare war on them.
    if not isinstance(getattr(cog, "_undeclared_war_applied", None), set):
        cog._undeclared_war_applied = set()
    if not isinstance(getattr(cog, "_war_declared_pending_rep", None), dict):
        cog._war_declared_pending_rep = {}
    for (i, j), i_is_attacker in pair_attacker.items():
        attacker_idx = i if i_is_attacker else j
        defender_idx = j if i_is_attacker else i
        for attacker_clan in sides[attacker_idx]:
            if not attacker_clan or attacker_clan == "NPC":
                continue
            for defender_clan in sides[defender_idx]:
                if not defender_clan or defender_clan == "NPC":
                    continue
                # Keyed per battle (province) so each battle costs its own, while a
                # re-run of the same battle cannot double-apply.
                battle_key = (attacker_clan, defender_clan, province)
                if battle_key in cog._undeclared_war_applied:
                    continue
                at_war = any(
                    (
                        (
                            r.get("clan_a") == attacker_clan
                            and r.get("clan_b") == defender_clan
                        )
                        or (
                            r.get("clan_a") == defender_clan
                            and r.get("clan_b") == attacker_clan
                        )
                    )
                    for r in state.clan_relations
                    if r.get("state") == "at_war"
                )
                if not at_war:
                    cog._undeclared_war_applied.add(battle_key)
                    await _update_rep_notify(
                        cog,
                        attacker_clan,
                        game().rep("undeclared_battle"),
                        state=state,
                        reason=f"Attacked {defender_clan} without declaration of war",
                    )
                else:
                    # Only the attacker's own declaration counts: a clan that
                    # declared war and was then attacked pays nothing for it.
                    _pending = cog._war_declared_pending_rep.get(
                        (attacker_clan, defender_clan)
                    )
                    if _pending is not None:
                        _pending["count"] += 1

    # --- Step 12: Post umpire breakdown ---
    for line in battle_log_lines:
        await cog._post_to_channel(umpire_channel, line)

    # Post battle log to each involved clan's orders channel
    involved_clans = {c for side in sides for c in side}
    for _clan in involved_clans:
        _clan_ch = cog._get_named_channel(f"{_clan.lower()}_orders")
        for line in battle_log_lines:
            await cog._post_to_channel(_clan_ch, line)

    # --- Step 13: Per-army outcome summaries ---
    is_inconclusive = len(sides_holding_field) >= 2

    # Build a per-side description of what happened to enemy forces, for inclusion in winner messages.
    side_enemy_summaries: list[str] = []
    for s_idx in range(len(sides)):
        enemy_parts: list[str] = []
        for other_idx in range(len(sides)):
            if other_idx == s_idx:
                continue
            for other_army in side_armies[other_idx]:
                other_name = other_army.get("army_name", "?")
                if army_original_totals.get(other_name, 0) == 0:
                    continue
                other_cas = army_casualties.get(other_name, 0)
                cas_note = f", taking {other_cas} casualties" if other_cas > 0 else ""
                if _army_unit_total(other_army) == 0:
                    enemy_parts.append(
                        f"**{other_name}** was destroyed ({other_cas} casualties)"
                    )
                else:
                    other_loc = other_army.get("location", "")
                    if other_loc and other_loc != province:
                        enemy_parts.append(
                            f"**{other_name}** retreated to **{other_loc}**{cas_note}"
                        )
        side_enemy_summaries.append("; ".join(enemy_parts) if enemy_parts else "")

    for side_idx, side in enumerate(sides):
        side_held = not sides_retreated[side_idx]
        enemy_summary = (
            side_enemy_summaries[side_idx]
            if side_idx < len(side_enemy_summaries)
            else ""
        )
        enemy_note = f" — {enemy_summary}" if enemy_summary else ""
        for army in side_armies[side_idx]:
            army_name = army.get("army_name", "")
            clan = army.get("clan", "")
            ch = cog._get_named_channel(f"{clan.lower()}_orders")
            casualties = army_casualties.get(army_name, 0)
            original = army_original_totals.get(army_name, 0)
            if original == 0:
                continue
            new_loc = army.get("location", "")
            is_destroyed = _army_unit_total(army) == 0

            cas_str = f", taking {casualties} casualties" if casualties > 0 else ""
            if is_inconclusive:
                await cog._post_to_channel(
                    ch,
                    f"**{army_name}** — battle in **{province}** was inconclusive, battle lines are still drawn{cas_str}. Neither side was forced to retreat.",
                )
            elif side_held:
                firearms = firearm_captures.get(army_name, 0)
                firearm_str = f", capturing {firearms} firearms" if firearms > 0 else ""
                if province_captured_by_winner and side_idx == capture_winner_side_idx:
                    # Capture message already sent in step 9; add per-army casualties note + enemy fate
                    await cog._post_to_channel(
                        ch,
                        f"**{army_name}** is now in **{province}**{cas_str}{firearm_str}{enemy_note}.",
                    )
                else:
                    await cog._post_to_channel(
                        ch,
                        f"**{army_name}** held **{province}**{cas_str}{firearm_str}{enemy_note}.",
                    )
            else:
                if is_destroyed:
                    await cog._post_to_channel(
                        ch,
                        f"**{army_name}** was destroyed at **{province}** after taking {casualties} casualties. The enemy held the field.",
                    )
                elif new_loc and new_loc != province:
                    await cog._post_to_channel(
                        ch,
                        f"**{army_name}** took {casualties} casualties and retreated to **{new_loc}**. The enemy held the field.",
                    )
                else:
                    await cog._post_to_channel(
                        ch,
                        f"**{army_name}** took {casualties} casualties at **{province}**. The enemy held the field.",
                    )

    # --- Step 14: Ally reputation bonus ---
    # Each clan on a side with ≥ 2 different clans earns reputation for fighting alongside allies.
    for side_armies_list in side_armies:
        side_clans = {a.get("clan") for a in side_armies_list if a.get("clan")}
        if len(side_clans) >= 2:
            for clan_name in side_clans:
                if clan_name:
                    await _update_rep_notify(
                        cog,
                        clan_name,
                        game().rep("fight_beside_ally"),
                        state=state,
                        reason="Fought alongside allies in battle",
                    )


async def release_unbesieged_garrisons(
    cog: "ResolversCog",
    state: "GameState",
) -> None:
    """Convert fortress garrisons to field armies when no hostile forces are present.

    Runs after battle resolution. Any fortress whose siege_status is "" (not besieged)
    but still has garrison units, and has no hostile field army in the same province,
    releases those units as a new leaderless field army.
    """
    for fortress_row in state.fortress_status:
        province_name = fortress_row.get("province_name", "")
        if not province_name:
            continue

        if fortress_row.get("siege_status") == "Besieged":
            continue

        garrison_total = _army_unit_total(fortress_row)
        if garrison_total == 0:
            continue

        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if not province_row:
            continue

        controller = province_row.get("controlled_by", "")
        armies_here = [
            a
            for a in state.armies
            if (a.get("location") or "").strip() == province_name
            and _army_unit_total(a) > 0
        ]
        hostile_present = any(
            not _are_cooperating(
                a.get("clan", ""),
                controller,
                state.diplo_grid,
            )
            and a.get("clan", "") != controller
            for a in armies_here
        )
        if hostile_present:
            continue

        army_name = generate_name()
        army_data: dict = {
            "army_name": army_name,
            "clan": controller,
            "location": province_name,
            "leader_id": "",
            **{col: int(fortress_row.get(col) or 0) for col in game().fighters},
        }
        await army_queries.create_army(cog.bot.db, army_data)
        state.armies.append(army_data)

        fortress_clear = dict.fromkeys(game().fighters, 0)
        await prov_queries.update_fortress(cog.bot.db, province_name, **fortress_clear)
        fortress_row.update(fortress_clear)

        msg = (
            f"**Garrison Released** — the garrison at **{province_name}** has no enemies present "
            f"and formed **{army_name}** ({garrison_total} units)."
        )
        orders_ch = (
            cog._get_named_channel(f"{controller.lower()}_orders")
            if controller
            else None
        )
        umpire_ch = cog._get_named_channel("umpire")
        if orders_ch:
            await cog._post_to_channel(orders_ch, msg)
        await cog._post_to_channel(umpire_ch, msg)
