"""Game packs: loading, validation, and proof that rules follow the active pack."""

import re
import shutil
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands

from bot.game import PackError, game, guide, load_pack, use_pack, vocab
from bot.game.__main__ import effects_markdown
from bot.game.pack import GAMES_DIR, REPO_ROOT, pack_path
from bot.game.validate import validate

PACKS = sorted(p.name for p in GAMES_DIR.iterdir() if p.is_dir())


@pytest.fixture
def norse():
    with use_pack("norse") as pack:
        yield pack


@pytest.fixture
def copy(tmp_path):
    """A scratch copy of the example pack, plus a helper to edit its files."""
    root = tmp_path / "game"
    shutil.copytree(GAMES_DIR / "norse", root)

    def edit(file: str, old: str, new: str):
        path = root / file
        text = path.read_text()
        assert old in text
        path.write_text(text.replace(old, new, 1))
        return root

    return edit


@pytest.mark.parametrize("name", PACKS)
def test_shipped_packs_are_valid(name):
    errors, warnings = validate(load_pack(GAMES_DIR / name))
    assert errors == []
    assert warnings == []


def test_default_pack_is_shipped(monkeypatch):
    monkeypatch.delenv("GAME_PACK")
    assert pack_path().is_dir()


def test_reference_pack():
    assert validate(game())[0] == []
    assert vocab.vocabulary(game()) == {}  # says exactly what the engine says


def test_effects_doc_is_current():
    assert (REPO_ROOT / "docs" / "effects.md").read_text() == effects_markdown()


@pytest.mark.parametrize(
    "file, old, new, message",
    [
        ("techs.yaml", "friendly_move_range", "fly", "fly is not an effect"),
        ("techs.yaml", "[2, 5,", "[2, 2,", "breakpoints must increase"),
        ("techs.yaml", "  piety:", "  Old Gods:", "must be lowercase"),
        ("techs.yaml", "  piety:", "  knowledge:", "must be lowercase"),
        ("techs.yaml", "name: Old Gods", "name: Runes", "names must all be different"),
        (
            "techs.yaml",
            "  piety:\n    name: Old Gods",
            "  gods:\n    name: Clan Gods",
            "'Clan Gods'",
        ),
        ("units.yaml", "  sword_levies:", "  Sword Levies:", "must be lowercase"),
        ("units.yaml", "  sword_levies:", "  location:", "must be lowercase"),
        ("units.yaml", "name: Raiders", "name: Bondi", "too close to that of"),
        ("units.yaml", "name: Raiders", "name: Samurai", "is also an engine word"),
        ("units.yaml", "role: elite", "role: hero", "role 'hero' is not"),
        ("units.yaml", "role: elite", "role: levy", "needs role: elite"),
        ("units.yaml", "name: Rams,", "name: Rams, strength: 2,", "don't fight"),
        ("units.yaml", "name: Rams,", "name: Rams, siege_power: 0,", "at least 1"),
        ("units.yaml", "cavalry, samurai]", "cavalry]", "every levy and elite once"),
        ("rules.yaml", "building_slots: 3", "building_slots: 6", "1 to 5"),
        ("buildings.yaml", "fortress: 1", "seat: 1", "exactly one building"),
        ("buildings.yaml", "type: Town, cost", "type: Moon, cost", "'Moon'"),
        ("factions.yaml", "capital: Kaupang", "capital: Oslo", "not on the map"),
        ("factions.yaml", "capital: Kaupang", "capital: Hedeby", "does not own"),
        ("factions.yaml", "#4a7dd4", "blue", "color must look like"),
        ("game.yaml", "supreme: High King", "supreme: Jarl", "all be different"),
        ("game.yaml", "clan: hold", "clan: Silver clan", "changed again"),
        ("game.yaml", "warfare: 1", "warfare: 9", "no such level"),
        ("map/provinces.csv", "0.45,0.22,Forest", "4.5,0.22,Forest", "between 0 and 1"),
        ("map/provinces.csv", "0.22,Forest", "0.22,Swamp", "unknown terrain 'Swamp'"),
        ("map/provinces.csv", "Vestfold,,Longhouse", "Vestfold,,Hut", "'Hut'"),
        ("map/connections.csv", "Uppsala,Gotland", "Uppsala,Atlantis", "Atlantis"),
        ("map/connections.csv", "Sogn,Rogaland", "Sogn,Trondelag", "listed twice"),
    ],
)
def test_validator_reports_mistakes(copy, file, old, new, message):
    errors, _ = validate(load_pack(copy(file, old, new)))
    assert any(message in e for e in errors), errors


def test_validator_finds_unreachable_provinces(copy):
    copy("map/connections.csv", "Uppsala,Gotland,,yes,\n", "")
    root = copy("map/connections.csv", "Gotland,Skane,,yes,\n", "")
    errors, _ = validate(load_pack(root))
    assert any("can't be reached" in e and "Gotland" in e for e in errors)


@pytest.mark.parametrize(
    "file, old, new, message",
    [
        ("game.yaml", "start_year: 860", "start: 860", "start_year"),
        ("game.yaml", "name: Winter Kings", "name: [", "not valid YAML"),
        ("rules.yaml", "die: 6", "dye: 6", "combat.die is missing"),
        ("rules.yaml", "die: 6", "dye: 6", "combat.dye is not a setting"),
        ("map/provinces.csv", "name,x,y", "name,x,lat", "missing column(s): y"),
        ("map/provinces.csv", "Trondelag,0.30", "Trondelag,east", "must be a number"),
    ],
)
def test_unreadable_packs_say_where(copy, file, old, new, message):
    with pytest.raises(PackError) as e:
        load_pack(copy(file, old, new))
    assert message in str(e.value)


# --- the engine follows the pack ---


def test_calendar(norse):
    from bot.cogs.resolvers import _absolute_turn, _season_for_turn

    assert [_season_for_turn(t) for t in range(1, 7)] == (
        ["Thaw"] * 2 + ["Harvest"] * 2 + ["Long Night"] * 2
    )
    assert _absolute_turn(861, 1) == 7
    assert [t for t in range(1, 7) if norse.is_winter(t)] == [5, 6]
    assert [t for t in range(1, 7) if norse.is_consolidation_turn(t)] == [6]


def test_province_numbers(norse):
    from bot.cogs import state

    seafarers = {"expansion": 3}
    assert state._compute_tax_cap("Town", seafarers, True, ["Smokehouse"]) == 8
    assert state._compute_unit_type(["Longhouse"]) == "sword_levies"
    assert state._compute_mon_bonus(["Silver Mine", "Gold Mine"]) == 3
    assert state._compute_mon_bonus(["Silver Mine", "Silver Mine"]) == 3


def test_battle_strength(norse):
    from bot.cogs._resolvers_battles import _calc_leader_cs, _calculate_army_cs

    army = {"clan": "Svear", "sword_levies": 4, "samurai": 1}

    def strength(terrain):
        return _calculate_army_cs(army, terrain, [], [], include_leader=False)

    # 4 raiders (doubled in a fjord), a huscarl worth 3, +1 for support
    assert strength("Fjord") - strength("Forest") == 4
    assert strength("Forest") == 4 + 3 + 1
    marshal = {"faction": "Svear", "title": "Marshal"}
    assert _calc_leader_cs(marshal, [{"clan": "Svear", "warfare": 2}]) == 4 + 3 + 5
    hyobu = {"faction": "Svear", "title": "Hyobu Kyo"}
    assert _calc_leader_cs(hyobu, []) == 4


def test_unused_tree_and_missing_effects(norse):
    from bot.cogs.tech_selection import tech_choosers

    everything = dict.fromkeys(
        ("expansion", "development", "warfare", "piety", "learning"), 9
    )
    assert "development" not in norse.trees
    assert norse.tech(everything, "buy_guns") == 0
    assert norse.move_range({"expansion": 1}) == 2
    assert norse.character_limit(everything, supreme=True, pariah=False) == 6
    assert tech_choosers() == ["Jarl", "Lawspeaker"]


def add_trees(copy, count: int):
    """The example pack plus `count` trees of its own making."""
    extra = "".join(
        f"  lore_{i}:\n    name: Lore {i}\n    levels:\n      1: {{buy_guns: 1}}\n"
        for i in range(count)
    )
    return load_pack(copy("techs.yaml", "breakpoints:", extra + "breakpoints:"))


def test_pack_can_add_trees(copy):
    pack = add_trees(copy, 3)
    assert validate(pack) == ([], [])
    assert len(pack.trees) == 7
    assert pack.tech({"lore_2": 1}, "buy_guns") == 1
    assert pack.requirement("buy_guns") == "Lore 0 1"
    assert "Lore 2" in guide.render("rules_guide.md", pack)


def test_requirement_gap_with_similar_tree_names(copy):
    pack = add_trees(copy, 11)
    pack.trees["lore_1"].levels.clear()
    for i in (0, *range(2, 10)):
        pack.trees[f"lore_{i}"].levels.clear()
    # "Lore 1" is a prefix of "Lore 10".
    gap = pack.requirement_gap({"lore_1": 5, "lore_10": 0}, "buy_guns")
    assert gap == "Lore 10 1 (your clan has Lore 10 0)"


@pytest.mark.parametrize("extra", [3, 21, 22, 121])
async def test_tech_prompt_offers_every_tree(copy, extra):
    from bot.cogs.tech_selection import TechSelectionCog, TechSelectionView

    pack = add_trees(copy, extra)
    assert validate(pack)[0] == []
    with use_pack(pack):
        view = TechSelectionView(MagicMock(), "Vestfold")
        embed = TechSelectionCog(MagicMock())._build_prompt_embed("Vestfold", 1, {})
    offered = []
    for item in view.children:
        if isinstance(item, discord.ui.Select):
            offered += [o.label for o in item.options]
        else:
            offered.append(item.label)
    assert offered == [t.name for t in pack.trees.values()]
    shown = str(embed.to_dict())
    assert all(name in shown for name in offered)
    assert len(embed.fields) <= 25 and len(embed.description) <= 4096


async def test_tech_menu_picks_the_chosen_tree(copy):
    from bot.cogs.tech_selection import TechSelectionView

    with use_pack(add_trees(copy, 30)):
        cog = MagicMock(_handle_tech_button=AsyncMock())
        view = TechSelectionView(cog, "Vestfold")
        menu, click = view.children[1], MagicMock()
        menu._values = ["lore_25"]
        await menu.callback(click)
    cog._handle_tech_button.assert_awaited_once_with(click, "Vestfold", "lore_25", view)


def test_too_many_trees_is_an_error(copy):
    errors, _ = validate(add_trees(copy, 122))
    assert any("more than 125 trees" in e for e in errors)


# --- vocabulary ---


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Your clan has 3 Mon.", "Your hold has 3 Silver."),
        ("The Daimyo of two Clans", "The Jarl of two Holds"),
        ("Raiders and Huscarls", "Raiders and Huscarls"),
        ("a month of clannish monks", "a month of clannish monks"),
        ("<#123> <@&456>", "<#123> <@&456>"),
        ("Siege Weapons and Samurai", "Rams and Huscarls"),
    ],
)
def test_translate(norse, text, expected):
    assert vocab.translate(text) == expected


def test_commands_are_renamed(norse):
    async def callback(interaction: discord.Interaction, samurai: int, clan: str):
        pass

    client = discord.Client(intents=discord.Intents.none())
    tree = app_commands.CommandTree(client)
    army = app_commands.Group(name="army", description="Army orders")
    army.add_command(
        app_commands.Command(
            name="hire-samurai", description="Hire Samurai for Mon.", callback=callback
        )
    )
    house = app_commands.Group(name="clan", description="Clan tools")
    house.add_command(
        app_commands.Command(name="invite", description="Invite", callback=callback)
    )
    tree.add_command(army)
    tree.add_command(house)
    try:
        vocab.rename_commands(tree)
        hire = tree.get_command("army").get_command("hire-huscarls")
        assert hire.description == "Hire Huscarls for Silver."
        assert [p.display_name for p in hire.parameters] == ["huscarls", "hold"]
        assert tree.get_command("clan") is None
        assert tree.get_command("hold").get_command("invite")
        assert vocab.translate("Use /army hire-samurai, /clan invite.") == (
            "Use /army hire-huscarls, /hold invite."
        )
    finally:
        vocab._command_paths.clear()


async def test_every_real_command_survives_renaming(norse, monkeypatch):
    """No two commands collide, and Discord would accept every new name."""
    from discord.ext import commands, tasks

    from bot.core import GameBot

    monkeypatch.setattr(tasks.Loop, "start", lambda self, *a, **k: None)
    bot = commands.Bot(command_prefix="/", intents=discord.Intents.none())
    bot.config = MagicMock()
    bot.db = MagicMock()
    await GameBot._load_cogs(bot)
    before = len(list(bot.tree.walk_commands()))
    try:
        vocab.rename_commands(bot.tree)
        after = list(bot.tree.walk_commands())
        assert len(after) == before
        for command in after:
            assert re.fullmatch(r"[a-z0-9_-]{1,32}", command.name), command.name
            assert 1 <= len(command.description) <= 100
            names = [p.display_name for p in getattr(command, "parameters", [])]
            assert len(set(names)) == len(names), (command.qualified_name, names)
            for name in names:
                assert re.fullmatch(r"[a-z0-9_-]{1,32}", name), name
        assert "army hire-huscarls" in {c.qualified_name for c in after}
    finally:
        vocab._command_paths.clear()


async def test_player_text_is_left_alone(norse):
    sent = []

    class Channel:
        async def send(self, content=None, **kwargs):
            sent.append((content, kwargs))

    vocab._wrap(Channel, "send")
    embed = discord.Embed(title="Clan report").add_field(name="Mon", value="3 Samurai")
    await Channel().send("The clan is rich", embed=embed)
    with vocab.raw():
        await Channel().send("The clan is rich")
    assert sent[0][0] == "The hold is rich"
    new = sent[0][1]["embed"]
    assert (new.title, new.fields[0].name) == ("Hold report", "Silver")
    assert new.fields[0].value == "3 Huscarls"
    assert embed.title == "Clan report"
    assert sent[1][0] == "The clan is rich"
