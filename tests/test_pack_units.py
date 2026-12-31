"""A pack with several levies, elites, siege and gun units plays by its own units."""

from __future__ import annotations

import importlib.util
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
import yaml

from bot.game import load_pack, use_pack, vocab
from bot.game.guide import render
from bot.game.pack import GAMES_DIR, REPO_ROOT
from bot.game.validate import MAX_UNITS, validate
from bot.services.queries import _units
from bot.services.queries import armies as army_queries

UNITS = {
    "militia": {"name": "Militia", "role": "levy", "strength": 1},
    "riders": {"name": "Riders", "role": "levy", "strength": 2, "breaks_ties": True},
    "scouts": {"name": "Scouts", "role": "levy", "strength": 1, "breaks_ties": True},
    "muskets": {"name": "Muskets", "role": "levy", "strength": 2, "uses_guns": True},
    "cannoneers": {
        "name": "Cannoneers",
        "role": "levy",
        "strength": 3,
        "uses_guns": True,
    },
    "guard": {"name": "House Guard", "role": "elite", "strength": 3, "cost": 5},
    "champions": {
        "name": "Champions",
        "role": "elite",
        "strength": 5,
        "cost": 12,
        "cost_supreme": 9,
    },
    "rams": {"name": "Rams", "role": "siege", "cost": 8},
    "towers": {"name": "Siege Towers", "role": "siege", "cost": 20, "siege_power": 2},
}
FIGHTERS = [k for k, u in UNITS.items() if u["role"] != "siege"]


def make_pack(tmp_path, units=UNITS):
    import shutil

    root = tmp_path / "game"
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(GAMES_DIR / "norse", root)
    fighters = [k for k, u in units.items() if u["role"] != "siege"]
    (root / "units.yaml").write_text(
        yaml.safe_dump(
            {
                "units": units,
                "casualty_order": fighters,
                "winter_order": ["militia"],
            },
            sort_keys=False,
        )
    )
    buildings = (root / "buildings.yaml").read_text()
    for old, new in (
        ("unit: spear_levies", "unit: militia"),
        ("unit: sword_levies", "unit: riders"),
        ("unit: archer_levies", "unit: scouts"),
        ("unit: cavalry", "unit: riders"),
    ):
        buildings = buildings.replace(old, new)
    (root / "buildings.yaml").write_text(buildings)
    rules = (root / "rules.yaml").read_text()
    for old, new in (
        ("spear_levies", "militia"),
        ("sword_levies", "riders"),
        ("archer_levies", "scouts"),
        ("cavalry", "muskets"),
        ("samurai", "guard"),
        ("guns: false", "guns: true"),
    ):
        rules = rules.replace(old, new)
    (root / "rules.yaml").write_text(rules)
    return load_pack(root)


@pytest.fixture
def pack(tmp_path):
    with use_pack(make_pack(tmp_path)) as active:
        yield active


def make_cog():
    cog = MagicMock()
    cog.bot.db = MagicMock()
    for name in ("_post_to_channel", "_append_mission_log", "_append_character_log"):
        setattr(cog, name, AsyncMock())
    cog._drilled_armies = set()
    return cog


def posts(cog) -> str:
    return "\n".join(str(c.args[1]) for c in cog._post_to_channel.await_args_list)


def test_pack_is_valid(pack):
    assert validate(pack)[0] == []
    assert pack.levies == ("militia", "riders", "scouts", "muskets", "cannoneers")
    assert pack.elites == ("guard", "champions")
    assert pack.siege_units == ("rams", "towers")
    assert (pack.default_levy, pack.default_elite) == ("militia", "guard")
    assert pack.unit_cost(pack.elites) == "5–12"
    assert pack.unit_cost(pack.elites, supreme=True) == "5–9"


def test_unit_limit(tmp_path):
    def many(n):
        extra = {
            f"levy_{i}": {"name": f"Levy {i}", "role": "levy", "strength": 1}
            for i in range(n - len(UNITS))
        }
        return validate(make_pack(tmp_path, UNITS | extra))[0]

    assert many(MAX_UNITS) == []
    assert any("more than 24 units" in e for e in many(MAX_UNITS + 1))


def test_words(pack):
    assert vocab.translate("Hire Samurai") == "Hire Elites"
    assert vocab.translate("3 House Guard, 1 Siege Towers") == (
        "3 House Guard, 1 Siege Towers"
    )


def test_a_name_may_contain_an_engine_word(tmp_path):
    units = {k: v for k, v in UNITS.items() if k != "champions"}
    units["guard"] = UNITS["guard"] | {"name": "Elite Samurai"}
    pack = make_pack(tmp_path, units)
    assert validate(pack)[0] == []
    assert vocab.translate("Hire Samurai", pack) == "Hire Elite Samurai"
    assert vocab.translate("2 Elite Samurai", pack) == "2 Elite Samurai"


def test_battle_strength_and_casualties(pack):
    from bot.cogs._resolvers_battles import _apply_casualties, _calculate_army_cs

    army = {"clan": "Svear", "militia": 6, "riders": 3, "guard": 1, "champions": 1}
    army |= {"rams": 5}
    support = min(
        3 * pack.combat["elite_support_rate"], 2 * pack.combat["elite_support_cap"]
    )
    assert _calculate_army_cs(army, "Forest", [], [], include_leader=False) == round(
        6 + 6 + 3 + 5 + support
    )
    left = army | _apply_casualties(army, 8)
    assert (left["militia"], left["riders"], left["champions"]) == (0, 1, 1)


async def test_hire_a_chosen_elite(pack):
    from bot.cogs._resolvers_army import _split_hire_order

    assert _split_hire_order("2") == (2, None, "guard")
    assert _split_hire_order("2;First Army") == (2, "First Army", "guard")
    assert _split_hire_order("2;;champions") == (2, None, "champions")
    assert _split_hire_order("2;;dragons") == (2, None, "guard")


async def test_drill_into_a_chosen_gun_unit(pack):
    from bot.cogs._resolvers_army import resolve_firearm_drill

    army = {"army_name": "First", "clan": "Svear", "militia": 5, "riders": 4}
    state = SimpleNamespace(
        armies=[army], clans=[{"clan_name": "Svear", "gun_stockpile": 6}]
    )
    character = {
        "discord_id": "1",
        "character_name": "Olaf",
        "faction": "Svear",
        "order_meta": "First;cannoneers;militia=5,riders=4,muskets=3",
    }
    cog = make_cog()
    with (
        patch("bot.services.queries.armies.update_army", AsyncMock()) as update,
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await resolve_firearm_drill(cog, [character], state)
    assert update.await_args.kwargs == {
        "militia": 0,
        "riders": 3,
        "cannoneers": 6,
        "leader_id": "1",
    }
    assert state.clans[0]["gun_stockpile"] == 0
    assert "5 Militia, 1 Riders** → **6 Cannoneers" in posts(cog)


async def test_strongest_siege_units_fire_first(pack):
    from bot.cogs._resolvers_battles import _expend_siege_weapons

    first = {"army_name": "First", "clan": "Svear", "rams": 3}
    second = {"army_name": "Second", "clan": "Svear", "towers": 1, "rams": 1}
    fortress = {"province_name": "Kaupang", "fortress_level": 5, "champions": 1}
    with (
        patch("bot.services.queries.armies.update_army", AsyncMock()) as update,
        patch("bot.services.queries.provinces.update_fortress", AsyncMock()),
    ):
        destroyed = await _expend_siege_weapons(
            make_cog(), "Kaupang", fortress, 2, [first, second], {"Svear"}, None
        )
    assert not destroyed
    assert fortress["fortress_level"] == 5 - 2 - 1
    assert (first["rams"], second["towers"], second["rams"]) == (2, 0, 1)
    saved = {c.args[1]: c.kwargs for c in update.await_args_list}
    assert saved == {"First": {"rams": 2}, "Second": {"towers": 0}}


def test_captured_siege_units_keep_their_kind(pack):
    from bot.cogs._resolvers_battles import _guns_lost, _siege_gained

    assert _siege_gained({"rams": 1}, {"rams": 2, "towers": 1}) == {
        "rams": 3,
        "towers": 1,
    }
    before = {"muskets": 5, "cannoneers": 2}
    assert _guns_lost(before, {"muskets": 3, "cannoneers": 0, "militia": 1}) == 4


async def test_every_tie_breaking_unit_counts(pack):
    from bot.cogs._resolvers_army import _crossing_loser

    a = {"army_row": {"militia": 6, "riders": 2, "scouts": 2}}
    b = {"army_row": {"militia": 7, "riders": 3}}
    assert await _crossing_loser(make_cog(), a, b, "Kaupang - Uppland") is b


def test_rows_are_flattened_and_checked(pack):
    row = _units.flatten({"army_name": "First", "units": json.dumps({"rams": 2})})
    assert row["rams"] == 2 and row["champions"] == 0 and "units" not in row
    sql, values = _units.update_sql(
        "armies", "army_name", {"rams": 1, "location": "Kaupang"}, {"location"}
    )
    assert "units = units || $3::jsonb" in sql
    assert values == ["Kaupang", '{"rams": 1}']
    with pytest.raises(ValueError, match="dragons"):
        _units.update_sql("armies", "army_name", {"dragons": 1}, set())


def load_army_orders():
    """army_orders as it is when the bot starts with the active pack."""
    path = REPO_ROOT / "bot" / "cogs" / "army_orders.py"
    spec = importlib.util.spec_from_file_location("army_orders_for_pack", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_commands_offer_every_unit(pack):
    module = load_army_orders()
    bot = MagicMock()
    commands = {c.name: c for c in module.ArmyOrdersCog(bot).army_group.commands}

    def options(name):
        return {p.display_name: p for p in commands[name].parameters}

    split = options("split")
    assert set(split) == {
        "army",
        *(vocab.option_name(u["name"]) for u in UNITS.values()),
    }
    assert split["siege_towers"].type is discord.AppCommandOptionType.integer
    drill = options("firearm-drill")
    assert set(drill) == {"army", "into", "set_for", "militia", "riders", "scouts"}
    assert [c.value for c in drill["into"].choices] == ["muskets", "cannoneers"]
    for command, units in (
        ("hire-samurai", ["guard", "champions"]),
        ("rally-samurai", ["guard", "champions"]),
        ("produce-siege-weapons", ["rams", "towers"]),
    ):
        assert [c.value for c in options(command)["unit"].choices] == units
    assert "5–12 Mon" in commands["hire-samurai"].description
    assert module._hire_meta(2, None, "guard") == "2"
    assert module._hire_meta(2, None, "champions") == "2;;champions"


def test_one_unit_of_a_kind_needs_no_choice():
    from bot.cogs.army_orders import ArmyOrdersCog

    for command in ArmyOrdersCog.army_group.commands:
        assert not {"unit", "into"} & {p.name for p in command.parameters}


def test_guides_list_every_unit(pack):
    rules, user = render("rules_guide.md", pack), render("user_guide.md", pack)
    for unit in UNITS.values():
        assert f"| {unit['name']} |" in rules
    assert "lowers a Ringfort by 2 levels" in rules
    assert "strongest first" in rules
    assert "[unit (optional)]" in user
    drill = render("user_guide.md", load_pack(REPO_ROOT / "tests/packs/reference"))
    assert "[spear_levies] [sword_levies] [archer_levies] [cavalry]" in drill


async def test_unknown_units_never_reach_the_database(pack):
    db = MagicMock()
    with pytest.raises(ValueError):
        await army_queries.create_army(db, {"army_name": "X", "spear_levies": 1})
    db.acquire.assert_not_called()
