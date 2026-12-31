"""``python -m bot.game new``, with and without wishes."""

import sys

import pytest

from bot.game import create, guide, load_pack
from bot.game.__main__ import main
from bot.game.create import CreateError, Wishes
from bot.game.validate import validate

NAMES = [f"House {c}" for c in "ABCDEFGHIJKL"]


@pytest.mark.parametrize("template", create.TEMPLATES)
@pytest.mark.parametrize("count", [0, 2, 3, 7, 12])
def test_new_packs_are_valid(tmp_path, template, count):
    root = tmp_path / "mygame"
    create.create(root, Wishes(template, factions=NAMES[:count]))
    pack = load_pack(root)
    assert validate(pack) == ([], [])
    for name in guide.GUIDES:
        guide.render(name, pack)
    if count:
        assert list(pack.factions) == NAMES[:count]


def test_a_new_map_is_fair(tmp_path):
    root = tmp_path / "mygame"
    create.create(root, Wishes(factions=NAMES[:5]))
    pack = load_pack(root)

    def lands(faction):
        held = [p for p in pack.provinces.values() if p.owner == faction]
        borders = [sum(p.name in (c.a, c.b) for c in pack.connections) for p in held]
        return [(p.type, p.terrain, p.resource, p.fortress) for p in held], borders

    assert all(lands(f) == lands(NAMES[0]) for f in NAMES[:5])


@pytest.mark.parametrize("template", create.TEMPLATES)
def test_name_and_systems(tmp_path, template):
    root, title = tmp_path / "mygame", r'The "Last" War: C:\new'
    create.create(root, Wishes(template, title, without=["captivity", "supreme"]))
    pack = load_pack(root)
    assert pack.name == title
    assert not pack.has("captivity") and not pack.has("supreme")
    assert pack.has("reputation")
    if template == "full":  # the explanation beside it stays
        assert "captivity: false   # prisoners" in (root / "rules.yaml").read_text()
    assert validate(pack)[0] == []


@pytest.mark.parametrize(
    "folder, wishes, message",
    [
        ("My Game", Wishes(), "can't be a folder name"),
        ("taken", Wishes(), "already exists"),
        ("mygame", Wishes(without=["gun"]), "did you mean 'guns'?"),
        ("mygame", Wishes(factions=["Red"]), "2 to 12"),
        ("mygame", Wishes(factions=["Red", "red"]), "different names"),
        ("mygame", Wishes(factions=["Red", "a: b"]), "can't be a faction name"),
    ],
)
def test_impossible_wishes_create_nothing(tmp_path, folder, wishes, message):
    (tmp_path / "taken").mkdir()
    with pytest.raises(CreateError, match=message):
        create.create(tmp_path / folder, wishes)
    assert [p.name for p in tmp_path.iterdir()] == ["taken"]


def _run(monkeypatch, *args, answers=None):
    monkeypatch.setattr(sys, "argv", ["bot.game", *map(str, args)])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: answers is not None)
    replies = iter(answers or ())
    monkeypatch.setattr("builtins.input", lambda _question: next(replies))
    main()


def test_questions(tmp_path, monkeypatch):
    root = tmp_path / "mygame"
    _run(monkeypatch, "new", root, answers=["Iron Age", "m", "Ash, Elm, Oak", "guns"])
    pack = load_pack(root)
    assert (pack.name, list(pack.factions)) == ("Iron Age", ["Ash", "Elm", "Oak"])
    assert "spearmen" in pack.units and not pack.has("guns")


def test_options_without_a_terminal(tmp_path, monkeypatch):
    root = tmp_path / "mygame"
    _run(monkeypatch, "new", root, "--name", "Iron Age", "--minimal")
    assert load_pack(root).name == "Iron Age"
    _run(monkeypatch, "new", tmp_path / "plain")
    assert load_pack(tmp_path / "plain").name == "Winter Kings"
