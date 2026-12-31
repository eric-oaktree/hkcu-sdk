"""A misspelled setting is reported with its file, line and the likely word."""

import shutil

import pytest

from bot.game import PackError, load_pack
from bot.game.create import SCHEMAS, TEMPLATES
from bot.game.pack import GAMES_DIR
from bot.game.schema import FILES, json_schemas
from bot.game.validate import validate


def _problems(root) -> str:
    try:
        errors, warnings = validate(load_pack(root))
    except PackError as e:
        return str(e)
    return "\n".join(errors + warnings)


@pytest.fixture
def broken(tmp_path):
    """Problems of the example pack after replacing text in one of its files."""
    root = tmp_path / "game"
    shutil.copytree(GAMES_DIR / "norse", root)

    def edit(file: str, old: str, new: str) -> tuple[str, int]:
        text = (root / file).read_text()
        assert old in text
        line = text[: text.index(old)].count("\n") + 1
        (root / file).write_text(text.replace(old, new, 1))
        return _problems(root), line

    return edit


@pytest.mark.parametrize(
    "file, old, new, meant",
    [
        ("game.yaml", "timezone:", "timezne:", "timezone"),
        ("game.yaml", "terms:", "trems:", "terms"),
        ("game.yaml", "supreme: High", "supeme: High", "supreme"),
        ("game.yaml", "{levy_bonus: 1}", "{levy_bonsu: 1}", "levy_bonus"),
        ("game.yaml", "requires: {warfare", "require: {warfare", "requires"),
        ("game.yaml", "{leader_strength: 5}", "{leader_stregth: 5}", "leader_strength"),
        ("rules.yaml", "reputation:\n", "reputaton:\n", "reputation"),
        ("rules.yaml", "systems:\n", "sytems:\n", "systems"),
        ("rules.yaml", "escape_max:", "escpe_max:", "escape_max"),
        ("rules.yaml", "cap: 5, urban", "cap: 5, ubran", "urban"),
        ("units.yaml", "terrain_strength", "terain_strength", "terrain_strength"),
        ("units.yaml", "strength: 1}", "strenght: 1}", "strength"),
        ("techs.yaml", "friendly_move_range", "freindly_move_range", "friendly_move"),
        ("techs.yaml", "emoji:", "emojy:", "emoji"),
        ("buildings.yaml", "cost: 8", "csot: 8", "cost"),
        ("buildings.yaml", "effects: {tax_yield", "efects: {tax_yield", "effects"),
        ("factions.yaml", "treasury", "tresury", "treasury"),
        ("map/provinces.csv", "resource", "resorce", "resource"),
    ],
)
def test_typos_are_reported(broken, file, old, new, meant):
    problems, line = broken(file, old, new)
    assert f"did you mean '{meant}" in problems
    if file.endswith(".yaml"):
        assert f"{file}:{line}: " in problems
    else:
        assert file in problems


@pytest.mark.parametrize(
    "file, old, new, message",
    [
        ("rules.yaml", "  guns: false", "  gun: false", "did you mean 'guns'?"),
        ("rules.yaml", "travel:", "travle:", "did you mean 'travel'?"),
        ("rules.yaml", "Fjord:", "Fiord:", "did you mean 'Fiord'?"),
        ("rules.yaml", "attack: 12", "atack: 12", "terrain.Fjord.attack is missing"),
        ("factions.yaml", "capital: Kaupang", "capital: Kaupnag", "mean 'Kaupang'?"),
        ("factions.yaml", "treasury: 5", "treasury: five", "must be a whole number"),
        ("game.yaml", "name: Winter Kings", "name: 1066", "put it in quotes"),
        ("game.yaml", "Mon: Silver", "Mno: Silver", "never says 'Mno'"),
        ("buildings.yaml", "Grove:", "Harbour:", "'Harbour' is listed twice"),
        ("buildings.yaml", "cost: 8", "cost 8", "buildings.yaml:"),
        ("units.yaml", "units:", "- units:", "units.yaml:"),
        (
            "map/provinces.csv",
            "Fish,yes,Norway,Hladir",
            "Fish,yse,Norway,Hladir",
            "yse",
        ),
        ("map/provinces.csv", "Hladir,1,", "Hladir,1,,x", "more values than"),
        ("map/connections.csv", "Sogn,Rogaland,,,", "Sogn,Rogalnd,,,", "'Rogaland'?"),
    ],
)
def test_other_slips_are_reported(broken, file, old, new, message):
    assert message in broken(file, old, new)[0]


def test_every_mistake_in_all_files_is_listed_at_once(broken):
    broken("factions.yaml", "treasury", "tresury")
    problems, _ = broken("rules.yaml", "attack: 12", "atack: 12")
    assert "tresury" in problems and "atack" in problems and "is missing" in problems


def test_schemas_are_current():
    """python -m bot.game docs"""
    assert {p.name: p.read_text() for p in SCHEMAS.iterdir()} == json_schemas()


@pytest.mark.parametrize("file", FILES)
@pytest.mark.parametrize("root", [GAMES_DIR / "norse", GAMES_DIR / "mars"], ids=str)
def test_packs_point_editors_to_their_schema(root, file):
    first = (root / file).read_text().splitlines()[0]
    prefix = "# yaml-language-server: $schema="
    assert first.startswith(prefix)
    assert (root / first.removeprefix(prefix)).is_file()


def test_the_minimal_template_is_valid():
    assert validate(load_pack(TEMPLATES["minimal"])) == ([], [])
