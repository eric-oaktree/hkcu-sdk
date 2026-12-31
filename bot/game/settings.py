"""Rule settings a pack may leave out, and the systems it may switch off.

Game authors never edit this file: a pack sets these in rules.yaml, and anything it
leaves out keeps the default here. The loader fills the defaults in, so rules read
``game().reputation["peace"]`` or ``game().has("captivity")``.
``python -m bot.game docs`` writes docs/settings.md from this file.
"""

from __future__ import annotations

from dataclasses import dataclass

from bot.game.spelling import did_you_mean


@dataclass(frozen=True)
class Setting:
    default: int | float
    text: str
    low: float = 0
    high: float = 1000
    kind: type = int  # int, or float to allow fractions


def _rep(default: int, text: str) -> Setting:
    return Setting(default, text, -200, 200)


def _percent(default: int, text: str) -> Setting:
    return Setting(default, text, 0, 100)


def _share(default: float, text: str) -> Setting:
    return Setting(default, text, 0, 1, float)


def _d20(default: int, text: str) -> Setting:
    return Setting(default, text, 0, 20)


# combat, economy and characters also have settings every pack must give:
# see REQUIRED in schema.py.
SECTIONS: dict[str, dict[str, Setting]] = {
    "combat": {
        "levies_per_support": Setting(
            3, "Levies needed for each `elite_support_rate` of strength", 1
        ),
        "rout_share": _share(0.5, "Share of a side's units lost that makes it retreat"),
        "leader_risk_from": _share(
            0.3, "Share of an army lost from which its leader is in danger"
        ),
        "leader_death_min": _share(0.1, "Chance of the leader's death at that share"),
        "leader_death_max": _share(0.5, "Chance when the whole army is lost"),
        "leader_capture_band": _share(
            0.1,
            "A routed leader is captured when the roll is this close to the chance "
            "of death",
        ),
        "gun_recovery_spread": _share(
            0.3, "Luck in how many guns are recovered after a battle; 0 is none"
        ),
        "vision_range": Setting(
            2, "Provinces from its own land at which a faction sees armies", 0, 100
        ),
    },
    "economy": {
        "elite_upkeep": Setting(1, "Money each elite costs per winter turn"),
        "provinces_per_seat_income": Setting(
            2, "Provinces owned for each 1 money a `seat` building gives per turn", 1
        ),
    },
    "characters": {
        "recruit_cost_honorable": Setting(
            0, "`recruit_cost` for a faction of the top reputation tier"
        ),
    },
    "authority": {
        "decay": Setting(1, "Authority every character loses each turn"),
        "battle_leader": Setting(5, "Authority for the leader who wins a battle"),
        "battle_faction_leader": Setting(
            2, "Authority for the head of each faction that wins a battle"
        ),
    },
    "reputation": {
        "peace": _rep(1, "Each turn at war with nobody"),
        "peace_streak": _rep(3, "Each full year in a row without a war"),
        "long_alliance": _rep(
            1, "Each turn, for each alliance a year old with a neighbour"
        ),
        "alliance_milestone": _rep(5, "Once, when such an alliance turns a year old"),
        "ally_dishonorable": _rep(-1, "Each turn, for each dishonorable ally"),
        "ally_pariah": _rep(-2, "Each turn, for each pariah ally"),
        "supreme": _rep(1, "Each turn as the supreme faction"),
        "fight_beside_ally": _rep(1, "Each battle fought beside another faction"),
        "break_alliance": _rep(-10, "Breaking an alliance or pact a year old"),
        "downgrade_alliance": _rep(-5, "Turning an alliance a year old into a pact"),
        "ignore_bond": _rep(
            -20, "Not joining the war of an ally or pact partner of a year or more"
        ),
        "war_on_honorable": _rep(
            -10,
            "Each battle or capture against an honorable faction on the turn war is "
            "declared on it",
        ),
        "war_on_respected": _rep(-5, "The same, against a respected faction"),
        "surprise_honorable": _rep(
            -35, "Attacking an honorable faction on the turn war is declared"
        ),
        "surprise_respected": _rep(-25, "The same, against a respected faction"),
        "surprise_other": _rep(-15, "The same, against others; pariahs cost nothing"),
        "undeclared_battle": _rep(-5, "Each battle against a faction not at war with"),
        "undeclared_capture": _rep(-5, "Each province taken from such a faction"),
        "peace_of_honour": _rep(5, "Both sides, for ending a war long enough"),
        "defenders_honour": _rep(5, "On top, for the side that didn't declare it"),
        "execution": _rep(-10, "A public execution"),
        "failed_execution": _rep(-10, "A failed execution, public or secret"),
        "pillage_per_money": _rep(-1, "For each 1 money pillaged from the faction"),
        "elite_strength_honorable": Setting(
            1, "Strength added to each elite of an honorable faction", -100, 100, float
        ),
        "elite_strength_respected": Setting(1, "Respected", -100, 100, float),
        "elite_strength_dishonorable": Setting(-1, "Dishonorable", -100, 100, float),
        "elite_strength_pariah": Setting(-1, "Pariah", -100, 100, float),
        "levy_strength_honorable": Setting(
            0.25,
            "Strength added to each levy of an honorable faction, except the first "
            "levy in units.yaml",
            -100,
            100,
            float,
        ),
    },
    "diplomacy": {
        "war_opportunity_turns": Setting(
            1, "Turns an ally or pact partner has to join a war for free", 1, 100
        ),
        "peace_min_turns": Setting(
            4, "Turns a war must last before peace earns reputation"
        ),
        "peace_min_battles": Setting(2, "Battles it must have seen"),
    },
    "captivity": {
        "base_threshold": _d20(
            18, "A capture or execution succeeds on a d20 roll of this or less"
        ),
        "authority_swing": _d20(
            5, "Most that the difference in Authority changes it, either way"
        ),
        "secret_penalty": _d20(4, "Taken off when the attempt is secret"),
        "leads_army_penalty": _d20(3, "Taken off when the target leads an army"),
        "foreign_penalty": _d20(3, "Taken off when the target is of another faction"),
        "escape_per_turn": _percent(5, "Escape chance gained per turn held"),
        "escape_authority_step": Setting(
            10, "Authority that adds 1 to `escape_per_turn`", 1
        ),
        "escape_max": _percent(80, "Highest escape chance without help"),
        "assist_max": _percent(20, "Most that secret helpers add"),
        "assist_full_authority": Setting(
            50, "Authority at which one helper adds `assist_max`", 1
        ),
        "exposure": _percent(
            100, "Chance a helper is exposed by an escape, less their Authority"
        ),
        "rescue_base": _percent(25, "Added by a clanmate infiltrating the province"),
        "rescue_per_authority": _percent(
            2, "Added to that for each point of their Authority"
        ),
        "rescue_max": _percent(75, "Most that a rescuer adds"),
        "guard_cost": Setting(2, "Money per turn for each step of guards", 1),
        "guard_effect": _percent(5, "Escape chance each step takes off"),
        "guard_max_cost": Setting(40, "Most money per turn on one prisoner"),
    },
    "contest": {
        "base_threshold": _d20(10, "Threshold at equal Authority"),
        "per_authority": _d20(
            1, "Taken off for each point of Authority the winner is ahead"
        ),
        "fortress_bonus": _d20(4, "Added when the loser is in a fortress province"),
        "army_bonus": _d20(3, "Added when the loser leads an army"),
        "threshold_min": _d20(2, "Lowest threshold"),
        "threshold_max": _d20(18, "Highest threshold"),
        "flee_margin": _d20(
            2, "The loser flees on a d20 roll at least this far below the threshold"
        ),
        "capture_margin": _d20(
            2, "Above that, captured up to this far over it; beyond, killed"
        ),
        "exile_range": Setting(
            2, "Provinces from the capital a loser without an army flees to", 0, 100
        ),
    },
    "rebellion": {
        "attempts_honorable": Setting(
            0, "Turns of agitation needed against an honorable faction; 0 = impossible"
        ),
        "attempts_respected": Setting(0, "Respected"),
        "attempts_neutral": Setting(3, "Neutral"),
        "attempts_dishonorable": Setting(2, "Dishonorable"),
        "attempts_pariah": Setting(1, "Pariah"),
        "attempts_uncontrolled": Setting(1, "In a province nobody controls"),
        "levies": Setting(5, "Levies the rebels start with"),
        "levies_per_manpower": Setting(
            3, "Levies added for each point of the province's manpower"
        ),
    },
}

SECTION_TEXT = {
    "combat": "Besides the required settings in [game-pack.md](game-pack.md).",
    "economy": "Besides the required settings in [game-pack.md](game-pack.md).",
    "characters": "Besides the required settings in [game-pack.md](game-pack.md).",
    "authority": "What orders change is in [orders.md](orders.md).",
    "reputation": "Changes to a faction's score, then what its tier is worth in "
    "battle. What orders change is in [orders.md](orders.md); the scores of the tiers "
    "are `reputation_tiers`.",
    "diplomacy": "",
    "captivity": "The first five also decide executions, and still do with the system "
    "off. Percentages are chances in 100.",
    "contest": "What happens to the loser of a Claim Daimyo order.",
    "rebellion": "The Rally Peasants order. Tiers are those of the faction that "
    "controls the province.",
}

# Every system is on unless the pack turns it off.
SYSTEMS = {
    "guns": "Guns: the stockpile, Firearm Drill, and guns in trade and transfers",
    "supreme": "A supreme faction: claiming the title and all it brings. "
    "`titles.supreme` can then be left out",
    "captivity": "Prisoners. Without them, whoever would be captured gets away: a "
    "battle leader or a loser of a leadership contest escapes, and a spy who is caught "
    "is sent home without a report. Free all prisoners before turning it off in a "
    "running game",
    "reputation": "Reputation. Without it every faction counts as neutral",
    "rebellion": "Founding factions with Rally Peasants",
}

# What goes with a system: orders (keys of ORDERS) and other commands.
SYSTEM_ORDERS = {
    "guns": ("firearm_drill",),
    "supreme": ("claim_shogunate", "rally_samurai"),
    "reputation": ("promote_clan", "infamize_clan"),
    "rebellion": ("rally_peasants",),
}
SYSTEM_COMMANDS = {
    "guns": ("army count-guns",),
    "captivity": ("clan capture", "clan prisoners", "player escape"),
    "reputation": ("clan reputation",),
}


def fill(section: str, given: dict | None) -> dict:
    """A section as the rules read it: the pack's values over the defaults."""
    return {k: s.default for k, s in SECTIONS[section].items()} | (given or {})


def check(section: str, values: dict) -> list[str]:
    """Mistakes in a filled section. Unknown settings are the caller's to report."""
    errors = []
    for key, setting in SECTIONS[section].items():
        value = values[key]
        if (
            isinstance(value, bool)
            or not isinstance(value, int | setting.kind)
            or not setting.low <= value <= setting.high
        ):
            what = "number" if setting.kind is float else "whole number"
            errors.append(
                f"{section}.{key} must be a {what} from {setting.low:g} to "
                f"{setting.high:g}"
            )
    return errors


def check_systems(systems: dict) -> list[str]:
    errors = []
    for name, on in systems.items():
        if name not in SYSTEMS:
            errors.append(
                f"systems.{name} is not a system (see docs/settings.md)"
                f"{did_you_mean(name, SYSTEMS)}"
            )
        elif not isinstance(on, bool):
            errors.append(f"systems.{name} must be true or false")
    return errors


def settings_markdown() -> str:
    """docs/settings.md."""
    lines = [
        "# Rule settings",
        "",
        "Generated by `python -m bot.game docs` from `bot/game/settings.py`.",
        "",
        "Set these in your pack's `rules.yaml`. Anything you leave out keeps its "
        "default. The example pack, `games/norse`, lists every one.",
        "",
        "```yaml",
        "systems: {guns: false}",
        "reputation: {peace: 0, break_alliance: -15}",
        "captivity: {escape_max: 60}",
        "```",
        "",
        "## `systems`",
        "",
        "Each is `true` unless you set it to `false`. That removes its commands from "
        "Discord and its rules from the player guides.",
        "",
        "| System | What it covers | Also removes |",
        "|---|---|---|",
    ]
    for name, text in SYSTEMS.items():
        gone = [f"`{o}`" for o in SYSTEM_ORDERS.get(name, ())]
        gone += [f"`/{c}`" for c in SYSTEM_COMMANDS.get(name, ())]
        lines.append(f"| `{name}` | {text} | {', '.join(gone)} |")
    lines += [
        "",
        "To remove a single order, set it to `false` under `orders`: "
        "`orders: {slander_opponent: false}`.",
    ]
    for section, settings in SECTIONS.items():
        lines += ["", f"## `{section}`", ""]
        if SECTION_TEXT[section]:
            lines += [SECTION_TEXT[section], ""]
        lines += ["| Setting | Default | Meaning |", "|---|---|---|"]
        lines += [f"| `{k}` | {s.default:g} | {s.text} |" for k, s in settings.items()]
    return "\n".join(lines) + "\n"
