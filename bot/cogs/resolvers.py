from __future__ import annotations

import asyncio
import logging
import math
import random
import re
from dataclasses import dataclass, field
from functools import partial

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.game.orders import signed
from bot.checks import require_admin
from bot.services.namegen import generate_name

logger = logging.getLogger(__name__)

NPC_ID_PREFIX = "npc:"


def is_npc_id(discord_id: str) -> bool:
    """True if discord_id does not belong to a real Discord user.

    Empty string (legacy) or an ``npc:`` placeholder id both mean "not a
    player-controlled row" — NPCs are never processed as mission-takers.
    """
    return not discord_id or discord_id.startswith(NPC_ID_PREFIX)


# Read-only access for a prisoner on their clan's channels and province channels.
PRISONER_OVERWRITE = discord.PermissionOverwrite(
    view_channel=True,
    send_messages=False,
    send_messages_in_threads=False,
    create_public_threads=False,
    create_private_threads=False,
    add_reactions=False,
)

# Jail threads live in bot/cogs/_jail.py; this alias keeps existing call sites.
from bot.cogs import _jail  # noqa: E402

_create_jail_thread = _jail.open_thread


# ---------------------------------------------------------------------------
# Mission resolution order
# ---------------------------------------------------------------------------

MISSION_RESOLVE_ORDER = [
    "sally_out",  # must run before any movement or battle resolution
    "move",
    "slander_opponent",
    "bestow_praises",
    "praise_self",
    "promote_clan",
    "infamize_clan",
    "establish_relations",
    "counterspy",
    "conduct_experiments",
    "transfer",
    "produce_siege_weapons",
    "hire_samurai",
    "rally_samurai",
    "lead_trade_mission",
    "facilitate_foreign_trade",  # must follow lead_trade_mission — trade checks roster missions before they're cleared
    "tax_province",
    "research",
    "administrate_province",
    "recruit_levies",
    "firearm_drill",
    "bribe_army",
    "recruit_character",
    "oversee_construction",
    "remove_building",
    "assault",
    "move_army",
    "claim_daimyo",
    "claim_shogunate",
    "rally_peasants",
    "track_down",  # must run last — reads end-of-turn locations
]


def mission_order() -> list[str]:
    """MISSION_RESOLVE_ORDER with the pack's own orders, just before armies move."""
    at = MISSION_RESOLVE_ORDER.index("assault")
    own = [*game().custom_orders]
    return [*MISSION_RESOLVE_ORDER[:at], *own, *MISSION_RESOLVE_ORDER[at:]]


# ---------------------------------------------------------------------------
# Pre-fetched game state — all sheets loaded once at resolution start
# ---------------------------------------------------------------------------


@dataclass
class GameState:
    """All DB data fetched once at the start of resolution."""

    roster: list[dict] = field(default_factory=list)
    provinces: list[dict] = field(default_factory=list)
    province_connections: list[dict] = field(default_factory=list)
    armies: list[dict] = field(default_factory=list)
    clans: list[dict] = field(default_factory=list)
    knowledge: list[dict] = field(default_factory=list)
    buildings: list[dict] = field(default_factory=list)
    diplo_grid: list[dict] = field(
        default_factory=list
    )  # derived from clan_relations; wide format
    fortress_status: list[dict] = field(default_factory=list)
    current_turn: int = 0
    current_year: int = 0
    shogun_clan: str = ""
    winter: bool = (
        False  # set True by _apply_winter_attrition; blocks move_army resolution
    )
    clan_relations: list[dict] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _season_for_turn(turn: int | str) -> str:
    """Return the season name for a given turn number."""
    return game().season(turn).name


def _absolute_turn(year: int, turn: int) -> int:
    """Convert a (year, turn) pair to a monotonically increasing absolute turn number."""
    return game().absolute_turn(year, turn)


def _reputation_tier(score: int) -> str:
    """Return the reputation tier label for a given reputation score."""
    return game().reputation_tier(score)


def _shogun_clan(gs: dict | None) -> str:
    """The Shogunate's clan, or "" if none or the game has no such title."""
    return (gs.get("shogun_clan") or "").strip() if gs and game().has("supreme") else ""


def _war_rep_penalty(target_score: int) -> int:
    """Cost of each battle or capture on the turn war is declared on this clan."""
    tier = _reputation_tier(target_score)
    if tier in ("honorable", "respected"):
        return game().rep(f"war_on_{tier}")
    return 0


def vision_text(knowledge: dict | None = None) -> str:
    reach = game().vision_range(knowledge)
    return f"within {reach} province{'' if reach == 1 else 's'}"


def opportunity_deadline() -> str:
    """When a war opportunity lapses, for messages."""
    turns = game().diplomacy["war_opportunity_turns"]
    return "before next turn resolves" if turns == 1 else f"within {turns} turns"


def no_rep_cost() -> str:
    return " at **no reputation cost**" if game().has("reputation") else ""


async def _update_rep_notify(
    cog: "ResolversCog",
    faction: str,
    delta: int,
    *,
    state: "GameState | None" = None,
    reason: str = "",
    reasons_breakdown: list[tuple[str, int]] | None = None,
) -> None:
    """Update clan reputation in DB, update in-memory state, and post to orders channel.

    Pass reasons_breakdown for multi-source changes (e.g. passive turn).
    Pass state=None when GameState has not been loaded yet (e.g. execute/diplo queue).
    """
    from bot.services.queries import clans as clan_queries

    if delta == 0 or not game().has("reputation"):
        return

    await clan_queries.update_clan_reputation(cog.bot.db, faction, delta=delta)

    new_score: int | None = None
    if state is not None:
        cr = next((c for c in state.clans if c.get("clan_name") == faction), None)
        if cr is not None:
            new_score = max(
                -100, min(100, int(cr.get("reputation_score") or 0) + delta)
            )
            cr["reputation_score"] = new_score

    channel = cog._get_named_channel(f"{faction.lower()}_orders")
    if channel is None:
        return

    sign = "+" if delta > 0 else ""

    if reasons_breakdown:
        lines = ["Your clan's reputation changed:"]
        for r, d in reasons_breakdown:
            s = "+" if d > 0 else ""
            lines.append(f"• {r}: {s}{d}")
    else:
        lines = ["Your clan's reputation changed:"]
        lines.append(f"• {reason}: {sign}{delta}")

    if new_score is not None:
        tier = _reputation_tier(new_score)
        lines.append(
            f"**Total: {sign}{delta} — now {new_score} ({tier.capitalize()})**"
        )
    else:
        lines.append(f"**Total: {sign}{delta}**")

    await cog._post_to_channel(channel, "\n".join(lines))


def _clans_are_bordering(
    clan_a: str,
    clan_b: str,
    provinces: list[dict],
    province_connections: list[dict],
) -> bool:
    """Return True if any province owned by clan_a is adjacent to any owned by clan_b."""
    a_provs = {
        p["province_name"] for p in provinces if p.get("province_owner") == clan_a
    }
    b_provs = {
        p["province_name"] for p in provinces if p.get("province_owner") == clan_b
    }
    for edge in province_connections:
        p = edge.get("province_a", "")
        cp = edge.get("province_b", "")
        if (p in a_provs and cp in b_provs) or (p in b_provs and cp in a_provs):
            return True
    return False


async def _apply_reputation_passives(
    cog: "ResolversCog",
    state: "GameState",
    all_alliances: list[dict],
    pre_diplo_relations: list[dict] | None = None,
) -> None:
    """Apply per-turn passive reputation changes to all clans.

    pre_diplo_relations: snapshot of clan_relations taken before diplo processing
    this turn. When provided it is used for the at-war check so that clans that
    declared war this turn still receive the peace bonus for the turn they were
    still at peace.
    """
    from bot.services.queries import clans as clan_queries
    from bot.services.queries import diplomacy as diplo_queries

    clan_rep_delta: dict[str, int] = {}
    clan_rep_reasons: dict[str, list[tuple[str, int]]] = {}

    def change(clan: str, key: str, reason: str) -> None:
        amount = game().rep(key)
        if clan and amount:
            clan_rep_delta[clan] = clan_rep_delta.get(clan, 0) + amount
            clan_rep_reasons.setdefault(clan, []).append((reason, amount))

    # Build alliance lookup: clan -> set of allied clans (mirror both directions)
    allies_of: dict[str, set[str]] = {}
    for row in all_alliances:
        clan = row.get("clan", "")
        target = row.get("target", "")
        if clan and target:
            allies_of.setdefault(clan, set()).add(target)
            allies_of.setdefault(target, set()).add(clan)

    # Ally-dishonorable / ally-pariah penalty
    for clan_name, ally_set in allies_of.items():
        for ally in ally_set:
            ally_row = next(
                (c for c in state.clans if c.get("clan_name") == ally), None
            )
            if not ally_row:
                continue
            ally_tier = _reputation_tier(int(ally_row.get("reputation_score") or 0))
            if ally_tier == "pariah":
                change(clan_name, "ally_pariah", f"Allied with pariah clan ({ally})")
            elif ally_tier == "dishonorable":
                change(
                    clan_name,
                    "ally_dishonorable",
                    f"Allied with dishonorable clan ({ally})",
                )

    # Long-standing alliance: every turn after a year allied with a bordering clan.
    # Milestone: once, when such an alliance first reaches a year.
    long_standing = game().turns_per_year
    for row in all_alliances:
        clan_a = row.get("clan", "")
        clan_b = row.get("target", "")
        est_turn = int(row.get("established_turn") or 0)
        if (
            _absolute_turn(state.current_year, state.current_turn) - est_turn
            >= long_standing
        ):
            if not _clans_are_bordering(
                clan_a, clan_b, state.provinces, state.province_connections
            ):
                continue
            pairs = ((clan_a, clan_b), (clan_b, clan_a))
            for clan, ally in pairs:
                change(clan, "long_alliance", f"Long-standing alliance with {ally}")
            if not row.get("alliance_milestone_awarded"):
                for clan, ally in pairs:
                    change(
                        clan, "alliance_milestone", f"Alliance milestone with {ally}"
                    )
                await diplo_queries.mark_alliance_milestone(cog.bot.db, clan_a, clan_b)
                row["alliance_milestone_awarded"] = True

    # Peace bonus: every turn at war with nobody.
    # Streak tracking: increment consecutive_peace_turns each peace turn; reset on war.
    # Peace streak milestone: for every full year of consecutive peace.
    # Use pre-diplo relations so clans that declared war this turn still get credit.
    relations_for_war = (
        pre_diplo_relations if pre_diplo_relations is not None else state.clan_relations
    )
    war_clans = {
        r.get("clan_a") for r in relations_for_war if r.get("state") == "at_war"
    } | {r.get("clan_b") for r in relations_for_war if r.get("state") == "at_war"}

    streak_updates: list[tuple[str, int]] = []
    for clan_row in state.clans:
        clan_name = clan_row.get("clan_name", "")
        if not clan_name:
            continue
        if clan_name not in war_clans:
            old_streak = int(clan_row.get("consecutive_peace_turns") or 0)
            new_streak = old_streak + 1
            clan_row["consecutive_peace_turns"] = new_streak
            streak_updates.append((clan_name, new_streak))
            change(clan_name, "peace", "Peace bonus")
            if new_streak % long_standing == 0:
                change(
                    clan_name,
                    "peace_streak",
                    f"Peace streak milestone ({new_streak} turns)",
                )
        else:
            if int(clan_row.get("consecutive_peace_turns") or 0) != 0:
                clan_row["consecutive_peace_turns"] = 0
                streak_updates.append((clan_name, 0))

    for clan_name, new_streak in streak_updates:
        await clan_queries.update_clan(
            cog.bot.db, clan_name, consecutive_peace_turns=new_streak
        )

    change(state.shogun_clan, "supreme", "Shogunate")

    # Write deltas to DB, update in-memory, and notify orders channels
    for clan_name, delta in clan_rep_delta.items():
        await _update_rep_notify(
            cog,
            clan_name,
            delta,
            state=state,
            reasons_breakdown=clan_rep_reasons.get(clan_name, []),
        )


def _format_diplo_section(diplo_queue: list[dict]) -> list[str]:
    lines = ["== DIPLO QUEUE =="]
    if not diplo_queue:
        lines.append("(none)")
        return lines
    for entry in diplo_queue:
        faction = entry.get("clan", "").strip()
        target = entry.get("target", "").strip()
        change = entry.get("change", "").strip()
        lines.append(f"• {faction} → {target}: {change}")
    return lines


def _format_execute_section(murder_queue: list[dict], roster: list[dict]) -> list[str]:
    lines = ["== EXECUTE / CAPTURE QUEUE =="]
    if not murder_queue:
        lines.append("(none)")
        return lines

    def _name(discord_id: str) -> str:
        char = next((r for r in roster if r.get("discord_id") == discord_id), None)
        if not char:
            return f"unknown ({discord_id})"
        return f"{char.get('character_name', '?')} ({char.get('faction', '?')})"

    for entry in murder_queue:
        entry_type = entry.get("entry_type", "").strip().lower()
        executor_id = entry.get("discord_id", "").strip()
        target_id = entry.get("target_discord_id", "").strip()
        executor_str = _name(executor_id)
        target_str = _name(target_id)

        if entry_type == "capture_done":
            lines.append(
                f"• [capture_done] {executor_str} → {target_str} | already resolved this turn"
            )
        else:
            secret_val = entry.get("secret")
            secret = (
                secret_val
                if isinstance(secret_val, bool)
                else str(secret_val).upper() == "TRUE"
            )
            secret_str = "yes" if secret else "no"
            lines.append(
                f"• [execute] {executor_str} → {target_str} | secret: {secret_str}"
            )

    return lines


def _format_missions_section(state: "GameState") -> list[str]:
    lines = ["== MISSIONS =="]
    by_mission: dict[str, list[dict]] = {}
    for char in state.roster:
        mission = char.get("mission", "")
        if mission:
            by_mission.setdefault(mission, []).append(char)

    found_any = False
    for mission_type in mission_order():
        chars = by_mission.get(mission_type, [])
        if not chars:
            continue
        found_any = True
        lines.append(f"[{mission_type}]")
        for char in chars:
            name = char.get("character_name", "?")
            faction = char.get("faction", "?")
            location = char.get("location", "?")
            meta = char.get("order_meta", "")
            meta_str = f"  meta: {meta}" if meta else ""
            lines.append(f"  • {name} ({faction}) @ {location}{meta_str}")
        lines.append("")

    if not found_any:
        lines.append("(none)")
    return lines


def _project_move_army_orders(
    state: "GameState",
) -> tuple[dict[str, str], list[str]]:
    """Project final army locations after applying move_army orders from state.roster.

    Returns (projected_locations, notes):
    - projected_locations: {army_name: final_location} for all armies
    - notes: human-readable lines describing each projected move outcome
    """
    import random as _rnd
    from bot.cogs._resolvers_army import _army_total, _are_mutual_allies

    army_current_loc: dict[str, str] = {
        a["army_name"]: a.get("location", "")
        for a in state.armies
        if a.get("army_name")
    }
    result: dict[str, str] = dict(army_current_loc)
    notes: list[str] = []

    movers = [
        c
        for c in state.roster
        if c.get("mission") == "move_army" and c.get("order_meta")
    ]
    if not movers:
        return result, notes

    if state.winter:
        for c in movers:
            notes.append(f"  {c.get('order_meta', '')}: held (winter — no movement)")
        return result, notes

    pending: list[dict] = []
    armies_in_pending: set[str] = set()

    for character in movers:
        army_name = character.get("order_meta", "")
        target = character.get("location", "")
        faction = character.get("faction", "")

        army_row = next(
            (
                a
                for a in state.armies
                if a.get("army_name") == army_name and a.get("clan") == faction
            ),
            None,
        )
        if army_row is None:
            continue

        origin = army_row.get("location", "")

        # Siege-lock: besieging army can only move to own-controlled territory
        if target != origin:
            fortress_row = next(
                (f for f in state.fortress_status if f.get("province_name") == origin),
                None,
            )
            if fortress_row and fortress_row.get("siege_status") == "Besieged":
                target_prov = next(
                    (p for p in state.provinces if p.get("province_name") == target),
                    None,
                )
                if (target_prov or {}).get("controlled_by", "") != faction:
                    notes.append(
                        f"  {army_name}: blocked at {origin} (siege-locked, can't move to {target})"
                    )
                    continue

        if army_name in armies_in_pending:
            continue

        # Pinning: can't move to non-own-controlled territory if hostile army or fortress pins at origin
        if target != origin:
            target_prov = next(
                (p for p in state.provinces if p.get("province_name") == target), None
            )
            target_is_controlled = (target_prov or {}).get(
                "controlled_by", ""
            ) == faction

            if not target_is_controlled:
                origin_prov = next(
                    (p for p in state.provinces if p.get("province_name") == origin),
                    None,
                )
                origin_is_hostile = (origin_prov or {}).get(
                    "controlled_by", ""
                ) != faction
                other_at_origin = [
                    a
                    for a in state.armies
                    if a is not army_row and a.get("location") == origin
                ]
                has_hostile_army = any(
                    a.get("clan") != faction
                    and not _are_mutual_allies(
                        faction, a.get("clan", ""), state.diplo_grid
                    )
                    for a in other_at_origin
                )
                origin_fortress = next(
                    (
                        f
                        for f in state.fortress_status
                        if f.get("province_name") == origin
                    ),
                    None,
                )
                fortress_pins = (
                    origin_is_hostile
                    and origin_fortress is not None
                    and int(origin_fortress.get("fortress_level") or 0) >= 1
                )
                if has_hostile_army or fortress_pins:
                    notes.append(
                        f"  {army_name}: pinned at {origin} (hostile forces present)"
                    )
                    continue

        armies_in_pending.add(army_name)
        pending.append(
            {
                "army_name": army_name,
                "origin": origin,
                "target": target,
                "faction": faction,
                "army_row": army_row,
            }
        )

    # Crossing-conflict: A→B while B→A, not allies → larger army wins
    crossing_blocked: set[int] = set()
    for i in range(len(pending)):
        for j in range(i + 1, len(pending)):
            a = pending[i]
            b = pending[j]
            if not (a["target"] == b["origin"] and b["target"] == a["origin"]):
                continue
            if _are_mutual_allies(a["faction"], b["faction"], state.diplo_grid):
                continue
            total_a = _army_total(a["army_row"])
            total_b = _army_total(b["army_row"])
            if total_a > total_b:
                crossing_blocked.add(j)
            elif total_b > total_a:
                crossing_blocked.add(i)
            else:
                fast_a = game().ties_broken_by(a["army_row"])
                fast_b = game().ties_broken_by(b["army_row"])
                if fast_a > fast_b:
                    crossing_blocked.add(j)
                elif fast_b > fast_a:
                    crossing_blocked.add(i)
                else:
                    if _rnd.random() < 0.5:
                        crossing_blocked.add(j)
                    else:
                        crossing_blocked.add(i)

    for idx, move in enumerate(pending):
        army_name = move["army_name"]
        if idx in crossing_blocked:
            result[army_name] = move["origin"]
            notes.append(
                f"  {army_name}: blocked at {move['origin']} (crossing conflict with enemy army)"
            )
        elif move["origin"] == move["target"]:
            result[army_name] = move["origin"]
            notes.append(f"  {army_name}: held position at {move['origin']}")
        else:
            result[army_name] = move["target"]
            notes.append(f"  {army_name}: {move['origin']} → {move['target']}")

    return result, notes


def _format_army_section(state: "GameState") -> tuple[list[str], list[dict]]:
    """Return (report_lines, province_changes) where province_changes is a list of
    {"province", "from_controller", "to_controller", "reason"} dicts."""
    import random as _rnd
    from bot.cogs._resolvers_battles import (
        _are_cooperating,
        _are_cooperating_ctx,
        _calc_combined_side_cs,
        _has_clanless_defenders,
        _pick_battle_leader,
        _calc_leader_cs,
        _calculate_damage,
        _army_unit_total,
        _defense,
    )

    lines: list[str] = ["== ARMY POSITIONS & BATTLES =="]
    province_changes: list[dict] = []

    projected_locs, move_notes = _project_move_army_orders(state)
    if move_notes:
        lines.append("")
        lines.append("Projected army moves (before battles):")
        lines.extend(move_notes)

    by_province: dict[str, list[dict]] = {}
    for army in state.armies:
        army_name = army.get("army_name", "")
        loc = (projected_locs.get(army_name) or army.get("location") or "").strip()
        if loc and _army_unit_total(army) > 0:
            by_province.setdefault(loc, []).append(army)

    siege_provinces = {
        f.get("province_name", "").strip()
        for f in state.fortress_status
        if f.get("siege_status") == "Besieged"
    }

    for province in sorted(set(by_province.keys()) | siege_provinces):
        prov_row = next(
            (p for p in state.provinces if p.get("province_name") == province), None
        )
        terrain = (
            (prov_row.get("province_terrain") or "Unknown") if prov_row else "Unknown"
        )
        owner = (prov_row.get("province_owner") or "?") if prov_row else "?"
        controller = (prov_row.get("controlled_by") or "?") if prov_row else "?"

        lines.append("")
        lines.append(
            f"[{province}] {terrain} — owned: {owner}, controlled: {controller}"
        )

        if province in siege_provinces:
            lines.append("  [SIEGE in progress — outcome not simulated]")
            continue

        province_armies = by_province.get(province, [])
        if not province_armies:
            continue

        clans_here = list({a.get("clan", "") for a in province_armies if a.get("clan")})

        # BFS cooperation grouping into sides
        remaining = set(clans_here)
        sides: list[set[str]] = []
        while remaining:
            seed = next(iter(remaining))
            side: set[str] = {seed}
            remaining.remove(seed)
            queue = [seed]
            while queue:
                current = queue.pop()
                for other in list(remaining):
                    if _are_cooperating_ctx(
                        current,
                        other,
                        controller,
                        state.diplo_grid,
                    ):
                        side.add(other)
                        remaining.remove(other)
                        queue.append(other)
            sides.append(side)

        side_css: list[int] = []
        for side in sides:
            side_armies = [a for a in province_armies if a.get("clan", "") in side]
            clan_label = " & ".join(sorted(side))
            side_total = sum(_army_unit_total(a) for a in side_armies)
            combined_cs = _calc_combined_side_cs(
                side_armies, terrain, state.roster, state.knowledge, clans=state.clans
            )
            side_css.append(combined_cs)
            leader = _pick_battle_leader(side_armies, state.roster)
            if leader:
                lname = leader.get("character_name", "?")
                ltitle = leader.get("title", "").strip()
                lauth = int(leader.get("authority") or 0)
                lcs = _calc_leader_cs(leader, state.knowledge)
                title_part = f", {ltitle}" if ltitle else ""
                lines.append(
                    f"  {clan_label}: {side_total} units  CS:{combined_cs}  | Leader: {lname}{title_part}, auth {lauth} → +{lcs} CS"
                )
            else:
                lines.append(f"  {clan_label}: {side_total} units  CS:{combined_cs}")
            for army in side_armies:
                a_name = army.get("army_name", "?")
                origin_loc = army.get("location", "")
                if (
                    projected_locs.get(a_name)
                    and projected_locs.get(a_name) != origin_loc
                ):
                    lines.append(f"    {a_name}: moved from {origin_loc}")

        controller_eff = controller if controller != "?" else ""

        if len(sides) == 1:
            occupying = sides[0]
            if controller_eff:
                any_hostile = controller_eff not in occupying and any(
                    not _are_cooperating(
                        clan,
                        controller_eff,
                        state.diplo_grid,
                    )
                    for clan in occupying
                )
            else:
                any_hostile = occupying != {"NPC"} and not _has_clanless_defenders(
                    province_armies
                )
            if any_hostile:
                best = max(
                    (
                        a
                        for a in province_armies
                        if a.get("clan", "") in occupying
                        and not _are_cooperating(
                            a.get("clan", ""),
                            controller_eff,
                            state.diplo_grid,
                        )
                    ),
                    key=_army_unit_total,
                    default=None,
                )
                captor = best.get("clan", "?") if best else "?"
                lines.append(
                    f"  [uncontested — hostile to controller {controller_eff}]"
                    if controller_eff
                    else "  [uncontested — province has no controller]"
                )
                lines.append(f"  Projected: {captor} captures {province}")
                province_changes.append(
                    {
                        "province": province,
                        "from_controller": controller_eff or "?",
                        "to_controller": captor,
                        "reason": "uncontested occupation",
                    }
                )
            else:
                lines.append("  [uncontested — no control change]")

        elif len(sides) >= 2:
            terrain_mods = game().terrain_mods(terrain)
            cs_a, cs_b = side_css[0], side_css[1]
            label_a = " & ".join(sorted(sides[0]))
            label_b = " & ".join(sorted(sides[1]))
            roll_a = _rnd.randint(1, game().combat["die"])
            roll_b = _rnd.randint(1, game().combat["die"])
            mod_a = terrain_mods[0] + _defense(sides[0], prov_row or {})
            mod_b = terrain_mods[1] + _defense(sides[1], prov_row or {})
            dmg_a = _calculate_damage(cs_a, roll_a, mod_a)
            dmg_b = _calculate_damage(cs_b, roll_b, mod_b)

            lines.append("  ⚔️  CONTESTED — simulated (rolls differ live):")
            lines.append(
                f"      {label_a} roll {roll_a} → deals {dmg_a} dmg ({label_b} loses ~{dmg_a} units)"
            )
            lines.append(
                f"      {label_b} roll {roll_b} → deals {dmg_b} dmg ({label_a} loses ~{dmg_b} units)"
            )

            if dmg_a == dmg_b:
                lines.append("      Projected winner: tie — no control change")
            else:
                winner = sides[0] if dmg_a > dmg_b else sides[1]
                winner_label = label_a if dmg_a > dmg_b else label_b
                lines.append(f"      Projected winner: {winner_label}")
                any_hostile = (
                    bool(controller_eff)
                    and controller_eff not in winner
                    and any(
                        not _are_cooperating(
                            clan,
                            controller_eff,
                            state.diplo_grid,
                        )
                        for clan in winner
                    )
                )
                if any_hostile:
                    best = max(
                        (
                            a
                            for a in province_armies
                            if a.get("clan", "") in winner
                            and not _are_cooperating(
                                a.get("clan", ""),
                                controller_eff,
                                state.diplo_grid,
                            )
                        ),
                        key=_army_unit_total,
                        default=None,
                    )
                    new_ctrl = best.get("clan", "?") if best else "?"
                    lines.append(
                        f"      Projected control: {controller_eff} → {new_ctrl}"
                    )
                    province_changes.append(
                        {
                            "province": province,
                            "from_controller": controller_eff,
                            "to_controller": new_ctrl,
                            "reason": "battle victory",
                        }
                    )
                else:
                    lines.append(
                        f"      Projected control: no change (already {controller_eff or winner_label})"
                    )

    return lines, province_changes


def _format_province_changes_summary(province_changes: list[dict]) -> list[str]:
    lines = ["== PROJECTED PROVINCE CONTROL CHANGES =="]
    if not province_changes:
        lines.append("(none projected)")
        return lines
    for change in province_changes:
        province = change["province"]
        from_ctrl = change["from_controller"]
        to_ctrl = change["to_controller"]
        reason = change["reason"]
        lines.append(f"• {province}: {from_ctrl} → {to_ctrl}  ({reason})")
    return lines


def _chunk_report(lines: list[str], max_len: int = 1900) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in lines:
        line_len = len(line) + 1  # +1 for newline separator
        if current and current_len + line_len > max_len:
            chunks.append("\n".join(current))
            current = [line]
            current_len = line_len
        else:
            current.append(line)
            current_len += line_len
    if current:
        chunks.append("\n".join(current))
    return chunks


def _build_dry_run_report(
    state: "GameState",
    diplo_queue: list[dict],
    murder_queue: list[dict],
) -> list[str]:
    season = _season_for_turn(state.current_turn)
    all_lines: list[str] = [
        f"--- DRY RUN: Turn {state.current_turn}, Year {state.current_year} ({season}) ---",
        "",
    ]
    all_lines += _format_diplo_section(diplo_queue)
    all_lines.append("")
    all_lines += _format_execute_section(murder_queue, state.roster)
    all_lines.append("")
    absent = _drop_absent_orders(state.roster, state.armies, state.province_connections)
    if absent:
        all_lines.append("== CANCELLED: NOT WHERE THEY NEED TO BE ==")
        for char, summary, problem in absent:
            all_lines.append(
                f"  • {char.get('character_name', '?')} ({char.get('faction', '?')}): "
                f"{summary}, but {problem}"
            )
        all_lines.append("")
    all_lines += _format_missions_section(state)
    all_lines.append("")
    army_lines, province_changes = _format_army_section(state)
    all_lines += army_lines
    all_lines.append("")

    for entry in diplo_queue:
        change = entry.get("change", "").strip()
        if change.startswith("Transfer: "):
            province = change[len("Transfer: ") :]
            target = entry.get("target", "").strip()
            prov_row = next(
                (p for p in state.provinces if p.get("province_name") == province), None
            )
            current_ctrl = (prov_row.get("controlled_by") or "?") if prov_row else "?"
            province_changes.append(
                {
                    "province": province,
                    "from_controller": current_ctrl,
                    "to_controller": target,
                    "reason": "diplo transfer",
                }
            )

    all_lines += _format_province_changes_summary(province_changes)
    return _chunk_report(all_lines)


def _movement_update(character: dict) -> dict:
    """Return the update dict for movement + mission-clear. Call after resolver logic.

    An order given by letter leaves the character where they are.
    """
    from bot.game import game

    update = {
        "current_location": character.get("location", ""),
        "location": "",
        "mission": "",
        "order_meta": "",
    }
    if game().by_letter(character.get("mission")):
        del update["current_location"]
    return update


def _ends_turn_at(character: dict) -> str:
    """Where a character's order leaves them, before resolution."""
    from bot.game import game

    here = character.get("current_location") or ""
    if game().by_letter(character.get("mission")):
        return here
    return character.get("location") or here


# ---------------------------------------------------------------------------
# Resolver registry — import submodules after GameState/_movement_update are
# defined to avoid circular-import issues.
# ---------------------------------------------------------------------------

from bot.cogs import _resolvers_social as _soc  # noqa: E402
from bot.cogs import _resolvers_econ as _eco  # noqa: E402
from bot.cogs import _resolvers_army as _arm  # noqa: E402
from bot.cogs import _resolvers_custom as _cus  # noqa: E402

_RESOLVER_REGISTRY: dict[str, object] = {
    "sally_out": _arm.resolve_sally_out,
    "move": _soc.resolve_move,
    "slander_opponent": _soc.resolve_slander_opponent,
    "bestow_praises": _soc.resolve_bestow_praises,
    "praise_self": _soc.resolve_praise_self,
    "promote_clan": _soc.resolve_promote_clan,
    "infamize_clan": _soc.resolve_infamize_clan,
    "establish_relations": _soc.resolve_establish_relations,
    "infiltrate_province": _soc.resolve_infiltrate_province,
    "counterspy": _soc.resolve_counterspy,
    "claim_daimyo": _soc.resolve_claim_daimyo,
    "claim_shogunate": _soc.resolve_claim_shogunate,
    "rally_peasants": _soc.resolve_rally_peasants,
    "track_down": _soc.resolve_track_down,
    "conduct_experiments": _eco.resolve_conduct_experiments,
    "transfer": _eco.resolve_transfer,  # add this line
    "firearm_drill": _arm.resolve_firearm_drill,
    "produce_siege_weapons": _arm.resolve_produce_siege_weapons,
    "hire_samurai": _arm.resolve_hire_samurai,
    "rally_samurai": _arm.resolve_rally_samurai,
    "lead_trade_mission": _eco.resolve_lead_trade_mission,
    "facilitate_foreign_trade": _eco.resolve_facilitate_foreign_trade,
    "tax_province": _eco.resolve_tax_province,
    "research": _eco.resolve_research,
    "administrate_province": _eco.resolve_administrate_province,
    "recruit_levies": _eco.resolve_recruit_levies,
    "bribe_army": _arm.resolve_bribe_army,
    "recruit_character": _eco.resolve_recruit_character,
    "oversee_construction": _eco.resolve_oversee_construction,
    "remove_building": _eco.resolve_remove_building,
    "assault": _arm.resolve_assault,
    "move_army": _arm.resolve_move_army,
}


def _province_size_key(province: dict) -> tuple:
    """Sort key ranking provinces by size (larger first when sorted descending).

    Cities outrank villages; ties break on combined tax + manpower regen, then
    combined stockpile caps.
    """

    def _int(key: str) -> int:
        try:
            return int(province.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    # Pack order: the biggest type is listed first.
    types = list(game().province_types.values())
    size = -types.index(game().province_type(province.get("province_type")))
    regen = _int("tax_regen_per_turn") + _int("manpower_regen_per_turn")
    caps = _int("tax_stockpile_cap") + _int("manpower_stockpile_cap")
    return (size, regen, caps)


def _is_prisoner_of(character: dict, clan_name: str) -> bool:
    return (character.get("status") or "").lower() == "captured" and (
        character.get("capturing_clan") == clan_name
    )


async def _free_prisoner(cog: "ResolversCog", character: dict, message: str) -> None:
    """Free a prisoner during resolution and announce why."""
    from bot.services.queries import characters as char_queries

    before = dict(character)
    from bot.services.queries import captivity

    cleared = {
        "status": "active",
        "capturing_clan": None,
        "jail_thread_id": None,
        "captured_resolves": 0,
        "escape_guard_mon": 0,
        "escape_guard_paid": 0,
    }
    await char_queries.update_character(
        cog.bot.db, str(character.get("discord_id", "")), **cleared
    )
    await captivity.clear_assists(cog.bot.db, str(character.get("discord_id", "")))
    character.update(cleared)
    try:
        await cog._lift_prisoner_restrictions(before)
    except Exception:
        logger.warning(
            "_free_prisoner: could not lift restrictions for %r",
            character.get("discord_id"),
            exc_info=True,
        )

    await cog._post_to_channel(cog._get_named_channel("umpire"), message)
    faction = character.get("faction") or ""
    if faction:
        await cog._post_to_channel(
            cog._get_named_channel(f"{faction.lower()}_orders"), message
        )


async def _transfer_prisoners_at_fallen_capital(
    cog: "ResolversCog",
    state: "GameState",
    clan_name: str,
    capital: str,
    controller: str,
) -> None:
    """Hand prisoners jailed in a captured capital to whoever took it.

    They go free instead if the conqueror is their own clan, or isn't a clan that
    can hold them (e.g. NPC rebels). They keep their jail thread; the jail sync
    moves them to the new captor's capital and swaps the thread's members.
    """
    from bot.services.queries import characters as char_queries

    active_clans = {
        c.get("clan_name")
        for c in state.clans
        if c.get("clan_name") and not c.get("eliminated")
    }
    for character in state.roster:
        if not _is_prisoner_of(character, clan_name):
            continue
        if (character.get("current_location") or "").strip() != capital:
            continue

        name = character.get("character_name", "Unknown")
        if controller == character.get("faction") or controller not in active_clans:
            await _free_prisoner(
                cog,
                character,
                f"**{name}** was freed when **{controller}** took **{capital}** "
                f"from **{clan_name}**.",
            )
            continue

        # Guards and assists belong to the old captor's clan; they don't carry over.
        from bot.services.queries import captivity

        await captivity.clear_assists(cog.bot.db, str(character.get("discord_id", "")))
        handed = {
            "capturing_clan": controller,
            "escape_guard_mon": 0,
            "escape_guard_paid": 0,
        }
        await char_queries.update_character(
            cog.bot.db, str(character.get("discord_id", "")), **handed
        )
        character.update(handed)
        message = (
            f"**{controller}** took **{capital}** and now holds **{name}**, "
            f"who was a prisoner of **{clan_name}**."
        )
        await cog._post_to_channel(cog._get_named_channel("umpire"), message)
        await cog._post_to_channel(
            cog._get_named_channel(f"{clan_name.lower()}_orders"), message
        )


async def _sync_jails(cog: "ResolversCog", state: "GameState") -> None:
    """Keep every prisoner jailed at their captor's capital, in a working #jail thread.

    Moves prisoners whose captor's capital changed (or who changed hands), opens
    a thread for anyone missing one (or still in a legacy colocation thread), and
    makes each thread's members the prisoner plus the captors where they are held.
    Prisoners stay put while the captor's capital is itself in enemy hands. A
    failure is retried next resolve.
    """
    from bot.services.queries import characters as char_queries

    guild = cog.bot.get_guild(cog.bot.config.guild_id)
    if not guild:
        return
    capitals = {c.get("clan_name"): c.get("capital", "") for c in state.clans}
    controllers = {
        p.get("province_name"): p.get("controlled_by") for p in state.provinces
    }
    absent = getattr(cog, "_absent_member_ids", None)
    jail = await _jail.get_jail_channel(cog.bot, guild)

    for character in state.roster:
        captor = character.get("capturing_clan")
        if not captor or (character.get("status") or "").lower() != "captured":
            continue
        discord_id = str(character.get("discord_id", ""))
        capital = capitals.get(captor, "")
        can_hold = bool(capital) and controllers.get(capital) in (captor, "", None)
        location = (character.get("current_location") or "").strip()
        held_at = capital if can_hold else location

        thread = await _jail.fetch_thread(
            cog.bot, guild, character.get("jail_thread_id")
        )
        in_jail = (
            thread is not None
            and jail is not None
            and getattr(thread, "parent_id", None) == jail.id
        )
        if in_jail and location == held_at:
            if not is_npc_id(discord_id):
                try:
                    await _jail.sync_thread_members(
                        cog.bot,
                        guild,
                        thread,
                        discord_id,
                        captor,
                        held_at,
                        state.roster,
                        absent,
                    )
                except Exception:
                    logger.warning(
                        "_sync_jails: member sync failed for %r",
                        discord_id,
                        exc_info=True,
                    )
            continue

        jail_capital = await _create_jail_thread(
            cog.bot,
            guild,
            discord_id,
            character.get("character_name", "Unknown"),
            captor,
            absent,
            held_at=held_at,
        )
        if not jail_capital:
            continue
        if location != held_at:
            await char_queries.update_character(
                cog.bot.db, discord_id, current_location=held_at
            )
        updated = await char_queries.get_character(cog.bot.db, discord_id)
        character.update(
            current_location=held_at,
            jail_thread_id=(updated or {}).get("jail_thread_id"),
        )


async def _renew_escape_guards(cog: "ResolversCog") -> None:
    """Charge each captor for next turn's prisoner guards.

    A clan that can't pay for every guard keeps as many as it can afford
    (prisoners in name order) and its Daimyo is told which were lowered.
    """
    from bot.services.queries import characters as char_queries
    from bot.services.queries import clans as clan_queries

    roster = await char_queries.get_all_characters(cog.bot.db)
    clans = {
        c.get("clan_name"): dict(c)
        for c in await clan_queries.get_all_clans(cog.bot.db)
    }
    charged: dict[str, int] = {}
    lowered: dict[str, list[str]] = {}
    step = game().captivity["guard_cost"]

    prisoners = sorted(
        (
            r
            for r in roster
            if (r.get("status") or "").lower() == "captured"
            and (
                int(r.get("escape_guard_mon") or 0)
                or int(r.get("escape_guard_paid") or 0)
            )
        ),
        key=lambda r: (r.get("character_name") or "").lower(),
    )
    for prisoner in prisoners:
        discord_id = str(prisoner.get("discord_id", ""))
        level = int(prisoner.get("escape_guard_mon") or 0)
        clan = clans.get(prisoner.get("capturing_clan"))
        if not level or clan is None:
            await char_queries.update_character(
                cog.bot.db, discord_id, escape_guard_mon=0, escape_guard_paid=0
            )
            continue
        treasury = int(clan.get("treasury_mon") or 0)
        afford = min(level, max(0, treasury) // step * step)
        clan["treasury_mon"] = treasury - afford
        captor = clan["clan_name"]
        charged[captor] = charged.get(captor, 0) + afford
        if afford < level:
            lowered.setdefault(captor, []).append(
                f"**{prisoner.get('character_name')}** ({level} → {afford} Mon)"
            )
        await char_queries.update_character(
            cog.bot.db,
            discord_id,
            escape_guard_mon=afford,
            escape_guard_paid=afford,
        )

    for captor, total in charged.items():
        if total:
            await clan_queries.update_clan(
                cog.bot.db, captor, treasury_mon=clans[captor]["treasury_mon"]
            )
        message = f"🛡 Prisoner guards for next turn cost **{total} Mon**."
        if captor in lowered:
            message += (
                " Not enough Mon for every guard, so these were lowered: "
                + ", ".join(lowered[captor])
                + "."
            )
        await cog._post_to_channel(
            cog._get_named_channel(f"{captor.lower()}_orders"), message
        )


async def _relocate_captured_capitals(cog: "ResolversCog", state: "GameState") -> None:
    """Move a clan's capital when another clan controls it.

    The new capital is the clan's largest remaining province that it both owns
    and controls (falling back to merely controlled). If the clan holds no
    province, the capital is left unchanged. Either way, prisoners jailed in the
    captured capital pass to its conqueror.
    """
    from bot.services.queries import clans as clan_queries

    provinces_by_name = {
        p.get("province_name", ""): p for p in state.provinces if p.get("province_name")
    }

    for clan_row in state.clans:
        clan_name = clan_row.get("clan_name", "")
        capital = clan_row.get("capital", "")
        if not clan_name or not capital or clan_row.get("eliminated"):
            continue
        capital_province = provinces_by_name.get(capital)
        if capital_province is None:
            continue
        controller = capital_province.get("controlled_by", "")
        if not controller or controller == clan_name:
            continue

        await _transfer_prisoners_at_fallen_capital(
            cog, state, clan_name, capital, controller
        )

        controlled = [
            p
            for p in state.provinces
            if p.get("controlled_by") == clan_name and p.get("province_name") != capital
        ]
        candidates = [
            p for p in controlled if p.get("province_owner") == clan_name
        ] or controlled
        if not candidates:
            logger.info(
                "_relocate_captured_capitals: %r lost capital %r but controls no "
                "other province — capital unchanged",
                clan_name,
                capital,
            )
            continue

        # Sort by name first so ties resolve deterministically (max keeps the first).
        candidates.sort(key=lambda p: p.get("province_name", ""))
        new_capital = max(candidates, key=_province_size_key).get("province_name", "")
        logger.info(
            "_relocate_captured_capitals: %r capital %r → %r (captured by %r)",
            clan_name,
            capital,
            new_capital,
            controller,
        )
        await clan_queries.update_clan(cog.bot.db, clan_name, capital=new_capital)
        clan_row["capital"] = new_capital

        msg = (
            f"**{clan_name}** lost control of their capital **{capital}** to "
            f"**{controller}** — the capital has moved to **{new_capital}**."
        )
        await cog._post_to_channel(
            cog._get_named_channel(f"{clan_name.lower()}_orders"), msg
        )
        await cog._post_to_channel(cog._get_named_channel("umpire"), msg)


async def _check_faction_elimination(cog: "ResolversCog", state: "GameState") -> None:
    """Mark clans with no armies and no controlled provinces as eliminated."""
    from bot.services.queries import characters as char_queries
    from bot.services.queries import clans as clan_queries

    clans_with_armies: set[str] = {
        a.get("clan", "") for a in state.armies if a.get("clan")
    }
    clans_with_provinces: set[str] = {
        p.get("controlled_by", "") for p in state.provinces if p.get("controlled_by")
    }
    world_decs = cog._get_named_channel("world_decs")
    guild = next((g for g in cog.bot.guilds), None)

    for clan_row in state.clans:
        clan_name = clan_row.get("clan_name", "")
        if not clan_name:
            continue
        if clan_row.get("eliminated"):
            continue
        if clan_name in clans_with_armies or clan_name in clans_with_provinces:
            continue

        logger.info("_check_faction_elimination: eliminating %r", clan_name)
        await clan_queries.update_clan(cog.bot.db, clan_name, eliminated=True)
        clan_row["eliminated"] = True

        from bot.services.queries import diplomacy as diplo_queries

        for rel in list(state.clan_relations):
            if rel.get("clan_a") == clan_name or rel.get("clan_b") == clan_name:
                await diplo_queries.delete_relation(
                    cog.bot.db, rel.get("clan_a", ""), rel.get("clan_b", "")
                )
                state.clan_relations.remove(rel)

        for char in state.roster:
            if char.get("faction") == clan_name and char.get("status", "") != "dead":
                await char_queries.update_character(
                    cog.bot.db, str(char.get("discord_id", "")), faction=""
                )
                char["faction"] = ""

        # An eliminated clan can no longer hold anyone.
        for char in state.roster:
            if _is_prisoner_of(char, clan_name):
                await _free_prisoner(
                    cog,
                    char,
                    f"**{char.get('character_name', 'Unknown')}** was freed when "
                    f"**{clan_name}** was eliminated.",
                )

        if guild:
            role_id = clan_row.get("discord_role_id")
            if role_id:
                role = guild.get_role(int(role_id))
                if role:
                    try:
                        await role.delete(reason="Faction eliminated")
                    except Exception as e:
                        logger.warning(
                            "_check_faction_elimination: could not delete role %d for %r: %s",
                            role_id,
                            clan_name,
                            e,
                        )
            for ch_id_key in ("orders_channel_id", "team_chat_channel_id"):
                ch_id = clan_row.get(ch_id_key)
                if ch_id:
                    ch = guild.get_channel(int(ch_id))
                    if ch:
                        try:
                            await ch.delete(reason="Faction eliminated")
                        except Exception as e:
                            logger.warning(
                                "_check_faction_elimination: could not delete channel %d: %s",
                                ch_id,
                                e,
                            )

        if guild:
            clan_names = {c["clan_name"] for c in state.clans if c.get("clan_name")}
            clan_lower = clan_name.lower()
            for cat_id in cog.bot.config.diplo_category_ids:
                category = guild.get_channel(int(cat_id))
                if not isinstance(category, discord.CategoryChannel):
                    continue
                for ch in category.text_channels:
                    if clan_lower not in ch.name.lower():
                        continue
                    try:
                        await ch.set_permissions(
                            guild.default_role,
                            overwrite=discord.PermissionOverwrite(view_channel=False),
                        )
                        for other_name in clan_names:
                            if other_name == clan_name:
                                continue
                            if other_name.lower() not in ch.name.lower():
                                continue
                            other_role = discord.utils.get(guild.roles, name=other_name)
                            if other_role:
                                await ch.set_permissions(
                                    other_role,
                                    overwrite=discord.PermissionOverwrite(
                                        view_channel=True,
                                        send_messages=False,
                                        read_message_history=True,
                                    ),
                                )
                        if not ch.name.lower().startswith("archived-"):
                            await ch.edit(name=f"archived-{ch.name}")
                        await ch.send(
                            f"**{clan_name}** has been eliminated. This channel is now archived."
                        )
                    except Exception as e:
                        logger.warning(
                            "_check_faction_elimination: could not archive diplo channel %s: %s",
                            ch.name,
                            e,
                        )

        await cog._post_to_channel(
            world_decs,
            f"**{clan_name}** has been **eliminated** — all members are now ronin.",
        )


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


def _drop_unavailable_orders(roster: list[dict]) -> list[tuple[str, dict]]:
    """Clear orders held by dead or captured characters so they are never resolved.

    /clan capture resolves instantly, so a target may already have submitted an
    order for this turn. Mutates ``roster`` and returns the character updates.
    """
    updates: list[tuple[str, dict]] = []
    for char in roster:
        if not char.get("mission"):
            continue
        if (char.get("status") or "").lower() not in ("dead", "captured"):
            continue
        cleared = {"location": "", "mission": "", "order_meta": ""}
        char.update(cleared)
        updates.append((char.get("discord_id", ""), cleared))
    return updates


def _drop_absent_orders(
    roster: list[dict], armies: list[dict], connections: list[dict]
) -> list[tuple[dict, str, str]]:
    """Cancel orders for provinces their characters aren't in, or in range of by
    letter (packs with ``require_presence``). Order commands refuse these, but a character can be
    moved after ordering, by an admin for example.

    Mutates ``roster``. Returns (character, order summary, what was wrong).
    """
    from bot.cogs._order_base import absence, describe_order, missing_from, order_site

    dropped: list[tuple[dict, str, str]] = []
    for char in roster:
        site = order_site(char, armies)
        mission = char.get("mission") or ""
        if site is None or not missing_from(char, site, mission, connections):
            continue
        summary = describe_order(char["mission"], char.get("location") or "")
        char.update({"location": "", "mission": "", "order_meta": ""})
        dropped.append((char, summary, absence(mission, site)))
    return dropped


def _clear_stale_leaders(
    roster: list[dict], armies: list[dict]
) -> list[tuple[str, dict]]:
    """Clear leader_id on armies whose leader won't be with them this turn.

    - move_army characters lead only the army named in their order_meta; any other
      army still pointing at them is cleared (they marched off with a different army).
    - Everyone else is absent from an army when they end the turn elsewhere.
    - Dead and captured characters lead nothing, wherever they are.

    Mutates ``armies`` in place and returns ``(army_name, {"leader_id": ""})`` updates.
    """
    updates: list[tuple[str, dict]] = []
    for char in roster:
        char_id = char.get("discord_id", "")
        if not char_id:
            continue
        mission = char.get("mission", "")
        moving_army = (
            (char.get("order_meta") or "").strip() if mission == "move_army" else None
        )
        char_loc = _ends_turn_at(char).strip()
        unavailable = (char.get("status") or "").lower() in ("dead", "captured")
        for army in armies:
            if (army.get("leader_id") or "").strip() != char_id:
                continue
            army_name = army.get("army_name", "")
            army_loc = (army.get("location") or "").strip()
            if unavailable:
                stale = True
            elif moving_army is not None:
                # Empty order_meta: move will fail anyway — leave leadership untouched.
                stale = bool(moving_army) and army_name != moving_army
            else:
                stale = bool(char_loc and army_loc and char_loc != army_loc)
            if not stale:
                continue
            army["leader_id"] = ""
            updates.append((army_name, {"leader_id": ""}))
            logger.info(
                "resolution: cleared leader_id=%r from army=%r "
                "(char at %r, army at %r, mission=%r, moving_army=%r)",
                char_id,
                army_name,
                char_loc,
                army_loc,
                mission,
                moving_army,
            )
    return updates


class ResolutionInProgressError(RuntimeError):
    """Raised when a resolution entry point is invoked while one is running."""


class ResolversCog(commands.Cog):
    """Turn resolution pipeline."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._absent_member_ids: set[int] = set()
        # Serialises every resolution entry point (/resolve, /resolve-finish,
        # auto-resolve) so two runs can never interleave in one process.
        self._resolution_lock = asyncio.Lock()

    @property
    def resolution_running(self) -> bool:
        return self._resolution_lock.locked()

    async def _run_exclusive(self, coro_fn, *, clear_marker_on_failure: bool) -> None:
        """Run ``coro_fn()`` under the resolution lock with the in-progress
        marker (``res_started_ts``) set for its duration.

        Raises ResolutionInProgressError immediately if a run is already active.
        The marker is cleared on success; on a handled failure it is cleared only
        if ``clear_marker_on_failure``. A crash or cancellation always leaves it
        set so the next startup can warn the umpire.
        """
        import time as _time

        from bot.services.queries import game_state as gs_queries

        if self._resolution_lock.locked():
            raise ResolutionInProgressError("A resolution is already running.")
        async with self._resolution_lock:
            await gs_queries.set_res_started_ts(self.bot.db, int(_time.time()))

            async def _clear_marker() -> None:
                try:
                    await gs_queries.clear_res_started_ts(self.bot.db)
                except Exception:
                    logger.exception("resolution: failed to clear res_started_ts")

            # Deliberately `except Exception`, not `finally`: a CancelledError
            # (cog unload / shutdown mid-run) must leave the marker set, exactly
            # like a process crash, so the interruption is reported on restart.
            try:
                await coro_fn()
            except Exception:
                if clear_marker_on_failure:
                    await _clear_marker()
                raise
            await _clear_marker()

    async def run_resolution_exclusive(self) -> None:
        """Full pipeline, guarded against concurrent runs. Use this, not
        run_resolution(), from any command or background task."""
        await self._run_exclusive(self.run_resolution, clear_marker_on_failure=True)

    # ------------------------------------------------------------------
    # Top-level pipeline
    # ------------------------------------------------------------------

    async def run_resolution(self) -> None:
        """Execute the full turn resolution pipeline."""
        self._army_previous_locations: dict[str, str] = {}
        self._army_crossing_origins: dict[str, str] = {}
        self._assaulting_armies: set[str] = set()
        self._siege_weapon_orders: dict[str, int] = {}
        self._drilled_armies: set[str] = set()
        self._counterspy_checked_spy_ids: set[str] = set()
        self._counterspy_caught_spy_ids: set[str] = set()
        self._undeclared_war_applied: set[tuple[str, str, str]] = set()
        self._tax_consumed_provinces: set[str] = set()
        self._mp_consumed_provinces: set[str] = set()
        self._absent_member_ids: set[int] = set()

        # 1. Pre-resolution state
        logger.info("resolution: running pre-resolution state setters")
        state_cog = self.bot.cogs.get("StateCog")
        if state_cog:
            await state_cog.run_all_setters()

        # 1.5 Snapshot pre-diplo relation state for reputation passives
        from bot.services.queries import diplomacy as _pre_diplo_queries

        pre_diplo_relations = await _pre_diplo_queries.get_all_relations(self.bot.db)

        # 2. Process queues
        logger.info("resolution: processing queues")
        await self._process_diplo_queue()
        murder_counts = await self._process_execute_queue()

        # 3. Fetch all sheet data in one batch
        logger.info("resolution: fetching game state")
        state = await self._fetch_game_state()

        # 3.5 Clan log snapshot (before missions resolve)
        logger.info("resolution: appending clan log snapshot")
        await self._append_clan_log(state, murder_counts)

        # 3.5b Set winter flag before missions so resolvers can block winter-restricted actions
        if game().is_winter(state.current_turn):
            state.winter = True

        # 3.55 Dead and captured characters do not carry out submitted orders.
        _dropped_orders = _drop_unavailable_orders(state.roster)
        if _dropped_orders:
            from bot.services.queries import characters as _char_queries

            await _char_queries.update_characters_bulk(self.bot.db, _dropped_orders)

        # Nor are orders the pack has since removed from the game.
        _removed = [
            c for c in state.roster if not game().allows_mission(c.get("mission"))
        ]
        if _removed:
            from bot.services.queries import characters as _char_queries

            cleared = {"location": "", "mission": "", "order_meta": ""}
            await _char_queries.update_characters_bulk(
                self.bot.db, [(c.get("discord_id", ""), cleared) for c in _removed]
            )
            for character in _removed:
                character.update(cleared)

        # 3.56 Nor do characters who aren't where their order takes place.
        _absent = _drop_absent_orders(
            state.roster, state.armies, state.province_connections
        )
        if _absent:
            from bot.services.queries import characters as _char_queries

            cleared = {"location": "", "mission": "", "order_meta": ""}
            await _char_queries.update_characters_bulk(
                self.bot.db, [(c.get("discord_id", ""), cleared) for c, _, _ in _absent]
            )
            for char, summary, problem in _absent:
                faction = char.get("faction") or ""
                if faction:
                    await self._post_to_channel(
                        self._get_named_channel(f"{faction.lower()}_orders"),
                        f"**{char.get('character_name', 'Unknown')}** could not carry "
                        f"out {summary}: they are {problem}.",
                    )

        # 3.6 Clear stale leader_id for characters who won't be with their army this turn.
        _stale_leader_updates = _clear_stale_leaders(state.roster, state.armies)
        if _stale_leader_updates:
            from bot.services.queries import armies as _army_queries

            await _army_queries.update_armies_bulk(self.bot.db, _stale_leader_updates)

        # 4. Group characters by mission type
        by_mission: dict[str, list[dict]] = {}
        for character in state.roster:
            mission = character.get("mission", "")
            if mission:
                by_mission.setdefault(mission, []).append(character)

        # 5. Resolve each mission type in order
        for mission_type in mission_order():
            characters = by_mission.get(mission_type, [])
            if not characters:
                continue

            logger.info(
                "resolution: resolving %d character(s) with mission %r",
                len(characters),
                mission_type,
            )

            resolver_fn = _RESOLVER_REGISTRY.get(mission_type)
            if own_order := game().custom_orders.get(mission_type):
                resolver_fn = partial(_cus.resolve_custom, order=own_order)
            if resolver_fn is None:
                logger.warning("resolution: no resolver for mission %r", mission_type)
                continue

            updates, messages = await resolver_fn(self, characters, state)

            if updates:
                from bot.services.queries import characters as char_queries

                await char_queries.update_characters_bulk(self.bot.db, updates)

            for msg in messages:
                await self._post_resolution_message(msg)

        # 5b. Passive Development levy bonus (runs every turn regardless of active missions)
        await self._apply_passive_development_levies(state)

        # 5c. Passive Court income (runs every turn regardless of active missions)
        await self._apply_passive_court_mon(state)

        # 5c-2. Per-turn Mon, Knowledge and Reputation from tech and buildings
        await self._apply_passive_yields(state)

        # 5d. Passive Firearm Maker gun production (runs every turn)
        await self._apply_passive_firearm_maker_guns(state)

        # 5e. Per-turn reputation passives
        # Use a fresh alliance fetch so alliances broken this turn are excluded from
        # the long-standing bonus. The pre-diplo relations snapshot is still used for
        # the war_clans check so clans that declared war this turn get peace-streak
        # credit for the turn they were still at peace.
        from bot.services.queries import clans as _post_clan_queries

        post_diplo_alliances = await _post_clan_queries.get_all_alliances_with_turn(
            self.bot.db
        )
        await _apply_reputation_passives(
            self, state, post_diplo_alliances, pre_diplo_relations
        )

        # 6. Post-resolution consequence checks
        logger.info("resolution: running post-resolution checks")
        self._surprise_attack_applied: set = set()
        await self._post_resolution_checks()

        # 6b onward: letters, state setters, regen + turn advancement, cleanup,
        # reports, tech prompts. Shared with /resolve-finish.
        await self._run_resolution_tail(state_cog, run_syncs=False)

        logger.info("resolution: complete")
        self._army_previous_locations = {}
        self._army_crossing_origins = {}
        self._assaulting_armies = set()
        self._siege_weapon_orders = {}
        self._drilled_armies = set()

    async def _run_resolution_tail(self, state_cog, *, run_syncs: bool) -> None:
        """Run everything from step 6b onward: letters, post-resolution state
        setters, stockpile regen + turn advancement, zero-unit army cleanup,
        clan reports, tech prompts, fortress-flag cleanup.

        Shared by ``run_resolution`` (``run_syncs=False`` — ``_post_resolution_checks``
        already ran the syncs) and ``/resolve-finish`` (``run_syncs=True`` — the
        aborted run never reached them). Every step here is idempotent.
        """
        if run_syncs:
            state = await self._fetch_game_state()
            await self._run_post_resolution_syncs(state)

        # 6b. Dispatch pending letters
        logger.info("resolution: dispatching pending letters")
        from bot.cogs.letters import send_letters

        await send_letters(self.bot)

        # 7. Post-resolution state
        logger.info("resolution: running post-resolution state setters")
        if state_cog:
            await state_cog.run_all_setters()

        # 8. Regen stockpiles, apply end-of-turn bonuses, advance turn counter.
        # This is the point of no return: it has no per-turn guard, so anything
        # AFTER it that could raise on a Discord hiccup must be isolated —
        # otherwise a retry of /resolve-finish would advance the turn twice.
        logger.info("resolution: running regen and turn advancement")
        state = await self._fetch_game_state()
        await self._regen_and_move_time_forward(state)

        # delete armies with zero units
        logger.info("delete zero unit armies")
        state = await self._fetch_game_state()
        await self._delete_zero_unit_armies(state)

        # 10. Post end-of-turn clan reports
        logger.info("resolution: posting clan reports")
        state = await self._fetch_game_state()
        await self._safe_discord_sync("clan_reports", self._post_clan_reports(state))

        # 9. Tech tree selection — prompt clans with unspent tech points
        logger.info("resolution: checking for pending tech selections")
        tech_cog = self.bot.cogs.get("TechSelectionCog")
        if tech_cog:
            await self._safe_discord_sync("tech_check", tech_cog.check_and_prompt_all())
        else:
            logger.warning(
                "resolution: TechSelectionCog not loaded, skipping tech check"
            )

        await self._clear_fortress_no_retreat_flags(state)

    async def _fetch_game_state(self) -> GameState:
        """Load all relevant DB data in parallel."""
        from bot.services.queries import (
            characters,
            provinces,
            armies,
            clans,
            knowledge,
            reference,
            game_state as gs_queries,
            diplomacy as diplo_queries,
        )

        (
            roster,
            all_provinces,
            connections,
            all_armies,
            all_clans,
            all_knowledge,
            buildings,
            fortress,
            gs,
            clan_relations,
        ) = await asyncio.gather(
            characters.get_all_characters(self.bot.db),
            provinces.get_all_provinces(self.bot.db),
            provinces.get_all_connections(self.bot.db),
            armies.get_all_armies(self.bot.db),
            clans.get_all_clans(self.bot.db),
            knowledge.get_all_knowledge(self.bot.db),
            reference.get_all_building_types(self.bot.db),
            provinces.get_all_fortress_status(self.bot.db),
            gs_queries.get_game_state(self.bot.db),
            diplo_queries.get_all_relations(self.bot.db),
        )
        # Build diplo_grid from allied + defensive_pact rows in wide format
        # Both states allow mutual movement and shared battle sides; cascade logic uses clan_relations directly
        all_allied_and_pacts = await clans.get_all_allied_and_pacts(self.bot.db)
        clan_names = [c["clan_name"] for c in all_clans]
        diplo_grid = []
        for clan_name in clan_names:
            row = {"Clan": clan_name}
            for a in all_allied_and_pacts:
                if a["clan"] == clan_name:
                    row[a["target"]] = "A"
                elif a["target"] == clan_name:
                    row[a["clan"]] = "A"
            diplo_grid.append(row)

        return GameState(
            roster=roster,
            provinces=all_provinces,
            province_connections=connections,
            armies=all_armies,
            clans=all_clans,
            knowledge=all_knowledge,
            buildings=buildings,
            fortress_status=fortress,
            diplo_grid=diplo_grid,
            current_turn=gs["current_turn"] if gs else 1,
            current_year=gs["current_year"] if gs else game().start_year,
            shogun_clan=_shogun_clan(gs),
            clan_relations=clan_relations,
        )

    # ------------------------------------------------------------------
    # Channel helpers
    # ------------------------------------------------------------------

    def _get_named_channel(self, name: str) -> discord.TextChannel | None:
        """Look up a Discord channel by config key name.

        Config keys are read from self.bot.config.channels (a dict), e.g.:
            channels:
              resolution: <snowflake>
              announcements: <snowflake>

        Returns None and logs a warning if the key is missing or the channel
        is not in the bot's cache.
        """
        channels_cfg = self.bot.config.channels
        channel_id = channels_cfg.get(name)
        if not channel_id:
            logger.warning("resolution: no channel configured for key %r", name)
            return None
        channel = self.bot.get_channel(int(channel_id))
        if channel is None:
            logger.warning(
                "resolution: channel %r (id=%s) not found in cache", name, channel_id
            )
        return channel

    async def _post_to_channel(
        self, channel: discord.TextChannel | None, content: str
    ) -> None:
        """Send content to a channel if it is not None.

        Content over Discord's 2000-character limit is split on line breaks into
        several messages (a single over-long line is hard-cut), so a long report
        cannot fail with 400 Invalid Form Body.
        """
        if not channel:
            return
        if len(content) <= 2000:
            await channel.send(content)
            return
        lines: list[str] = []
        for line in content.split("\n"):
            while len(line) > 1900:
                lines.append(line[:1900])
                line = line[1900:]
            lines.append(line)
        for chunk in _chunk_report(lines):
            await channel.send(chunk)

    async def _post_resolution_message(self, content: str) -> None:
        """Post a message to the resolution channel (convenience wrapper)."""
        await self._post_to_channel(self._get_named_channel("resolution"), content)

    # ------------------------------------------------------------------
    # Log helpers
    # ------------------------------------------------------------------

    async def _append_mission_log(self, character: dict, state: GameState) -> None:
        """Append a row to the mission_log for a resolved character.

        Call this before _movement_update clears the character's mission fields.
        """
        from bot.services.queries import logs

        await logs.append_mission_log(
            self.bot.db,
            discord_id=character.get("discord_id", ""),
            character_name=character.get("character_name", ""),
            faction=character.get("faction", ""),
            location=character.get("location", ""),
            mission=character.get("mission", ""),
            title=character.get("title", ""),
            order_meta=character.get("order_meta", ""),
            year=state.current_year,
            turn=state.current_turn,
        )

    async def _append_character_log(
        self,
        character: dict,
        state: GameState,
        *,
        authority_delta: int = 0,
        mon_earned: int = 0,
        buildings_built: int = 0,
        knowledge_gained: int = 0,
        units_killed: int = 0,
        battles_won: int = 0,
        units_lost: int = 0,
        battles_lost: int = 0,
    ) -> None:
        """Append a stat row to the character_log for a resolved mission.

        Pass only the stats relevant to the mission; the rest default to 0.
        """
        from bot.services.queries import logs

        await logs.append_character_log(
            self.bot.db,
            discord_id=character.get("discord_id", ""),
            character_name=character.get("character_name", ""),
            year=state.current_year,
            turn=state.current_turn,
            authority=character.get("authority", 0),
            authority_delta=authority_delta,
            mon_earned=mon_earned,
            buildings_built=buildings_built,
            knowledge_gained=knowledge_gained,
            units_killed=units_killed,
            battles_won=battles_won,
            units_lost=units_lost,
            battles_lost=battles_lost,
        )

    async def _append_clan_log(
        self, state: GameState, murder_counts: dict[str, int]
    ) -> None:
        """Snapshot per-clan stats and append rows to the clan_log table."""
        from bot.services.queries import logs, letters as letter_queries

        # Fetch all pending letters for sent/received counts (pending = this turn's letters)
        all_letters = await letter_queries.get_pending_letters(self.bot.db)

        for clan_row in state.clans:
            faction = clan_row.get("clan_name", "")
            if not faction:
                continue

            mon = int(clan_row.get("treasury_mon") or 0)
            province_count = sum(
                1 for p in state.provinces if p.get("province_owner") == faction
            )
            clan_armies = [a for a in state.armies if a.get("clan") == faction]
            army_count = len(clan_armies)
            unit_count = sum(game().unit_total(a, game().units) for a in clan_armies)
            k_row = next((k for k in state.knowledge if k.get("clan") == faction), None)
            knowledge_total = int((k_row or {}).get("knowledge") or 0)
            letters_sent = sum(
                1 for l in all_letters if l.get("sender_clan") == faction
            )
            letters_received = sum(
                1 for l in all_letters if l.get("recipient_clan") == faction
            )
            guns = int(clan_row.get("gun_stockpile") or 0)
            murders = murder_counts.get(faction, 0)

            await logs.append_clan_log(
                self.bot.db,
                clan=faction,
                year=state.current_year,
                turn=state.current_turn,
                mon=mon,
                provinces=province_count,
                armies=army_count,
                units=unit_count,
                knowledge=knowledge_total,
                battles=0,
                kills=0,
                letters_sent=letters_sent,
                letters_received=letters_received,
                guns=guns,
                murders=murders,
            )

    async def _post_clan_reports(self, state: GameState) -> None:
        """Post end-of-turn holdings and army intelligence to each clan's orders channel."""
        for clan_row in state.clans:
            faction = clan_row.get("clan_name", "")
            if not faction:
                continue

            orders_channel = self._get_named_channel(f"{faction.lower()}_orders")
            if not orders_channel:
                continue

            # --- Province holdings ---
            owned_provinces = [
                p for p in state.provinces if p.get("province_owner") == faction
            ]
            controlled_provinces = [
                p
                for p in state.provinces
                if p.get("controlled_by") == faction
                and p.get("province_owner") != faction
            ]
            if owned_provinces or controlled_provinces:
                lines = [
                    f"**{faction} Province Holdings (Beginning of Turn {state.current_turn} {state.current_year}):**"
                ]
                for prov in sorted(
                    owned_provinces, key=lambda p: p.get("province_name", "")
                ):
                    pname = prov.get("province_name", "?")
                    tax = int(prov.get("tax_stockpile_current") or 0)
                    tax_cap = int(prov.get("tax_stockpile_cap") or 0)
                    mp = int(prov.get("manpower_stockpile_current") or 0)
                    mp_cap = int(prov.get("manpower_stockpile_cap") or 0)
                    controlled = prov.get("controlled_by", "")
                    ctrl_note = (
                        f" (Controlled by: {controlled})"
                        if controlled and controlled != faction
                        else ""
                    )
                    lines.append(
                        f"  **{pname}**{ctrl_note} — Tax: {tax}/{tax_cap}, Manpower: {mp}/{mp_cap}"
                    )
                for prov in sorted(
                    controlled_provinces, key=lambda p: p.get("province_name", "")
                ):
                    pname = prov.get("province_name", "?")
                    tax = int(prov.get("tax_stockpile_current") or 0)
                    tax_cap = int(prov.get("tax_stockpile_cap") or 0)
                    mp = int(prov.get("manpower_stockpile_current") or 0)
                    mp_cap = int(prov.get("manpower_stockpile_cap") or 0)
                    owner = prov.get("province_owner", "?")
                    lines.append(
                        f"  **{pname}** (Controlled, owned by {owner}) — Tax: {tax}/{tax_cap}, Manpower: {mp}/{mp_cap}"
                    )
                await self._post_to_channel(orders_channel, "\n".join(lines))

            # --- Army intelligence ---
            # Own armies
            own_armies = [a for a in state.armies if a.get("clan") == faction]

            # Owned province names for proximity check
            owned_province_names = {p.get("province_name", "") for p in owned_provinces}

            # Provinces within sight of owned territory
            visible_provinces: set[str] = set(owned_province_names)
            frontier = set(owned_province_names)
            clan_know = next(
                (k for k in state.knowledge if k.get("clan") == faction), None
            )
            for _ in range(game().vision_range(clan_know)):
                next_frontier: set[str] = set()
                for pname in frontier:
                    for edge in state.province_connections:
                        a, b = edge.get("province_a", ""), edge.get("province_b", "")
                        if a == pname and b:
                            next_frontier.add(b)
                        elif b == pname and a:
                            next_frontier.add(a)
                next_frontier -= visible_provinces
                visible_provinces |= next_frontier
                frontier = next_frontier

            # Foreign armies in visible provinces
            foreign_visible = [
                a
                for a in state.armies
                if a.get("clan") != faction
                and (a.get("location", "") or "") in visible_provinces
                and game().unit_total(a, game().units) > 0
            ]

            army_lines = [
                f"**{faction} Army Intelligence (Beginning of Turn {state.current_turn} {state.current_year}):**"
            ]
            if own_armies:
                army_lines.append("Own armies:")
                for army in own_armies:
                    loc = army.get("location", "?")
                    aname = army.get("army_name", "?")
                    units = game().unit_list(army) or "No units"
                    army_lines.append(f"  **{aname}** at **{loc}**: {units}")
            if foreign_visible:
                army_lines.append(
                    f"Spotted foreign armies ({vision_text(clan_know)} of your territory):"
                )
                prov_clan_totals: dict[str, dict[str, int]] = {}
                for army in foreign_visible:
                    loc = army.get("location", "") or "Unknown"
                    clan = army.get("clan", "Unknown")
                    total = game().unit_total(army, game().units)
                    prov_clan_totals.setdefault(loc, {})
                    prov_clan_totals[loc][clan] = (
                        prov_clan_totals[loc].get(clan, 0) + total
                    )
                for loc in sorted(prov_clan_totals):
                    for clan, total in sorted(prov_clan_totals[loc].items()):
                        army_lines.append(f"  **{loc}** — {clan}: {total} units")
            if own_armies or foreign_visible:
                await self._post_to_channel(orders_channel, "\n".join(army_lines))

    # ------------------------------------------------------------------
    # Queue processors
    # ------------------------------------------------------------------

    async def _sweep_expired_war_opportunities(self) -> None:
        """Auto-break any pending_war_opportunities row past its expires_turn."""
        from bot.services.queries import diplomacy as diplo_queries
        from bot.services.queries import game_state as gs_queries

        gs = await gs_queries.get_game_state(self.bot.db)
        current_turn = int(gs.get("current_turn") or 1) if gs else 1
        current_year = (
            int(gs.get("current_year") or game().start_year)
            if gs
            else game().start_year
        )
        current_abs_turn = _absolute_turn(current_year, current_turn)
        world_decs = self._get_named_channel("world_decs")

        all_relations_final = await diplo_queries.get_all_relations(self.bot.db)
        for opp in await diplo_queries.get_all_war_opportunities(self.bot.db):
            if int(opp.get("expires_turn") or 0) > current_abs_turn:
                continue
            opp_clan = opp.get("clan", "")
            ally_clan = opp.get("ally_clan", "")
            enemy_clan = opp.get("enemy_clan", "")
            already_at_war = any(
                r.get("state") == "at_war"
                and {r.get("clan_a"), r.get("clan_b")} == {opp_clan, enemy_clan}
                for r in all_relations_final
            )
            if already_at_war:
                # opp_clan already fulfilled the obligation this opportunity
                # represented (e.g. it went to war with enemy_clan through some
                # other route) — clear it silently, no alliance break/penalty.
                await diplo_queries.delete_war_opportunities(
                    self.bot.db, opp_clan, [ally_clan]
                )
                continue
            bond_rel = next(
                (
                    r
                    for r in all_relations_final
                    if r.get("state") in ("allied", "defensive_pact")
                    and {r.get("clan_a"), r.get("clan_b")} == {opp_clan, ally_clan}
                ),
                None,
            )
            if bond_rel:
                bond_label = (
                    "alliance"
                    if bond_rel.get("state") == "allied"
                    else "defensive pact"
                )
                established = int(bond_rel.get("established_turn") or 0)
                if (current_abs_turn - established) >= game().turns_per_year:
                    await _update_rep_notify(
                        self,
                        opp_clan,
                        game().rep("ignore_bond"),
                        reason=f"Did not honor {bond_label} with {ally_clan} in {enemy_clan}'s war",
                    )
                await diplo_queries.delete_relation(self.bot.db, opp_clan, ally_clan)
                await self._post_to_channel(
                    world_decs,
                    f"**{opp_clan}**'s {bond_label} with **{ally_clan}** has been "
                    f"broken — they did not honor it in **{enemy_clan}**'s war.",
                )
            await diplo_queries.delete_war_opportunities(
                self.bot.db, opp_clan, [ally_clan]
            )

    async def _process_diplo_queue(self) -> None:
        """Process all pending diplo queue entries and clear them."""
        from bot.services.queries import (
            clans as clan_queries,
            diplomacy as diplo_queries,
            provinces as prov_queries,
        )
        from bot.services.queries import game_state as gs_queries
        from bot.services.queries import logs as log_queries

        self._war_declared_pending_rep: dict[tuple[str, str], dict] = {}
        self._opportunity_exempt_pairs: set[tuple[str, str]] = set()
        # (faction, target) for clans that declared back on a clan that had already
        # declared on them this pass; clan_relations.declared_by only keeps the first.
        self._mutual_war_declarers: set[tuple[str, str]] = set()

        queue_entries = await clan_queries.get_diplo_queue(self.bot.db)
        if not queue_entries:
            await ResolversCog._sweep_expired_war_opportunities(self)
            return

        _DIPLO_ORDER = {
            "propose_alliance": 0,
            "propose_defensive_pact": 0,
            "break_alliance": 1,
            "downgrade_alliance": 1,
            "declare_peace": 2,
            "declare_war": 3,
        }
        queue_entries = sorted(
            queue_entries,
            key=lambda e: _DIPLO_ORDER.get(e.get("action_type", ""), 99),
        )

        world_decs = self._get_named_channel("world_decs")
        gs = await gs_queries.get_game_state(self.bot.db)
        current_turn = int(gs.get("current_turn") or 1) if gs else 1
        current_year = (
            int(gs.get("current_year") or game().start_year)
            if gs
            else game().start_year
        )
        current_abs_turn = _absolute_turn(current_year, current_turn)

        def _partners(clan: str, state: str) -> set[str]:
            result = set()
            for r in all_relations:
                if r["state"] == state:
                    if r["clan_a"] == clan:
                        result.add(r["clan_b"])
                    elif r["clan_b"] == clan:
                        result.add(r["clan_a"])
            return result

        def _already_at_war(clan_x: str, clan_y: str) -> bool:
            return any(
                r.get("state") == "at_war"
                and {r.get("clan_a"), r.get("clan_b")} == {clan_x, clan_y}
                for r in all_relations
            )

        _processed_pairs: set = set()
        _wars_declared_this_pass: set[frozenset] = set()
        all_relations: list[dict] = []

        for entry in queue_entries:
            all_relations = await diplo_queries.get_all_relations(self.bot.db)
            faction = entry.get("clan", "").strip()
            target = entry.get("target", "").strip()

            if not faction or not target:
                continue

            action_type = entry.get("action_type", "") or ""
            action_meta = entry.get("action_meta", "") or ""

            if action_type == "declare_war":
                war_pair = frozenset({faction, target})
                already_at_war = any(
                    r.get("state") == "at_war"
                    and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                    for r in all_relations
                )
                mutual_this_pass = war_pair in _wars_declared_this_pass
                if already_at_war or mutual_this_pass:
                    if mutual_this_pass:
                        # Target declared war on us earlier in this same pass; apply
                        # faction's penalties and stamp. Cascade already ran from target's side.
                        self._mutual_war_declarers.add((faction, target))
                        existing_alliance_snap = next(
                            (
                                r
                                for r in all_relations
                                if r.get("state") == "allied"
                                and {r.get("clan_a"), r.get("clan_b")}
                                == {faction, target}
                            ),
                            None,
                        )
                        if existing_alliance_snap:
                            est_t = int(
                                existing_alliance_snap.get("established_turn") or 0
                            )
                            if (current_abs_turn - est_t) >= game().turns_per_year:
                                await _update_rep_notify(
                                    self,
                                    faction,
                                    game().rep("break_alliance"),
                                    reason=f"Broke long-standing alliance with {target} to declare war",
                                )
                        opportunities_mut = (
                            await diplo_queries.get_war_opportunities_for_clan(
                                self.bot.db, faction
                            )
                        )
                        if any(
                            o.get("enemy_clan") == target for o in opportunities_mut
                        ):
                            self._opportunity_exempt_pairs.add((faction, target))
                            await diplo_queries.delete_war_opportunities(
                                self.bot.db, faction, [target]
                            )
                        else:
                            target_clan_row_mut = await clan_queries.get_clan(
                                self.bot.db, target
                            )
                            target_rep_mut = int(
                                (target_clan_row_mut or {}).get("reputation_score") or 0
                            )
                            war_rep_penalty_mut = _war_rep_penalty(target_rep_mut)
                            if war_rep_penalty_mut:
                                self._war_declared_pending_rep[(faction, target)] = {
                                    "rate": war_rep_penalty_mut,
                                    "count": 0,
                                }
                        await self._post_to_channel(
                            world_decs,
                            f"**{faction}** also declared **WAR** on **{target}**!",
                        )
                        await log_queries.append_diplo_log(
                            self.bot.db,
                            turn=current_turn,
                            year=current_year,
                            clan=faction,
                            target=target,
                            action_type="declare_war",
                            event="applied",
                        )
                    continue

                _gs_shogun_clan = _shogun_clan(gs)

                # If faction was allied with target, breaking that alliance is on faction.
                existing_alliance = next(
                    (
                        r
                        for r in all_relations
                        if r.get("state") == "allied"
                        and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                    ),
                    None,
                )
                if existing_alliance:
                    est_alliance_turn = int(
                        existing_alliance.get("established_turn") or 0
                    )
                    if (current_abs_turn - est_alliance_turn) >= game().turns_per_year:
                        await _update_rep_notify(
                            self,
                            faction,
                            game().rep("break_alliance"),
                            reason=f"Broke long-standing alliance with {target} to declare war",
                        )
                    await self._post_to_channel(
                        world_decs,
                        f"**{faction}** has broken their alliance with **{target}**.",
                    )
                await diplo_queries.set_relation(
                    self.bot.db,
                    faction,
                    target,
                    "at_war",
                    established_turn=current_abs_turn,
                    declared_by=faction,
                )
                opportunities = await diplo_queries.get_war_opportunities_for_clan(
                    self.bot.db, faction
                )
                opportunity_exercised = any(
                    o.get("enemy_clan") == target for o in opportunities
                )

                async def _create_opportunity(clan, ally_clan, enemy_clan, bond_type):
                    await diplo_queries.create_war_opportunity(
                        self.bot.db,
                        clan,
                        ally_clan,
                        enemy_clan,
                        bond_type,
                        created_turn=current_abs_turn,
                        expires_turn=current_abs_turn
                        + game().diplomacy["war_opportunity_turns"],
                    )
                    bond_label = (
                        "alliance" if bond_type == "allied" else "defensive pact"
                    )
                    cost = game().rep("ignore_bond")
                    penalty = (
                        f", which is **{signed(cost)} Reputation** if it has stood "
                        "for a year"
                        if cost
                        else ""
                    )
                    await self._post_to_channel(
                        self._get_named_channel(f"{clan.lower()}_orders"),
                        f"**{ally_clan}** is now at war with **{enemy_clan}**. "
                        f"Because of your {bond_label} with them, you may declare "
                        f"war on **{enemy_clan}** {opportunity_deadline()}"
                        f"{no_rep_cost()}. If you don't, your "
                        f"{bond_label} with **{ally_clan}** will automatically "
                        f"end{penalty}.",
                    )

                if opportunity_exercised:
                    self._opportunity_exempt_pairs.add((faction, target))
                    await diplo_queries.delete_war_opportunities(
                        self.bot.db, faction, [target]
                    )
                else:
                    target_clan_row = await clan_queries.get_clan(self.bot.db, target)
                    target_rep = int(
                        (target_clan_row or {}).get("reputation_score") or 0
                    )
                    war_rep_penalty = _war_rep_penalty(target_rep)
                    if war_rep_penalty:
                        self._war_declared_pending_rep[(faction, target)] = {
                            "rate": war_rep_penalty,
                            "count": 0,
                        }
                await self._post_to_channel(
                    world_decs, f"**{faction}** has declared **WAR** on **{target}**!"
                )
                await log_queries.append_diplo_log(
                    self.bot.db,
                    turn=current_turn,
                    year=current_year,
                    clan=faction,
                    target=target,
                    action_type="declare_war",
                    event="applied",
                )

                if not opportunity_exercised:
                    # A clan already at war with the enemy has already fulfilled
                    # the obligation an alliance/pact would otherwise impose —
                    # skip the opportunity (and the alliance-break threat) for them.
                    side_a = _partners(faction, "allied") - {target}
                    side_a = {c for c in side_a if not _already_at_war(c, target)}
                    side_b_allies = _partners(target, "allied") - {faction}
                    side_b_allies = {
                        c for c in side_b_allies if not _already_at_war(c, faction)
                    }
                    side_b_pacts = _partners(target, "defensive_pact") - {faction}
                    side_b_pacts = {
                        c for c in side_b_pacts if not _already_at_war(c, faction)
                    }

                    for clan in side_a:
                        await _create_opportunity(clan, faction, target, "allied")
                    for clan in side_b_allies:
                        await _create_opportunity(clan, target, faction, "allied")
                    for clan in side_b_pacts:
                        await _create_opportunity(
                            clan, target, faction, "defensive_pact"
                        )
                elif _gs_shogun_clan and target == _gs_shogun_clan:
                    # The Shogun struck first — the clan actually attacked gets
                    # the immediate opportunity (granted at aggression time by
                    # _create_shogun_aggression_opportunity). Now that the victim
                    # has declared war back, cascade to BOTH sides' allies: the
                    # victim's allies may join against the Shogun, and the
                    # Shogun's allies may honour their bond and join against the
                    # victim. The defender-side cascade is essential — without it
                    # a clan allied to both belligerents (e.g. a Shogun ally that
                    # also holds a pact with the aggressor) could never choose a
                    # side, and its bond would silently bridge the two war camps.
                    for clan in _partners(faction, "allied") - {target}:
                        if _already_at_war(clan, target):
                            continue
                        await _create_opportunity(clan, faction, target, "allied")
                    for clan in _partners(faction, "defensive_pact") - {target}:
                        if _already_at_war(clan, target):
                            continue
                        await _create_opportunity(
                            clan, faction, target, "defensive_pact"
                        )
                    for clan in _partners(target, "allied") - {faction}:
                        if _already_at_war(clan, faction):
                            continue
                        await _create_opportunity(clan, target, faction, "allied")
                    for clan in _partners(target, "defensive_pact") - {faction}:
                        if _already_at_war(clan, faction):
                            continue
                        await _create_opportunity(
                            clan, target, faction, "defensive_pact"
                        )

                _wars_declared_this_pass.add(war_pair)
                continue

            if action_type == "propose_alliance":
                pair = frozenset({faction, target})
                if pair in _processed_pairs:
                    continue
                mirror = next(
                    (
                        e
                        for e in queue_entries
                        if e.get("action_type") == "propose_alliance"
                        and e.get("clan") == target
                        and e.get("target") == faction
                    ),
                    None,
                )
                if mirror:
                    _processed_pairs.add(pair)
                    await diplo_queries.set_relation(
                        self.bot.db,
                        faction,
                        target,
                        "allied",
                        established_turn=current_abs_turn,
                    )
                    await self._post_to_channel(
                        world_decs,
                        f"**{faction}** and **{target}** have formed an **alliance**.",
                    )
                    await log_queries.append_diplo_log(
                        self.bot.db,
                        turn=current_turn,
                        year=current_year,
                        clan=faction,
                        target=target,
                        action_type="propose_alliance",
                        event="accepted",
                    )
                    # Allying the Shogun clears any pending opportunity against them.
                    shogun_clan = _shogun_clan(gs)
                    if shogun_clan:
                        for allied_clan, allied_target in [
                            (faction, target),
                            (target, faction),
                        ]:
                            if allied_target == shogun_clan:
                                await diplo_queries.delete_war_opportunities(
                                    self.bot.db, allied_clan, [shogun_clan]
                                )
                continue

            if action_type == "propose_defensive_pact":
                pair = frozenset({faction, target})
                if pair in _processed_pairs:
                    continue
                mirror = next(
                    (
                        e
                        for e in queue_entries
                        if e.get("action_type") == "propose_defensive_pact"
                        and e.get("clan") == target
                        and e.get("target") == faction
                    ),
                    None,
                )
                if mirror:
                    _processed_pairs.add(pair)
                    await diplo_queries.set_relation(
                        self.bot.db,
                        faction,
                        target,
                        "defensive_pact",
                        established_turn=current_abs_turn,
                    )
                    await self._post_to_channel(
                        world_decs,
                        f"**{faction}** and **{target}** have established a **defensive pact**.",
                    )
                    await log_queries.append_diplo_log(
                        self.bot.db,
                        turn=current_turn,
                        year=current_year,
                        clan=faction,
                        target=target,
                        action_type="propose_defensive_pact",
                        event="accepted",
                    )
                continue

            if action_type == "break_alliance":
                pair = frozenset({faction, target})
                if pair in _processed_pairs:
                    continue
                rel_row = next(
                    (
                        r
                        for r in all_relations
                        if r.get("state") in ("allied", "defensive_pact")
                        and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                    ),
                    None,
                )
                if not rel_row:
                    await self._post_to_channel(
                        self._get_named_channel(f"{faction.lower()}_orders"),
                        f"Cannot break alliance with **{target}** — no alliance exists.",
                    )
                    continue
                _processed_pairs.add(pair)
                mirror = next(
                    (
                        e
                        for e in queue_entries
                        if e.get("action_type") == "break_alliance"
                        and e.get("clan") == target
                        and e.get("target") == faction
                    ),
                    None,
                )
                # Breaking a long-standing bond alone costs reputation
                established_turn_val = int(rel_row.get("established_turn") or 0)
                if (
                    not mirror
                    and (current_abs_turn - established_turn_val)
                    >= game().turns_per_year
                ):
                    await _update_rep_notify(
                        self,
                        faction,
                        game().rep("break_alliance"),
                        reason=f"Unilaterally broke long-standing alliance with {target}",
                    )
                await diplo_queries.delete_relation(self.bot.db, faction, target)
                await self._post_to_channel(
                    world_decs,
                    f"**{faction}** has broken their alliance with **{target}**.",
                )
                await log_queries.append_diplo_log(
                    self.bot.db,
                    turn=current_turn,
                    year=current_year,
                    clan=faction,
                    target=target,
                    action_type="break_alliance",
                    event="applied",
                )
                continue

            if action_type == "downgrade_alliance":
                pair = frozenset({faction, target})
                if pair in _processed_pairs:
                    continue
                rel_row = next(
                    (
                        r
                        for r in all_relations
                        if r.get("state") == "allied"
                        and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                    ),
                    None,
                )
                if not rel_row:
                    existing = next(
                        (
                            r
                            for r in all_relations
                            if r.get("state") == "defensive_pact"
                            and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                        ),
                        None,
                    )
                    if existing:
                        await self._post_to_channel(
                            self._get_named_channel(f"{faction.lower()}_orders"),
                            f"Cannot downgrade alliance with **{target}** — already a defensive pact, not a full alliance.",
                        )
                    else:
                        await self._post_to_channel(
                            self._get_named_channel(f"{faction.lower()}_orders"),
                            f"Cannot downgrade alliance with **{target}** — no alliance exists.",
                        )
                    continue
                _processed_pairs.add(pair)
                established_turn_val = int(rel_row.get("established_turn") or 0)
                if (current_abs_turn - established_turn_val) >= game().turns_per_year:
                    await _update_rep_notify(
                        self,
                        faction,
                        game().rep("downgrade_alliance"),
                        reason=f"Unilaterally downgraded long-standing alliance with {target}",
                    )
                await diplo_queries.set_relation(
                    self.bot.db,
                    faction,
                    target,
                    "defensive_pact",
                    established_turn=current_abs_turn,
                )
                await self._post_to_channel(
                    world_decs,
                    f"**{faction}** has downgraded their alliance with **{target}** to a defensive pact.",
                )
                await log_queries.append_diplo_log(
                    self.bot.db,
                    turn=current_turn,
                    year=current_year,
                    clan=faction,
                    target=target,
                    action_type="downgrade_alliance",
                    event="applied",
                )
                continue

            if action_type == "declare_peace":
                pair = frozenset({faction, target})
                if pair in _processed_pairs:
                    continue
                mirror = next(
                    (
                        e
                        for e in queue_entries
                        if e.get("action_type") == "declare_peace"
                        and e.get("clan") == target
                        and e.get("target") == faction
                    ),
                    None,
                )
                if mirror:
                    at_war = any(
                        r.get("state") == "at_war"
                        and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                        for r in all_relations
                    )
                    if not at_war:
                        _processed_pairs.add(pair)
                        continue
                    _processed_pairs.add(pair)
                    await diplo_queries.delete_relation(self.bot.db, faction, target)
                    await log_queries.append_diplo_log(
                        self.bot.db,
                        turn=current_turn,
                        year=current_year,
                        clan=faction,
                        target=target,
                        action_type="declare_peace",
                        event="accepted",
                    )

                    # Find war_rel for duration check and Defender's Honour
                    war_rel = next(
                        (
                            r
                            for r in all_relations
                            if r.get("state") == "at_war"
                            and {r.get("clan_a"), r.get("clan_b")} == {faction, target}
                        ),
                        None,
                    )
                    war_start = int((war_rel or {}).get("established_turn") or 0)
                    war_duration = current_abs_turn - war_start
                    combats_fought = int((war_rel or {}).get("combats_fought") or 0)
                    min_turns = game().diplomacy["peace_min_turns"]
                    min_battles = game().diplomacy["peace_min_battles"]
                    meets_bonus_requirements = (
                        war_duration >= min_turns and combats_fought >= min_battles
                    )
                    honour = game().rep("peace_of_honour")
                    defence = game().rep("defenders_honour")

                    await self._post_to_channel(
                        world_decs,
                        f"**{faction}** and **{target}** have declared **peace**.",
                    )

                    if not (honour or defence):
                        continue
                    if not meets_bonus_requirements:
                        await self._post_to_channel(
                            world_decs,
                            f"The war lasted {war_duration} turn(s) with {combats_fought} combat(s) — no peace bonus is awarded (requires {min_turns}+ turns and {min_battles}+ battles).",
                        )
                    else:
                        # Peace of Honour: both clans, for an honourable war
                        for clan, other in ((faction, target), (target, faction)):
                            await _update_rep_notify(
                                self,
                                clan,
                                honour,
                                reason=f"Peace of Honour with {other}",
                            )
                        if honour:
                            await self._post_to_channel(
                                world_decs,
                                f"**{faction}** and **{target}** each receive a **Peace of Honour** bonus ({signed(honour)} Reputation).",
                            )

                        # Defender's Honour: on top, for the clan that did NOT start the war
                        if war_rel and defence:
                            declared_by = war_rel.get("declared_by")
                            faction_declared = declared_by == faction
                            target_declared = declared_by == target
                            if faction_declared and not target_declared:
                                await _update_rep_notify(
                                    self,
                                    target,
                                    defence,
                                    reason=f"Defender's Honour (defended against {faction})",
                                )
                                await self._post_to_channel(
                                    world_decs,
                                    f"**{target}** receives a **Defender's Honour** bonus ({signed(defence)} Reputation).",
                                )
                            elif target_declared and not faction_declared:
                                await _update_rep_notify(
                                    self,
                                    faction,
                                    defence,
                                    reason=f"Defender's Honour (defended against {target})",
                                )
                                await self._post_to_channel(
                                    world_decs,
                                    f"**{faction}** receives a **Defender's Honour** bonus ({signed(defence)} Reputation).",
                                )
                continue

            if action_type == "transfer_province":
                province_name = (
                    action_meta or entry.get("change", "")[len("Transfer: ") :]
                )
                pair_key = (frozenset({faction, target}), province_name)
                if pair_key in _processed_pairs:
                    continue
                mirror = next(
                    (
                        e
                        for e in queue_entries
                        if e.get("action_type") == "transfer_province"
                        and e.get("clan") == target
                        and e.get("target") == faction
                        and (
                            e.get("action_meta")
                            or e.get("change", "")[len("Transfer: ") :]
                        )
                        == province_name
                    ),
                    None,
                )
                if not mirror:
                    msg = (
                        f"**{faction}**'s transfer of **{province_name}** with **{target}** was not completed "
                        f"— **{target}** did not submit a matching order."
                    )
                    await self._post_to_channel(
                        self._get_named_channel(f"{faction.lower()}_orders"), msg
                    )
                    await log_queries.append_diplo_log(
                        self.bot.db,
                        turn=current_turn,
                        year=current_year,
                        clan=faction,
                        target=target,
                        action_type="transfer_province",
                        action_meta=province_name,
                        event="expired",
                    )
                    continue
                _processed_pairs.add(pair_key)
                prov_row = await prov_queries.get_province(self.bot.db, province_name)
                controlled_by = (prov_row or {}).get("controlled_by", "")
                owned_by = (prov_row or {}).get("province_owner", "")
                if (
                    not prov_row
                    or controlled_by not in {faction, target}
                    or owned_by == controlled_by
                ):
                    msg = (
                        f"**{faction}** and **{target}** attempted to transfer **{province_name}** "
                        f"but it is not a valid transfer target (must be controlled but not owned)."
                    )
                    await self._post_to_channel(self._get_named_channel("umpire"), msg)
                    await self._post_to_channel(
                        self._get_named_channel(f"{faction.lower()}_orders"), msg
                    )
                    await self._post_to_channel(
                        self._get_named_channel(f"{target.lower()}_orders"), msg
                    )
                    await log_queries.append_diplo_log(
                        self.bot.db,
                        turn=current_turn,
                        year=current_year,
                        clan=faction,
                        target=target,
                        action_type="transfer_province",
                        action_meta=province_name,
                        event="expired",
                    )
                    continue
                giver = controlled_by
                receiver = target if giver == faction else faction
                await prov_queries.update_province(
                    self.bot.db, province_name, controlled_by=receiver
                )
                await log_queries.append_diplo_log(
                    self.bot.db,
                    turn=current_turn,
                    year=current_year,
                    clan=faction,
                    target=target,
                    action_type="transfer_province",
                    action_meta=province_name,
                    event="accepted",
                )
                msg = f"**{giver}** has transferred control of **{province_name}** to **{receiver}**."
                await self._post_to_channel(self._get_named_channel("umpire"), msg)
                await self._post_to_channel(
                    self._get_named_channel(f"{giver.lower()}_orders"), msg
                )
                await self._post_to_channel(
                    self._get_named_channel(f"{receiver.lower()}_orders"), msg
                )
                continue

        # Notify clans whose mutual-requirement proposal went unmatched this turn
        _mutual_actions = {
            "propose_alliance": "alliance proposal",
            "propose_defensive_pact": "defensive pact proposal",
            "declare_peace": "peace declaration",
        }
        for entry in queue_entries:
            a_type = entry.get("action_type", "")
            if a_type not in _mutual_actions:
                continue
            f = entry.get("clan", "").strip()
            t = entry.get("target", "").strip()
            if not f or not t:
                continue
            if frozenset({f, t}) in _processed_pairs:
                continue
            label = _mutual_actions[a_type]
            await self._post_to_channel(
                self._get_named_channel(f"{f.lower()}_orders"),
                f"**Diplomacy Notice:** Your {label} to **{t}** was not matched — **{t}** did not submit a matching action this turn.",
            )
            await log_queries.append_diplo_log(
                self.bot.db,
                turn=current_turn,
                year=current_year,
                clan=f,
                target=t,
                action_type=a_type,
                event="expired",
            )

        await ResolversCog._sweep_expired_war_opportunities(self)

        await clan_queries.clear_diplo_queue(self.bot.db)
        logger.info("_process_diplo_queue: processed %d entr(ies)", len(queue_entries))

    async def _process_execute_queue(self) -> dict[str, int]:
        """Process all pending murder_queue entries and clear them.

        Returns a dict mapping clan → successful executions (murders) for use in clan log.
        """
        from bot.services.queries import (
            queues,
            characters as char_queries,
            clans as clan_queries,
            armies as army_queries,
        )

        all_entries = await queues.get_murder_queue(self.bot.db)
        murder_counts: dict[str, int] = {}
        if not all_entries:
            return murder_counts

        # Fetch data needed for validation
        roster, all_clans, all_armies = await asyncio.gather(
            char_queries.get_all_characters(self.bot.db),
            clan_queries.get_all_clans(self.bot.db),
            army_queries.get_all_armies(self.bot.db),
        )

        guild = self.bot.get_guild(self.bot.config.guild_id)
        graveyard_channel = self._get_named_channel("graveyard")
        world_decs_channel = self._get_named_channel("world_decs")
        umpire_channel = self._get_named_channel("umpire")

        seen_targets: set[str] = set()

        for entry in all_entries:
            executor_id = entry.get("discord_id", "").strip()
            target_id = entry.get("target_discord_id", "").strip()
            secret_val = entry.get("secret")
            if isinstance(secret_val, bool):
                secret = secret_val
            elif isinstance(secret_val, str):
                secret = secret_val.upper() == "TRUE"
            else:
                secret = bool(secret_val)

            # Skip tombstones from instant-resolved captures (must be first, before all guards)
            if entry.get("entry_type", "").strip().lower() == "capture_done":
                continue

            # Per-target safety dedup: only process the first entry per target
            if target_id in seen_targets:
                continue

            # Executor must still be a Daimyo
            executor = next(
                (r for r in roster if r.get("discord_id") == executor_id), None
            )
            if not executor or executor.get("title", "").strip().lower() != "daimyo":
                logger.warning(
                    "_process_execute_queue: executor %r is not a Daimyo, skipping",
                    executor_id,
                )
                continue

            target = next((r for r in roster if r.get("discord_id") == target_id), None)
            if not target:
                logger.warning(
                    "_process_execute_queue: target %r not found on roster, skipping",
                    target_id,
                )
                continue

            target_status = (target.get("status") or "").lower()
            if target_status == "dead":
                logger.warning(
                    "_process_execute_queue: target %r is already dead, skipping",
                    target_id,
                )
                continue

            faction = executor.get("faction", "")
            target_faction = target.get("faction", "")
            capital = next(
                (
                    c.get("capital", "")
                    for c in all_clans
                    if c.get("clan_name") == faction
                ),
                "",
            )
            is_in_clan = target_faction == faction
            is_at_capital = target.get("current_location", "") == capital

            # A clan's own prisoner stays in reach even if its capital has since moved.
            is_own_prisoner = (
                target_status == "captured" and target.get("capturing_clan") == faction
            )

            # Target must be a clan member, a foreign character at the executor's
            # capital, or a prisoner the executor's clan holds
            if not is_in_clan and not is_at_capital and not is_own_prisoner:
                logger.warning(
                    "_process_execute_queue: target %r not in clan or at capital, skipping",
                    target_id,
                )
                continue

            is_foreign = not is_in_clan

            # d20, succeed if roll ≤ threshold (shared with the /clan panels)
            target_leads_army = any(a.get("leader_id") == target_id for a in all_armies)
            threshold, mods_parts = _jail.roll_threshold(
                int(executor.get("authority") or 0),
                int(target.get("authority") or 0),
                secret=secret,
                leads_army=target_leads_army,
                foreign=is_foreign,
            )

            roll = random.randint(1, 20)
            success = roll <= threshold

            executor_name = executor.get("character_name", "Unknown")
            target_name = target.get("character_name", "Unknown")
            executor_orders = self._get_named_channel(f"{faction.lower()}_orders")
            target_orders = self._get_named_channel(f"{target_faction.lower()}_orders")

            # Post full roll details to umpire channel (always, regardless of secret)
            mods_str = ", ".join(mods_parts) if mods_parts else "none"
            outcome_str = "**SUCCESS**" if success else "**FAIL**"
            umpire_msg = (
                f"🎲 **Execute** | **{executor_name}** ({faction}) → **{target_name}** ({target_faction})"
                f" | Roll: **{roll}** / Threshold: **{threshold}** | Modifiers: {mods_str}"
                f" | Secret: {'yes' if secret else 'no'} | {outcome_str}"
            )
            await self._post_to_channel(umpire_channel, umpire_msg)

            if success:
                murder_counts[faction] = murder_counts.get(faction, 0) + 1
                death_fields: dict = {"status": "dead", "title": "", "faction": ""}
                if target_status == "captured":
                    death_fields.update(
                        capturing_clan=None,
                        jail_thread_id=None,
                        captured_resolves=0,
                        escape_guard_mon=0,
                        escape_guard_paid=0,
                    )
                    from bot.services.queries import captivity

                    await captivity.clear_assists(self.bot.db, target_id)
                await char_queries.update_character(
                    self.bot.db, target_id, **death_fields
                )
                if target_status == "captured" and guild:
                    await self._close_jail_thread(guild, target.get("jail_thread_id"))
                if faction and not secret:
                    await _update_rep_notify(
                        self,
                        faction,
                        game().rep("execution"),
                        reason=f"Executed {target_name} of {target_faction}",
                    )

                # Remove Discord title/Daimyo roles from target (faction role is kept on death)
                if guild and not is_npc_id(target_id):
                    member = guild.get_member(int(target_id))
                    if member:
                        role_names = [game().leader_title]
                        title = target.get("title", "").strip()
                        if title and title.lower() != "daimyo":
                            role_names.append(title)
                        roles_to_remove = [
                            r
                            for name in role_names
                            if name
                            and (r := discord.utils.get(guild.roles, name=name))
                            and r in member.roles
                        ]
                        if roles_to_remove:
                            try:
                                await member.remove_roles(*roles_to_remove)
                            except Exception:
                                logger.warning(
                                    "_process_execute_queue: could not remove roles from %r",
                                    target_id,
                                )

                if not secret:
                    await self._post_to_channel(
                        graveyard_channel,
                        f"**{target_name}** of **{target_faction}** has been executed.",
                    )
                    await self._post_to_channel(
                        world_decs_channel,
                        f"**{executor_name}** of **{faction}** has executed **{target_name}**.",
                    )
                # Post to colocation on public success only (secret successes are secret)
                if not secret:
                    target_location = target.get("current_location", "").strip()
                    if guild and target_location:
                        ch_name = re.sub(
                            r"-+",
                            "-",
                            re.sub(
                                r"[^a-z0-9\-_]",
                                "",
                                target_location.lower().replace(" ", "-"),
                            ),
                        ).strip("-")[:100]
                        colocation_ch = self._find_colocation_channel(ch_name)
                        await self._post_to_channel(
                            colocation_ch,
                            f"**{target_name}** was the target of a successful execution order.",
                        )
            else:
                await self._post_to_channel(
                    executor_orders,
                    f"The execution order against **{target_name}** failed.",
                )
                if faction:
                    await _update_rep_notify(
                        self,
                        faction,
                        game().rep("failed_execution"),
                        reason=f"Failed execution attempt against {target_name}",
                    )
                if not secret:
                    await self._post_to_channel(
                        target_orders,
                        f"**{target_name}** was the target of an assassination attempt!",
                    )
                # Post failure notice to the target's colocation channel (always, even if secret)
                target_location = target.get("current_location", "").strip()
                if guild and target_location:
                    ch_name = re.sub(
                        r"-+",
                        "-",
                        re.sub(
                            r"[^a-z0-9\-_]",
                            "",
                            target_location.lower().replace(" ", "-"),
                        ),
                    ).strip("-")[:100]
                    colocation_ch = self._find_colocation_channel(ch_name)
                    await self._post_to_channel(
                        colocation_ch,
                        f"An execution attempt against **{target_name}** has failed.",
                    )
                # Move target to their clan capital on failure (prisoners stay jailed)
                target_capital = next(
                    (
                        c.get("capital", "")
                        for c in all_clans
                        if c.get("clan_name") == target_faction
                    ),
                    "",
                )
                if target_capital and target_status != "captured":
                    await char_queries.update_character(
                        self.bot.db, target_id, current_location=target_capital
                    )

            seen_targets.add(target_id)

        await queues.clear_murder_queue(self.bot.db)
        logger.info("_process_execute_queue: processed %d entr(ies)", len(all_entries))
        return murder_counts

    # ------------------------------------------------------------------
    # Post-resolution consequence checks
    # ------------------------------------------------------------------

    async def _post_resolution_checks(self) -> None:
        """Run all post-resolution automatic consequence checks."""
        from bot.cogs._resolvers_battles import (
            resolve_battles,
            release_unbesieged_garrisons,
        )

        # Fetch state; run battles (replaces notify-only _check_army_collisions)
        state = await self._fetch_game_state()
        if game().is_winter(state.current_turn):
            state.winter = True
        await resolve_battles(self, state)

        # Re-fetch after battle writes before running remaining checks
        state = await self._fetch_game_state()
        await release_unbesieged_garrisons(self, state)

        # Resolve infiltrate_province using post-battle state so the intel snapshot
        # reflects the province's ownership and army positions after combat.
        from bot.cogs._resolvers_social import resolve_infiltrate_province

        infiltrate_chars = [
            c for c in state.roster if c.get("mission") == "infiltrate_province"
        ]
        if infiltrate_chars:
            from bot.services.queries import characters as char_queries

            inf_updates, inf_messages = await resolve_infiltrate_province(
                self, infiltrate_chars, state
            )
            if inf_updates:
                await char_queries.update_characters_bulk(self.bot.db, inf_updates)
            for msg in inf_messages:
                await self._post_resolution_message(msg)

        # Apply winter attrition to post-battle survivors
        await self._apply_winter_attrition(state)
        # await self._check_hostile_army_presence(state)  # disabled

        # Re-fetch state to pick up status/location changes from infiltrate and battles
        state = await self._fetch_game_state()

        await _check_faction_elimination(self, state)
        await _relocate_captured_capitals(self, state)
        from bot.services.queries import characters as _char_q

        await _char_q.increment_captured_resolves(self.bot.db)
        await _renew_escape_guards(self)
        from bot.services.queries import invites as _invites

        await _invites.clear_all_invites(self.bot.db)  # invitations last one turn
        await self._run_post_resolution_syncs(state)

    async def _run_post_resolution_syncs(self, state: "GameState") -> None:
        """Cosmetic Discord sync steps + pillage + map post.

        Split out of ``_post_resolution_checks`` so ``/resolve-finish`` can re-run
        just this tail after a resolution that aborted here. Every step is
        idempotent: colocation/role/channel/thread syncs converge to current
        state, and ``_check_pillage`` drains a province's tax stockpile at most
        once per stockpile (subsequent runs find nothing left until regen).
        """
        # Pre-populate the member cache via the gateway before the sync loops,
        # so individual fetch_member REST calls (which trigger 429s) are avoided.
        _guild = self.bot.get_guild(self.bot.config.guild_id)
        if _guild:
            try:
                await _guild.chunk()
            except discord.HTTPException as exc:
                logger.warning("post-resolution: guild.chunk() failed (%s)", exc)

        # A transient Discord outage in any of these must not abort the pipeline
        # before the turn counter advances. Each step is isolated so one failure
        # is logged and the rest still run. Jails go first: they move prisoners
        # to their captor's capital, which the colocation sync then reflects.
        await self._safe_discord_sync("jail_threads", self._sync_jail_threads(state))
        await self._safe_discord_sync(
            "colocation", self._check_player_colocation(state)
        )
        await self._safe_discord_sync("player_roles", self._sync_player_roles(state))
        await self._safe_discord_sync(
            "diplomatic_channels", self._sync_diplomatic_channels(state)
        )
        await self._safe_discord_sync(
            "prisoner_channels", self._sync_prisoner_channels(state)
        )
        await self._safe_discord_sync(
            "letter_threads", self._sync_letter_threads(state)
        )
        await self._check_pillage(state)

        map_cog = self.bot.get_cog("MapCog")
        if map_cog:
            world_decs = self._get_named_channel("world_decs")
            if world_decs:
                await self._safe_discord_sync("post_map", map_cog.post_map(world_decs))

    async def _safe_discord_sync(self, label: str, coro) -> None:
        """Await a cosmetic post-resolution Discord sync step, swallowing Discord API
        failures so a transient outage cannot abort the pipeline before the turn
        counter advances. Non-Discord errors still propagate.
        """
        try:
            await coro
        except discord.HTTPException as exc:
            logger.error(
                "post-resolution sync %r failed with a Discord API error (%s) — "
                "continuing so the turn still advances; re-run the relevant "
                "/refresh-* / /sync command afterwards",
                label,
                exc,
            )

    async def _clear_fortress_no_retreat_flags(self, state: "GameState") -> None:
        """Clear fortress_no_retreat only for provinces where no hostile army remains.

        Uses mutual-alliance check so a province is only kept locked while a genuinely
        hostile army (not mutually allied with the controller) is present.
        """
        from bot.cogs._resolvers_battles import _both_allied

        for province_row in state.provinces:
            if not province_row.get("fortress_no_retreat"):
                continue
            province_name = province_row.get("province_name", "")
            controller = province_row.get("controlled_by", "")
            armies_here = [
                a for a in state.armies if a.get("location") == province_name
            ]
            hostile_present = any(
                not _both_allied(controller, a.get("clan", ""), state.diplo_grid)
                and a.get("clan", "") != controller
                for a in armies_here
            )
            if not hostile_present:
                await self.bot.db.execute(
                    "UPDATE provinces SET fortress_no_retreat = FALSE WHERE province_name = $1",
                    province_name,
                )

    async def _delete_zero_unit_armies(self, state: GameState) -> None:
        """Delete any army whose total unit count is zero."""
        from bot.cogs._resolvers_army import _army_total
        from bot.services.queries import armies as army_queries

        for army in state.armies:
            if _army_total(army) == 0:
                await army_queries.delete_army(self.bot.db, army["army_name"])

    async def _check_hostile_army_presence(self, state: GameState) -> None:
        """10% death chance for characters in a province with a hostile army and no friendly army.

        Hostile = army from a clan not mutually allied with the character's clan.
        A friendly army in the same province (same clan) provides protection.
        Dead characters have status/title/faction cleared and are announced in graveyard.
        """
        import discord
        from bot.cogs._resolvers_army import _army_total

        def _both_allied(faction_a: str, faction_b: str) -> bool:
            row_a = next(
                (r for r in state.diplo_grid if r.get("Clan") == faction_a), None
            )
            row_b = next(
                (r for r in state.diplo_grid if r.get("Clan") == faction_b), None
            )
            return bool(row_a and row_a.get(faction_b)) and bool(
                row_b and row_b.get(faction_a)
            )

        guild = self.bot.get_guild(self.bot.config.guild_id)
        graveyard = self._get_named_channel("graveyard")

        # Index non-empty armies by province for fast lookup
        armies_by_province: dict[str, list[dict]] = {}
        for army in state.armies:
            location = army.get("location", "").strip()
            if location and _army_total(army) > 0:
                armies_by_province.setdefault(location, []).append(army)

        roster_updates: list[tuple[str, dict]] = []

        for character in state.roster:
            if character.get("status", "").lower() in ("dead", "captured"):
                continue

            faction = character.get("faction", "")
            location = character.get("current_location", "").strip()
            if not faction or not location:
                continue

            province_armies = armies_by_province.get(location, [])
            if not province_armies:
                continue

            has_friendly = any(a.get("clan") == faction for a in province_armies)
            if has_friendly:
                continue

            has_hostile = any(
                a.get("clan")
                and a.get("clan") != faction
                and not _both_allied(faction, a.get("clan", ""))
                for a in province_armies
            )
            if not has_hostile:
                continue

            if random.random() > 0.10:
                continue

            # Character dies
            discord_id = character.get("discord_id", "")
            roster_updates.append(
                (discord_id, {"status": "dead", "title": "", "faction": ""})
            )

            # Remove Discord title/Daimyo roles (faction role is kept on death)
            if guild and not is_npc_id(discord_id):
                member = guild.get_member(int(discord_id))
                if member:
                    role_names = [game().leader_title]
                    title = character.get("title", "").strip()
                    if title and title.lower() != "daimyo":
                        role_names.append(title)
                    roles_to_remove = [
                        r
                        for name in role_names
                        if name
                        and (r := discord.utils.get(guild.roles, name=name))
                        and r in member.roles
                    ]
                    if roles_to_remove:
                        try:
                            await member.remove_roles(*roles_to_remove)
                        except Exception:
                            logger.warning(
                                "_check_hostile_army_presence: could not remove roles from %r",
                                discord_id,
                            )

            name = character.get("character_name", "Unknown")
            hostile_clans = sorted(
                {
                    a.get("clan")
                    for a in province_armies
                    if a.get("clan")
                    and a.get("clan") != faction
                    and not _both_allied(faction, a.get("clan", ""))
                }
            )
            await self._post_to_channel(
                graveyard,
                f"**{name}** of **{faction}** was caught in hostile territory in **{location}** "
                f"and killed by {', '.join(f'**{c}**' for c in hostile_clans)}.",
            )
            logger.info(
                "_check_hostile_army_presence: %r killed in %r by %s",
                name,
                location,
                hostile_clans,
            )

        if roster_updates:
            from bot.services.queries import characters as char_queries

            await char_queries.update_characters_bulk(self.bot.db, roster_updates)

    def _find_colocation_channel(self, ch_name: str) -> "discord.TextChannel | None":
        """Search all region categories for an existing colocation channel by name."""
        for key in game().regions.values():
            cat_id = self.bot.config.channels.get(key)
            if not cat_id:
                continue
            cat = self.bot.get_channel(cat_id)
            if not cat:
                continue
            ch = discord.utils.get(cat.text_channels, name=ch_name)
            if ch:
                return ch
        return None

    async def _check_player_colocation(self, state: GameState) -> None:
        """Sync per-province Discord text channels based on current character locations.

        Provinces are split across three Discord categories (North / Central / South)
        based on the region stored in state.provinces. For each province with 1+ non-dead
        characters: find or create a text channel in the correct category and set
        per-member permission overwrites. Channels for empty provinces have their member
        overwrites cleared (leaving only the @everyone deny).
        """
        guild = self.bot.get_guild(self.bot.config.guild_id)
        if not guild:
            return

        def _ch_name(province: str) -> str:
            name = province.lower().replace(" ", "-")
            name = re.sub(r"[^a-z0-9\-_]", "", name)
            name = re.sub(r"-+", "-", name).strip("-")
            return name[:100]

        # Build region → category channel map
        categories: dict[str, "discord.CategoryChannel | None"] = {}
        for region, key in game().regions.items():
            cat_id = self.bot.config.channels.get(key)
            categories[region] = self.bot.get_channel(cat_id) if cat_id else None

        # Build province_name → region lookup from state
        province_region: dict[str, str] = {
            p["province_name"]: p.get("region", "")
            for p in state.provinces
            if p.get("province_name")
        }

        # Gather all existing colocation channels across all categories
        existing: dict[str, "discord.TextChannel"] = {}
        for category in categories.values():
            if category:
                for ch in category.text_channels:
                    existing[ch.name] = ch

        # Group non-dead characters by current_location (captured characters included)
        by_location: dict[str, list[dict]] = {}
        for character in state.roster:
            if character.get("status", "").lower() == "dead":
                continue
            location = character.get("current_location", "").strip()
            if not location:
                continue
            by_location.setdefault(location, []).append(character)

        locations_with_colocation = {
            loc for loc, chars in by_location.items() if len(chars) >= 1
        }
        active_ch_names = {_ch_name(loc) for loc in locations_with_colocation}

        # Create or update channels for colocation provinces
        for location in locations_with_colocation:
            characters = by_location[location]
            ch_name = _ch_name(location)

            region = province_region.get(location, "")
            if not region:
                logger.warning(
                    "colocation: province %r has no region set — skipping", location
                )
                continue
            category = categories.get(region)
            if not category:
                logger.error(
                    "colocation: no category channel configured for region %r — skipping",
                    region,
                )
                continue

            member_chars: list[tuple["discord.Member", dict]] = []
            for character in characters:
                discord_id = character.get("discord_id", "")
                member = await self._resolve_guild_member(
                    guild, discord_id, context="colocation"
                )
                if member is None:
                    continue
                member_chars.append((member, character))

            overwrites: dict = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
            }
            for member, character in member_chars:
                if character.get("status", "").lower() == "captured":
                    # Read-only. Jail threads live in #jail, so prisoners need no
                    # thread access here; allowing it would let prisoners held in
                    # the same place talk in a public thread.
                    overwrites[member] = discord.PermissionOverwrite(
                        view_channel=True,
                        send_messages=False,
                        send_messages_in_threads=False,
                        create_public_threads=False,
                        create_private_threads=False,
                        add_reactions=False,
                    )
                else:
                    overwrites[member] = discord.PermissionOverwrite(
                        view_channel=True, send_messages=True, read_message_history=True
                    )

            if ch_name in existing:
                await existing[ch_name].edit(overwrites=overwrites)
            else:
                await guild.create_text_channel(
                    name=ch_name,
                    category=category,
                    overwrites=overwrites,
                )
            await asyncio.sleep(0.5)

        # Clear member overwrites from channels no longer needed
        for ch_name, channel in existing.items():
            if ch_name not in active_ch_names:
                await channel.edit(
                    overwrites={
                        guild.default_role: discord.PermissionOverwrite(
                            view_channel=False
                        ),
                    }
                )
                await asyncio.sleep(0.5)

    async def _resolve_guild_member(
        self, guild: discord.Guild, discord_id: str, context: str = ""
    ) -> discord.Member | None:
        """Resolve a Discord member by ID, with a fetch fallback for uncached members."""
        if is_npc_id(discord_id):
            return None
        try:
            mid = int(discord_id)
        except ValueError:
            return None
        if mid in self._absent_member_ids:
            return None
        member = guild.get_member(mid)
        if member is None:
            try:
                member = await guild.fetch_member(mid)
            except discord.NotFound:
                self._absent_member_ids.add(mid)
                logger.warning(
                    "%s: member %s not found in guild",
                    context or "_resolve_guild_member",
                    discord_id,
                )
                return None
            except discord.HTTPException as exc:
                # Transient Discord failure (503/5xx, rate limit, gateway timeout).
                # Skip this id for the current pass WITHOUT blacklisting it —
                # _absent_member_ids is reserved for confirmed-gone (404) members.
                logger.warning(
                    "%s: transient Discord error fetching member %s (%s) — skipping",
                    context or "_resolve_guild_member",
                    discord_id,
                    exc,
                )
                return None
        return member

    def _faction_channels(
        self, guild: discord.Guild, state: GameState, faction: str
    ) -> list[discord.TextChannel]:
        """Return team_chat, orders, and any channel whose name contains the faction name."""
        clan_row = next((c for c in state.clans if c["clan_name"] == faction), None)
        channels: list[discord.TextChannel] = []
        if clan_row:
            for col in (
                "team_chat_id",
                "order_channel_id",
                "team_chat_channel_id",  # rally-peasants clans
                "orders_channel_id",
            ):
                ch_id = clan_row.get(col, "")
                if not ch_id:
                    continue
                ch = self.bot.get_channel(int(ch_id))
                if ch:
                    channels.append(ch)
        if not faction:
            return channels
        # Match whole words: "mori" must not match a colocation channel like "aomori".
        token = re.escape(faction.lower().replace(" ", "-"))
        pattern = re.compile(rf"(?:^|[-_]){token}(?:$|[-_])")
        for ch in guild.text_channels:
            if pattern.search(ch.name.lower()) and ch not in channels:
                channels.append(ch)
        return channels

    async def _sync_player_roles(self, state: GameState) -> None:
        """Reconcile Discord faction roles and clear stale channel overwrites.

        Discord faction roles are the source of truth for clan membership. If a member's
        Discord role differs from the DB faction, the DB is updated to match.

        Active players: ensure faction role present; set server nickname to character_name;
        clear stale per-member send restrictions from faction channels (team_chat, orders,
        and any channel whose name contains the faction name).

        Dead players: no role changes (they keep their faction role).

        Captured players: no role changes (they keep their faction role for read access).
        """
        from bot.services.queries import characters as char_queries

        guild = self.bot.get_guild(self.bot.config.guild_id)
        if not guild:
            return

        clan_names = {c["clan_name"] for c in state.clans if c.get("clan_name")}

        for character in state.roster:
            status = character.get("status", "").lower()
            discord_id = character.get("discord_id", "")
            faction = character.get("faction", "")
            if is_npc_id(discord_id):
                continue

            member = await self._resolve_guild_member(
                guild, discord_id, "_sync_player_roles"
            )
            if member is None:
                continue

            # Prefer Discord role as source of truth for faction.
            # Detect ambiguity first (multiple clan roles) and alert umpire.
            discord_clan_roles = [r for r in member.roles if r.name in clan_names]
            if len(discord_clan_roles) > 1:
                role_names = ", ".join(r.name for r in discord_clan_roles)
                logger.warning(
                    "_sync_player_roles: %s has multiple clan roles: %s",
                    discord_id,
                    role_names,
                )
                char_name = character.get("character_name", discord_id)
                umpire_ch = self._get_named_channel("umpire")
                await self._post_to_channel(
                    umpire_ch,
                    f"⚠️ Role conflict: {member.mention} ({char_name}) holds multiple clan roles: {role_names}. Manual review needed.",
                )

            discord_faction = discord_clan_roles[0].name if discord_clan_roles else None
            old_faction = faction
            if discord_faction and discord_faction != faction:
                try:
                    await char_queries.update_character(
                        self.bot.db, discord_id, faction=discord_faction
                    )
                    character["faction"] = discord_faction
                    faction = discord_faction
                except Exception:
                    logger.warning(
                        "_sync_player_roles: could not update DB faction for %s",
                        discord_id,
                    )

            faction_role = (
                discord.utils.get(guild.roles, name=faction) if faction else None
            )

            if status == "active":
                if faction_role and faction_role not in member.roles:
                    try:
                        await member.add_roles(faction_role)
                    except Exception:
                        logger.warning(
                            "_sync_player_roles: could not add role to %s", discord_id
                        )
                character_name = character.get("character_name", "")
                if character_name and member.nick != character_name:
                    try:
                        await member.edit(nick=character_name)
                    except Exception:
                        logger.warning(
                            "_sync_player_roles: could not set nickname for %s",
                            discord_id,
                        )
                # Clear stale overwrites on current faction channels
                if faction:
                    for ch in self._faction_channels(guild, state, faction):
                        if member in ch.overwrites:
                            await ch.set_permissions(member, overwrite=None)
                # Clear stale overwrites on old faction channels after a faction correction
                if old_faction and old_faction != faction:
                    for ch in self._faction_channels(guild, state, old_faction):
                        if member in ch.overwrites:
                            await ch.set_permissions(member, overwrite=None)

            # Dead and captured: no role changes (faction role is kept)

    async def _close_jail_thread(self, guild: discord.Guild, thread_id) -> None:
        """Archive and lock a finished jail thread, keeping its history. Best effort."""
        await _jail.close_thread(self.bot, guild, thread_id)

    async def _lift_prisoner_restrictions(self, character: dict) -> None:
        """Immediately undo a released prisoner's channel restrictions.

        Clears the per-member overwrites on their faction channels, restores normal
        access wherever else they were muted (the captor's colocation channel), and
        closes their jail thread. Uses the row as it was before the release, since
        the jail thread id is cleared from the roster at that point.
        """
        guild = self.bot.get_guild(self.bot.config.guild_id)
        discord_id = character.get("discord_id", "")
        if not guild or is_npc_id(discord_id):
            return

        await self._close_jail_thread(guild, character.get("jail_thread_id"))

        member = await self._resolve_guild_member(
            guild, discord_id, "_lift_prisoner_restrictions"
        )
        if member is None:
            return

        state = await self._fetch_game_state()
        faction_channels = self._faction_channels(
            guild, state, character.get("faction") or ""
        )
        for ch in guild.text_channels:
            overwrite = ch.overwrites.get(member)
            if overwrite is None or overwrite.send_messages is not False:
                continue
            if ch in faction_channels or _jail.is_jail_channel(self.bot, ch):
                await ch.set_permissions(member, overwrite=None)
            else:
                await ch.set_permissions(
                    member,
                    overwrite=discord.PermissionOverwrite(
                        view_channel=True,
                        send_messages=True,
                        read_message_history=True,
                    ),
                )
            await asyncio.sleep(0.5)

    async def _restrict_new_prisoner(self, character: dict) -> None:
        """Apply a just-captured prisoner's channel restrictions now.

        Instant captures (``/clan capture``) happen between resolves, so the
        prisoner must not keep writing in their clan's channels or in the province
        channel they were in until the next resolve. Mirrors _sync_prisoner_channels.
        """
        guild = self.bot.get_guild(self.bot.config.guild_id)
        discord_id = character.get("discord_id", "")
        if not guild or is_npc_id(discord_id):
            return
        member = await self._resolve_guild_member(
            guild, discord_id, "_restrict_new_prisoner"
        )
        if member is None:
            return
        state = await self._fetch_game_state()
        faction_channels = self._faction_channels(
            guild, state, character.get("faction") or ""
        )
        for ch in faction_channels:
            await ch.set_permissions(member, overwrite=PRISONER_OVERWRITE)
            await asyncio.sleep(0.5)
        for key in game().regions.values():
            cat_id = self.bot.config.channels.get(key)
            category = self.bot.get_channel(int(cat_id)) if cat_id else None
            for ch in getattr(category, "text_channels", None) or []:
                if ch in faction_channels:
                    continue
                overwrite = ch.overwrites.get(member)
                if overwrite is not None and overwrite.send_messages:
                    await ch.set_permissions(member, overwrite=PRISONER_OVERWRITE)
                    await asyncio.sleep(0.5)

    async def _sync_clan_change_access(
        self, member: "discord.Member", old_faction: str, new_faction: str
    ) -> None:
        """Move a player's private access to their new clan at once (defect, leave, revive).

        Roles carry team chat and orders, but per-member access does not: stale
        overwrites on other clans' channels, the old clan's letter thread and the
        jail threads of the old clan's prisoners would otherwise stay open to them
        until the next resolve (or, for overwrites, for good).
        """
        guild = member.guild
        state = await self._fetch_game_state()
        keep = (
            set(self._faction_channels(guild, state, new_faction))
            if new_faction
            else set()
        )
        for clan in state.clans:
            name = clan.get("clan_name") or ""
            if not name or name == new_faction:
                continue
            for ch in self._faction_channels(guild, state, name):
                if ch not in keep and member in ch.overwrites:
                    await ch.set_permissions(member, overwrite=None)
                    await asyncio.sleep(0.5)

        async def _thread(thread_id):
            return await _jail.fetch_thread(self.bot, guild, thread_id)

        for clan in state.clans:
            name = clan.get("clan_name") or ""
            thread_id = clan.get("letter_thread_id")
            if not thread_id or name not in (old_faction, new_faction):
                continue
            thread = await _thread(thread_id)
            if thread is None:
                continue
            try:
                if name == new_faction:
                    await thread.add_user(member)
                else:
                    await thread.remove_user(member)
            except Exception:
                logger.warning(
                    "clan change: could not update %s letter thread for %s",
                    name,
                    member.id,
                )

        if old_faction:
            for prisoner in state.roster:
                if (
                    prisoner.get("capturing_clan") != old_faction
                    or (prisoner.get("status") or "").lower() != "captured"
                    or not prisoner.get("jail_thread_id")
                ):
                    continue
                thread = await _thread(prisoner["jail_thread_id"])
                if thread is None:
                    continue
                try:
                    await thread.remove_user(member)
                except Exception:
                    logger.warning(
                        "clan change: could not remove %s from jail thread %s",
                        member.id,
                        prisoner["jail_thread_id"],
                    )

    async def _sync_prisoner_channels(self, state: GameState) -> None:
        """Apply/remove Discord channel restrictions for captured characters.

        Captured characters receive read-only access on their faction's team chat
        and orders channels (view only, no send, no threads, no reactions).
        Active characters have any stale per-member overwrites removed.
        """
        guild = self.bot.get_guild(self.bot.config.guild_id)
        if not guild:
            return

        captured = []
        for c in state.roster:
            if c.get("status", "").lower() != "captured":
                continue
            if not c.get("faction", ""):
                logger.warning(
                    "prisoner_channels: captured character %r has no faction, skipping",
                    c.get("character_name", c.get("discord_id", "?")),
                )
                continue
            captured.append(c)
        active = [
            c
            for c in state.roster
            if c.get("status", "").lower() not in ("dead", "captured")
            and c.get("faction", "")
        ]

        _prisoner_overwrite = PRISONER_OVERWRITE

        # Apply restrictions for captured characters
        for character in captured:
            member = await self._resolve_guild_member(
                guild, character.get("discord_id", ""), "_sync_prisoner_channels"
            )
            if member is None:
                continue
            for ch in self._faction_channels(guild, state, character["faction"]):
                await ch.set_permissions(member, overwrite=_prisoner_overwrite)
                await asyncio.sleep(0.5)

        # Remove stale restrictions for active characters
        for character in active:
            member = await self._resolve_guild_member(
                guild, character.get("discord_id", ""), "_sync_prisoner_channels"
            )
            if member is None:
                continue
            for ch in self._faction_channels(guild, state, character["faction"]):
                if member in ch.overwrites:
                    await ch.set_permissions(member, overwrite=None)
                    await asyncio.sleep(0.5)

    async def _sync_jail_threads(self, state: GameState) -> None:
        """Move prisoners to their captor's capital and sync their #jail threads."""
        await _sync_jails(self, state)

    async def _sync_letter_threads(self, state: GameState) -> None:
        """Sync membership of clan and personal letter threads based on current faction."""
        guild = self.bot.get_guild(self.bot.config.guild_id)
        if not guild:
            return

        # Build faction → active discord_ids (non-dead)
        clan_members: dict[str, set[str]] = {}
        clanless_chars: list[dict] = []
        for character in state.roster:
            if character.get("status", "").lower() == "dead":
                continue
            discord_id = character.get("discord_id", "")
            if is_npc_id(discord_id):
                continue
            faction = character.get("faction", "")
            if faction:
                clan_members.setdefault(faction, set()).add(discord_id)
            else:
                clanless_chars.append(character)

        # Sync clan letter threads
        for clan_row in state.clans:
            clan_name = clan_row.get("clan_name", "")
            thread_id = clan_row.get("letter_thread_id", "")
            if not clan_name or not thread_id:
                continue

            try:
                thread = guild.get_thread(int(thread_id))
                if thread is None:
                    thread = await self.bot.fetch_channel(int(thread_id))
            except Exception:
                logger.warning(
                    "_sync_letter_threads: could not fetch thread %s for clan %s",
                    thread_id,
                    clan_name,
                )
                continue

            expected_ids = clan_members.get(clan_name, set())

            try:
                current_members = await thread.fetch_members()
            except Exception:
                logger.warning(
                    "_sync_letter_threads: could not fetch members for thread %s",
                    thread_id,
                )
                continue

            current_ids = {str(m.id) for m in current_members}

            for discord_id in expected_ids:
                if discord_id not in current_ids:
                    member = await self._resolve_guild_member(
                        guild, discord_id, "_sync_letter_threads"
                    )
                    if member:
                        try:
                            await thread.add_user(member)
                            await asyncio.sleep(0.5)
                        except Exception:
                            logger.warning(
                                "_sync_letter_threads: could not add %s to %s thread",
                                discord_id,
                                clan_name,
                            )

            for tm in current_members:
                mid = str(tm.id)
                gm = guild.get_member(tm.id)
                if gm and gm.bot:
                    continue
                if mid not in expected_ids:
                    member = await self._resolve_guild_member(
                        guild, mid, "_sync_letter_threads"
                    )
                    if member:
                        try:
                            await thread.remove_user(member)
                            await asyncio.sleep(0.5)
                        except Exception:
                            logger.warning(
                                "_sync_letter_threads: could not remove %s from %s thread",
                                mid,
                                clan_name,
                            )

        # Ensure clanless characters are in their personal letter threads
        for character in clanless_chars:
            discord_id = character.get("discord_id", "")
            thread_id = character.get("letter_thread_id", "")
            if not thread_id:
                continue
            try:
                thread = guild.get_thread(int(thread_id))
                if thread is None:
                    thread = await self.bot.fetch_channel(int(thread_id))
            except Exception:
                logger.warning(
                    "_sync_letter_threads: could not fetch personal thread %s",
                    thread_id,
                )
                continue
            member = await self._resolve_guild_member(
                guild, discord_id, "_sync_letter_threads"
            )
            if member:
                try:
                    await thread.add_user(member)
                except Exception:
                    logger.warning(
                        "_sync_letter_threads: could not add %s to personal thread",
                        discord_id,
                    )

    async def _sync_diplomatic_channels(self, state: GameState) -> None:
        """Ensure each involved clan's Discord role has view/send access to its
        diplomatic ("establish relations") channels.

        Access is granted at the role level, matching how the channel is
        created in `resolve_establish_relations`, so that new/departed clan
        members are automatically covered by `_sync_player_roles` without
        this function needing to enumerate roster membership. Per-member
        cleanup and captured-player restrictions are handled by
        `_sync_prisoner_channels` (which also matches these channels via the
        faction-name substring in `_faction_channels`) — that function must
        run *after* this one so its captured-member overwrite isn't wiped.
        """
        guild = self.bot.get_guild(self.bot.config.guild_id)
        if not guild:
            return

        categories = [
            category
            for cat_id in self.bot.config.diplo_category_ids
            if isinstance(
                category := self.bot.get_channel(cat_id), discord.CategoryChannel
            )
        ]
        if not categories:
            return

        clan_names = {c["clan_name"] for c in state.clans if c.get("clan_name")}
        umpire_ch = self._get_named_channel("umpire")

        for channel in [ch for category in categories for ch in category.text_channels]:
            involved_clans = [
                clan_name
                for clan_name in clan_names
                if clan_name.lower() in channel.name.lower()
            ]
            if not involved_clans:
                logger.warning(
                    "_sync_diplomatic_channels: could not identify clans for channel %s",
                    channel.name,
                )
                continue

            try:
                await channel.set_permissions(
                    guild.default_role,
                    overwrite=discord.PermissionOverwrite(view_channel=False),
                )
                await asyncio.sleep(0.5)
            except Exception:
                logger.warning(
                    "_sync_diplomatic_channels: could not deny @everyone on %s",
                    channel.name,
                )

            for clan_name in involved_clans:
                role = discord.utils.get(guild.roles, name=clan_name)
                if role is None:
                    logger.warning(
                        "_sync_diplomatic_channels: no Discord role named %r for channel %s",
                        clan_name,
                        channel.name,
                    )
                    await self._post_to_channel(
                        umpire_ch,
                        f"⚠️ Diplomatic channel **{channel.name}** references clan "
                        f"**{clan_name}**, but no matching Discord role exists. "
                        "That clan cannot access this channel until the role is fixed.",
                    )
                    continue
                try:
                    await channel.set_permissions(
                        role,
                        overwrite=discord.PermissionOverwrite(
                            view_channel=True,
                            send_messages=True,
                            read_message_history=True,
                        ),
                    )
                    await asyncio.sleep(0.5)
                except Exception:
                    logger.warning(
                        "_sync_diplomatic_channels: could not grant role %r on %s",
                        clan_name,
                        channel.name,
                    )

    async def _check_pillage(self, state: GameState) -> None:
        """Drain tax stockpile for armies uncontested on provinces they don't own or control.

        An army is uncontested if all armies at that province are mutually allied.
        The pillaged tax is split evenly (floor division) between pillaging clans.
        The province is added to _tax_consumed_provinces to suppress regen.
        """
        from bot.cogs._resolvers_battles import (
            _are_cooperating,
            _are_cooperating_ctx,
            _pillage_proof,
        )
        from bot.services.queries import (
            provinces as prov_queries,
            clans as clan_queries,
        )

        def _unit_total(army: dict) -> int:
            return game().unit_total(army, game().fighters)

        # Group armies with at least one combat unit by province
        by_province: dict[str, list[dict]] = {}
        for army in state.armies:
            location = army.get("location", "").strip()
            if location and _unit_total(army) > 0:
                by_province.setdefault(location, []).append(army)

        province_updates: list[tuple[str, dict]] = []
        clan_mon_delta: dict[str, int] = {}
        loser_rep_delta: dict[str, int] = {}
        loser_rep_reasons: dict[str, list[tuple[str, int]]] = {}

        for province_name, armies in by_province.items():
            province_row = next(
                (p for p in state.provinces if p.get("province_name") == province_name),
                None,
            )
            if not province_row:
                continue

            # Identify pillaging clans
            owner = province_row.get("province_owner", "")
            controller = province_row.get("controlled_by", "")

            # Contested check — BFS side grouping (same as _check_army_collisions)
            clans_here = list({a.get("clan", "") for a in armies if a.get("clan")})
            remaining = set(clans_here)
            sides: list[set[str]] = []
            while remaining:
                seed = next(iter(remaining))
                side: set[str] = {seed}
                remaining.remove(seed)
                queue = [seed]
                while queue:
                    current = queue.pop()
                    for other in list(remaining):
                        if _are_cooperating_ctx(
                            current,
                            other,
                            controller,
                            state.diplo_grid,
                        ):
                            side.add(other)
                            remaining.remove(other)
                            queue.append(other)
                sides.append(side)

            if len(sides) > 1:
                continue  # contested — battle already flagged

            pillaging_clans = [
                c
                for c in clans_here
                if c != owner
                and c != controller
                and c != "NPC"
                and not _are_cooperating(c, controller or owner, state.diplo_grid)
            ]
            if not pillaging_clans:
                continue

            # Piety 5: the defender (controller if set, else owner) cannot be pillaged
            defender = (
                controller
                if controller and controller not in pillaging_clans
                else (owner if owner and owner not in pillaging_clans else None)
            )
            if defender:
                defender_know = next(
                    (k for k in state.knowledge if k.get("clan") == defender), None
                )
                if _pillage_proof(defender_know, province_row):
                    continue

            tax = int(province_row.get("tax_stockpile_current") or 0)
            if tax <= 0:
                continue

            pillage_per_clan = tax // len(pillaging_clans)
            if pillage_per_clan <= 0:
                continue

            # Queue province write and regen suppression
            province_updates.append((province_name, {"tax_stockpile_current": 0}))
            self._tax_consumed_provinces.add(province_name)

            # Queue clan treasury updates
            for clan in pillaging_clans:
                clan_mon_delta[clan] = clan_mon_delta.get(clan, 0) + pillage_per_clan

            # Messages
            for clan in pillaging_clans:
                orders_ch = self._get_named_channel(f"{clan.lower()}_orders")
                clan_armies = [
                    a.get("army_name", "?") for a in armies if a.get("clan") == clan
                ]
                await self._post_to_channel(
                    orders_ch,
                    f"**{', '.join(clan_armies)}** pillaged **{province_name}**, "
                    f"seizing **{pillage_per_clan} Mon** for the clan treasury.",
                )
            umpire_ch = self._get_named_channel("umpire")
            clans_str = " & ".join(f"**{c}**" for c in sorted(pillaging_clans))
            await self._post_to_channel(
                umpire_ch,
                f"Pillage: {clans_str} seized **{tax} Mon** total from **{province_name}** "
                f"(uncontested, {tax // len(pillaging_clans)} per clan).",
            )
            # Notify the province owner/controller that their tax stockpile was drained
            loser_clan = (
                controller
                if controller and controller not in pillaging_clans
                else (owner if owner and owner not in pillaging_clans else None)
            )
            if loser_clan:
                loser_pillage_ch = self._get_named_channel(
                    f"{loser_clan.lower()}_orders"
                )
                await self._post_to_channel(
                    loser_pillage_ch,
                    f"Hostile forces have pillaged **{province_name}**, seizing **{tax} Mon** from the tax stockpile.",
                )
                cost = tax * game().rep("pillage_per_money")
                loser_rep_delta[loser_clan] = loser_rep_delta.get(loser_clan, 0) + cost
                loser_rep_reasons.setdefault(loser_clan, []).append(
                    (
                        f"Province pillaged (−{tax} Mon seized from {province_name})",
                        cost,
                    )
                )
            logger.info(
                "_check_pillage: %s pillaged %r for %d Mon (%d clans)",
                sorted(pillaging_clans),
                province_name,
                tax,
                len(pillaging_clans),
            )

        # Write province updates
        if province_updates:
            await prov_queries.update_provinces_bulk(self.bot.db, province_updates)

        # Write clan treasury updates
        clan_updates: list[tuple[str, dict]] = []
        for clan, delta in clan_mon_delta.items():
            clan_row = next(
                (c for c in state.clans if c.get("clan_name") == clan), None
            )
            if not clan_row:
                continue
            current = int(clan_row.get("treasury_mon") or 0)
            clan_updates.append((clan, {"treasury_mon": current + delta}))
        if clan_updates:
            await clan_queries.update_clans_bulk(self.bot.db, clan_updates)

        # Reputation penalty for the clan whose province was pillaged
        for clan, delta in loser_rep_delta.items():
            await _update_rep_notify(
                self,
                clan,
                delta,
                state=state,
                reasons_breakdown=loser_rep_reasons.get(clan, []),
            )

    async def _apply_passive_court_mon(self, state: GameState) -> None:
        """Grant passive Mon each turn to clans that own a Court building.

        Income is pack.seat_income(). Called once per turn resolution.
        """
        from bot.services.queries import clans as clan_queries

        _BUILDING_SLOTS = (
            "building_slot_1",
            "building_slot_2",
            "building_slot_3",
            "building_slot_4",
            "building_slot_5",
        )

        clan_updates: list[tuple[str, dict]] = []

        for clan_row in state.clans:
            faction = clan_row.get("clan_name", "")
            if not faction:
                continue

            owned = [p for p in state.provinces if p.get("province_owner") == faction]
            has_court = any(
                game().is_building(p.get(slot), "seat")
                for p in owned
                for slot in _BUILDING_SLOTS
            )
            if not has_court:
                continue

            seat = " / ".join(game().buildings_with("seat"))
            passive_mon = game().seat_income(len(owned))
            if passive_mon <= 0:
                continue

            current_mon = int(clan_row.get("treasury_mon") or 0)
            new_mon = current_mon + passive_mon
            clan_row["treasury_mon"] = new_mon
            clan_updates.append((faction, {"treasury_mon": new_mon}))

            orders_channel = self._get_named_channel(f"{faction.lower()}_orders")
            await self._post_to_channel(
                orders_channel,
                f"**{faction}** {seat} income: +**{passive_mon} Mon** ({len(owned)} provinces owned).",
            )

        if clan_updates:
            await clan_queries.update_clans_bulk(self.bot.db, clan_updates)

    @staticmethod
    def _per_turn(state: GameState, faction: str, effect: str) -> int:
        """A per-turn effect: the clan's tech, plus buildings where it owns and controls."""
        from bot.cogs._order_base import buildings_in

        know = next((k for k in state.knowledge if k.get("clan") == faction), None)
        return int(game().tech(know, effect)) + sum(
            int(game().building(buildings_in(p), effect))
            for p in state.provinces
            if p.get("province_owner") == p.get("controlled_by") == faction
        )

    async def _apply_passive_yields(self, state: GameState) -> None:
        """Pay the income, knowledge_per_turn and reputation_per_turn effects."""
        from bot.services.queries import clans as clan_queries
        from bot.services.queries import knowledge as know_queries

        for clan_row in state.clans:
            faction = clan_row.get("clan_name", "")
            if not faction or clan_row.get("eliminated"):
                continue
            gains = []
            if mon := self._per_turn(state, faction, "income"):
                clan_row["treasury_mon"] = max(
                    0, int(clan_row.get("treasury_mon") or 0) + mon
                )
                await clan_queries.update_clan(
                    self.bot.db, faction, treasury_mon=clan_row["treasury_mon"]
                )
                gains.append(f"{signed(mon)} Mon")
            know = next((k for k in state.knowledge if k.get("clan") == faction), None)
            learned = self._per_turn(state, faction, "knowledge_per_turn")
            if learned and know is not None:
                know["knowledge"] = max(0, int(know.get("knowledge") or 0) + learned)
                await know_queries.update_clan_knowledge(
                    self.bot.db, faction, knowledge=know["knowledge"]
                )
                gains.append(f"{signed(learned)} Knowledge")
            if gains:
                await self._post_to_channel(
                    self._get_named_channel(f"{faction.lower()}_orders"),
                    f"**{faction}** gets **{' and '.join(gains)}** this turn from its "
                    "tech and buildings.",
                )
            await _update_rep_notify(
                self,
                faction,
                self._per_turn(state, faction, "reputation_per_turn"),
                state=state,
                reason="Tech and buildings",
            )

    async def _apply_passive_firearm_maker_guns(self, state: GameState) -> None:
        """Grant guns from gun-making buildings owned by each clan.

        Called once per turn resolution. Each province owned by a clan that
        contains one contributes its guns_per_turn to that clan's gun_stockpile.
        """
        from bot.services.queries import clans as clan_queries

        _BUILDING_SLOTS = (
            "building_slot_1",
            "building_slot_2",
            "building_slot_3",
            "building_slot_4",
            "building_slot_5",
        )

        clan_updates: list[tuple[str, dict]] = []
        gun_maker = " / ".join(game().buildings_with("guns_per_turn"))

        for clan_row in state.clans:
            faction = clan_row.get("clan_name", "")
            if not faction:
                continue

            owned = [p for p in state.provinces if p.get("province_owner") == faction]
            guns_produced = sum(
                game().building((p.get(slot),), "guns_per_turn")
                for p in owned
                for slot in _BUILDING_SLOTS  # every copy counts, unlike other effects
            )
            if not guns_produced:
                continue

            current_guns = int(clan_row.get("gun_stockpile") or 0)
            new_guns = current_guns + guns_produced
            clan_row["gun_stockpile"] = new_guns
            clan_updates.append((faction, {"gun_stockpile": new_guns}))

            orders_channel = self._get_named_channel(f"{faction.lower()}_orders")
            await self._post_to_channel(
                orders_channel,
                f"**{faction}** {gun_maker}: +**{guns_produced} Gun(s)** added to stockpile.",
            )

        if clan_updates:
            await clan_queries.update_clans_bulk(self.bot.db, clan_updates)

    async def _apply_passive_development_levies(
        self, state: GameState, clans_filter: set | None = None
    ) -> None:
        """Grant free levies at the capital (tech effect capital_free_levies).

        Levy type mirrors what a recruit order would produce there.
        Fires every turn as long as the clan owns and controls their capital.
        """
        for know in state.knowledge:
            faction = know.get("clan", "")
            if not faction:
                continue
            if clans_filter is not None and faction not in clans_filter:
                continue
            free_levies = int(game().tech(know, "capital_free_levies"))
            if not free_levies:
                continue
            source = game().tech_note(know, "capital_free_levies")
            clan_row = next(
                (c for c in state.clans if c.get("clan_name") == faction), None
            )
            capital = clan_row.get("capital", "") if clan_row else ""
            if not capital:
                continue
            orders_channel = self._get_named_channel(f"{faction.lower()}_orders")
            capital_province = next(
                (p for p in state.provinces if p.get("province_name") == capital), None
            )
            if capital_province:
                if (
                    capital_province.get("province_owner") != faction
                    or capital_province.get("controlled_by") != faction
                ):
                    await self._post_to_channel(
                        orders_channel,
                        f"**{faction}** {source} bonus: capital **{capital}** is not owned and controlled — no levies raised this turn.",
                    )
                    continue
            if state.winter:
                await self._post_to_channel(
                    orders_channel,
                    f"**{faction}** {source} bonus: no levies raised this winter.",
                )
            else:
                from bot.cogs.state import (
                    _buildings_in_province,
                    _compute_unit_type,
                    _largest_clan_army_in_province,
                )

                levy_mode = (
                    clan_row.get("levy_mode", "new_army") if clan_row else "new_army"
                )
                levy_column = _compute_unit_type(
                    _buildings_in_province(capital_province) if capital_province else []
                )
                target_army_name: str | None = None
                if levy_mode == "largest_army":
                    target_army_name = _largest_clan_army_in_province(
                        state.armies, faction, capital
                    )
                army_name = await self._add_levies_to_province_army(
                    faction=faction,
                    province_name=capital,
                    # Nobody recruited these, so a new army has no leader. Naming a
                    # clan member who is elsewhere could kill them in its battle.
                    discord_id="",
                    state=state,
                    levy_column=levy_column,
                    units_recruited=free_levies,
                    target_army_name=target_army_name,
                )
                unit_label = game().unit_name(levy_column)
                await self._post_to_channel(
                    orders_channel,
                    f"**{faction}** {source} bonus: **{free_levies} {unit_label}** raised at **{capital}** (army: **{army_name}**).",
                )

    async def _apply_winter_attrition(self, state: GameState) -> None:
        """Apply winter attrition to post-battle army survivors (winter turns only).

        Runs after battle resolution so armies fight at full pre-attrition strength.
        The winter flag (state.winter) is set earlier in the pipeline so mission
        resolvers can still block winter-restricted actions.

        Elite upkeep: economy.elite_upkeep per elite unit. Unpaid elites suffer 100% attrition
        (Warfare does not reduce it), distributed proportionally across armies and
        garrisons.

        The loss rate is combat.winter_loss_rate less the winter_loss_reduction
        tech effect. Units die in the pack's winter_order; types not listed are safe.
        """
        from bot.services.queries import armies as army_queries, clans as clan_queries

        if not game().is_winter(state.current_turn):
            return

        state.winter = True

        # --- Elite upkeep ---
        upkeep = game().economy["elite_upkeep"]
        # Maps clan_name -> total elite losses to apply proportionally later.
        clan_upkeep_treasury_updates: list[tuple[str, dict]] = []
        clan_unpaid_elites: dict[str, int] = {}
        elites = game().elites
        # With one kind of elite its name, with several the pack's word for them.
        elite_word = game().unit_name(elites[0]) if len(elites) == 1 else "Samurai"

        for clan_row in state.clans:
            clan_name = clan_row.get("clan_name", "")
            if not clan_name:
                continue

            total_elites = sum(
                game().unit_total(a, elites)
                for a in state.armies
                if a.get("clan") == clan_name
            ) + sum(
                game().unit_total(f, elites)
                for f in state.fortress_status
                if next(
                    (
                        p.get("controlled_by")
                        for p in state.provinces
                        if p.get("province_name")
                        == (f.get("province_name") or "").strip()
                    ),
                    None,
                )
                == clan_name
            )

            if total_elites == 0 or not upkeep:
                continue

            treasury = int(clan_row.get("treasury_mon") or 0)
            elites_covered = min(total_elites, max(0, treasury) // upkeep)
            mon_deducted = elites_covered * upkeep
            unpaid = max(0, total_elites - elites_covered)

            if mon_deducted > 0:
                clan_row["treasury_mon"] = treasury - mon_deducted
                clan_upkeep_treasury_updates.append(
                    (clan_name, {"treasury_mon": treasury - mon_deducted})
                )

            orders_channel = self._get_named_channel(f"{clan_name.lower()}_orders")

            if unpaid == 0:
                await self._post_to_channel(
                    orders_channel,
                    f"**Winter upkeep**: **{mon_deducted} Mon** paid for **{total_elites} {elite_word}**.",
                )
            else:
                # Unpaid elites desert entirely — 100% attrition, no Warfare reduction.
                unpaid_to_lose = unpaid

                if mon_deducted > 0:
                    msg = (
                        f"**Winter upkeep**: **{mon_deducted} Mon** paid, covering "
                        f"**{elites_covered} of {total_elites} {elite_word}**. "
                        f"**{unpaid} unpaid {elite_word}** are lost to attrition."
                    )
                else:
                    msg = (
                        f"**Winter upkeep**: too little Mon — all **{total_elites} {elite_word}** "
                        f"are unpaid and lost to attrition."
                    )
                await self._post_to_channel(orders_channel, msg)
                clan_unpaid_elites[clan_name] = unpaid_to_lose

        if clan_upkeep_treasury_updates:
            await clan_queries.update_clans_bulk(
                self.bot.db, clan_upkeep_treasury_updates
            )

        # Apply elite attrition losses from unpaid upkeep proportionally across armies/garrisons.
        if clan_unpaid_elites:
            from bot.services.queries import provinces as prov_queries

            upkeep_army_updates: list[tuple[str, dict]] = []
            upkeep_garrison_updates: list[tuple[str, dict]] = []

            for clan_name, losses_to_apply in clan_unpaid_elites.items():
                # Every group of elites: armies first, then garrisons.
                groups: list[tuple[dict, str, str, str]] = [
                    (a, a.get("army_name", ""), "army", unit)
                    for a in state.armies
                    if a.get("clan") == clan_name
                    for unit in elites
                    if int(a.get(unit) or 0) > 0
                ]
                for f in state.fortress_status:
                    prov_name = (f.get("province_name") or "").strip()
                    ctrl = next(
                        (
                            p.get("controlled_by")
                            for p in state.provinces
                            if p.get("province_name") == prov_name
                        ),
                        None,
                    )
                    if ctrl == clan_name:
                        groups += [
                            (f, prov_name, "garrison", unit)
                            for unit in elites
                            if int(f.get(unit) or 0) > 0
                        ]

                clan_elites = sum(int(e[unit]) for e, _, _, unit in groups)
                if clan_elites == 0:
                    continue

                counts = [int(e[unit]) for e, _, _, unit in groups]
                losses = [
                    min(n, round(n / clan_elites * losses_to_apply)) for n in counts
                ]
                # Rounding can leave a few too many or too few: fix that from the end.
                for i in reversed(range(len(groups))):
                    off = losses_to_apply - sum(losses)
                    losses[i] = max(0, min(counts[i], losses[i] + off))
                for (entity, key, kind, unit), count, removed in zip(
                    groups, counts, losses
                ):
                    if removed <= 0:
                        continue
                    entity[unit] = count - removed
                    updates = (
                        upkeep_army_updates
                        if kind == "army"
                        else upkeep_garrison_updates
                    )
                    updates.append((key, {unit: entity[unit]}))

            if upkeep_army_updates:
                await army_queries.update_armies_bulk(self.bot.db, upkeep_army_updates)
            if upkeep_garrison_updates:
                for prov_name, update in upkeep_garrison_updates:
                    await prov_queries.update_fortress(self.bot.db, prov_name, **update)

        from bot.cogs._order_base import buildings_in

        def _winter_shelter(clan: str, province: str | None, know: dict | None):
            """What a clan's tech, and buildings in a province it controls, save."""
            row = next(
                (
                    p
                    for p in state.provinces
                    if p.get("province_name") == province
                    and p.get("controlled_by") == clan
                ),
                None,
            )
            return game().bonus(
                "winter_loss_reduction", knowledge=know, buildings=buildings_in(row)
            )

        _ATTRITION_COLUMNS = game().winter_order
        base_loss_rate = game().combat["winter_loss_rate"]

        army_updates: list[tuple[str, dict]] = []
        gun_returns: dict[str, int] = {}

        for idx, army in enumerate(state.armies):
            clan = army.get("clan", "")
            army_name = army.get("army_name", f"Army {idx + 1}")
            if not clan:
                continue

            know = next((k for k in state.knowledge if k.get("clan") == clan), None)
            loss_rate = max(
                0, base_loss_rate - _winter_shelter(clan, army.get("location"), know)
            )

            # Total non-siege units
            total_units = sum(int(army.get(col) or 0) for col in _ATTRITION_COLUMNS)
            if total_units == 0:
                continue

            units_to_lose = math.ceil(total_units * loss_rate)
            if units_to_lose == 0:
                continue

            # Remove units from weakest type first
            update: dict = {}
            remaining_loss = units_to_lose
            firearms_lost = 0
            for col in _ATTRITION_COLUMNS:
                if remaining_loss <= 0:
                    break
                current = int(army.get(col) or 0)
                removed = min(current, remaining_loss)
                if removed > 0:
                    update[col] = current - removed
                    remaining_loss -= removed
                    if col in game().gun_units:
                        firearms_lost += removed

            army_updates.append((army_name, update))
            army.update(update)  # keep in-memory state consistent with DB write

            if firearms_lost:
                gun_returns[clan] = gun_returns.get(clan, 0) + firearms_lost

            orders_channel = self._get_named_channel(f"{clan.lower()}_orders")
            await self._post_to_channel(
                orders_channel,
                f"**Winter attrition** hits army **{army_name}** ({clan}): "
                f"**{units_to_lose}** of **{total_units}** units lost to the cold "
                f"(loss rate {round(loss_rate * 100)}%).",
            )

        if army_updates:
            await army_queries.update_armies_bulk(self.bot.db, army_updates)

        if gun_returns:
            clan_gun_updates: list[tuple[str, dict]] = []
            for clan_name, guns in gun_returns.items():
                clan_row = next(
                    (c for c in state.clans if c.get("clan_name") == clan_name), None
                )
                if clan_row is not None:
                    new_total = int(clan_row.get("gun_stockpile") or 0) + guns
                    clan_row["gun_stockpile"] = new_total
                    clan_gun_updates.append((clan_name, {"gun_stockpile": new_total}))
            if clan_gun_updates:
                await clan_queries.update_clans_bulk(self.bot.db, clan_gun_updates)

        # Apply attrition to garrison units in fortress_status
        from bot.services.queries import provinces as prov_queries

        fortress_attrition_updates: list[tuple[str, dict, str, int, float]] = []
        for fortress in state.fortress_status:
            prov_name = (fortress.get("province_name") or "").strip()
            if not prov_name:
                continue
            total_garrison = sum(
                int(fortress.get(col) or 0) for col in _ATTRITION_COLUMNS
            )
            if total_garrison == 0:
                continue
            prov_row = next(
                (p for p in state.provinces if p.get("province_name") == prov_name),
                None,
            )
            clan = prov_row.get("controlled_by", "") if prov_row else ""
            know = next((k for k in state.knowledge if k.get("clan") == clan), None)
            f_loss_rate = max(
                0, base_loss_rate - _winter_shelter(clan, prov_name, know)
            )
            units_to_lose = math.ceil(total_garrison * f_loss_rate)
            if units_to_lose == 0:
                continue
            update: dict = {}
            remaining_loss = units_to_lose
            for col in _ATTRITION_COLUMNS:
                if remaining_loss <= 0:
                    break
                current = int(fortress.get(col) or 0)
                removed = min(current, remaining_loss)
                if removed > 0:
                    update[col] = current - removed
                    remaining_loss -= removed
            if update:
                fortress_attrition_updates.append(
                    (prov_name, update, clan, units_to_lose, f_loss_rate)
                )
                fortress.update(update)

        for (
            prov_name,
            update,
            clan,
            units_to_lose,
            f_loss_rate,
        ) in fortress_attrition_updates:
            await prov_queries.update_fortress(self.bot.db, prov_name, **update)
            if clan:
                orders_channel = self._get_named_channel(f"{clan.lower()}_orders")
                await self._post_to_channel(
                    orders_channel,
                    f"**Winter attrition** hits the garrison in **{prov_name}**: "
                    f"**{units_to_lose}** unit(s) lost to the cold (loss rate {round(f_loss_rate * 100)}%).",
                )

    async def _regen_and_move_time_forward(self, state: GameState) -> None:
        """Last step in the resolve pipeline: regen stockpiles, automatic bonuses, advance the turn."""
        from bot.services.queries import (
            provinces as prov_queries,
            characters as char_queries,
            clans as clan_queries,
            game_state as gs_queries,
        )

        # ------------------------------------------------------------------
        # 1. Province stockpile regen
        # ------------------------------------------------------------------
        province_updates: list[tuple[str, dict]] = []
        for province in state.provinces:
            name = province.get("province_name", "")
            if not name:
                continue

            # Captured provinces (controlled by a clan other than the owner) are
            # frozen: neither stockpile regenerates until control is restored or
            # winter consolidation makes the controller the owner.
            owner = province.get("province_owner") or ""
            controller = province.get("controlled_by") or ""
            if owner and controller and owner != controller:
                continue

            def _regen(current_key: str, regen_key: str, cap_key: str) -> int | None:
                current = int(province.get(current_key) or 0)
                regen = int(province.get(regen_key) or 0)
                cap = int(province.get(cap_key) or 0)
                if regen <= 0 or current >= cap:
                    return None
                return min(current + regen, cap)

            update: dict = {}
            if name not in self._tax_consumed_provinces:
                new_tax = _regen(
                    "tax_stockpile_current", "tax_regen_per_turn", "tax_stockpile_cap"
                )
                if new_tax is not None:
                    update["tax_stockpile_current"] = new_tax
            if name not in self._mp_consumed_provinces:
                new_mp = _regen(
                    "manpower_stockpile_current",
                    "manpower_regen_per_turn",
                    "manpower_stockpile_cap",
                )
                if new_mp is not None:
                    update["manpower_stockpile_current"] = new_mp

            if update:
                province_updates.append((name, update))

        if province_updates:
            await prov_queries.update_provinces_bulk(self.bot.db, province_updates)

        # ------------------------------------------------------------------
        # 2. Authority: what titles give, less authority.decay (min 0)
        # ------------------------------------------------------------------
        authority_updates: list[tuple[str, dict]] = []
        decay = game().authority["decay"]
        for character in state.roster:
            discord_id = character.get("discord_id", "")
            if not discord_id:
                continue
            if character.get("status", "").lower() == "dead":
                continue
            current_auth = int(character.get("authority") or 0)
            earned = 0
            if (character.get("status") or "").lower() not in ("dead", "captured"):
                title = character.get("title")
                earned = int(game().officer(title, "authority_per_turn"))
            new_auth = max(0, current_auth + earned - decay)
            if new_auth != current_auth:
                authority_updates.append((discord_id, {"authority": new_auth}))

        if authority_updates:
            await char_queries.update_characters_bulk(self.bot.db, authority_updates)

        # ------------------------------------------------------------------
        # 3. Fortress points from tech and buildings
        # ------------------------------------------------------------------
        for know in state.knowledge:
            faction = know.get("clan", "")
            if not faction:
                continue
            fp_gain = self._per_turn(state, faction, "fortress_points")
            if not fp_gain:
                continue
            clan_row = next(
                (c for c in state.clans if c.get("clan_name") == faction), None
            )
            if not clan_row:
                continue
            current_fp = int(clan_row.get("fortress_points") or 0)
            await clan_queries.update_clan(
                self.bot.db, faction, fortress_points=current_fp + fp_gain
            )
            # Update in-memory so subsequent iterations see the updated value
            clan_row["fortress_points"] = current_fp + fp_gain

        # ------------------------------------------------------------------
        # 4. Ownership consolidation (seasons with the consolidate effect)
        #    Controlled provinces become Owned — effective next turn.
        # ------------------------------------------------------------------
        if game().is_consolidation_turn(state.current_turn):
            ownership_updates: list[tuple[str, dict]] = []
            umpire_ch = self._get_named_channel("umpire")
            for province in state.provinces:
                controlled_by = province.get("controlled_by", "")
                if not controlled_by:
                    continue
                name = province.get("province_name", "")
                if not name:
                    continue
                old_owner = province.get("province_owner", "")
                ownership_updates.append((name, {"province_owner": controlled_by}))
                if old_owner != controlled_by:
                    await self._post_to_channel(
                        umpire_ch,
                        f"**{name}** ownership changed to **{controlled_by}** (was **{old_owner}**) — winter consolidation.",
                    )

            if ownership_updates:
                await prov_queries.update_provinces_bulk(self.bot.db, ownership_updates)

        # ------------------------------------------------------------------
        # 5. Advance the turn counter
        # ------------------------------------------------------------------
        if state.current_turn >= game().turns_per_year:
            new_turn = 1
            new_year = state.current_year + 1
        else:
            new_turn = state.current_turn + 1
            new_year = state.current_year

        await gs_queries.set_turn_year(
            self.bot.db, new_turn=new_turn, new_year=new_year
        )

    async def _add_levies_to_province_army(
        self,
        *,
        faction: str,
        province_name: str,
        discord_id: str,
        state: GameState,
        levy_column: str,
        units_recruited: int,
        bonus_elites: int = 0,
        target_army_name: str | None = None,
    ) -> str:
        """Add levies to a clan army, creating a new one if needed.

        When target_army_name is given and found in state.armies, units are added
        to that army. If not found, a new army is created (fallback).
        When target_army_name is None (default), a new army is always created.
        Callers that do not pass target_army_name always get a new army.

        Special sentinel: target_army_name='Garrison' routes units directly into
        the fortress garrison for the province. Falls through to field army creation
        if no fortress exists at the province.
        """
        from bot.services.queries import armies as army_queries

        elite = game().default_elite  # what bonus_elites adds
        if target_army_name == "Garrison":
            fortress_row = next(
                (
                    f
                    for f in state.fortress_status
                    if f.get("province_name") == province_name
                ),
                None,
            )
            if fortress_row and int(fortress_row.get("fortress_level") or 0) > 0:
                from bot.services.queries import provinces as prov_queries

                garrison_update: dict = {
                    levy_column: int(fortress_row.get(levy_column) or 0)
                    + units_recruited
                }
                if bonus_elites:
                    garrison_update[elite] = (
                        int(fortress_row.get(elite) or 0) + bonus_elites
                    )
                await prov_queries.update_fortress(
                    self.bot.db, province_name, **garrison_update
                )
                fortress_row.update(garrison_update)
                return province_name
            # No fortress — fall through to normal field army creation.
            target_army_name = None

        existing = None
        if target_army_name:
            existing = next(
                (a for a in state.armies if a.get("army_name") == target_army_name),
                None,
            )

        if existing:
            army_name = existing["army_name"]
            update: dict = {
                levy_column: int(existing.get(levy_column) or 0) + units_recruited
            }
            if bonus_elites:
                update[elite] = int(existing.get(elite) or 0) + bonus_elites
            await army_queries.update_army(self.bot.db, army_name, **update)
            # Update in-memory so subsequent calls see the new counts.
            for army in state.armies:
                if army.get("army_name") == army_name:
                    army[levy_column] = update[levy_column]
                    if bonus_elites:
                        army[elite] = update[elite]
                    # Track units added to retreated armies for threshold check in resolve_battles.
                    if existing.get("retreated"):
                        army["_retreat_reinforcements"] = (
                            army.get("_retreat_reinforcements", 0)
                            + units_recruited
                            + bonus_elites
                        )
                    break
        else:
            new_army: dict = {
                "army_name": generate_name(),
                "location": province_name,
                "leader_id": discord_id,
                "clan": faction,
                levy_column: units_recruited,
            }
            if bonus_elites:
                new_army[elite] = new_army.get(elite, 0) + bonus_elites
            await army_queries.create_army(self.bot.db, new_army)
            state.armies.append(new_army)
            army_name = new_army["army_name"]
        return army_name

    # ------------------------------------------------------------------
    # Admin command
    # ------------------------------------------------------------------

    @app_commands.command(
        name="resolve",
        description="Run the full turn resolution pipeline. Admin only.",
    )
    @require_admin()
    async def resolve(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import game_state as gs_queries

            if self.resolution_running:
                await interaction.followup.send(
                    "A resolution is already running (possibly auto-resolve). "
                    "Wait for it to finish.",
                    ephemeral=True,
                )
                return
            await gs_queries.clear_res_scheduled_ts(self.bot.db)
            await self.run_resolution_exclusive()
            await interaction.followup.send("Turn resolved.", ephemeral=True)
        except ResolutionInProgressError:
            await interaction.followup.send(
                "A resolution is already running (possibly auto-resolve). "
                "Wait for it to finish.",
                ephemeral=True,
            )
        except Exception as e:
            logger.exception("resolution failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @app_commands.command(
        name="resolve-finish",
        description=(
            "Recover a /resolve that aborted mid post-resolution: run the "
            "remaining tail only. Admin only."
        ),
    )
    @require_admin()
    async def resolve_finish(self, interaction: discord.Interaction) -> None:
        """Re-run only the tail of the pipeline (post-resolution syncs onward).

        Use this when /resolve crashed *after* missions, passives and battles were
        already committed but *before* the turn counter advanced — re-running the
        whole pipeline would double-apply those. This runs exactly the steps that
        did not fire: colocation/role/channel/thread syncs, pillage, map post,
        letter dispatch, state setters, stockpile regen + turn advance, zero-unit
        army cleanup, clan reports, tech prompts.

        The syncs/pillage/letters half is idempotent — safe to re-run. Regen +
        turn advance (step 8) has NO per-turn guard; the Discord steps after it
        are isolated so a hiccup there won't abort past it, but if this command
        fails at or after regen, check the turn counter before retrying. Do NOT
        run it after a clean /resolve.
        """
        await interaction.response.defer(ephemeral=True)
        try:
            state_cog = self.bot.cogs.get("StateCog")

            async def _tail() -> None:
                # Instance state the tail expects (normally set up by run_resolution).
                # Reset only once we hold the resolution lock, so a concurrent run's
                # state is never clobbered. Start fresh: the syncs' _check_pillage
                # repopulates _tax_consumed_provinces for whatever it actually
                # drains this run, which is exactly what regen should then skip.
                self._tax_consumed_provinces = set()
                self._mp_consumed_provinces = set()
                self._absent_member_ids = getattr(self, "_absent_member_ids", set())
                await self._run_resolution_tail(state_cog, run_syncs=True)

            logger.info("resolve-finish: running resolution tail")
            await self._run_exclusive(_tail, clear_marker_on_failure=True)
            logger.info("resolve-finish: complete")
            await interaction.followup.send(
                "Resolution tail completed (syncs, pillage, letters, regen, "
                "turn advance, reports).",
                ephemeral=True,
            )
        except ResolutionInProgressError:
            await interaction.followup.send(
                "A resolution is already running. Wait for it to finish.",
                ephemeral=True,
            )
        except Exception as e:
            logger.exception("resolve-finish failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @app_commands.command(
        name="dry-resolve",
        description="Post a read-only sanity-check report of all queued orders. Admin only.",
    )
    @require_admin()
    async def dry_resolve(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import clans as clan_queries, queues

            state, diplo_queue, murder_queue = await asyncio.gather(
                self._fetch_game_state(),
                clan_queries.get_diplo_queue(self.bot.db),
                queues.get_murder_queue(self.bot.db),
            )

            chunks = _build_dry_run_report(state, diplo_queue, murder_queue)
            dry_run_channel = self._get_named_channel("dry_run")

            for chunk in chunks:
                await self._post_to_channel(dry_run_channel, chunk)

            await interaction.followup.send(
                "Dry run posted to dry-run channel.", ephemeral=True
            )
        except Exception as e:
            logger.exception("dry-resolve failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @app_commands.command(
        name="refresh-colos",
        description="Re-sync colocation channels to current player locations. Admin only.",
    )
    @require_admin()
    async def refresh_colos(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            state = await self._fetch_game_state()
            guild = self.bot.get_guild(self.bot.config.guild_id)
            if guild:
                await guild.chunk()
            await self._sync_jail_threads(state)
            await self._check_player_colocation(state)
            await self._sync_player_roles(state)
            await self._sync_diplomatic_channels(state)
            await self._sync_prisoner_channels(state)
            await self._sync_letter_threads(state)
            await interaction.followup.send(
                "Colocation channels, roles, jail threads, letter threads, and diplomatic channels refreshed.",
                ephemeral=True,
            )
        except Exception as e:
            logger.exception("refresh-colos failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(ResolversCog(bot))
