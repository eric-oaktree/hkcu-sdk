"""``python -m bot.game battle`` and the bots' choices."""

import random

import pytest

from bot.game import load_pack, use_pack
from bot.game.battle import BattleError, Side, odds, parse_army, parse_techs, report
from bot.game.bots import World, choose_tech, plan
from bot.game.pack import GAMES_DIR
from bot.game.simulate import Result
from bot.game.simulate import report as games_report

NORSE = load_pack(GAMES_DIR / "norse")
MARS = load_pack(GAMES_DIR / "mars")


def test_parse():
    assert parse_army("Raiders 10, 2 Huscarls", NORSE) == {
        "sword_levies": 10,
        "samurai": 2,
    }
    assert parse_techs("Shieldwall 2, piety 1", NORSE) == {"warfare": 2, "piety": 1}


@pytest.mark.parametrize(
    "text, message",
    [
        ("Raider 10", "did you mean 'Raiders'?"),
        ("Raiders", "a unit and a number"),
        ("Rams 2", "don't fight"),
        ("Raiders 0", "at least one"),
    ],
)
def test_bad_armies(text, message):
    with pytest.raises(BattleError) as e:
        parse_army(text, NORSE)
    assert message in str(e.value)


def test_odds():
    army = {"spear_levies": 10}
    even = odds(NORSE, Side(army), Side(army), "Farmland")
    # Equal armies on even ground: the defender only gains the ties.
    assert even.strength == (14, 14)
    assert 0 < even.wins[0] < even.wins[1]
    strong = odds(NORSE, Side({"samurai": 20}), Side(army), "Farmland")
    assert strong.wins == (1, 0) and strong.routs[1] == 1
    river = odds(NORSE, Side(army), Side(army), "Farmland", "river")
    assert river.losses[1] < even.losses[1]
    plain = odds(NORSE, Side(army), Side(army, None), "Farmland")
    assert plain.strength == (14, 10)
    trained = odds(NORSE, Side(army, techs={"warfare": 2}), Side(army), "Farmland")
    assert trained.strength[0] == 17
    assert "Winter Kings" in report(NORSE, (Side(army), Side(army)), "Forest", "river")


def test_report_points_out_a_lopsided_start():
    def results(winner, n):
        others = dict.fromkeys(NORSE.factions, 2)
        return [Result(i, others | {winner: 6}, []) for i in range(n)]

    text = games_report(NORSE, results("Svear", 20), 4, 4)
    assert "Svear wins more often than luck explains" in text
    fair = [r for f in NORSE.factions for r in results(f, 5)]
    assert "No faction stands out" in games_report(NORSE, fair, 4, 4)


def _world(pack, faction, treasury=20):
    """The opening position, with a crew at the capital."""
    from bot.cogs.state import _compute_building_cost_reduction

    provinces = {}
    for p in pack.provinces.values():
        slots = (list(p.buildings) + [""] * 5)[:5]
        provinces[p.name] = {
            "province_name": p.name,
            "province_owner": p.owner,
            "controlled_by": p.owner,
            "province_terrain": p.terrain,
            "province_type": p.type,
            "rgo_type": p.resource,
            "coastal": p.coastal,
            "tax_stockpile_current": 2,
            "manpower_stockpile_current": 2,
            "mon_bonus": 0,
            "levy_bonus": 0,
            "building_cost_reduction": _compute_building_cost_reduction({}, slots),
            **{f"building_slot_{i}": b for i, b in enumerate(slots, 1)},
        }
    return World(
        turn=1,
        provinces=provinces,
        armies=[
            {
                "army_name": p.name,
                "location": p.name,
                "clan": p.owner or "NPC",
                "retreated": False,
                **pack.start_units[p.type],
            }
            for p in pack.provinces.values()
        ],
        clans={
            f: {"clan_name": f, "treasury_mon": treasury, "fortress_points": 0}
            for f in pack.factions
        },
        knowledge={f: {"clan": f, "knowledge": 0} for f in pack.factions},
        fortresses={},
        connections=[
            {
                "province_a": c.a,
                "province_b": c.b,
                "mountain": c.mountain,
                "has_river": c.river,
                "has_crossing": c.crossing,
            }
            for c in pack.connections
        ],
        roster=[
            {
                "discord_id": str(i),
                "faction": faction,
                "status": "active",
                "current_location": pack.factions[faction].capital,
            }
            for i in range(4)
        ],
        wars=set(),
    )


def _check_order(world, pack, o) -> None:
    from bot.cogs._order_base import missing_from

    assert o.place in pack.provinces
    if o.mission == "move":
        return
    site = o.place
    if o.mission == "move_army":  # armies are named after where they start here
        site = o.meta
        assert o.place in world.neighbours(site)
    who = next(c for c in world.roster if c["discord_id"] == o.who)
    assert not missing_from(who, site, o.mission, world.connections)
    if o.mission == "oversee_construction":
        b, p = pack.buildings[o.meta], pack.provinces[o.place]
        assert b.type in ("Universal", p.type) or b.resource == p.resource
        assert not b.requires


def test_bots_give_legal_orders_of_every_kind():
    seen = set()
    for pack in (NORSE, MARS):
        faction = next(iter(pack.factions))
        with use_pack(pack):
            for seed in range(150):
                world = _world(pack, faction, treasury=(0, 4, 20, 80)[seed % 4])
                orders = plan(world, faction, random.Random(seed)).orders
                assert len({o.who for o in orders}) == len(orders) == 4
                for o in orders:
                    _check_order(world, pack, o)
                    seen.add(o.mission)
    assert seen == {
        *("move", "move_army", "tax_province", "recruit_levies", "research"),
        *("lead_trade_mission", "hire_samurai", "oversee_construction"),
    }


def test_bots_respect_removed_orders(tmp_path):
    import dataclasses

    off = ("lead_army", "research", "lead_trade_mission")
    pack = dataclasses.replace(NORSE, orders=dict.fromkeys(off, False))
    with use_pack(pack):
        for seed in range(30):
            orders = plan(_world(pack, "Svear"), "Svear", random.Random(seed)).orders
            assert not {"move_army", *off} & {o.mission for o in orders}


def test_bots_spend_their_advances():
    with use_pack(NORSE):
        rng = random.Random(1)
        assert choose_tech({"knowledge": 1}, rng) is None
        assert choose_tech({"knowledge": 2}, rng) in NORSE.trees
        assert choose_tech({"knowledge": 2, "piety": 1}, rng) is None
        full = {t: len(tree.levels) for t, tree in NORSE.trees.items()}
        assert choose_tech({"knowledge": 1000, **full}, rng) is None
