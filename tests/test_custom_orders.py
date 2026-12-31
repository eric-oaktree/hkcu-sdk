"""Orders a pack makes up itself (custom_orders in rules.yaml)."""

import shutil
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml

from bot.cogs._order_base import describe_order
from bot.cogs._resolvers_custom import find_target, problem
from bot.cogs.custom_orders import CustomOrdersCog
from bot.cogs.resolvers import MISSION_RESOLVE_ORDER, _movement_update, mission_order
from bot.game import game, guide, load_pack, use_pack
from bot.game.custom import COSTS, EFFECTS, GROUP, TARGET_OF, build, described
from bot.game.pack import pack_path
from bot.game.validate import validate

FEAST = {"name": "Feast", "gains": {"authority": 2}}


def pack_with(**custom_orders):
    return replace(game(), custom_orders=build(custom_orders))


@pytest.fixture
def problems(tmp_path):
    """What validate says about the example pack with these orders and settings."""

    def check(custom_orders: dict, **changes) -> str:
        root = tmp_path / "game"
        shutil.copytree(pack_path("norse"), root, dirs_exist_ok=True)
        rules = yaml.safe_load((root / "rules.yaml").read_text())
        rules |= {"custom_orders": custom_orders} | changes
        (root / "rules.yaml").write_text(yaml.safe_dump(rules, allow_unicode=True))
        try:
            return "\n".join(validate(load_pack(root))[0])
        except ValueError as e:
            return str(e)

    return check


# -- validation ----------------------------------------------------------------


def test_a_full_order_is_accepted(problems):
    full = {
        "name": "Great Feast",
        "description": "All of it.",
        "where": "capital",
        "requires": {
            "building": "Grove",
            "tech": {"learning": 1},
            "title": "Lawspeaker",
            "season": "Harvest",
            "province_type": "Town",
            "resource": "Fish",
            "authority": 3,
            "reputation": "neutral",
        },
        "cost": {k: 1 for k in COSTS if k != "guns"},
        "chance": 50,
        "gains": {k: 1 for k in EFFECTS if k not in TARGET_OF and k != "guns"},
        "failure": {"target_mon": -1},
        "target": "faction",
        "per_turn": 2,
        "in_person": True,
    }
    assert problems({"feast": full}) == ""


@pytest.mark.parametrize(
    "change, message",
    [
        ({"gian": 1}, "is not a setting"),
        ({"gains": {"authorty": 1}}, "did you mean 'authority'"),
        ({"gains": {"authority": "two"}}, "must be a whole number"),
        ({"gains": {}}, "would do nothing"),
        ({"where": "nowhere"}, "where"),
        ({"chance": 0}, "chance"),
        ({"cost": {"mon": -3}}, "cost.mon"),
        ({"gains": {"levies": -1}}, "gains.levies"),
        ({"gains": {"authority": 5000}}, "gains.authority"),
        ({"per_turn": 0}, "per_turn"),
        ({"target": "army"}, "target"),
        ({"description": "x" * 101}, "100 characters"),
        ({"requires": {"building": "Groev"}}, "did you mean 'Grove'"),
        ({"requires": {"building": "Ringfort"}}, "can't be the fortress"),
        ({"requires": {"title": "King"}}, "requires.title"),
        ({"requires": {"season": "Autumn"}}, "requires.season"),
        ({"requires": {"tech": {"runes": 1}}}, "unknown tech tree"),
        ({"requires": {"tech": {"learning": 9}}}, "no such level"),
        ({"requires": {"reputation": "good"}}, "requires.reputation"),
        ({"gains": {"target_mon": -1}}, "needs target: faction"),
        ({"target": "character"}, "target does nothing"),
        ({"where": "foreign", "gains": {"levies": 1}}, "needs where"),
        ({"where": "any", "cost": {"tax": 1}}, "needs where"),
        ({"failure": {"mon": -1}}, "chance below 100"),
        ({"gains": {"guns": 1}}, "systems.guns is false"),
        (
            {"gains": {"levies": 1}, "requires": {"season": "Long Night"}},
            "none can be raised",
        ),
        ({"name": "Clan Feast"}, "wording"),
    ],
)
def test_mistakes_are_reported(problems, change, message):
    assert message in problems({"feast": FEAST | change})


def test_keys_and_names_must_be_free(problems):
    assert "order of the engine" in problems({"research": FEAST})
    assert "order of the engine" in problems({"praise_self": FEAST})
    assert "lowercase" in problems({"Big-Feast": FEAST})
    assert "same name" in problems({"one": FEAST, "two": FEAST})
    many = {f"feast_{i}": FEAST | {"name": f"Feast {i}"} for i in range(26)}
    assert "more than 25" in problems(many)


def test_reputation_needs_its_system(problems):
    order = FEAST | {"gains": {"reputation": 1}}
    found = problems({"feast": order}, systems={"reputation": False, "guns": False})
    assert "systems.reputation is false" in found


# -- what the rest of the engine knows of them -----------------------------------


def test_they_resolve_after_the_economy_and_before_armies_move():
    with use_pack(pack_with(feast=FEAST)):
        order = mission_order()
        assert order.index("remove_building") < order.index("feast")
        assert order.index("feast") < order.index("move_army")
        assert [m for m in order if m != "feast"] == MISSION_RESOLVE_ORDER


def test_an_order_taken_out_of_the_pack_is_dropped():
    assert pack_with(feast=FEAST).allows_mission("feast")
    assert not pack_with().allows_mission("feast")
    assert pack_with().allows_mission("")
    assert pack_with().allows_mission("infiltrate_province")


def test_letters():
    pack = pack_with(feast=FEAST, duel=FEAST | {"in_person": True})
    char = {"location": "Redfield", "current_location": "Redcastle"}
    with use_pack(replace(pack, orders={"require_presence": "letter"})):
        by_letter = _movement_update(char | {"mission": "feast"})
        in_person = _movement_update(char | {"mission": "duel"})
    assert "current_location" not in by_letter
    assert in_person["current_location"] == "Redfield"


def test_it_goes_by_its_name():
    with use_pack(pack_with(feast=FEAST | {"name": "The Great Feast"})):
        assert describe_order("feast", "Redcastle") == (
            "**The Great Feast** at **Redcastle**"
        )


def test_described():
    assert described({"authority": 2, "fortress_points": 1, "mon": -1}) == (
        "+2 Authority, +1 Fortress Point, −1 Mon"
    )
    assert described({"mon": 3, "guns": 2}, cost=True) == "3 Mon, 2 guns"


async def test_commands():
    orders = {
        "feast": FEAST,
        "curse": FEAST | {"target": "character", "where": "any"},
        "council": FEAST | {"where": "capital"},
    }
    with use_pack(pack_with(**orders)):
        cog = CustomOrdersCog(MagicMock())
    options = {
        c.name: {p.name: p.required for p in c.parameters} for c in cog.group.commands
    }
    assert options == {
        "feast": {"province": False, "set_for": False},
        "curse": {"target": True, "province": False, "set_for": False},
        "council": {"set_for": False},
    }
    assert all(c.checks for c in cog.group.commands)  # blocked while the game is locked


async def test_no_orders_no_command():
    for orders, added in (({}, 0), ({"feast": FEAST}, 1)):
        bot = MagicMock()
        with use_pack(pack_with(**orders)):
            await CustomOrdersCog(bot).cog_load()
        assert bot.tree.add_command.call_count == added


def test_guides_describe_them():
    with use_pack("norse") as pack:
        rules = guide.render("rules_guide.md", pack)
        user = guide.render("user_guide.md", pack)
        without = replace(pack, custom_orders={})
        plain = "".join(guide.render(g, without) for g in guide.GUIDES)
    assert "| Hold a Blót | +2 Authority | 3 Silver |" in rules
    assert f"#### `/{GROUP} mock-in-verse [target] [province (optional)]`" in user
    assert "70% chance: −2 Authority for the target. Otherwise: −1 Authority" in user
    assert f"/{GROUP}" not in plain


# -- who can do them ----------------------------------------------------------


CLAN = {
    "clan_name": "Red",
    "capital": "Redcastle",
    "treasury_mon": 5,
    "reputation_score": 0,
}
PROVINCE = {
    "province_name": "Redcastle",
    "province_owner": "Red",
    "controlled_by": "Red",
    "building_slot_2": "Laboratory",
    "tax_stockpile_current": 2,
}
CHAR = {"faction": "Red", "authority": 5, "title": "Daimyo"}


def why(change: dict, province=None, char=None, clan=None, turn=1) -> str | None:
    order = build({"feast": FEAST | change})["feast"]
    return problem(
        order,
        CHAR | (char or {}),
        province=PROVINCE | (province or {}),
        clan=CLAN | (clan or {}),
        knowledge={"clan": "Red", "knowledge": 1, "learning": 2},
        turn=turn,
    )


def test_what_it_takes():
    occupied = {"controlled_by": "Blue"}
    theirs = {"province_owner": "Blue", "controlled_by": "Blue"}
    assert why({}) is None
    assert "owns and controls" in why({}, province=occupied)
    assert why({"where": "any"}, province=occupied) is None
    assert "neither owns nor controls" in why({"where": "foreign"}, province=occupied)
    assert why({"where": "foreign"}, province=theirs) is None
    assert why({"where": "capital"}) is None
    assert "capital" in why({"where": "capital"}, clan={"capital": "Redfield"})
    assert "capital" in why({"where": "capital"}, province=occupied)
    assert "members of a clan" in why({}, char={"faction": ""})

    def needs(**requires):
        return {"requires": requires}

    assert why(needs(building="Laboratory")) is None
    assert "no **Wharf**" in why(needs(building="Wharf"))
    assert why(needs(tech={"learning": 2})) is None
    assert "it takes" in why(needs(tech={"learning": 3}))
    assert why(needs(title="Daimyo")) is None
    assert "Daimyo" in why(needs(title="Daimyo"), char={"title": ""})
    assert why(needs(authority=5)) is None
    assert "6 Authority" in why(needs(authority=6))
    assert why(needs(reputation="neutral")) is None
    assert why(needs(reputation="dishonorable")) is None
    assert "Respected" in why(needs(reputation="respected"))
    first, last = game().seasons[0].name, game().turns_per_year
    assert why(needs(season=first)) is None
    assert first in why(needs(season=first), turn=last)

    assert why({"cost": {"mon": 5, "tax": 2, "knowledge": 1, "authority": 5}}) is None
    assert "6 Mon" in why({"cost": {"mon": 6}})
    assert "costs" in why({"cost": {"tax": 3}})


def test_no_levies_in_winter():
    winter = next(t for t in range(1, 20) if game().is_winter(t))
    assert why({"gains": {"levies": 1}}) is None
    assert "no levies" in why({"gains": {"levies": 1}}, turn=winter)
    assert why({"gains": {"elites": 1}}, turn=winter) is None


def test_targets():
    roster = [
        {"discord_id": "1", "character_name": "Akira", "faction": "Red"},
        {"discord_id": "2", "character_name": "Emi", "faction": "Blue"},
        {"discord_id": "3", "character_name": "Fumi", "status": "dead"},
    ]
    clans = [CLAN, {"clan_name": "Blue"}, {"clan_name": "Old", "eliminated": True}]

    def find(kind, wanted):
        order = build({"feast": FEAST | {"target": kind}})["feast"]
        return find_target(order, wanted, "Red", roster, clans)

    assert find("character", "2") is roster[1]
    assert find("character", "emi") is roster[1]
    assert find("character", "3") is None
    assert find("character", "") is None
    assert find("faction", "blue") is clans[1]
    assert find("faction", "Red") is None
    assert find("faction", "Old") is None


async def test_the_command_reports_what_is_wrong():
    with use_pack(pack_with(feast=FEAST)):
        cog = CustomOrdersCog(MagicMock())
    cog._give = AsyncMock(side_effect=RuntimeError("no Grove"))
    interaction = AsyncMock()
    await cog.group.get_command("feast").callback(interaction)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    interaction.followup.send.assert_awaited_once_with(
        "Error: no Grove", ephemeral=True
    )
