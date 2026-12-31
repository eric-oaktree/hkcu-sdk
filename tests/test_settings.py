"""Rule settings and switches of a pack (bot/game/settings.py)."""

import re
import shutil
from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
import yaml

from bot.cogs import _jail
from bot.cogs._resolvers_battles import (
    _calculate_army_cs,
    _leader_death_chance,
    _leader_death_check,
)
from bot.cogs._resolvers_social import resolve_claim_daimyo, resolve_counterspy
from bot.game import game, guide, load_pack, use_pack, vocab
from bot.game.orders import ORDER_COMMANDS, ORDERS
from bot.game.pack import REPO_ROOT, pack_path
from bot.game.seed import admin_rules
from bot.game.settings import (
    SECTIONS,
    SYSTEM_COMMANDS,
    SYSTEM_ORDERS,
    SYSTEMS,
    settings_markdown,
)
from bot.game.validate import validate

REFERENCE = REPO_ROOT / "tests" / "packs" / "reference"
ALL_OFF = dict.fromkeys(SYSTEMS, False)


@contextmanager
def rules(systems=None, **sections):
    """The reference pack with some settings changed."""
    pack = game()
    changed = {name: getattr(pack, name) | new for name, new in sections.items()}
    if systems is not None:
        changed["systems"] = systems
    with use_pack(replace(pack, **changed)):
        yield game()


@pytest.fixture
def edit(tmp_path):
    """Copy a pack, change its YAML and load it."""

    def make(name="reference", file="rules.yaml", **changes):
        source = REFERENCE if name == "reference" else pack_path(name)
        folder = tmp_path / "pack"
        shutil.copytree(source, folder, dirs_exist_ok=True)
        path = folder / file
        path.write_text(yaml.safe_dump(yaml.safe_load(path.read_text()) | changes))
        return load_pack(folder)

    return make


@pytest.fixture
async def tree(monkeypatch):
    from discord.ext import commands, tasks

    from bot.core import GameBot

    monkeypatch.setattr(tasks.Loop, "start", lambda self, *a, **k: None)
    bot = commands.Bot(command_prefix="/", intents=discord.Intents.none())
    bot.config = MagicMock()
    bot.db = MagicMock()
    await GameBot._load_cogs(bot)
    return bot.tree


def _names(tree) -> set[str]:
    return {c.qualified_name for c in tree.walk_commands()}


# ---------------------------------------------------------------------------
# What pack authors see
# ---------------------------------------------------------------------------


def test_the_example_lists_every_setting():
    """Authors copy games/norse, so nothing may be missing from it."""
    given = yaml.safe_load((pack_path("norse") / "rules.yaml").read_text())
    assert given["systems"].keys() == SYSTEMS.keys()
    for section, settings in SECTIONS.items():
        assert settings.keys() <= given[section].keys(), section


def test_docs_are_current():
    """python -m bot.game docs"""
    assert (REPO_ROOT / "docs" / "settings.md").read_text() == settings_markdown()


def test_the_engine_reads_every_setting():
    folders = [REPO_ROOT / "bot" / "cogs", REPO_ROOT / "bot" / "game"]
    source = "".join(
        p.read_text()
        for folder in folders
        for p in folder.glob("*.py")
        if p.name not in ("settings.py", "guide.py", "validate.py")
    )
    built = tuple(re.findall(r'f"([a-z_]+_)\{', source))
    for section, settings in SECTIONS.items():
        for key in settings:
            assert f'"{key}"' in source or key.startswith(built), f"{section}.{key}"


def test_left_out_settings_keep_their_defaults():
    pack = load_pack(REFERENCE)
    for section, settings in SECTIONS.items():
        values = getattr(pack, section)
        for key, setting in settings.items():
            assert values[key] == setting.default, f"{section}.{key}"
    assert all(pack.has(system) for system in SYSTEMS)


@pytest.mark.parametrize(
    "changes, error",
    [
        ({"captivity": {"escape_mx": 5}}, "escape_mx"),
        ({"captivity": {"escape_max": 101}}, "captivity.escape_max must be"),
        ({"reputation": {"peace": 1.5}}, "reputation.peace must be a whole number"),
        ({"reputation": {"peace": True}}, "reputation.peace must be a whole number"),
        ({"systems": {"magic": False}}, "systems.magic is not a system"),
        ({"systems": {"guns": "no"}}, "systems.guns must be true or false"),
        ({"systems": {"guns": False}}, "Firearm Levies uses, makes or sells guns"),
        ({"contest": {"threshold_min": 19}}, "threshold_min"),
    ],
)
def test_mistakes_are_reported(edit, changes, error):
    errors, _ = validate(edit(**changes))
    assert any(error in e for e in errors), errors


def test_a_wrong_time_zone_is_reported(edit):
    calendar = yaml.safe_load((REFERENCE / "game.yaml").read_text())["calendar"]
    pack = edit(file="game.yaml", calendar=calendar | {"timezone": "Mars/Olympus"})
    assert any("Mars/Olympus" in e for e in validate(pack)[0])


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------


def test_leader_death_follows_the_pack():
    assert _leader_death_chance(0.3) == pytest.approx(0.1)
    assert _leader_death_chance(1.0) == pytest.approx(0.5)
    with rules(combat={"leader_risk_from": 0.5, "leader_death_max": 0.9}):
        assert _leader_death_chance(0.4) == 0
        assert _leader_death_chance(1.0) == pytest.approx(0.9)


def test_strength_follows_the_pack():
    army = {"clan": "Oda", "spear_levies": 4, "samurai": 2}
    clans = [{"clan_name": "Oda", "reputation_score": 100}]

    def strength():
        return _calculate_army_cs(army, "", [], [], clans=clans)

    before = strength()
    with rules(combat={"levies_per_support": 1}):
        assert strength() == before + 3  # 4 groups of levies instead of 1
    with rules(reputation={"elite_strength_honorable": 5}):
        assert strength() == before + 2 * 4
    with rules({"reputation": False}):
        assert strength() == before - 2


def test_escape_follows_the_pack():
    assert _jail.escape_rate(20) == 7
    with rules(captivity={"escape_per_turn": 1, "escape_authority_step": 5}):
        assert _jail.escape_rate(20) == 5


# ---------------------------------------------------------------------------
# Switches
# ---------------------------------------------------------------------------


async def test_every_order_and_system_has_a_real_command(tree):
    real = _names(tree)
    assert ORDER_COMMANDS.keys() == ORDERS.keys()
    assert set(ORDER_COMMANDS.values()) <= real
    assert {c for cs in SYSTEM_COMMANDS.values() for c in cs} <= real
    assert {o for os in SYSTEM_ORDERS.values() for o in os} <= ORDERS.keys()


async def test_switched_off_systems_lose_their_commands(tree):
    before = _names(tree)
    with rules(ALL_OFF) as pack:
        vocab.remove_commands(tree, pack)
    gone = before - _names(tree)
    expected = {c for cs in SYSTEM_COMMANDS.values() for c in cs}
    expected |= {ORDER_COMMANDS[o] for os in SYSTEM_ORDERS.values() for o in os}
    assert gone == expected
    for path, option in (("lead-trade-mission", "guns"), ("transfer", "resource_type")):
        command = tree.get_command("econ").get_command(path)
        assert option not in {p.name for p in command.parameters}


async def test_one_order_can_be_removed(tree):
    before = _names(tree)
    with use_pack(replace(game(), orders={"slander_opponent": False})) as pack:
        assert not pack.allows("slander_opponent")
        assert not pack.allows_mission("slander_opponent")
        assert pack.allows("travel")
        vocab.remove_commands(tree, pack)
        text = guide.render("user_guide.md", pack) + guide.render(
            "rules_guide.md", pack
        )
    assert before - _names(tree) == {ORDER_COMMANDS["slander_opponent"]}
    assert "slander" not in text.lower()


def test_no_reputation_makes_everyone_neutral():
    with rules({"reputation": False}) as pack:
        assert pack.reputation_tier(100) == "neutral"
        assert pack.reputation_tier(-100) == "neutral"
        assert pack.rep("execution") == 0
        assert pack.order("promote_clan", "reputation") == 0


async def _leader_fate(systems):
    cog = MagicMock()
    cog._post_to_channel = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild.return_value = None
    state = MagicMock(roster=[{"discord_id": "3", "character_name": "G"}], clans=[])
    armies = [{"army_name": "A", "leader_id": "3", "clan": "Oda", "retreated": True}]
    roll = _leader_death_chance(0.5)
    with (
        rules(systems),
        patch("random.random", return_value=roll),
        patch("bot.services.queries.armies.update_army", new=AsyncMock()),
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as update,
    ):
        await _leader_death_check(cog, state, armies, {"A": 5}, {"A": 10}, "Kyoto")
    return [c.kwargs.get("status") for c in update.call_args_list]


async def test_routed_leader_gets_away_without_captivity():
    assert await _leader_fate({}) == ["captured"]
    assert await _leader_fate({"captivity": False}) == []


def _social_cog():
    cog = MagicMock()
    cog.bot.get_guild.return_value = None
    cog._get_named_channel.side_effect = lambda name: name
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._counterspy_checked_spy_ids = set()
    cog._counterspy_caught_spy_ids = set()
    return cog


def _state(roster):
    from bot.cogs.resolvers import GameState

    return GameState(
        roster=roster,
        clans=[
            {"clan_name": "Oda", "capital": "Owari"},
            {"clan_name": "Imagawa", "capital": "Suruga"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Oda",
                "province_owner": "Oda",
            }
        ],
    )


def _person(discord_id, faction, authority, mission="", **more):
    return {
        "discord_id": discord_id,
        "character_name": f"Char {discord_id}",
        "faction": faction,
        "title": "",
        "authority": authority,
        "status": "active",
        "mission": mission,
        "location": "Kyoto",
        "current_location": "Kyoto",
        "order_meta": "",
    } | more


async def test_caught_spy_is_sent_home_without_captivity():
    catcher = _person("1", "Oda", 50, "counterspy")
    spy = _person("2", "Imagawa", 1, "infiltrate_province")
    cog = _social_cog()
    with rules({"captivity": False}), patch("random.randint", return_value=1):
        updates, _ = await resolve_counterspy(cog, [catcher], _state([catcher, spy]))
    fate = {k: v for who, u in updates if who == "2" for k, v in u.items()}
    assert "status" not in fate
    assert fate["current_location"] == "Suruga"
    assert "2" in cog._counterspy_caught_spy_ids


@pytest.mark.parametrize("captivity", [True, False])
async def test_contest_loser_flees_without_captivity(captivity):
    daimyo = _person("1", "Oda", 10, title="Daimyo")
    rival = _person("2", "Oda", 20, "claim_daimyo")
    with (
        rules({"captivity": captivity}),
        patch("random.randint", return_value=2),  # the threshold is 2: captured
        patch("bot.services.queries.armies.update_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            new=AsyncMock(return_value="Owari"),
            create=True,
        ),
    ):
        state = _state([daimyo, rival])
        updates, _ = await resolve_claim_daimyo(_social_cog(), [rival], state)
    fate = {k: v for who, u in updates if who == "1" for k, v in u.items()}
    assert (fate.get("status") == "captured") == captivity
    assert (fate.get("faction") == "Rebel Oda") == (not captivity)


# ---------------------------------------------------------------------------
# Guides
# ---------------------------------------------------------------------------


def test_guides_leave_out_systems_that_are_off(edit):
    # Norse has no guns, so the switch is all it takes.
    pack = edit("norse", systems=ALL_OFF)
    assert validate(pack)[0] == []
    removed = pack.removed_commands()
    for name in guide.GUIDES:
        text = guide.render(name, pack)
        for word in (
            "High King",
            "High Seat",
            "Honorable",
            "Pariah",
            "Rally Peasants",
            "prisoner",
            "jail",
            "captured by",
            "be captured",
            "be **captured**",
            "gun",
        ):
            assert word.lower() not in text.lower(), (name, word)
        for path in removed:
            assert f"/{path}" not in text, (name, path)
        # Only the section that says so, and its line in the contents.
        assert text.count("Reputation") <= 3, name


def test_guides_quote_the_packs_numbers():
    with rules(
        reputation={"execution": -44},
        captivity={"escape_max": 61},
        contest={"base_threshold": 12},
        combat={"rout_share": 0.65},
        authority={"battle_leader": 33},
    ) as pack:
        text = guide.render("rules_guide.md", pack)
    for quote in ("−44", "up to **61%**", "= 12 −", "**65% or more**", "+33"):
        assert quote in text, quote


# ---------------------------------------------------------------------------
# The admin site
# ---------------------------------------------------------------------------


def test_admin_rules():
    """The numbers admin/tests/armies-cs.test.ts works with."""
    found = admin_rules(load_pack(REFERENCE))
    assert found["combat"] == {
        "leader_strength": 3,
        "levies_per_support": 3,
        "elite_support_rate": 1,
        "elite_support_cap": 3,
    }
    assert found["techs"]["leader_strength"]["warfare"] == {"5": 5}
    assert found["techs"]["elite_support_rate"]["piety"] == {"6": 1}
    assert found["techs"]["elite_support_cap"]["piety"] == {"5": 2, "6": 1}
    assert found["officers"] == {"Hyobu Kyo": 4}
    assert [(t["key"], t["from"]) for t in found["tiers"]] == [
        ("honorable", 80),
        ("respected", 30),
        ("neutral", -20),
        ("dishonorable", -61),
        ("pariah", -100),
    ]
    assert found["tiers"][0]["levy_strength"] == 0.25

    norse = admin_rules(load_pack(pack_path("norse")))
    assert norse["words"]["Mon"] == "Silver"
    assert norse["systems"]["guns"] is False


def test_admin_rules_without_reputation():
    with rules({"reputation": False}) as pack:
        tiers = admin_rules(pack)["tiers"]
    assert [t["key"] for t in tiers] == ["neutral"]
    assert tiers[0]["elite_strength"] == 0
