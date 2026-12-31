"""What each YAML file of a pack may contain.

One description serves two readers: :func:`problems` checks a pack against it, and
``python -m bot.game docs`` writes it to ``schemas/`` as JSON Schema, which editors use
to complete and explain settings. A setting the engine reads must be listed here, or
packs that use it are rejected.
"""

from __future__ import annotations

import json

from bot.game import custom, effects, orders, settings
from bot.game.spelling import did_you_mean

# Settings of rules.yaml without a default. The others are in settings.py.
REQUIRED: dict[str, dict[str, str]] = {
    "combat": {
        "die": "In battle both sides roll 1 to this",
        "leader_strength": "Strength the best leader adds to a side",
        "river_penalty": "Attack modifier when most of the troops crossed a river",
        "crossing_penalty": "Attack modifier when most of the troops crossed the sea",
        "retreat_recovery": "Share of its size a routed army needs in reinforcements",
        "siege_turns": "Turns a fortress holds out",
        "elite_support_rate": "Strength elites gain per `levies_per_support` levies",
        "elite_support_cap": "Most of that strength for each elite",
        "winter_loss_rate": "Share of units lost each winter turn",
        "move_range": "Provinces per move order",
    },
    "economy": {
        "trade_income": "Money from a trade mission",
        "trade_knowledge": "Knowledge from a trade mission",
        "gun_cost": "Price of a gun",
        "research_knowledge": "Knowledge from a research order",
        "elite_cost": "Price of an elite",
        "elite_cost_supreme": "Its price when the supreme faction rallies it",
        "siege_weapon_cost": "Price of a siege unit",
        "fortress_points_per_level": "Fortress Points needed per fortress level",
        "building_slots": "Building slots per province before tech, 1 to 5",
    },
    "characters": {
        "slots": "Characters a faction may have",
        "slots_supreme": "The same for the supreme faction",
        "slots_pariah_bonus": "Extra characters of a pariah faction",
        "recruit_cost": "Price of recruiting a character",
    },
}


class _CheckedElsewhere(dict):
    """A schema whose contents validate.py checks, with messages of its own."""


class _Group(dict):
    """A schema for a fixed set of names, and what to call one of them."""

    what = "a setting"


def _text(description: str = "", **more) -> dict:
    return {"type": "string", "description": description, **more}


def _whole(description: str = "", **more) -> dict:
    return {"type": "integer", "description": description, **more}


def _number(description: str = "", **more) -> dict:
    return {"type": "number", "description": description, **more}


def _switch(description: str = "") -> dict:
    return {"type": "boolean", "description": description}


def _list(items: dict, description: str = "") -> dict:
    return {"type": "array", "items": items, "description": description}


def _of(
    properties: dict, required=(), description: str = "", what: str = "a setting"
) -> dict:
    """A mapping with these settings and no others."""
    group = _Group(
        type="object",
        properties=properties,
        required=list(required),
        additionalProperties=False,
        description=description,
    )
    group.what = what
    return group


def _each(item: dict, description: str = "") -> dict:
    """A mapping whose keys the author chooses."""
    return {"type": "object", "additionalProperties": item, "description": description}


def _setting(s: settings.Setting | orders.Setting) -> dict:
    kind = "number" if s.kind is float else "integer"
    told = "none" if s.default is None else f"{s.default:g}"
    limits = {
        "type": kind,
        "minimum": s.low,
        "maximum": s.high,
        "description": f"{s.text}. Default: {told}",
    }
    if s.default is None:
        text = limits.pop("description")
        return {"description": text, "anyOf": [limits, {"const": orders.UNLIMITED}]}
    return limits


def _effects(known: dict[str, str]) -> dict:
    values = {name: _CheckedElsewhere(_number(text)) for name, text in known.items()}
    see = "See docs/effects.md"
    return _of(values, description=see, what="an effect (see docs/effects.md)")


def _section(name: str) -> dict:
    values = {key: _number(text) for key, text in REQUIRED.get(name, {}).items()}
    values |= {key: _setting(s) for key, s in settings.SECTIONS[name].items()}
    return _of(
        {key: _CheckedElsewhere(value) for key, value in values.items()},
        REQUIRED.get(name, ()),
        "See docs/settings.md",
        "a setting (see docs/settings.md)",
    )


def _orders() -> dict:
    values: dict = {
        "require_presence": {
            "enum": [True, False, orders.LETTER],
            "description": "Whether characters must be in a province to act there",
        },
        "letter_range": {
            "anyOf": [
                {"type": "integer", "minimum": 1},
                {"const": orders.UNLIMITED},
            ],
            "description": "Provinces an order by letter can reach",
        },
    }
    for name, known in orders.ORDERS.items():
        given = _of({key: _setting(s) for key, s in known.items()})
        values[name] = {
            "anyOf": [{"type": "boolean"}, given],
            "description": "false removes the order. See docs/orders.md",
        }
    return _CheckedElsewhere(_of(values, description="See docs/orders.md"))


_REQUIRES = _each(_whole("Level"), "The tech level it needs, such as {learning: 1}")


def _custom_orders() -> dict:
    told = custom.SETTINGS

    def amounts(known: dict, what: str, low: int = -custom.MOST) -> dict:
        values = {}
        for key, (text, _) in known.items():
            least = max(low, 0) if key in custom.UNITS else low
            values[key] = _whole(text, minimum=least, maximum=custom.MOST)
        return _of(values, description=told[what], what="one of its settings")

    needs: dict = {key: _text(text) for key, text in custom.REQUIRES.items()}
    needs["tech"] = _REQUIRES
    needs["authority"] = _whole(custom.REQUIRES["authority"], minimum=1)
    return _each(
        _of(
            {
                "name": _text(told["name"]),
                "description": _text(told["description"]),
                "where": _text(told["where"], enum=list(custom.WHERE)),
                "requires": _of(needs, description=told["requires"]),
                "cost": amounts(custom.COSTS, "cost", 1),
                "chance": _whole(told["chance"], minimum=1, maximum=100),
                "gains": amounts(custom.EFFECTS, "gains"),
                "failure": amounts(custom.EFFECTS, "failure"),
                "target": _text(told["target"], enum=list(custom.TARGETS)),
                "per_turn": _whole(told["per_turn"], minimum=1),
                "in_person": _switch(told["in_person"]),
            },
            ("name", "gains"),
        ),
        "Key of your choice: an order the engine doesn't have. See docs/orders.md",
    )


GAME = _of(
    {
        "name": _text("Name of the game"),
        "setting": _text("Where and when it plays, such as 9th-century Scandinavia"),
        "rules_guide": _text("Path of the house rules. Default: rules.md in the pack"),
        "calendar": _of(
            {
                "timezone": _text("Of deadlines, such as Europe/Oslo"),
                "start_year": _whole("First year"),
                "seasons": _list(
                    _of(
                        {
                            "name": _text("Name of the season"),
                            "turns": _whole("How many turns it lasts", minimum=1),
                            "effects": _effects(effects.SEASON_EFFECTS),
                        },
                        ("name", "turns"),
                    ),
                    "In order. Their turns add up to a year",
                ),
            },
            ("start_year", "seasons"),
        ),
        "titles": _of(
            {
                "leader": _text("Leader of a faction"),
                "supreme": _text("The one ruler of the realm"),
                "officers": _list(
                    _of(
                        {
                            "name": _text("The title"),
                            "requires": _REQUIRES,
                            "effects": _effects(effects.OFFICER_EFFECTS),
                        },
                        ("name",),
                    ),
                    "Titles a leader can give",
                ),
            },
            ("leader",),
        ),
        "regions": _each(
            _text("Key in config.yaml"), "Region: the key of its Discord category"
        ),
        "npc_factions": _list(_text(), "Factions hidden from player lists"),
        "terms": _each(
            {"type": ["string", "number"]}, "Word of the engine: your word for it"
        ),
    },
    ("name", "calendar", "titles"),
)

_TRADE = {
    "mon": _whole("Money per mission"),
    "knowledge": _whole("Knowledge per mission"),
    "rep": _whole("Reputation per mission"),
    "guns_allowed": _switch("Whether it sells guns"),
}

RULES = _of(
    {
        "systems": _CheckedElsewhere(
            _of(
                {name: _switch(text) for name, text in settings.SYSTEMS.items()},
                description="false removes a whole system",
            )
        ),
        "orders": _orders(),
        "custom_orders": _custom_orders(),
        **{name: _section(name) for name in settings.SECTIONS},
        "reputation_tiers": _of(
            {
                tier: _whole("Lowest score of the tier")
                for tier in ("honorable", "respected", "neutral", "dishonorable")
            }
            | {"pariah": _whole("Lowest score of all")},
            ("honorable", "respected", "neutral", "dishonorable", "pariah"),
            "The lowest score of each tier. Relabel the tiers in terms",
        ),
        "terrain": _each(
            _of(
                {
                    "attack": _number("Modifier for the attacker"),
                    "defend": _number("Modifier for the defender"),
                    "emoji": _text("Shown on the map"),
                },
                ("attack", "defend"),
            )
        ),
        "fortress_levels": _each(
            _of(
                {
                    "capacity": _whole("Units its garrison can hold"),
                    "attack": _number("Replaces the terrain's in an assault"),
                    "defend": _number("Replaces the terrain's in an assault"),
                },
                ("capacity", "attack", "defend"),
            ),
            "Numbered from 1",
        ),
        "province_types": _each(
            _of(
                {
                    "regen": _whole("Tax and manpower gained each turn"),
                    "cap": _whole("Most tax and manpower it can store"),
                    "urban": _switch("Whether it gets the urban effects"),
                    "free_elite_at": _whole("Levies raised at once for a free elite"),
                },
                ("regen", "cap"),
            ),
            "Largest first, the basic type last",
        ),
        "start_units": _each(
            _each(_whole("How many", minimum=0)),
            "Units in each province type at the start",
        ),
        "trade_partners": _each(_of(_TRADE, _TRADE), "Powers off the map"),
    },
    (*REQUIRED, "reputation_tiers", "terrain", "fortress_levels", "province_types"),
)

UNITS = _of(
    {
        "units": _each(
            _of(
                {
                    "name": _text("What players call it"),
                    "role": _CheckedElsewhere(
                        {
                            "enum": ["levy", "elite", "siege"],
                            "description": "Raised, bought, or for sieges only",
                        }
                    ),
                    "strength": _number("Strength of each one", minimum=0),
                    "terrain_strength": _each(
                        _number("Replaces strength on that terrain")
                    ),
                    "paired_with": _text("+1 strength for each pair with that unit"),
                    "breaks_ties": _switch("Wins when equal armies meet on a border"),
                    "uses_guns": _switch("Made with Firearm Drill, one gun each"),
                    "cost": _whole("Price of an elite or siege unit", minimum=1),
                    "cost_supreme": _whole("Price for the supreme faction", minimum=1),
                    "siege_power": _whole("Fortress levels it takes off", minimum=1),
                },
                ("name",),
            ),
            "Key of your choice: the unit",
        ),
        "casualty_order": _list(_text(), "Who dies first: every levy and elite"),
        "winter_order": _list(_text(), "Who dies first in winter"),
    },
    ("units", "casualty_order", "winter_order"),
)

_LEVEL = _effects(effects.TECH_EFFECTS)
_LEVEL["type"] = ["object", "null"]  # a level that only unlocks something

TECHS = _of(
    {
        "trees": _each(
            _of(
                {
                    "name": _text("What players call it"),
                    "emoji": _text("Shown on its button"),
                    "levels": _each(_LEVEL, "Numbered from 1"),
                },
                ("name",),
            ),
            "Key of your choice: the tech tree",
        ),
        "breakpoints": _list(
            _whole(), "Total knowledge for the 1st, 2nd, 3rd... advance"
        ),
    },
    ("trees", "breakpoints"),
)

BUILDINGS = _of(
    {
        "default_cost": _whole("Price of a building without a cost", minimum=0),
        "buildings": _each(
            _of(
                {
                    "type": _text("Universal, RGO (needs resource) or a province type"),
                    "resource": _text("Resource an RGO building needs"),
                    "cost": _whole("Price", minimum=0),
                    "description": _text("What players are told"),
                    "requires": _REQUIRES,
                    "unit": _text("Levy the province raises"),
                    "effects": _effects(effects.BUILDING_EFFECTS),
                }
            ),
            "Name: the building",
        ),
    },
    ("buildings",),
)

FACTIONS = _of(
    {
        "factions": _each(
            _of(
                {
                    "color": _text("Such as #4a7dd4", pattern="^#[0-9a-fA-F]{6}$"),
                    "capital": _text("A province it owns"),
                    "treasury": _whole("Money at the start"),
                },
                ("color", "capital"),
            ),
            "Name: the faction",
        )
    },
    ("factions",),
)

FILES = {
    "game.yaml": GAME,
    "rules.yaml": RULES,
    "units.yaml": UNITS,
    "techs.yaml": TECHS,
    "buildings.yaml": BUILDINGS,
    "factions.yaml": FACTIONS,
}


_TYPES = {
    "string": (str, "text"),
    "integer": (int, "a whole number"),
    "number": (int | float, "a number"),
    "boolean": (bool, "true or false"),
    "object": (dict, "a group of settings"),
    "array": (list, "a list"),
    "null": (type(None), "empty"),
}


def _is(value, kind: str) -> bool:
    if isinstance(value, bool) and kind != "boolean":
        return False
    return isinstance(value, _TYPES[kind][0])


def problems(file: str, data: dict) -> tuple[list[str], list[str]]:
    """Mistakes in one file: (what makes it unreadable, names it doesn't know)."""
    broken: list[str] = []
    unknown: list[str] = []

    def walk(value, schema: dict, path: tuple[str, ...], line: int | None) -> None:
        where = f"{file}:{line}" if line else file
        name = ".".join(path)
        leaf = isinstance(schema, _CheckedElsewhere)
        kinds = schema.get("type")
        if leaf and "object" not in (kinds or ()):
            return
        if kinds:
            kinds = [kinds] if isinstance(kinds, str) else kinds
            if not any(_is(value, k) for k in kinds):
                text = " or ".join(_TYPES[k][1] for k in kinds)
                hint = "; put it in quotes" if text == "text" and value else ""
                broken.append(f"{where}: {name or 'the file'} must be {text}{hint}")
                return
        if leaf:
            return
        if isinstance(value, list):
            for i, item in enumerate(value, start=1):
                own = getattr(item, "line", None) or line
                walk(item, schema["items"], (*path[:-1], f"{path[-1]}[{i}]"), own)
        if not isinstance(value, dict):
            return
        lines = getattr(value, "lines", {})
        known = schema.get("properties", {})
        others = schema["additionalProperties"]
        required = schema.get("required", ())
        for key, item in value.items():
            at = lines.get(key)
            place = (*path, str(key))
            if key in known:
                # An empty optional setting counts as left out.
                if item is not None or key in required:
                    walk(item, known[key], place, at)
            elif others is False:
                spot = f"{file}:{at}" if at else file
                missing = [k for k in known if k not in value]
                unknown.append(
                    f"{spot}: {'.'.join(place)} is not {schema.what}"
                    f"{did_you_mean(key, missing)}"
                )
            else:
                walk(item, others, place, at)
        for key in required:
            if key not in value:
                broken.append(f"{where}: {'.'.join((*path, key))} is missing")

    walk(data, FILES[file], (), None)
    return broken, unknown


def json_schemas() -> dict[str, str]:
    """File name in schemas/ → its text."""
    return {
        file.replace(".yaml", ".schema.json"): json.dumps(
            {
                "$schema": "http://json-schema.org/draft-07/schema#",
                "title": f"Game pack: {file}",
                **schema,
            },
            indent=1,
            ensure_ascii=False,
        )
        + "\n"
        for file, schema in FILES.items()
    }
