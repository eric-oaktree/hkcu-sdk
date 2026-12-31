"""What each order gains and costs, and the odds and limits that belong to it.

A pack changes these under ``orders`` in rules.yaml; anything it leaves out keeps the
default here. Rules read them with ``game().order("tax_province", "authority")``.
``python -m bot.game docs`` writes docs/orders.md from this file.
"""

from __future__ import annotations

from dataclasses import dataclass

from bot.game.spelling import did_you_mean


@dataclass(frozen=True)
class Setting:
    default: int | float | None
    text: str
    low: float = -1000
    high: float = 1000
    kind: type = int  # int, or float to allow fractions


# Every order takes these four. They default to 0 and apply when the order succeeds.
COMMON = {
    "authority": "Authority the character gains (minus: loses, never below 0)",
    "reputation": "Reputation their faction gains or loses",
    "knowledge": "Knowledge their faction gains or loses, never below 0",
    "mon": "Money their faction gains or loses, as far as the treasury goes",
}

UNLIMITED = "unlimited"
LETTER = "letter"  # a value of require_presence

# Mission keys that can't be ordered by letter: they put the character at the head of
# an army, or in danger where they act.
IN_PERSON = {
    "move_army",
    "assault",
    "sally_out",
    "firearm_drill",
    "infiltrate_province",
    "counterspy",
    "claim_daimyo",
    "rally_peasants",
}


def _order(defaults: dict[str, int] | None = None, **own: Setting) -> dict:
    given = defaults or {}
    return {k: Setting(given.get(k, 0), t) for k, t in COMMON.items()} | own


def _percent(default: int, text: str) -> Setting:
    return Setting(default, text, 0, 100)


ORDERS: dict[str, dict[str, Setting]] = {
    # Social
    "travel": _order(
        {"authority": -1, "knowledge": 1},
        range=Setting(
            None, "Most provinces a character can travel in one turn, or `unlimited`", 1
        ),
    ),
    "slander_opponent": _order(
        {"authority": -2},
        target_authority=Setting(-5, "Authority the target gains or loses"),
        target_authority_ronin=Setting(-1, "The same, ordered by a factionless player"),
    ),
    "bestow_praises": _order(
        target_authority=Setting(2, "Authority the target gains or loses"),
        target_authority_ronin=Setting(0, "The same, ordered by a factionless player"),
    ),
    "promote_self": _order(
        {"authority": 10},
        authority_ronin=Setting(2, "`authority` for a factionless player"),
    ),
    "promote_clan": _order({"reputation": 3}),
    "infamize_clan": _order({"reputation": -3}),
    "establish_relations": _order({"authority": 1}),
    "infiltrate_province": _order(
        {"authority": -2},
        stockpile_drain=Setting(1, "Tax and manpower each spy sabotages", 0),
        capture_chance=_percent(
            3, "Chance in 100 of capture, before the best army leader's Authority"
        ),
        kill_chance=_percent(3, "Chance in 100 of death, on the same terms"),
    ),
    "counterspy": _order(
        catch_chance=_percent(50, "Chance in 100 of a catch at equal Authority"),
        catch_per_authority=Setting(
            2.5, "Added for each point of Authority above the spy's", 0, 100, float
        ),
    ),
    "track_down": _order(),
    "rally_peasants": _order(),
    "claim_daimyo": _order(),
    "claim_shogunate": _order(
        {"authority": 12},
        lead_percent=Setting(
            25, "Percent more provinces and units needed than the supreme faction", 0
        ),
    ),
    # Economic
    "tax_province": _order({"authority": 1}),
    "recruit_levies": _order({"authority": 1}),
    "administrate_province": _order({"authority": 1, "reputation": 1}),
    "oversee_construction": _order({"authority": 1}),
    "remove_building": _order(),
    "research": _order({"reputation": 1}),
    "lead_trade_mission": _order(
        {"authority": -1},
        partner_mon=Setting(1, "Money for a player faction traded with", 0),
        partner_knowledge=Setting(1, "Knowledge for a player faction traded with", 0),
        tribute_percent=_percent(
            10, "Percent of trade income the supreme faction gets"
        ),
    ),
    "facilitate_foreign_trade": _order({"authority": -1, "reputation": 1}),
    "conduct_experiments": _order(
        mon_per_knowledge=Setting(3, "Money converted into 1 Knowledge", 1),
    ),
    "transfer": _order(),
    "recruit_character": _order(),
    # Military
    "sally_out": _order(),
    "lead_army": _order({"authority": 3}),
    "assault_management": _order({"authority": 3}),
    "hire_samurai": _order(
        {"authority": -1}, max_units=Setting(3, "Most units per order", 1)
    ),
    "rally_samurai": _order(max_units=Setting(5, "Most units per order", 1)),
    "produce_siege_weapons": _order(),
    "firearm_drill": _order(),
    "bribe_hostile_army": _order(
        {"authority": -1, "reputation": -10},
        range=Setting(2, "Provinces from the faction's own land or armies", 0, 100),
    ),
}

# Orders whose key on a character (characters.mission) isn't the name used here.
_MISSIONS = {
    "travel": "move",
    "promote_self": "praise_self",
    "lead_army": "move_army",
    "assault_management": "assault",
    "bribe_hostile_army": "bribe_army",
}
MISSION_ORDERS = {_MISSIONS.get(name, name): name for name in ORDERS}

# The slash command that gives each order. ORDERS is in this order: 13 social,
# 11 economic, then military.
_GROUPS = ["social"] * 13 + ["econ"] * 11
ORDER_COMMANDS = {
    name: f"{group} {'move' if name == 'travel' else name.replace('_', '-')}"
    for name, group in zip(ORDERS, _GROUPS + ["army"] * (len(ORDERS) - len(_GROUPS)))
}

# When "succeeds" needs saying.
NOTES = {
    "infiltrate_province": "Applies whatever becomes of the spy.",
    "counterspy": "Applies whether or not a spy is caught.",
    "bribe_hostile_army": "`authority` applies to every attempt, the rest to a "
    "successful one.",
    "claim_daimyo": "Applies to a challenger who wins.",
    "claim_shogunate": "Applies to the winner.",
    "rally_peasants": "Applies to each attempt that counts. Only `authority` matters: "
    "the player has no faction.",
    "lead_army": "Applies to a move or to holding position, not to a blocked army.",
    "research": "On top of `economy.research_knowledge`.",
    "lead_trade_mission": "On top of `economy.trade_income` and `trade_knowledge`.",
}


def signed(value: int | float) -> str:
    """+1, −2 or 0, as players see it."""
    return f"{'+' if value > 0 else '−' if value < 0 else ''}{abs(value):g}"


def check(orders: dict) -> list[str]:
    """Mistakes in a pack's ``orders`` section."""
    errors = []
    for name, given in orders.items():
        if name == "require_presence":
            if not isinstance(given, bool) and given != LETTER:
                errors.append(
                    f"orders.require_presence must be true, false or {LETTER}"
                )
            continue
        if name == "letter_range":
            whole = isinstance(given, int) and not isinstance(given, bool)
            if given != UNLIMITED and not (whole and given >= 1):
                errors.append(
                    "orders.letter_range must be a whole number of 1 or more, "
                    f"or {UNLIMITED}"
                )
            continue
        if name not in ORDERS:
            known = ["require_presence", "letter_range", *ORDERS]
            errors.append(
                f"orders.{name} is not an order (see docs/orders.md)"
                f"{did_you_mean(name, known)}"
            )
            continue
        if given is False or given is True:
            continue
        if not isinstance(given, dict):
            errors.append(
                f"orders.{name} must be false or list settings, like {{authority: 1}}"
            )
            continue
        for key, value in given.items():
            where, setting = f"orders.{name}.{key}", ORDERS[name].get(key)
            if setting is None:
                errors.append(
                    f"{where} is not a setting (see docs/orders.md)"
                    f"{did_you_mean(key, ORDERS[name])}"
                )
            elif setting.default is None and value == UNLIMITED:
                continue
            elif (
                isinstance(value, bool)
                or not isinstance(value, int | setting.kind)
                or not setting.low <= value <= setting.high
            ):
                what = "number" if setting.kind is float else "whole number"
                errors.append(
                    f"{where} must be a {what} from {setting.low:g} to {setting.high:g}"
                    + (f", or {UNLIMITED}" if setting.default is None else "")
                )
    return errors


def orders_markdown() -> str:
    """docs/orders.md."""
    from bot.game import custom

    lines = [
        "# Order settings",
        "",
        "Generated by `python -m bot.game docs` from `bot/game/orders.py`.",
        "",
        "Set these under `orders` in `rules.yaml`. Anything you leave out keeps its "
        "default.",
        "",
        "```yaml",
        "orders:",
        "  tax_province: {authority: 0, reputation: -1}",
        "  travel: {mon: -1, range: 3}",
        "```",
        "",
        "`false` removes an order from the game, command included: "
        "`slander_opponent: false`. [Systems](settings.md) remove several at once.",
        "",
        "Every order takes these four. They apply when the order succeeds:",
        "",
        "| Setting | Meaning |",
        "|---|---|",
        *(f"| `{k}` | {t} |" for k, t in COMMON.items()),
        "",
        "## Defaults",
        "",
        "Settings not shown here are 0.",
        "",
        "| Order | Setting | Default | Meaning |",
        "|---|---|---|---|",
    ]
    for name, settings in ORDERS.items():
        rows = [(k, s) for k, s in settings.items() if k not in COMMON or s.default]
        for key, s in rows or [("", None)]:
            if s is None:
                lines.append(f"| `{name}` | — | — | |")
                continue
            default = UNLIMITED if s.default is None else f"{s.default:g}"
            lines.append(
                f"| `{name}` | `{key}` | {default} | "
                f"{'' if key in COMMON else s.text} |"
            )
    lines += ["", "## When they apply", ""]
    lines += [f"- `{name}`: {text}" for name, text in NOTES.items()]
    lines += custom.markdown()
    return "\n".join(lines) + "\n"
