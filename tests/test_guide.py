"""The generated player guides: complete, current, and true to the bot's commands."""

import re
from dataclasses import replace
from unittest.mock import MagicMock

import discord
import pytest

from bot.game import effects, guide, load_pack, use_pack, vocab
from bot.game.pack import GAMES_DIR, pack_path

REFERENCE = "tests/packs/reference"
PACKS = [*sorted(p.name for p in GAMES_DIR.iterdir() if p.is_dir()), REFERENCE]


def _guides(name: str) -> dict[str, str]:
    pack = load_pack(pack_path(name))
    return {g: guide.render(g, pack) for g in guide.GUIDES}


def _commands(text: str) -> set[str]:
    spans = re.findall(r"`/([a-z][a-z -]*)", text)
    return {s.strip() for s in spans}


@pytest.fixture
async def tree(monkeypatch, request):
    from discord.ext import commands, tasks

    from bot.core import GameBot

    monkeypatch.setattr(tasks.Loop, "start", lambda self, *a, **k: None)
    bot = commands.Bot(command_prefix="/", intents=discord.Intents.none())
    bot.config = MagicMock()
    bot.db = MagicMock()
    # A pack's own orders become commands when the cogs load.
    with use_pack(request.getfixturevalue("name")):
        await GameBot._load_cogs(bot)
    return bot.tree


def test_every_effect_has_player_text():
    assert guide.TECH_TEXT.keys() == effects.TECH_EFFECTS.keys()
    assert guide.BUILDING_TEXT.keys() == effects.BUILDING_EFFECTS.keys()
    assert guide.OFFICER_TEXT.keys() == effects.OFFICER_EFFECTS.keys()
    assert guide.SEASON_TEXT.keys() == effects.SEASON_EFFECTS.keys()


def test_guides_name_every_source_of_an_effect():
    """With everything having every effect, no sentence breaks or leaves one out."""
    pack = load_pack(pack_path(REFERENCE))
    tree = next(iter(pack.trees.values()))
    hall = next(iter(pack.buildings.values()))
    full = replace(
        pack,
        trees={
            tree.slot: replace(tree, levels={1: dict.fromkeys(effects.TECH_EFFECTS, 1)})
        },
        buildings=pack.buildings
        | {
            "Hall": replace(
                hall, name="Hall", effects=dict.fromkeys(effects.BUILDING_EFFECTS, 1)
            )
        },
        officers=[
            replace(
                pack.officers[0],
                name="Steward",
                effects=dict.fromkeys(effects.OFFICER_EFFECTS, 1),
            )
        ],
        seasons=[
            replace(
                pack.seasons[0],
                name="Spring",
                effects=dict.fromkeys(effects.SEASON_EFFECTS, 1),
            )
        ],
    )
    rules = guide.render("rules_guide.md", full)
    user = guide.render("user_guide.md", full)
    level = f"{tree.name} 1 (+1)"
    line = next(x for x in rules.splitlines() if x.startswith("**Mon bonus when"))
    for source in (level, "Hall (+1)", "Steward (+1)", "Spring (+1)"):
        assert source in line
    assert "These add Knowledge: " + level in user
    assert "Steward (−1)" in rules  # building discount
    assert "These also pay Mon every turn: " + level in rules
    assert "They don't count in an assault" in rules
    assert "both chances are higher where" in rules


def test_admin_site_guides_are_current():
    """They must match a shipped pack: python -m bot.game guides <pack>."""
    if not guide.OUTPUT.is_dir():
        pytest.skip("the admin site isn't in this checkout")
    published = {g: (guide.OUTPUT / g).read_text("utf-8") for g in guide.GUIDES}
    shipped = [p.name for p in GAMES_DIR.iterdir() if p.is_dir()]
    assert any(_guides(name) == published for name in shipped)


@pytest.mark.parametrize("name", PACKS)
def test_links_and_tables(name):
    guides = _guides(name)
    ids = {
        g: {guide.heading_id(t) for _, t in guide._headings(guides[g])} for g in guides
    }
    for g, text in guides.items():
        for page, anchor in re.findall(r"\]\((/?)#([^)]+)\)", text):
            target = "rules_guide.md" if page else g
            assert anchor in ids[target], (g, anchor)
        lines = [""] + text.split("\n") + [""]
        for above, line, below in zip(lines, lines[1:], lines[2:]):
            if line.startswith("|") and not above.startswith("|"):
                assert above == "" and re.match(r"\| ?---", below), line
            if line.startswith("|") and not below.startswith("|"):
                assert below == "", line
        assert not re.search(r"\{\{|\{%|\[\[|[\ue000\ue001]", text)


@pytest.mark.parametrize("name", PACKS)
async def test_guides_name_real_commands(name, tree):
    guides = _guides(name)
    with use_pack(name) as pack:
        vocab.remove_commands(tree, pack)
        vocab.rename_commands(tree)
        vocab._command_paths.clear()
    real = {c.qualified_name for c in tree.walk_commands()}
    groups = {n for n in real if any(o.startswith(f"{n} ") for o in real)}
    for g, text in guides.items():
        assert _commands(text) <= real, g
    assert _commands(guides["user_guide.md"]) >= real - groups


def test_guides_follow_the_pack():
    norse, reference = _guides("norse"), _guides(REFERENCE)
    rules = norse["rules_guide.md"]
    for word in ("Daimyo", "Samurai", "Shogun", "Mon ", "clan", "Firearm", "guns"):
        assert word not in rules, word
    assert "Unlocks Bribe Hostile Army" in rules
    assert "Marshal (+5)" in rules
    assert "an Outlaw" in rules
    assert "`/army hire-huscarls [province] [count]" in norse["user_guide.md"]
    assert "Firearm Drill" in reference["rules_guide.md"]
    assert "Hyobu Kyo (+4)" in reference["rules_guide.md"]
