"""Simple players for simulated games.

They attack when the odds look good and otherwise tax, recruit, hire, build, trade and
research. They know nothing about diplomacy, spies, sieges by assault or letters, so
they show whether a map and its starting positions are fair, not how people will play.
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass, field

from bot.game.pack import NEUTRAL_CLAN, game

SLOTS = [f"building_slot_{i}" for i in range(1, 6)]


@dataclass
class Order:
    who: str
    mission: str
    place: str
    meta: str = ""


@dataclass
class Plan:
    orders: list[Order] = field(default_factory=list)
    wars: list[str] = field(default_factory=list)


@dataclass
class World:
    """The rows of one game, as the turn engine sees them."""

    turn: int
    provinces: dict[str, dict]
    armies: list[dict]
    clans: dict[str, dict]
    knowledge: dict[str, dict]
    fortresses: dict[str, dict]
    connections: list[dict]
    roster: list[dict]
    wars: set[frozenset[str]]

    def neighbours(self, province: str, mountains: bool = True) -> list[str]:
        return [
            c["province_b"] if c["province_a"] == province else c["province_a"]
            for c in self.connections
            if province in (c["province_a"], c["province_b"])
            and (mountains or not c["mountain"])
        ]

    def step(self, start: str, goals: set[str], allowed: set[str]) -> str | None:
        """First province on the shortest way to a goal, through allowed ones."""
        todo, seen = deque([(start, None)]), {start}
        while todo:
            here, first = todo.popleft()
            if here in goals and first:
                return first
            for n in self.neighbours(here, mountains=False):
                if n not in seen and (n in allowed or n in goals):
                    seen.add(n)
                    todo.append((n, first or n))
        return None


def choose_tech(knowledge: dict, rng: random.Random) -> str | None:
    """A tree to spend an advance on, or None when there is nothing to spend."""
    from bot.cogs.tech_selection import _calc_techs_unlocked

    trees = game().trees
    spent = sum(int(knowledge.get(t) or 0) for t in trees)
    if _calc_techs_unlocked(int(knowledge.get("knowledge") or 0)) <= spent:
        return None
    left = [t for t, tree in trees.items() if knowledge.get(t, 0) < len(tree.levels)]
    return rng.choice(left) if left else None


def plan(world: World, faction: str, rng: random.Random) -> Plan:
    """This turn's orders for a faction."""
    crew = [
        c
        for c in world.roster
        if c["faction"] == faction and c["status"].lower() not in ("dead", "captured")
    ]
    rng.shuffle(crew)
    result = Plan()
    if game().allows("lead_army") and not game().is_winter(world.turn):
        _march(world, faction, crew, result, rng)
    _work(world, faction, crew, result, rng)
    return result


def _give(world: World, crew: list[dict], order: str, where: str, meta: str) -> Order:
    """Take someone from the crew for an order. If nobody is there, someone travels."""
    from bot.cogs._order_base import missing_from

    mission = {"lead_army": "move_army"}.get(order, order)
    site = where
    if mission == "move_army":
        site = next(a["location"] for a in world.armies if a["army_name"] == meta)
    for c in crew:
        if not missing_from(c, site, mission, world.connections):
            crew.remove(c)
            return Order(c["discord_id"], mission, where, meta)
    c = crew.pop()
    reach = game().order("travel", "range")
    stop = c["current_location"]
    everywhere = set(world.provinces)
    for _ in range(len(everywhere) if reach is None else reach):
        if stop == site:
            break
        # Travellers may cross mountains; armies may not.
        ways = {n: n for n in world.neighbours(stop)}
        stop = ways.get(site) or world.step(stop, {site}, everywhere) or site
    return Order(c["discord_id"], "move", stop)


# -- armies ---------------------------------------------------------------


def _damage(strength: int, modifier: float) -> float:
    return max(0.0, (modifier + (game().combat["die"] + 1) / 2) / 100 * strength)


def _outlook(world: World, faction: str, army: dict, target: str) -> float:
    """Share of the enemy an attack should destroy, over the share it should cost."""
    from bot.cogs._resolvers_battles import (
        _army_unit_total,
        _calculate_army_cs,
        _get_river_mod,
    )

    row = world.provinces[target]
    terrain = row["province_terrain"]
    clans, techs = list(world.clans.values()), list(world.knowledge.values())

    def strength(a: dict) -> int:
        return _calculate_army_cs(a, terrain, [], techs, clans=clans)

    foes = [a for a in world.armies if a["location"] == target and a["clan"] != faction]
    size, their_size = _army_unit_total(army), sum(map(_army_unit_total, foes))
    if not their_size:
        return 5.0
    attack, defend = game().terrain_mods(terrain)
    leader = game().combat["leader_strength"]
    crossing = _get_river_mod(army["location"], target, world.connections)
    dealt = _damage(strength(army) + leader, attack + crossing) / their_size
    taken = _damage(sum(map(strength, foes)), defend) / size
    return min(5.0, dealt / taken) if taken else 5.0


def _march(world: World, faction: str, crew: list, result: Plan, rng) -> None:
    pack = game()
    mine = {n for n, p in world.provinces.items() if p["controlled_by"] == faction}
    enemies = {next(iter(pair - {faction})) for pair in world.wars if faction in pair}
    mountains = bool(pack.tech(world.knowledge.get(faction), "cross_mountains"))
    armies = [
        a
        for a in world.armies
        if a["clan"] == faction
        and not a["retreated"]
        and pack.unit_total(a, pack.fighters)
    ]
    armies.sort(key=lambda a: -pack.unit_total(a, pack.fighters))
    nerve = rng.uniform(1.0, 1.4)
    targeted: set[str] = set()
    for army in armies:
        if len(crew) <= 1:
            return
        here = army["location"]
        if here not in mine:
            continue  # besieging, or fighting on
        around = world.neighbours(here, mountains)
        options = []
        for n in around:
            if n in mine or n in targeted:
                continue
            row = world.provinces[n]
            owners = {
                row["controlled_by"],
                *(a["clan"] for a in world.armies if a["location"] == n),
            }
            owners -= {"", NEUTRAL_CLAN, faction}
            chance = _outlook(world, faction, army, n)
            if chance < nerve:
                continue
            if owners - enemies:
                # Declared this turn, fought from the next.
                if len(enemies) + len(result.wars) < 2:
                    result.wars += sorted(owners - enemies)[:1]
                continue
            urban = pack.province_type(row["province_type"]).urban
            options.append((chance * (1.5 if urban else 1) * rng.uniform(0.7, 1.3), n))
        if options:
            target = max(options)[1]
            targeted.add(target)
        elif all(n in mine for n in around) or rng.random() < 0.25:
            # Nothing to do here: go to the front, or join the strongest army.
            front = {p for p in mine if set(world.neighbours(p, mountains)) - mine}
            goals = front if here not in front else {armies[0]["location"]}
            target = world.step(here, goals - {here}, mine)
        else:
            target = None
        if target:
            result.orders.append(
                _give(world, crew, "lead_army", target, army["army_name"])
            )


# -- economy --------------------------------------------------------------


def _work(world: World, faction: str, crew: list, result: Plan, rng) -> None:
    pack = game()
    know = world.knowledge.get(faction) or {}
    clan = world.clans[faction]
    season, winter = pack.season(world.turn).effects, pack.is_winter(world.turn)
    lands = [
        p
        for p in world.provinces.values()
        if p["controlled_by"] == p["province_owner"] == faction
    ]
    money, points = int(clan["treasury_mon"]), int(clan["fortress_points"])
    elites = sum(
        pack.unit_total(a, pack.elites) for a in world.armies if a["clan"] == faction
    )
    reserve = elites * pack.economy["elite_upkeep"]
    done: set[tuple[str, str]] = set()
    while crew:
        # (worth, order, province, meta, price, points)
        options: list[tuple] = []
        for p in lands:
            name = p["province_name"]
            built = [p[s] for s in SLOTS if p[s]]
            tax = (
                p["tax_stockpile_current"] + p["mon_bonus"] + season.get("tax_yield", 0)
            )
            options.append((0.8 * tax, "tax_province", name, "", 0, 0))
            learned = pack.economy["research_knowledge"]
            sources = {"knowledge": know, "buildings": built, "turn": world.turn}
            learned += pack.bonus("research_knowledge", **sources)
            options.append((1.2 * learned, "research", name, "", 0, 0))
            if p["coastal"]:
                for partner in pack.trade_partners.values():
                    worth = pack.economy["trade_income"] + partner["mon"]
                    worth += pack.bonus("trade_income", **sources)
                    knowledge = pack.economy["trade_knowledge"] + partner["knowledge"]
                    knowledge += pack.bonus("trade_knowledge", **sources)
                    options.append(
                        (
                            0.8 * worth + 1.2 * knowledge + partner["rep"],
                            "lead_trade_mission",
                            name,
                            f"0;;{_name(pack.trade_partners, partner)}",
                            0,
                            0,
                        )
                    )
            if not winter:
                raised = p["manpower_stockpile_current"] + p["levy_bonus"]
                raised += season.get("levy_bonus", 0)
                options.append((raised, "recruit_levies", name, "", 0, 0))
                price = max(
                    1,
                    pack.units[pack.default_elite].cost
                    - pack.bonus("elite_discount", **sources),
                )
                limit = pack.order("hire_samurai", "max_units")
                count = min((money - reserve) // price, limit)
                if count > 0:
                    worth = count * pack.units[pack.default_elite].strength
                    meta = f"{count};;{pack.default_elite}"
                    options.append(
                        (worth, "hire_samurai", name, meta, count * price, 0)
                    )
            options += _buildings(world, p, built, know, money - reserve, points, rng)
        options = [
            (worth * rng.uniform(0.6, 1.4), *rest)
            for worth, *rest in options
            if pack.allows(rest[0]) and (rest[0], rest[1]) not in done
        ]
        if not options:
            return
        _, order, place, meta, price, fp = max(options)
        done.add((order, place))
        given = _give(world, crew, order, place, meta)
        result.orders.append(given)
        if given.mission != "move":
            money, points = money - price, points - fp


def _name(partners: dict, wanted: dict) -> str:
    return next(name for name, p in partners.items() if p is wanted)


def _buildings(world, p, built, know, money, points, rng) -> list[tuple]:
    """Something to build in a province, if there is room and money."""
    pack = game()
    room = len(built) < pack.building_slots(p["province_type"], know)
    discount = p["building_cost_reduction"]
    discount += pack.season_effect(world.turn, "building_discount")
    fortress = world.fortresses.get(p["province_name"], {}).get("fortress_level")
    options = []
    for b in pack.buildings.values():
        price, fp = max(0, b.cost - discount), 0
        if pack.is_building(b.name, "fortress"):
            fp = pack.economy["fortress_points_per_level"]
            if points < fp or (fortress or 0) >= max(pack.fortress_levels):
                continue
        elif not room or b.name in built or pack.is_building(b.name, "seat"):
            continue
        fits = b.type in ("Universal", p["province_type"]) or (
            b.type == "RGO" and b.resource == p["rgo_type"]
        )
        if not fits or price > money or not pack.meets(b.requires, know):
            continue
        if b.unit and set(built) & pack.unit_buildings:
            continue
        options.append(
            (4, "oversee_construction", p["province_name"], b.name, price, fp)
        )
    return [rng.choice(options)] if options else []
