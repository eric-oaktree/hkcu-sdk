"""Orders a pack makes up itself, from the effects listed here.

They go under ``custom_orders`` in rules.yaml. Each is a requirement, a price and what it
gives, so one resolver (bot/cogs/_resolvers_custom.py) carries them all out, and
bot/cogs/custom_orders.py makes a ``/special`` command for each. ``python -m bot.game
docs`` writes the second half of docs/orders.md from this file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from bot.game.orders import MISSION_ORDERS, ORDERS, signed
from bot.game.spelling import did_you_mean

GROUP = "special"  # the slash command they are under
MAX_ORDERS = 25  # Discord's limit for one group
MOST = 1000

WHERE = {
    "owned": "a province your clan owns and controls",
    "capital": "your clan's capital",
    "foreign": "a province your clan neither owns nor controls",
    "any": "any province",
}
HELD = ("owned", "capital")  # places whose stockpiles and people the clan can use
TARGETS = ("character", "faction")

# Setting → (what it means, how players read it after a number).
COSTS = {
    "mon": ("Money from the treasury", "Mon"),
    "knowledge": ("Knowledge of the faction", "Knowledge"),
    "authority": ("Authority of the character", "Authority"),
    "guns": ("Guns from the stockpile", "gun(s)"),
    "tax": ("Tax stockpile of the province", "from the province's Tax Stockpile"),
    "manpower": (
        "Manpower stockpile of the province",
        "from the province's Manpower Stockpile",
    ),
}
EFFECTS = {
    "authority": ("Authority of the character", "Authority"),
    "reputation": ("Reputation of the faction", "Reputation"),
    "knowledge": ("Knowledge of the faction", "Knowledge"),
    "mon": ("Money of the faction", "Mon"),
    "guns": ("Guns in the faction's stockpile", "gun(s)"),
    "fortress_points": ("Fortress Points of the faction", "Fortress Point(s)"),
    "tax": (
        "Tax stockpile of the province, up to its cap",
        "to the province's Tax Stockpile",
    ),
    "manpower": (
        "Manpower stockpile of the province, up to its cap",
        "to the province's Manpower Stockpile",
    ),
    "levies": ("Units of the province's levy, as a new army", "unit(s) of levies"),
    "elites": ("Units of the first elite in units.yaml, as a new army", "Samurai"),
    "target_authority": (
        "Authority of the character aimed at",
        "Authority for the target",
    ),
    "target_reputation": (
        "Reputation of the faction aimed at",
        "Reputation for the target",
    ),
    "target_knowledge": (
        "Knowledge of the faction aimed at",
        "Knowledge for the target",
    ),
    "target_mon": ("Money of the faction aimed at", "Mon for the target"),
}
UNITS = ("levies", "elites")
# Which target each target_ effect needs.
TARGET_OF = {
    "target_authority": "character",
    "target_reputation": "faction",
    "target_knowledge": "faction",
    "target_mon": "faction",
}
REQUIRES = {
    "building": "A building the province must have",
    "tech": "The tech level the faction needs, such as {learning: 1}",
    "title": "The title the character must hold",
    "season": "The season it can be done in",
    "province_type": "The type the province must be",
    "resource": "The resource the province must have",
    "authority": "The least Authority the character needs",
    "reputation": "The lowest reputation tier the faction may have",
}
SETTINGS = {
    "name": "What players call it",
    "description": "What players are told, in 100 characters or fewer",
    "where": "Where it is done: "
    "`owned` (default; a province the faction owns and controls), `capital`, "
    "`foreign` (one it neither owns nor controls) or `any`",
    "requires": "What it takes, below",
    "cost": "What it costs, below. Paid whether or not it succeeds, but not when a "
    "requirement isn't met",
    "chance": "Chance in 100 that it succeeds. Default: 100",
    "gains": "What success changes, below",
    "failure": "What failure changes. Takes the same settings as `gains`",
    "target": "`character` or `faction`: players pick one, and the `target_` settings "
    "apply to it",
    "per_turn": "Most characters of a faction who can do it in one turn. Default: no limit",
    "in_person": "With `require_presence: letter`, whether it can't be done by letter. "
    "Default: false",
}


@dataclass(frozen=True)
class CustomOrder:
    key: str  # also the mission stored for a character
    name: str
    description: str = ""
    where: str = "owned"
    requires: dict = field(default_factory=dict)
    cost: dict[str, int] = field(default_factory=dict)
    chance: int = 100
    gains: dict[str, int] = field(default_factory=dict)
    failure: dict[str, int] = field(default_factory=dict)
    target: str = ""
    per_turn: int | None = None
    in_person: bool = False

    @property
    def command(self) -> str:
        """Its slash command, without the slash."""
        return f"{GROUP} {self.key.replace('_', '-')}"

    @property
    def raises_levies(self) -> bool:
        return bool(self.gains.get("levies") or self.failure.get("levies"))


def build(given: dict | None) -> dict[str, CustomOrder]:
    """The ``custom_orders`` section as objects. Settings left empty count as absent."""

    def filled(d: dict) -> dict:
        return {k: v for k, v in d.items() if v is not None}

    return {
        str(key): CustomOrder(
            key=str(key),
            **{
                k: filled(v) if isinstance(v, dict) else v
                for k, v in filled(d).items()
                if k in SETTINGS
            },
        )
        for key, d in (given or {}).items()
    }


def described(changes: dict[str, int], *, cost: bool = False) -> str:
    """e.g. "+2 Authority, −1 Reputation", or "3 Mon, 1 Knowledge" for a cost."""
    known = COSTS if cost else EFFECTS
    return ", ".join(
        f"{value if cost else signed(value)} "
        + known[key][1].replace("(s)", "" if abs(value) == 1 else "s")
        for key, value in changes.items()
        if value
    )


def check(pack) -> list[str]:
    """Mistakes in a pack's custom orders. schema.py has checked the types, not the
    limits."""
    errors: list[str] = []
    taken = {*ORDERS, *MISSION_ORDERS, "idle"}
    names: dict[str, str] = {}
    if len(pack.custom_orders) > MAX_ORDERS:
        errors.append(f"custom_orders: Discord can't offer more than {MAX_ORDERS}")

    for key, order in pack.custom_orders.items():
        where = f"custom_orders.{key}"

        def err(text: str) -> None:
            errors.append(f"{where}{text}")

        def one_of(setting: str, value, known) -> None:
            if value and value not in known:
                err(
                    f".{setting}: {value!r} is not one of {', '.join(map(str, known))}"
                    f"{did_you_mean(value, known)}"
                )

        if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", key):
            err(
                ": its key must be lowercase letters, digits and underscores, "
                "32 at most"
            )
        if key in taken:
            err(" is an order of the engine; pick another key")
        other = names.setdefault(order.name.lower(), key)
        if other != key:
            err(f" has the same name as {other}")
        if len(order.description) > 100:
            err(".description must be 100 characters or fewer")
        one_of("where", order.where, WHERE)
        one_of("target", order.target, TARGETS)
        limits = [("chance", order.chance, 1, 100)]
        if order.per_turn is not None:
            limits.append(("per_turn", order.per_turn, 1, MOST))
        if "authority" in order.requires:
            limits.append(("requires.authority", order.requires["authority"], 1, MOST))
        limits += [(f"cost.{k}", v, 1, MOST) for k, v in order.cost.items()]
        for section in ("gains", "failure"):
            for k, v in getattr(order, section).items():
                limits.append((f"{section}.{k}", v, 0 if k in UNITS else -MOST, MOST))
        for setting, value, low, high in limits:
            if not low <= value <= high:
                err(f".{setting} must be a whole number from {low} to {high}")

        if not any(order.gains.values()):
            err(".gains is empty, so it would do nothing")

        needs = order.requires
        if needs.get("building"):
            one_of("requires.building", needs["building"], pack.buildings)
            if pack.is_building(needs["building"], "fortress"):
                err(".requires.building can't be the fortress")
        titles = [pack.leader_title, *(o.name for o in pack.officers)]
        one_of("requires.title", needs.get("title"), titles)
        one_of("requires.season", needs.get("season"), [s.name for s in pack.seasons])
        one_of(
            "requires.province_type", needs.get("province_type"), pack.province_types
        )
        one_of(
            "requires.resource",
            needs.get("resource"),
            sorted({p.resource for p in pack.provinces.values() if p.resource}),
        )
        one_of(
            "requires.reputation",
            needs.get("reputation"),
            [tier for tier, _ in pack.reputation_tiers],
        )

        changes = {"gains": order.gains, "failure": order.failure}
        for section, given in changes.items():
            for effect in given:
                kind = TARGET_OF.get(effect)
                if kind and order.target != kind:
                    err(f".{section}.{effect} needs target: {kind}")
                if effect in UNITS and order.where not in HELD:
                    err(f".{section}.{effect} needs where: {' or '.join(HELD)}")
        for stock in ("tax", "manpower"):
            if stock in order.cost and order.where not in HELD:
                err(f".cost.{stock} needs where: {' or '.join(HELD)}")
        if order.target and not any(
            TARGET_OF.get(e) for given in changes.values() for e in given
        ):
            err(".target does nothing without a target_ setting in gains or failure")
        if order.failure and order.chance == 100:
            err(".failure does nothing without a chance below 100")
        if order.raises_levies and needs.get("season"):
            season = next((s for s in pack.seasons if s.name == needs["season"]), None)
            if season and season.effects.get("winter"):
                err(" gives levies, and none can be raised in its season")

        used = {"requires": needs, "cost": order.cost, **changes}
        for system, words in (
            ("guns", ("guns",)),
            ("reputation", ("reputation", "target_reputation")),
        ):
            if pack.has(system):
                continue
            for section, given in used.items():
                for word in words:
                    if word in given:
                        err(f".{section}.{word}: systems.{system} is false")
    return errors


def markdown() -> list[str]:
    """The part of docs/orders.md about custom orders."""

    def table(rows: dict[str, str]) -> list[str]:
        lines = ["| Setting | Meaning |", "|---|---|"]
        return [*lines, *(f"| `{key}` | {text} |" for key, text in rows.items())]

    return [
        "",
        "## Your own orders",
        "",
        "Add orders the engine doesn't have under `custom_orders` in `rules.yaml`. Each "
        f"gets a command, such as `/{GROUP} hold-a-blot`, and its own entry in the player "
        "guides. The key, `hold_a_blot`, is yours to choose; only `name` and `gains` are "
        "required.",
        "",
        "```yaml",
        "custom_orders:",
        "  hold_a_blot:",
        "    name: Hold a Blót",
        "    description: Feast and sacrifice for the favour of the gods.",
        "    requires: {building: Grove}",
        "    cost: {mon: 3}",
        "    gains: {authority: 2}",
        "  spread_rumours:",
        "    name: Spread Rumours",
        "    where: foreign",
        "    target: faction",
        "    chance: 60",
        "    gains: {target_reputation: -5}",
        "    failure: {reputation: -5}",
        "```",
        "",
        *table(SETTINGS),
        "",
        "All of `requires` must be met, both when the order is given and when the turn "
        "resolves:",
        "",
        *table(REQUIRES),
        "",
        "`cost` takes any of these, as numbers above 0:",
        "",
        *table({k: text for k, (text, _) in COSTS.items()}),
        "",
        "`gains` and `failure` take any of these. A number below 0 takes away, never "
        "below 0; `levies` and `elites` can only be given:",
        "",
        *table({k: text for k, (text, _) in EFFECTS.items()}),
        "",
        "- Only members of a faction can give these orders.",
        "- Two characters of a faction can't give the same one in the same province in "
        "one turn, unless it has a `target`.",
        "- They resolve after every economic order and before armies move, in the order "
        "they are listed in the file.",
        "- `tax`, `manpower` and `levies` belong to the province the order is for.",
        "- No levies can be raised in winter, so orders that give them are refused then.",
        "- With `where: capital`, players don't pick a province.",
        f"- A pack can have {MAX_ORDERS}, Discord's limit for one command group.",
    ]
