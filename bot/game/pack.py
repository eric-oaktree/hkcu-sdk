"""Game packs: load a game's rules, theme and map from ``games/<name>/``.

The engine reads every themed name and tunable number through :func:`game`.
See docs/game-pack.md for the file formats.
"""

from __future__ import annotations

import csv
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from bot.game import custom, schema
from bot.game.orders import (
    IN_PERSON,
    LETTER,
    MISSION_ORDERS,
    ORDER_COMMANDS,
    ORDERS,
    UNLIMITED,
)
from bot.game.settings import SYSTEM_COMMANDS, SYSTEM_ORDERS, fill
from bot.game.spelling import did_you_mean

REPO_ROOT = Path(__file__).resolve().parents[2]
GAMES_DIR = REPO_ROOT / "games"
DEFAULT_PACK = "norse"

# levy: raised from provinces. elite: bought, paid each winter. siege: never fights.
UNIT_ROLES = ("levy", "elite", "siege")
# Clan of the armies guarding unowned provinces. The engine treats it as hostile to all.
NEUTRAL_CLAN = "NPC"

_TRUE = {"true", "yes", "y", "1", "x"}
_FALSE = {"", "false", "no", "n", "0"}


class PackError(ValueError):
    """The pack can't be loaded. The message says which file and what to fix."""


@dataclass(frozen=True)
class Season:
    name: str
    turns: int
    effects: dict[str, float]


@dataclass(frozen=True)
class Officer:
    name: str
    requires: dict[str, int]
    effects: dict[str, float]


@dataclass(frozen=True)
class Unit:
    slot: str
    name: str
    role: str  # one of UNIT_ROLES
    strength: float
    terrain_strength: dict[str, float]
    paired_with: str  # +1 strength per pair with this slot; "" = none
    uses_guns: bool  # levies only: made with Firearm Drill, one gun each
    breaks_ties: bool  # most of these wins when equal armies meet on a border
    cost: int  # elite and siege units
    cost_supreme: int  # elites rallied by the supreme faction
    siege_power: int  # fortress levels one siege unit takes off


@dataclass(frozen=True)
class Tree:
    slot: str
    name: str
    emoji: str
    levels: dict[int, dict[str, float]]


@dataclass(frozen=True)
class Building:
    name: str
    type: str  # "Universal", "RGO", or a province type
    resource: str
    cost: int
    description: str
    requires: dict[str, int]
    unit: str
    effects: dict[str, float]


@dataclass(frozen=True)
class Terrain:
    name: str
    attack: int
    defend: int
    emoji: str = ""


@dataclass(frozen=True)
class FortressLevel:
    capacity: int
    attack: int
    defend: int


@dataclass(frozen=True)
class ProvinceType:
    name: str
    regen: int
    cap: int
    urban: bool
    free_elite_at: int  # levy size that earns a free elite, given the tech


@dataclass(frozen=True)
class Province:
    name: str
    x: float
    y: float
    terrain: str
    type: str
    resource: str
    coastal: bool
    region: str
    owner: str
    fortress: int
    buildings: tuple[str, ...]


@dataclass(frozen=True)
class Connection:
    a: str
    b: str
    river: bool
    crossing: bool
    mountain: bool


@dataclass(frozen=True)
class Faction:
    name: str
    color: str
    capital: str
    treasury: int


@dataclass
class GamePack:
    path: Path
    name: str
    setting: str
    rules_guide: Path
    # game.yaml
    start_year: int
    timezone: str  # of the times given to /admin set-deadline
    seasons: list[Season]
    leader_title: str
    supreme_title: str
    officers: list[Officer]
    terms: dict[str, str]
    regions: dict[str, str]
    name_words: list[str]
    npc_factions: list[str]
    # rules.yaml
    combat: dict
    economy: dict
    characters: dict
    # Optional settings, filled in from bot/game/settings.py like the three above.
    authority: dict
    reputation: dict
    diplomacy: dict
    captivity: dict
    contest: dict
    rebellion: dict
    systems: dict[str, bool]  # read with has()
    orders: dict  # the pack's changes to bot/game/orders.py; read with order()
    custom_orders: dict[str, custom.CustomOrder]  # orders of its own, by mission key
    reputation_tiers: list[tuple[str, int]]
    trade_partners: dict[str, dict]
    start_units: dict[str, dict[str, int]]
    terrain: dict[str, Terrain]
    fortress_levels: dict[int, FortressLevel]
    province_types: dict[str, ProvinceType]
    # units.yaml, techs.yaml, buildings.yaml, factions.yaml, map/
    units: dict[str, Unit]
    casualty_order: tuple[str, ...]
    winter_order: tuple[str, ...]
    trees: dict[str, Tree]
    breakpoints: list[int]
    buildings: dict[str, Building]
    factions: dict[str, Faction]
    provinces: dict[str, Province]
    connections: list[Connection]
    # Names in the files that mean nothing to the engine. validate() reports them.
    unknown_settings: list[str] = field(default_factory=list)
    _terrain_default: Terrain = field(init=False)

    def __post_init__(self) -> None:
        self._terrain_default = Terrain("", 15, 15)

    # -- calendar ---------------------------------------------------------

    @property
    def turns_per_year(self) -> int:
        return sum(s.turns for s in self.seasons)

    def season(self, turn: int | str | None) -> Season:
        """Season of a turn, or by name. Unknown turns count as the last season."""
        for season in self.seasons:
            if season.name == turn:
                return season
        turn = int(turn or 0)
        end = 0
        for season in self.seasons:
            end += season.turns
            if 1 <= turn <= end:
                return season
        return self.seasons[-1]

    def season_effect(self, turn: int | str, effect: str) -> int:
        return self.season(turn).effects.get(effect, 0)

    def bonus(
        self,
        effect: str,
        *,
        knowledge: dict | None = None,
        buildings=(),
        title: str | None = "",
        turn: int | str | None = None,
    ) -> int | float:
        """An effect's total over the sources given: tech, buildings, title, season."""
        season = 0 if turn is None else self.season_effect(turn, effect)
        return (
            self.tech(knowledge, effect)
            + self.building(buildings, effect)
            + self.officer(title, effect)
            + season
        )

    def bonus_note(self, effect: str, **sources) -> str:
        """Who gives a bonus, e.g. "Harbour, Steward". Takes what bonus() takes."""
        knowledge, title = sources.get("knowledge"), sources.get("title")
        turn = sources.get("turn")
        names = [
            f"{tree.name} {level}"
            for tree in self.trees.values()
            for level, effects in sorted(tree.levels.items())
            if effects.get(effect)
            and int((knowledge or {}).get(tree.slot) or 0) >= level
        ]
        buildings = dict.fromkeys(sources.get("buildings") or ())
        names += [b for b in buildings if self.building((b,), effect)]
        if self.officer(title, effect):
            names.append(str(title).strip())
        if turn is not None and self.season_effect(turn, effect):
            names.append(self.season(turn).name)
        return ", ".join(names)

    def vision_range(self, knowledge: dict | None) -> int:
        """Provinces from its own land at which a faction sees armies."""
        return self.combat["vision_range"] + int(self.tech(knowledge, "vision_range"))

    def is_winter(self, turn: int) -> bool:
        return self.season_effect(turn, "winter") > 0

    def is_consolidation_turn(self, turn: int) -> bool:
        """True on the last turn of a season with the ``consolidate`` effect."""
        end = 0
        for season in self.seasons:
            end += season.turns
            if turn == end:
                return season.effects.get("consolidate", 0) > 0
        return False

    def absolute_turn(self, year: int, turn: int) -> int:
        return (year - self.start_year) * self.turns_per_year + turn

    # -- techs ------------------------------------------------------------

    def tech(self, knowledge: dict | None, effect: str) -> int | float:
        """Total of a tech effect for a ``clan_knowledge`` row."""
        total: int | float = 0
        for tree in self.trees.values():
            have = int((knowledge or {}).get(tree.slot) or 0)
            for level, effects in tree.levels.items():
                if have >= level:
                    total += effects.get(effect, 0)
        return total

    def tech_note(self, knowledge: dict | None, effect: str) -> str:
        """The tech level that gives a faction an effect, e.g. "Piety 2"."""
        for tree in self.trees.values():
            have = int((knowledge or {}).get(tree.slot) or 0)
            for level, effects in tree.levels.items():
                if have >= level and effects.get(effect):
                    return f"{tree.name} {level}"
        return ""

    def requirement_gap(self, knowledge: dict | None, effect: str) -> str:
        """Like requirement(), plus where the clan stands on that tree."""
        need = self.requirement(effect)
        name = need.rpartition(" ")[0]
        tree = next((t for t in self.trees.values() if t.name == name), None)
        if tree is None:
            return need
        have = int((knowledge or {}).get(tree.slot) or 0)
        return f"{need} (your clan has {tree.name} {have})"

    def requirement(self, effect: str) -> str:
        """Cheapest tech level giving an effect, e.g. "Learning 6", for messages."""
        found = [
            (level, tree.name)
            for tree in self.trees.values()
            for level, effects in tree.levels.items()
            if effects.get(effect)
        ]
        if not found:
            return "a technology this game does not have"
        level, name = min(found)
        return f"{name} {level}"

    def meets(self, requires: dict[str, int], knowledge: dict | None) -> bool:
        return all(
            int((knowledge or {}).get(slot) or 0) >= level
            for slot, level in requires.items()
        )

    def tree_name(self, slot: str) -> str:
        return self.trees[slot].name if slot in self.trees else slot.title()

    # -- rules shared by order commands and resolvers -----------------------

    def character_limit(
        self, knowledge: dict | None, *, supreme: bool, pariah: bool
    ) -> int:
        limit = self.characters["slots_supreme" if supreme else "slots"]
        limit += self.tech(knowledge, "character_slots")
        return limit + (self.characters["slots_pariah_bonus"] if pariah else 0)

    def building_slots(self, province_type: str | None, knowledge: dict | None) -> int:
        slots = self.economy["building_slots"]
        if self.province_type(province_type).urban:
            slots += self.tech(knowledge, "urban_building_slots")
        return min(slots, 5)

    def rally_attempts(self, tier: str) -> int:
        """Turns a rebellion takes against a tier. "" is no controller; 0, impossible."""
        return self.rebellion[f"attempts_{tier or 'uncontrolled'}"]

    def recruit_cost(self, tier: str) -> int:
        top = tier == "honorable"
        return self.characters["recruit_cost_honorable" if top else "recruit_cost"]

    @property
    def require_presence(self) -> bool:
        """Orders don't move characters: they must be there already, or send a letter."""
        return self.orders.get("require_presence") in (True, LETTER)

    @property
    def letter_range(self) -> int | None:
        """How many provinces away an order by letter reaches. None means unlimited."""
        value = self.orders.get("letter_range", UNLIMITED)
        return None if value == UNLIMITED else value

    def by_letter(self, mission: str | None) -> bool:
        """Can this order be given by letter, leaving the character where they are?"""
        own = self.custom_orders.get(mission or "")
        return (
            self.orders.get("require_presence") == LETTER
            and bool(mission)
            and mission != "move"
            and mission not in IN_PERSON
            and not (own and own.in_person)
        )

    def has(self, system: str) -> bool:
        """Is a system (SYSTEMS in bot/game/settings.py) part of this game?"""
        return self.systems.get(system, True)

    def allows(self, order: str) -> bool:
        """Is an order (a key of ORDERS) part of this game?"""
        return self.orders.get(order) is not False and all(
            self.has(system) or order not in orders
            for system, orders in SYSTEM_ORDERS.items()
        )

    def allows_mission(self, mission: str | None) -> bool:
        """allows(), for a mission key. Having no mission is allowed."""
        if not mission or mission == "idle" or mission in self.custom_orders:
            return True
        order = MISSION_ORDERS.get(mission)
        return order is not None and self.allows(order)

    def removed_commands(self) -> set[str]:
        """Slash commands this game doesn't have, as "army count-guns"."""
        gone = {ORDER_COMMANDS[name] for name in ORDERS if not self.allows(name)}
        for system, commands in SYSTEM_COMMANDS.items():
            if not self.has(system):
                gone.update(commands)
        return gone

    def order(self, name: str, key: str, *, ronin: bool = False) -> int | float | None:
        """A setting of an order (bot/game/orders.py). None means unlimited."""
        if key == "reputation" and not self.has("reputation"):
            return 0
        if ronin and f"{key}_ronin" in ORDERS[name]:
            key = f"{key}_ronin"
        given = self.orders.get(name)
        given = given if isinstance(given, dict) else {}
        value = given.get(key, ORDERS[name][key].default)
        return None if value == UNLIMITED else value

    def move_range(self, knowledge: dict | None) -> int:
        """Provinces per move order. Past combat.move_range, friendly ones only."""
        return self.combat["move_range"] + self.tech(knowledge, "friendly_move_range")

    def gun_traders(self) -> list[str]:
        return [n for n, d in self.trade_partners.items() if d.get("guns_allowed")]

    # -- buildings, officers, units ----------------------------------------

    def building(self, names, effect: str) -> int | float:
        """Total of a building effect in a province. A second copy adds nothing."""
        return sum(
            self.buildings[n].effects.get(effect, 0)
            for n in set(names)
            if n in self.buildings
        )

    def buildings_with(self, effect: str) -> list[str]:
        return [b.name for b in self.buildings.values() if b.effects.get(effect)]

    def seat_income(self, provinces: int) -> int:
        """Money a faction with a seat gets each turn for the provinces it owns."""
        return provinces // self.economy["provinces_per_seat_income"]

    def is_building(self, name: str | None, effect: str) -> bool:
        return bool(name) and self.building((name,), effect) > 0

    @property
    def unit_buildings(self) -> set[str]:
        return {b.name for b in self.buildings.values() if b.unit}

    def unit_from(self, names) -> str:
        """Levy slot raised by a province: first unit building in pack order."""
        present = set(names)
        for b in self.buildings.values():
            if b.unit and b.name in present:
                return b.unit
        return self.default_levy

    def officer(self, title: str | None, effect: str) -> int | float:
        title = (title or "").strip()
        for o in self.officers:
            if o.name == title:
                return o.effects.get(effect, 0)
        return 0

    def _units_with(self, role: str) -> tuple[str, ...]:
        return tuple(u.slot for u in self.units.values() if u.role == role)

    @property
    def levies(self) -> tuple[str, ...]:
        return self._units_with("levy")

    @property
    def elites(self) -> tuple[str, ...]:
        return self._units_with("elite")

    @property
    def siege_units(self) -> tuple[str, ...]:
        return self._units_with("siege")

    @property
    def fighters(self) -> tuple[str, ...]:
        """Every unit that takes part in battles: levies and elites."""
        return tuple(u.slot for u in self.units.values() if u.role != "siege")

    @property
    def gun_units(self) -> tuple[str, ...]:
        return tuple(u.slot for u in self.units.values() if u.uses_guns)

    @property
    def default_levy(self) -> str:
        """Raised where no building says otherwise: the first levy listed."""
        return self.levies[0]

    @property
    def default_elite(self) -> str:
        """Hired unless the order names another, and given free: the first listed."""
        return self.elites[0]

    def unit_name(self, slot: str) -> str:
        return self.units[slot].name if slot in self.units else slot

    def unit_list(self, counts: dict, slots=None) -> str:
        """e.g. "3 Raiders, 1 Rams". Leaves out units there are none of."""
        return ", ".join(
            f"{int(counts[s])} {self.unit_name(s)}"
            for s in (self.units if slots is None else slots)
            if int(counts.get(s) or 0) > 0
        )

    @staticmethod
    def unit_total(row: dict, slots) -> int:
        """How many of these units an army or garrison row holds."""
        return sum(int(row.get(s) or 0) for s in slots)

    def ties_broken_by(self, row: dict) -> int:
        return self.unit_total(
            row, (u.slot for u in self.units.values() if u.breaks_ties)
        )

    def unit_cost(self, slots, supreme: bool = False) -> str:
        """Price of these units for messages: "7", or "7–12" when they differ."""
        costs = [
            self.units[s].cost_supreme if supreme else self.units[s].cost for s in slots
        ]
        if not costs:
            return "0"
        low, high = min(costs), max(costs)
        return str(low) if low == high else f"{low}–{high}"

    # -- lookups with defaults ----------------------------------------------

    def terrain_mods(self, name: str) -> tuple[int, int]:
        t = self.terrain.get(name, self._terrain_default)
        return t.attack, t.defend

    def province_type(self, name: str | None) -> ProvinceType:
        """Case-insensitive. Unknown types act like the pack's last (basic) type."""
        wanted = (name or "").lower()
        types = list(self.province_types.values())
        return next((t for t in types if t.name.lower() == wanted), types[-1])

    def rep(self, key: str) -> int:
        """A change to a faction's score, from the `reputation` settings."""
        return self.reputation[key] if self.has("reputation") else 0

    def reputation_tier(self, score: int) -> str:
        if not self.has("reputation"):
            return "neutral"
        for tier, minimum in self.reputation_tiers:
            if score >= minimum:
                return tier
        return self.reputation_tiers[-1][0]

    def faction_color(self, name: str) -> str:
        """Pack colour, or a stable generated one for factions founded mid-game."""
        if name in self.factions:
            return self.factions[name].color
        return _FALLBACK_COLORS[sum(name.encode()) % len(_FALLBACK_COLORS)]


_FALLBACK_COLORS = (
    "#e07a5f",
    "#81b29a",
    "#f2cc8f",
    "#9a8cff",
    "#56b4c4",
    "#d96fa8",
    "#a3b18a",
    "#c08552",
)


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


# Columns of the map files: required, optional.
_PROVINCE_COLUMNS = (
    ("name", "x", "y", "terrain", "type"),
    ("resource", "coastal", "region", "owner", "fortress", "buildings"),
)
_CONNECTION_COLUMNS = (("a", "b"), ("river", "crossing", "mountain"))


class _Settings(dict):
    """A mapping from a YAML file that remembers its line and those of its keys."""

    line: int | None = None
    lines: dict


class _Loader(yaml.SafeLoader):
    """Loads mappings as _Settings, and refuses to let one key replace another."""

    def settings(self, node):
        data = _Settings()
        yield data
        data.line = node.start_mark.line + 1
        data.lines = {}
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue
            key, line = self.construct_object(key_node), key_node.start_mark.line + 1
            if key in data.lines:
                raise yaml.constructor.ConstructorError(
                    None, None, f"{key!r} is listed twice", key_node.start_mark
                )
            data.lines[key] = line
        data.update(self.construct_mapping(node))


_Loader.add_constructor("tag:yaml.org,2002:map", _Loader.settings)


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        raise PackError(f"{path}: file is missing")
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader=_Loader)
    except yaml.MarkedYAMLError as e:
        # The parser stops where it gets stuck, often just after the mistake.
        mark = e.problem_mark or e.context_mark
        line = f":{mark.line + 1}" if mark else ""
        why = ", ".join(t for t in (e.context, e.problem) if t)
        raise PackError(f"{path}{line}: not valid YAML: {why}") from e
    except yaml.YAMLError as e:
        raise PackError(f"{path}: not valid YAML: {e}") from e
    if not isinstance(data, dict):
        raise PackError(f"{path}: expected settings, such as 'name: My Game'")
    return data


def _read_csv(
    path: Path, required: tuple[str, ...], optional: tuple[str, ...]
) -> list[dict[str, str]]:
    if not path.exists():
        raise PackError(f"{path}: file is missing")
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        columns = [c for c in reader.fieldnames or [] if c and c.strip()]
        missing = [c for c in required if c not in columns]
        if missing:
            raise PackError(f"{path}: missing column(s): {', '.join(missing)}")
        for column in columns:
            if column not in required + optional:
                left = [c for c in required + optional if c not in columns]
                raise PackError(
                    f"{path}: unknown column {column!r}{did_you_mean(column, left)}"
                )
        rows = []
        for line, row in enumerate(reader, start=2):
            if any(v.strip() for v in row.pop(None, None) or []):
                raise PackError(f"{path}:{line}: more values than there are columns")
            clean = {k: (v or "").strip() for k, v in row.items() if k}
            if any(clean.values()):
                clean["_line"] = str(line)
                rows.append(clean)
        return rows


def _number(row: dict, col: str, path: Path, kind=float, default=0):
    raw = row.get(col, "")
    if raw == "":
        return default
    try:
        return kind(raw)
    except ValueError:
        raise PackError(
            f"{path}:{row['_line']}: {col} must be a number, got {raw!r}"
        ) from None


def _flag(row: dict, col: str, path: Path) -> bool:
    raw = row.get(col, "").lower()
    if raw not in _TRUE | _FALSE:
        raise PackError(
            f"{path}:{row['_line']}: {col} must be yes or blank, got {row[col]!r}"
        )
    return raw in _TRUE


def _unit_costs(unit: dict, economy: dict) -> dict[str, int]:
    """A unit's own prices, or the ones rules.yaml gives for its role."""
    if unit.get("role") == "siege":
        default = supreme = economy["siege_weapon_cost"]
    else:
        default, supreme = economy["elite_cost"], economy["elite_cost_supreme"]
    if "cost" in unit:
        default = supreme = unit["cost"]
    return {"cost": default, "cost_supreme": unit.get("cost_supreme", supreme)}


def load_pack(path: str | Path) -> GamePack:
    """Load a pack folder. Raises PackError on unreadable or malformed files."""
    path = Path(path)
    if not path.is_dir():
        raise PackError(f"{path}: no such game pack folder")
    try:
        return _build(path)
    except PackError:
        raise
    except KeyError as e:
        raise PackError(f"{path}: missing required setting {e}") from e
    except (TypeError, AttributeError, ValueError) as e:
        raise PackError(f"{path}: malformed setting: {e}") from e


def _build(path: Path) -> GamePack:
    files = {name: _read_yaml(path / name) for name in schema.FILES}
    broken, unknown = [], []
    for name, data in files.items():
        wrong, extra = schema.problems(name, data)
        broken += wrong
        unknown += extra
    if broken:
        # A misspelled name often explains a missing one, so report both.
        raise PackError("\n".join(broken + unknown))
    g, r, u, t, b, f = files.values()

    prov_csv = path / "map" / "provinces.csv"
    conn_csv = path / "map" / "connections.csv"
    provinces: dict[str, Province] = {}
    for row in _read_csv(prov_csv, *_PROVINCE_COLUMNS):
        name = row["name"]
        if name in provinces:
            raise PackError(f"{prov_csv}:{row['_line']}: duplicate province {name!r}")
        provinces[name] = Province(
            name=name,
            x=_number(row, "x", prov_csv),
            y=_number(row, "y", prov_csv),
            terrain=row["terrain"],
            type=row["type"],
            resource=row.get("resource", ""),
            coastal=_flag(row, "coastal", prov_csv),
            region=row.get("region", ""),
            owner=row.get("owner", ""),
            fortress=_number(row, "fortress", prov_csv, int),
            buildings=tuple(
                s.strip() for s in row.get("buildings", "").split("|") if s.strip()
            ),
        )
    connections = [
        Connection(
            row["a"],
            row["b"],
            river=_flag(row, "river", conn_csv),
            crossing=_flag(row, "crossing", conn_csv),
            mountain=_flag(row, "mountain", conn_csv),
        )
        for row in _read_csv(conn_csv, *_CONNECTION_COLUMNS)
    ]

    units = {
        slot: Unit(
            slot=slot,
            name=d["name"],
            role=d.get("role", "levy"),
            strength=d.get("strength", 0),
            terrain_strength=d.get("terrain_strength") or {},
            paired_with=d.get("paired_with") or "",
            uses_guns=bool(d.get("uses_guns")),
            breaks_ties=bool(d.get("breaks_ties")),
            siege_power=d.get("siege_power", 1),
            **_unit_costs(d, r["economy"]),
        )
        for slot, d in u["units"].items()
    }
    names_file = path / "names.txt"
    guide = g.get("rules_guide")

    return GamePack(
        path=path,
        name=g["name"],
        setting=g.get("setting", ""),
        rules_guide=(REPO_ROOT / guide) if guide else path / "rules.md",
        start_year=int(g["calendar"]["start_year"]),
        timezone=str(g["calendar"].get("timezone", "America/New_York")),
        seasons=[
            Season(s["name"], int(s["turns"]), s.get("effects") or {})
            for s in g["calendar"]["seasons"]
        ],
        leader_title=g["titles"]["leader"],
        supreme_title=g["titles"].get("supreme") or "",
        officers=[
            Officer(o["name"], o.get("requires") or {}, o.get("effects") or {})
            for o in g["titles"].get("officers") or []
        ],
        terms={str(k): str(v) for k, v in (g.get("terms") or {}).items()},
        regions=g.get("regions") or {},
        npc_factions=g.get("npc_factions") or [],
        name_words=(
            names_file.read_text(encoding="utf-8").split()
            if names_file.exists()
            else []
        ),
        combat=fill("combat", r["combat"]),
        economy=fill("economy", r["economy"]),
        characters=fill("characters", r["characters"]),
        authority=fill("authority", r.get("authority")),
        reputation=fill("reputation", r.get("reputation")),
        diplomacy=fill("diplomacy", r.get("diplomacy")),
        captivity=fill("captivity", r.get("captivity")),
        contest=fill("contest", r.get("contest")),
        rebellion=fill("rebellion", r.get("rebellion")),
        systems=r.get("systems") or {},
        orders=r.get("orders") or {},
        custom_orders=custom.build(r.get("custom_orders")),
        reputation_tiers=sorted(
            r["reputation_tiers"].items(), key=lambda kv: -int(kv[1])
        ),
        trade_partners=r.get("trade_partners") or {},
        start_units=r.get("start_units") or {},
        terrain={
            n: Terrain(n, d["attack"], d["defend"], d.get("emoji", ""))
            for n, d in r["terrain"].items()
        },
        fortress_levels={
            int(n): FortressLevel(d["capacity"], d["attack"], d["defend"])
            for n, d in r["fortress_levels"].items()
        },
        province_types={
            n: ProvinceType(
                n,
                d["regen"],
                d["cap"],
                bool(d.get("urban")),
                d.get("free_elite_at", 3),
            )
            for n, d in r["province_types"].items()
        },
        units=units,
        casualty_order=tuple(u["casualty_order"]),
        winter_order=tuple(u["winter_order"]),
        trees={
            slot: Tree(
                slot,
                d["name"],
                d.get("emoji", "📘"),
                {int(k): (v or {}) for k, v in (d.get("levels") or {}).items()},
            )
            for slot, d in t["trees"].items()
        },
        breakpoints=[0, *t["breakpoints"]],
        buildings={
            n: Building(
                name=n,
                type=d.get("type", "Universal"),
                resource=d.get("resource", ""),
                cost=int(d.get("cost", b.get("default_cost", 4))),
                description=d.get("description", ""),
                requires=d.get("requires") or {},
                unit=d.get("unit", ""),
                effects=d.get("effects") or {},
            )
            for n, d in b["buildings"].items()
        },
        factions={
            n: Faction(n, d["color"], d["capital"], int(d.get("treasury", 0)))
            for n, d in f["factions"].items()
        },
        provinces=provinces,
        connections=connections,
        unknown_settings=unknown,
    )


# ---------------------------------------------------------------------------
# The active pack
# ---------------------------------------------------------------------------

_active: GamePack | None = None


def pack_path(name: str | None = None) -> Path:
    """Folder of a pack: a name under games/, or a path to a folder anywhere."""
    name = name or os.environ.get("GAME_PACK") or DEFAULT_PACK
    return Path(name) if "/" in name else GAMES_DIR / name


def game() -> GamePack:
    """The active pack, loaded once from $GAME_PACK (default: norse)."""
    global _active
    if _active is None:
        _active = load_pack(pack_path())
    return _active


@contextmanager
def use_pack(pack: GamePack | str):
    """Swap the active pack inside a ``with`` block. For tests."""
    global _active
    previous = _active
    _active = load_pack(pack_path(pack)) if isinstance(pack, str) else pack
    try:
        yield _active
    finally:
        _active = previous
