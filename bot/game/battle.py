"""``python -m bot.game battle``: how a field battle between two armies tends to end.

Strength, damage and casualties come from the functions the turn engine uses. Sieges,
allies and guns taken as spoils are left out.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from bot.game.pack import GamePack, use_pack
from bot.game.spelling import did_you_mean


class BattleError(ValueError):
    """The armies or the place make no sense in this pack."""


@dataclass
class Side:
    units: dict[str, int]
    leader: str | None = ""  # an officer title, "" for no title, None for no leader
    techs: dict[str, int] | None = None


@dataclass
class Odds:
    strength: tuple[int, int]
    wins: tuple[float, float]  # attacker, defender
    losses: tuple[float, float]  # average units lost
    routs: tuple[float, float]  # share of all battles in which the side is routed


def parse_army(text: str, pack: GamePack) -> dict[str, int]:
    """``"Bondi 10, Huscarls 2"``, with unit names or keys, to units and counts."""
    known = {u.name.lower(): u.slot for u in pack.units.values()}
    known |= {slot.lower(): slot for slot in pack.units}
    army: dict[str, int] = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        m = re.fullmatch(r"(.+?)[\s=:]+(\d+)|(\d+)\s+(.+)", part)
        if not m:
            raise BattleError(f"{part!r} should be a unit and a number: 'Raiders 10'")
        name, count = (m[1] or m[4]).strip(), int(m[2] or m[3])
        slot = known.get(name.lower())
        if slot is None:
            names = [u.name for u in pack.units.values()]
            raise BattleError(f"no unit is called {name!r}{did_you_mean(name, names)}")
        if slot not in pack.fighters:
            raise BattleError(f"{pack.unit_name(slot)} don't fight")
        army[slot] = army.get(slot, 0) + count
    if not sum(army.values()):
        raise BattleError("an army needs at least one unit")
    return army


def parse_techs(text: str, pack: GamePack) -> dict[str, int]:
    """``"warfare 2, piety 1"`` to tech levels."""
    known = {t.name.lower(): slot for slot, t in pack.trees.items()}
    known |= {slot: slot for slot in pack.trees}
    techs = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        name, _, level = part.rpartition(" ")
        slot = known.get(name.strip().lower())
        if (
            slot is None
            or not level.isdigit()
            or int(level) > len(pack.trees[slot].levels)
        ):
            raise BattleError(
                f"{part!r} should be a tech tree and one of its levels: "
                f"'{next(iter(pack.trees))} 1'"
            )
        techs[slot] = int(level)
    return techs


def fight(
    pack: GamePack,
    attacker: Side,
    defender: Side,
    terrain: str,
    crossing: str = "",
    rolls: random.Random | None = None,
) -> tuple[int, tuple[int, int], tuple[int, int], tuple[bool, bool]]:
    """One battle: (winning side, strengths, losses, routs). 0 attacks, 1 defends."""
    from bot.cogs import _resolvers_battles as rules

    dice = rolls or random
    sides = (attacker, defender)
    with use_pack(pack):
        strengths, armies = [], []
        for i, side in enumerate(sides):
            army = {"army_name": str(i), "clan": str(i), **side.units}
            techs = [{"clan": str(i), **(side.techs or {})}]
            strength = rules._calculate_army_cs(army, terrain, [], techs)
            if side.leader is not None:
                strength += rules._calc_leader_cs(
                    {"faction": str(i), "title": side.leader}, techs
                )
            strengths.append(strength)
            armies.append(army)
        attack, defend = pack.terrain_mods(terrain)
        penalty = pack.combat[f"{crossing}_penalty"] if crossing else 0
        die = pack.combat["die"]
        dealt = (
            rules._calculate_damage(
                strengths[0], dice.randint(1, die), attack, penalty
            ),
            rules._calculate_damage(strengths[1], dice.randint(1, die), defend),
        )
        sizes = [rules._army_unit_total(a) for a in armies]
        # Whoever destroys the larger share of the enemy wins; the defender wins ties.
        winner = 0 if dealt[0] / sizes[1] > dealt[1] / sizes[0] else 1
        losses = [0, 0]
        for i, damage in enumerate((dealt[1], dealt[0])):
            cut, _ = rules._distribute_side_damage([armies[i]], damage)
            losses[i] = cut.get(str(i), 0)
        routs = tuple(
            i != winner and losses[i] / sizes[i] >= pack.combat["rout_share"]
            for i in (0, 1)
        )
    return winner, tuple(strengths), tuple(losses), routs


def odds(
    pack: GamePack,
    attacker: Side,
    defender: Side,
    terrain: str,
    crossing: str = "",
) -> Odds:
    """Exact odds: every pair of rolls once."""

    class Fixed:
        def __init__(self, *rolls):
            self.rolls = iter(rolls)

        def randint(self, low, high):
            return next(self.rolls)

    die = pack.combat["die"]
    results = [
        fight(pack, attacker, defender, terrain, crossing, Fixed(a, b))
        for a in range(1, die + 1)
        for b in range(1, die + 1)
    ]
    n = len(results)
    won = sum(r[0] == 0 for r in results) / n
    return Odds(
        strength=results[0][1],
        wins=(won, 1 - won),
        losses=tuple(sum(r[2][i] for r in results) / n for i in (0, 1)),
        routs=tuple(sum(r[3][i] for r in results) / n for i in (0, 1)),
    )


def report(
    pack: GamePack, sides: tuple[Side, Side], terrain: str, crossing: str
) -> str:
    result = odds(pack, *sides, terrain, crossing)
    place = (
        terrain
        + {"": "", "river": ", across a river", "crossing": ", by sea"}[crossing]
    )
    lines = [
        f"{pack.name}: a battle on {place}",
        "",
        f"{'':10}{'Strength':>9}{'Wins':>7}{'Losses':>14}{'Routed':>8}",
    ]
    for i, name in enumerate(("Attacker", "Defender")):
        size = sum(sides[i].units.values())
        lost = f"{result.losses[i]:.1f} of {size}"
        lines.append(
            f"{name:10}{result.strength[i]:>9}{result.wins[i]:>7.0%}{lost:>14}"
            f"{result.routs[i]:>8.0%}"
        )
    lines += [
        "",
        f"Averages of every roll of the d{pack.combat['die']}. A loser who isn't "
        "routed stays and fights on next turn.",
    ]
    return "\n".join(lines)
