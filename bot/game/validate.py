"""Check a game pack for mistakes before a game starts."""

from __future__ import annotations

import keyword
import re
from functools import cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bot.game import custom, settings
from bot.game.orders import LETTER
from bot.game.orders import check as check_orders
from bot.game.pack import NEUTRAL_CLAN, REPO_ROOT, UNIT_ROLES, GamePack
from bot.game.schema import REQUIRED
from bot.game.spelling import did_you_mean
from bot.game.vocab import TREE_WORDS, option_name, translate, vocabulary

# Tech levels share a dict with these columns of clan_knowledge.
RESERVED_TREES = {"clan", "knowledge", "techs_unlocked", "tech_levels"}
MAX_TREES = 125  # Discord: 5 menus of 25 options per message
# Unit counts share a dict with the columns of armies and fortress_status, and a
# slash command with these options.
RESERVED_UNITS = {
    *("army_name", "location", "leader_id", "clan", "retreated", "units"),
    *("province_name", "fortress_level", "siege_timer", "siege_status"),
    *("self", "interaction", "army", "into", "set_for"),
}
# Discord allows 25 options per command. /army split takes an army and every unit.
# /army firearm-drill takes up to three more, but never the elites or gun units.
MAX_UNITS = 24
TIERS = ("honorable", "respected", "neutral", "dishonorable", "pariah")


@cache
def _engine_text() -> str:
    """Everything the bot and the guides could say: their source."""
    folder = REPO_ROOT / "bot"
    files = [*folder.glob("cogs/*.py"), *folder.glob("game/guides/*.md")]
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted(files)).lower()


def _engine_says(word: str) -> bool:
    return bool(re.search(rf"\b{re.escape(word.lower())}s?\b", _engine_text()))


def validate(pack: GamePack) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). A pack with errors must not be used."""
    errors: list[str] = list(pack.unknown_settings)
    warnings: list[str] = []
    err, warn = errors.append, warnings.append

    def effects(where: str, given: dict) -> None:
        for name, value in given.items():
            if isinstance(value, bool) or not isinstance(value, int | float):
                err(f"{where}: effect {name} must be a number")

    def requires(where: str, given: dict) -> None:
        for slot, level in given.items():
            tree = pack.trees.get(slot)
            if tree is None:
                err(
                    f"{where}: requires unknown tech tree {slot!r}{did_you_mean(slot, pack.trees)}"
                )
            elif level not in tree.levels:
                err(f"{where}: requires {slot} {level}, which has no such level")
        if len(given) > 1:
            err(f"{where}: only one tech requirement is supported")

    def numbers(where: str, given: dict, keys) -> None:
        for key in keys:
            value = given.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                err(f"rules.yaml: {where}.{key} must be a number")

    # -- calendar and titles --
    if not pack.seasons:
        err("game.yaml: calendar needs at least one season")
    for s in pack.seasons:
        if s.turns < 1:
            err(f"game.yaml: season {s.name} needs at least 1 turn")
        effects(f"game.yaml: season {s.name}", s.effects)
    names = [s.name for s in pack.seasons]
    if len(set(names)) != len(names):
        err("game.yaml: season names must be unique")
    if not any(s.effects.get("consolidate") for s in pack.seasons):
        warn("no season has 'consolidate': conquered provinces never become owned")
    try:
        ZoneInfo(pack.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        err(
            f"game.yaml: calendar.timezone {pack.timezone!r} is not a time zone, "
            "such as Europe/Oslo"
        )
    if pack.has("supreme") and not pack.supreme_title:
        err("game.yaml: titles.supreme is needed unless systems.supreme is false")
    titles = [pack.leader_title, *(o.name for o in pack.officers)]
    if pack.supreme_title:
        titles.append(pack.supreme_title)
    if len(set(titles)) != len(titles):
        err("game.yaml: titles must all be different")
    for o in pack.officers:
        effects(f"game.yaml: title {o.name}", o.effects)
        requires(f"game.yaml: title {o.name}", o.requires)

    # -- rules --
    for section, required in REQUIRED.items():
        numbers(section, getattr(pack, section), required)
    for section in settings.SECTIONS:
        for problem in settings.check(section, getattr(pack, section)):
            err(f"rules.yaml: {problem}")
    contest, combat = pack.contest, pack.combat
    if contest["threshold_min"] > contest["threshold_max"]:
        err("rules.yaml: contest.threshold_min is above threshold_max")
    if combat["leader_death_min"] > combat["leader_death_max"]:
        err("rules.yaml: combat.leader_death_min is above leader_death_max")
    captivity = pack.captivity
    if captivity["guard_max_cost"] // max(1, captivity["guard_cost"]) > 24:
        err("rules.yaml: captivity.guard_max_cost allows over 24 steps of guard_cost")
    for problem in settings.check_systems(pack.systems):
        err(f"rules.yaml: {problem}")
    if not pack.has("guns"):
        for what, names in (
            ("unit", [u.name for u in pack.units.values() if u.uses_guns]),
            ("building", pack.buildings_with("guns_per_turn")),
            ("trade partner", pack.gun_traders()),
        ):
            for name in names:
                err(
                    f"systems.guns is false, but {what} {name} uses, makes or sells guns"
                )
    order_errors = check_orders(pack.orders)
    if not pack.allows("travel") and pack.require_presence:
        err("rules.yaml: orders.travel can't be false with require_presence")
    for problem in order_errors:
        err(f"rules.yaml: {problem}")
    for problem in custom.check(pack):
        err(f"rules.yaml: {problem}")
    for own in pack.custom_orders.values():
        requires(f"rules.yaml: custom_orders.{own.key}", own.requires.get("tech") or {})
    if (
        not order_errors
        and pack.order("travel", "range") is not None
        and not pack.require_presence
    ):
        warn(
            "orders.travel.range limits only the Travel order: without "
            "require_presence, other orders still move characters any distance"
        )
    if "letter_range" in pack.orders and pack.orders.get("require_presence") != LETTER:
        warn(
            "orders.letter_range does nothing unless orders.require_presence is letter"
        )
    if not 1 <= pack.economy.get("building_slots", 0) <= 5:
        err("rules.yaml: economy.building_slots must be 1 to 5")
    if tuple(t for t, _ in pack.reputation_tiers) != TIERS:
        err(f"rules.yaml: reputation_tiers must be {', '.join(TIERS)}, high to low")
    if sorted(pack.fortress_levels) != list(range(1, len(pack.fortress_levels) + 1)):
        err("rules.yaml: fortress_levels must be numbered 1, 2, 3...")
    for name, p in pack.trade_partners.items():
        if set(p) != {"mon", "knowledge", "rep", "guns_allowed"}:
            err(
                f"rules.yaml: trade partner {name} needs mon, knowledge, rep and guns_allowed"
            )
    for kind, stock in pack.start_units.items():
        if kind not in pack.province_types:
            err(
                f"rules.yaml: start_units for unknown province type {kind!r}"
                f"{did_you_mean(kind, pack.province_types)}"
            )
        for slot in set(stock) - set(pack.units):
            err(
                f"rules.yaml: start_units.{kind}: unknown unit {slot!r}"
                f"{did_you_mean(slot, pack.units)}"
            )

    # -- units and techs --
    for role, some in (("levy", pack.levies), ("elite", pack.elites)):
        if not some:
            err(f"units.yaml: at least one unit needs role: {role}")
    if len(pack.units) > MAX_UNITS:
        err(f"units.yaml: Discord can't offer more than {MAX_UNITS} units")
    options: dict[str, str] = {}
    for u in pack.units.values():
        where = f"units.yaml: {u.slot}"
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(u.slot)) or (
            u.slot in RESERVED_UNITS or keyword.iskeyword(u.slot)
        ):
            err(
                f"units.yaml: unit key {u.slot!r} must be lowercase letters, digits "
                f"and underscores, and not {', '.join(sorted(RESERVED_UNITS))}"
            )
        option = option_name(u.name)
        if not option or option in RESERVED_UNITS:
            err(f"{where}: the name {u.name!r} can't be used as a command option")
        elif option in options:
            err(f"{where}: its name is too close to that of {options[option]}")
        options[option] = u.slot
        if u.role not in UNIT_ROLES:
            err(f"{where}: role {u.role!r} is not {', '.join(UNIT_ROLES)}")
        for key, least in (
            ("strength", 0),
            ("cost", 1),
            ("cost_supreme", 1),
            ("siege_power", 1),
        ):
            value = getattr(u, key)
            kind = int | float if key == "strength" else int
            if isinstance(value, bool) or not isinstance(value, kind) or value < least:
                err(f"{where}: {key} must be a number of at least {least}")
        for t, value in u.terrain_strength.items():
            if isinstance(value, bool) or not isinstance(value, int | float):
                err(f"{where}: its strength on {t} must be a number")
        if u.uses_guns and u.role != "levy":
            err(f"{where}: only levies can have uses_guns")
        if u.role == "siege" and (u.strength or u.terrain_strength or u.paired_with):
            err(f"{where}: siege units don't fight, so they can't have a strength")
        if u.paired_with and u.paired_with not in pack.fighters:
            err(
                f"{where}: is paired with {u.paired_with!r}, not a fighting unit"
                f"{did_you_mean(u.paired_with, pack.fighters)}"
            )
        for t in set(u.terrain_strength) - set(pack.terrain):
            err(
                f"{where}: has a strength for unknown terrain {t!r}"
                f"{did_you_mean(t, pack.terrain)}"
            )
    if sorted(pack.casualty_order) != sorted(pack.fighters):
        err("units.yaml: casualty_order must list every levy and elite once")
    for slot in set(pack.winter_order) - set(pack.fighters):
        err(
            f"units.yaml: winter_order has {slot!r}, not a fighting unit"
            f"{did_you_mean(slot, pack.fighters)}"
        )
    if len(set(pack.winter_order)) != len(pack.winter_order):
        err("units.yaml: winter_order lists a unit twice")
    if pack.buildings_with("siege_works") and not pack.siege_units:
        warn("a building has 'siege_works', but no unit has role: siege")
    if pack.siege_units and not pack.buildings_with("siege_works"):
        warn("siege units can't be made: no building has 'siege_works'")
    for slot in pack.trees:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(slot)) or slot in RESERVED_TREES:
            err(
                f"techs.yaml: tree key {slot!r} must be lowercase letters, digits and "
                f"underscores, and not {', '.join(sorted(RESERVED_TREES))}"
            )
    tree_names = [t.name for t in pack.trees.values()]
    if len(set(tree_names)) != len(tree_names):
        err("techs.yaml: tree names must all be different")
    if len(pack.trees) > MAX_TREES:
        err(f"techs.yaml: Discord can't offer more than {MAX_TREES} trees")
    if not pack.trees:
        err("techs.yaml: at least one tree is needed")
    for tree in pack.trees.values():
        if sorted(tree.levels) != list(range(1, len(tree.levels) + 1)):
            err(f"techs.yaml: {tree.slot} levels must be numbered 1, 2, 3...")
        for level, given in tree.levels.items():
            effects(f"techs.yaml: {tree.slot} {level}", given)
    if any(b <= a for a, b in zip(pack.breakpoints, pack.breakpoints[1:])):
        err("techs.yaml: breakpoints must increase")

    # -- buildings --
    resources = {p.resource for p in pack.provinces.values()}
    for b in pack.buildings.values():
        where = f"buildings.yaml: {b.name}"
        effects(where, b.effects)
        requires(where, b.requires)
        if b.unit and b.unit not in pack.levies:
            err(
                f"{where}: unit {b.unit!r} is not a levy in units.yaml"
                f"{did_you_mean(b.unit, pack.levies)}"
            )
        if b.type not in ("Universal", "RGO", *pack.province_types):
            err(
                f"{where}: type {b.type!r} is not Universal, RGO or a province type"
                f"{did_you_mean(b.type, ('Universal', 'RGO', *pack.province_types))}"
            )
        if b.type == "RGO" and b.resource not in resources:
            warn(f"{where}: no province on the map has {b.resource or 'its resource'}")
        if b.resource and b.type != "RGO":
            err(f"{where}: only RGO buildings may name a resource")
    if len(pack.buildings_with("fortress")) != 1:
        err("buildings.yaml: exactly one building needs the 'fortress' effect")

    # -- factions and map --
    for f in pack.factions.values():
        where = f"factions.yaml: {f.name}"
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", f.color):
            err(f"{where}: color must look like #a1b2c3")
        home = pack.provinces.get(f.capital)
        if home is None:
            err(
                f"{where}: capital {f.capital!r} is not on the map"
                f"{did_you_mean(f.capital, pack.provinces)}"
            )
        elif home.owner != f.name:
            err(f"{where}: does not own its capital {f.capital}")
        if f.name == NEUTRAL_CLAN:
            err(f"{where}: this name is reserved for neutral armies")
        if f.name in pack.trade_partners:
            err(f"{where}: is also a trade partner")
    for p in pack.provinces.values():
        where = f"provinces.csv: {p.name}"
        if not (0 <= p.x <= 1 and 0 <= p.y <= 1):
            err(f"{where}: x and y must be between 0 and 1")
        if p.terrain not in pack.terrain:
            err(
                f"{where}: unknown terrain {p.terrain!r}"
                f"{did_you_mean(p.terrain, pack.terrain)}"
            )
        if p.type not in pack.province_types:
            err(
                f"{where}: unknown type {p.type!r}"
                f"{did_you_mean(p.type, pack.province_types)}"
            )
        if p.region not in pack.regions:
            err(
                f"{where}: region {p.region!r} is not in game.yaml"
                f"{did_you_mean(p.region, pack.regions)}"
            )
        if p.owner and p.owner not in pack.factions:
            err(
                f"{where}: unknown owner {p.owner!r}"
                f"{did_you_mean(p.owner, pack.factions)}"
            )
        if p.fortress and p.fortress not in pack.fortress_levels:
            err(f"{where}: no fortress level {p.fortress}")
        for b in p.buildings:
            if b not in pack.buildings:
                err(
                    f"{where}: unknown building {b!r}"
                    f"{did_you_mean(b, pack.buildings)}"
                )
            elif pack.is_building(b, "fortress"):
                err(f"{where}: put fortresses in the fortress column")
        if len(p.buildings) > pack.economy.get("building_slots", 5):
            err(f"{where}: more buildings than slots")
    spots: dict[tuple[float, float], str] = {}
    for p in pack.provinces.values():
        other = spots.setdefault((round(p.x, 2), round(p.y, 2)), p.name)
        if other != p.name:
            warn(f"provinces.csv: {p.name} and {other} overlap on the map")

    neighbours: dict[str, set[str]] = {n: set() for n in pack.provinces}
    seen: set[frozenset[str]] = set()
    for c in pack.connections:
        where = f"connections.csv: {c.a} - {c.b}"
        missing = [n for n in (c.a, c.b) if n not in pack.provinces]
        for n in missing:
            err(f"{where}: {n} not in provinces.csv{did_you_mean(n, pack.provinces)}")
        if missing:
            continue
        if c.a == c.b:
            err(f"{where}: connects a province to itself")
        if frozenset((c.a, c.b)) in seen:
            err(f"{where}: listed twice")
        seen.add(frozenset((c.a, c.b)))
        neighbours[c.a].add(c.b)
        neighbours[c.b].add(c.a)
    if neighbours:
        reached: set[str] = set()
        todo = [next(iter(neighbours))]
        while todo:
            here = todo.pop()
            if here not in reached:
                reached.add(here)
                todo += neighbours[here]
        cut_off = sorted(set(neighbours) - reached)
        if cut_off:
            err(
                f"connections.csv: can't be reached from the rest: {', '.join(cut_off)}"
            )
    else:
        err("provinces.csv: the map is empty")

    # -- words --
    for word in pack.terms:
        if not _engine_says(word):
            warn(
                f"game.yaml: terms.{word} does nothing: the engine never says {word!r}"
            )
    if len(set(pack.name_words)) < 20:
        err("names.txt: needs at least 20 different words for army names")
    if not pack.rules_guide.exists():
        warn(
            f"house rules {pack.rules_guide} are missing: Umpire Assist will lack them"
        )
    for old, new in vocabulary(pack).items():
        if translate(new, pack) != new:
            err(f"wording: {old!r} becomes {new!r}, which would be changed again")
    for tree in pack.trees.values():
        if tree.slot not in TREE_WORDS and translate(tree.name, pack) != tree.name:
            err(
                f"wording: tech tree name {tree.name!r} contains a word the pack changes"
            )
    for own in pack.custom_orders.values():
        for text in (own.name, own.key.replace("_", " ")):
            if translate(text, pack) != text:
                err(f"wording: custom order {text!r} contains a word the pack changes")
    for unit in pack.units.values():
        if translate(unit.name, pack) != unit.name:
            err(
                f"wording: unit name {unit.name!r} is also an engine word that this "
                "pack changes; pick another name"
            )
    return errors, warnings
