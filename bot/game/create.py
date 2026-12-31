"""``python -m bot.game new``: start a pack from a template, made to order."""

from __future__ import annotations

import csv
import json
import math
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from bot.game import schema
from bot.game.pack import GAMES_DIR, REPO_ROOT, load_pack
from bot.game.settings import SYSTEMS
from bot.game.spelling import did_you_mean

SCHEMAS = REPO_ROOT / "schemas"
TEMPLATES = {
    "full": GAMES_DIR / "norse",
    "minimal": Path(__file__).parent / "templates" / "minimal",
}
MAX_FACTIONS = 12
# Easy to tell apart on the dark map.
COLORS = """#b84040 #4a7dd4 #50c040 #d4a030 #9b59d0 #30b8b0 #e07a30 #d860a8 #8a9a40
#7a8cff #c8b890 #5f8f6f""".split()


class CreateError(ValueError):
    """The request can't be met."""


@dataclass
class Wishes:
    template: str = "full"
    title: str = ""
    factions: list[str] = field(default_factory=list)  # none: the template's
    without: list[str] = field(default_factory=list)  # systems


def check(target: Path, wishes: Wishes) -> None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", target.name):
        raise CreateError(
            f"{target.name!r} can't be a folder name: use lowercase letters, digits, "
            "- and _. Give the game's full name with --name"
        )
    if target.exists():
        raise CreateError(f"{target} already exists")
    for system in wishes.without:
        if system not in SYSTEMS:
            raise CreateError(
                f"{system!r} is not a system ({', '.join(SYSTEMS)})"
                f"{did_you_mean(system, SYSTEMS)}"
            )
    names = wishes.factions
    if not names:
        return
    if not 2 <= len(names) <= MAX_FACTIONS:
        raise CreateError(f"a new map takes 2 to {MAX_FACTIONS} factions")
    if len({n.lower() for n in names}) != len(names):
        raise CreateError("the factions need different names")
    for name in names:
        if not re.fullmatch(r"[^\W_][\w' -]*", name):
            raise CreateError(
                f"{name!r} can't be a faction name: use letters, digits, spaces, "
                "- and '"
            )


def create(target: Path, wishes: Wishes) -> None:
    check(target, wishes)
    template = TEMPLATES[wishes.template]
    shutil.copytree(template, target)
    try:
        if wishes.title:
            line = "name: " + json.dumps(wishes.title, ensure_ascii=False)
            _change(target / "game.yaml", r"^name: .*$", line.replace("\\", r"\\"))
        for system in wishes.without:
            _change(target / "rules.yaml", rf"^(  {system}: )true ?", r"\g<1>false")
        if wishes.factions:
            _write_map(target, wishes.factions)
        for name in schema.FILES:
            _point_to_schema(target / name)
    except BaseException:
        shutil.rmtree(target)
        raise


def _change(path: Path, pattern: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    path.write_text(re.sub(pattern, new, text, count=1, flags=re.M), encoding="utf-8")


def schema_line(path: Path) -> str:
    """The comment that tells editors which schema a pack file follows."""
    file = SCHEMAS / path.name.replace(".yaml", ".schema.json")
    where = os.path.relpath(file.resolve(), path.parent.resolve())
    return f"# yaml-language-server: $schema={Path(where).as_posix()}\n"


def _point_to_schema(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"\A# yaml-language-server:.*\n", "", text)
    path.write_text(schema_line(path) + text, encoding="utf-8")


def _write_map(target: Path, names: list[str]) -> None:
    """A fair map: everyone has the same lands, neighbours and way to the middle.

    Each faction gets a capital on the outer ring and a village behind it. Neutral
    provinces lie between the capitals, and one in the middle joins all villages.
    """
    pack = load_pack(target)
    town, village = next(iter(pack.province_types)), list(pack.province_types)[-1]
    grounds = list(pack.terrain)
    regions = list(pack.regions) or [""]
    resources = [b.resource for b in pack.buildings.values() if b.type == "RGO"]
    n, provinces, connections = len(names), [], []

    def spot(turn: float, reach: float) -> tuple[str, str]:
        angle = 2 * math.pi * turn / n - math.pi / 2
        x, y = 0.5 + 0.44 * reach * math.cos(angle), 0.5 + 0.42 * reach * math.sin(
            angle
        )
        return f"{x:.2f}", f"{y:.2f}"

    def add(name, where, ground, kind, place, coastal="", owner="", fortress=""):
        # The same resource for the same role, so that nobody gets the best one.
        role, sector = place
        resource = resources[role % len(resources)] if resources else ""
        region = regions[sector * len(regions) // n]
        provinces.append(
            [name, *where, ground, kind, resource, coastal, region, owner, fortress, ""]
        )

    capitals = [f"{name} Keep" for name in names]
    fields = [f"{name} Fields" for name in names]
    marches = [f"{name} March" for name in names]
    for i, name in enumerate(names):
        add(
            *(capitals[i], spot(i, 1), grounds[0], town, (0, i)),
            *("yes", name, 1),
        )
        add(fields[i], spot(i, 0.55), grounds[0], village, (1, i), "", name)
        add(marches[i], spot(i + 0.5, 1), grounds[-1], village, (2, i))
        connections += [
            (capitals[i], fields[i]),
            (capitals[i], marches[i]),
            (marches[i], capitals[(i + 1) % n]),
            (fields[i], "Crossroads"),
        ]
    add("Crossroads", ("0.50", "0.50"), grounds[-1], village, (3, 0))

    with (target / "map" / "provinces.csv").open("w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            "name x y terrain type resource coastal region owner fortress "
            "buildings".split()
        )
        out.writerows(provinces)
    with (target / "map" / "connections.csv").open("w", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow("a b river crossing mountain".split())
        out.writerows([a, b, "", "", ""] for a, b in connections)

    treasury = max(f.treasury for f in pack.factions.values())
    lines = ["factions:"]
    for i, name in enumerate(names):
        key, capital = json.dumps(name, ensure_ascii=False), json.dumps(
            capitals[i], ensure_ascii=False
        )
        lines.append(
            f'  {key}: {{color: "{COLORS[i]}", capital: {capital}, '
            f"treasury: {treasury}}}"
        )
    (target / "factions.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
