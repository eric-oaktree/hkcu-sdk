"""Jail: prisoner threads, capture/execution odds and escape rules.

Every prisoner gets one private thread in a single ``#jail`` channel. The thread
outlives capital moves and transfers between clans: only its members change
(the prisoner, plus the captor clan's active members where the prisoner is held).

Shared by the order cogs (instant capture, release, transfer, escape) and the
resolver (battle/spy captures, fallen capitals, the per-resolve jail sync).
Not auto-loaded as a cog.
"""

from __future__ import annotations

import logging
from collections import deque

import discord
from bot.game import game

logger = logging.getLogger(__name__)

JAIL_CHANNEL_KEY = "jail"
JAIL_CHANNEL_NAME = "jail"

# d20 roll for captures and executions: succeed on roll <= threshold.
BASE_THRESHOLD = 18
AUTHORITY_SWING = 5
SECRET_PENALTY = 4
LEADS_ARMY_PENALTY = 3
FOREIGN_PENALTY = 3

# /econ recruit-character order_meta for reviving a dead player instead of an NPC.
REVIVE_META_PREFIX = "revive:"

ESCAPE_PCT_PER_RESOLVE = 5
ESCAPE_AUTHORITY_PER_PCT = 10  # +1% per resolve for every 10 Authority
ESCAPE_MAX_PCT = 80

# Assist escape (free, per prisoner) is a betrayal: a non-Daimyo member of the
# captor's own clan secretly helps a prisoner their clan holds. Each assister
# adds Authority × 0.4%, up to +20% at 50 Authority; all assists together add at
# most +20%, so the final chance can reach 100%. On a successful escape each
# assister is revealed to their own clan with a (100 − Authority)% chance.
ASSIST_MAX_PCT = 20
ASSIST_FULL_AUTHORITY = 50

# Rescue: a member of the prisoner's own clan with a pending Infiltrate Province
# order on the province where the prisoner is held adds 25% + 2% per Authority,
# up to +75% at 25 Authority. Only the best infiltrator counts. On a successful
# escape the infiltrators go home with them.
RESCUE_BASE_PCT = 25
RESCUE_PCT_PER_AUTHORITY = 2
RESCUE_BONUS_PCT = 75  # cap
RESCUE_MISSION = "infiltrate_province"

# Guards (captor Daimyo, per prisoner): every 2 Mon per turn cuts escape by 5%.
GUARD_MON_PER_STEP = 2
GUARD_PCT_PER_STEP = 5
GUARD_MAX_MON = 40  # −100%: enough to cancel even a fully assisted 100%

# Everyone in a jail thread (prisoner and captors) needs to view #jail itself,
# or Discord hides the thread from them. #jail holds only private threads, so
# this exposes nothing else: they can write only inside threads they belong to,
# and can't post in the channel, open threads or react.
JAIL_ACCESS_OVERWRITE = discord.PermissionOverwrite(
    view_channel=True,
    read_message_history=True,
    send_messages=False,
    send_messages_in_threads=True,
    create_public_threads=False,
    create_private_threads=False,
    add_reactions=False,
)
PRISONER_JAIL_OVERWRITE = JAIL_ACCESS_OVERWRITE

BOT_JAIL_OVERWRITE = discord.PermissionOverwrite(
    view_channel=True,
    read_message_history=True,
    send_messages=True,
    send_messages_in_threads=True,
    create_private_threads=True,
    manage_threads=True,
    manage_permissions=True,
)

# Discord archives an idle thread after this many minutes (7 days, the maximum).
# Archived threads refuse member changes, so the sync also unarchives them.
THREAD_AUTO_ARCHIVE_MINUTES = 10080


# ---------------------------------------------------------------------------
# Odds
# ---------------------------------------------------------------------------


def roll_threshold(
    executor_authority: int,
    target_authority: int,
    *,
    secret: bool,
    leads_army: bool,
    foreign: bool,
) -> tuple[int, list[str]]:
    """Return the d20 success threshold and the modifier labels (for umpire logs)."""
    authority_diff = max(
        -AUTHORITY_SWING,
        min(AUTHORITY_SWING, int(executor_authority) - int(target_authority)),
    )
    threshold = BASE_THRESHOLD + authority_diff
    parts: list[str] = []
    if authority_diff:
        parts.append(f"authority {authority_diff:+d}")
    if secret:
        threshold -= SECRET_PENALTY
        parts.append(f"secret −{SECRET_PENALTY}")
    if leads_army:
        threshold -= LEADS_ARMY_PENALTY
        parts.append(f"leads army −{LEADS_ARMY_PENALTY}")
    if foreign:
        threshold -= FOREIGN_PENALTY
        parts.append(f"foreign −{FOREIGN_PENALTY}")
    return max(1, min(20, threshold)), parts


def visible_breakdown(
    *, secret: bool, leads_army: bool, foreign: bool
) -> list[tuple[str, int]]:
    """Modifiers a player may see. Target Authority is secret, so it is shown
    at its worst case (the −5 floor), which makes the result a guaranteed minimum."""
    rows = [("Base", BASE_THRESHOLD), ("Authority (worst case)", -AUTHORITY_SWING)]
    if foreign:
        rows.append(("Foreign", -FOREIGN_PENALTY))
    if leads_army:
        rows.append(("Leads army", -LEADS_ARMY_PENALTY))
    if secret:
        rows.append(("Secret", -SECRET_PENALTY))
    return rows


def min_threshold(*, secret: bool, leads_army: bool, foreign: bool) -> int:
    total = sum(
        v
        for _, v in visible_breakdown(
            secret=secret, leads_army=leads_army, foreign=foreign
        )
    )
    return max(1, min(20, total))


def min_chance_pct(*, secret: bool, leads_army: bool, foreign: bool) -> int:
    return 5 * min_threshold(secret=secret, leads_army=leads_army, foreign=foreign)


def escape_rate(authority: int | None) -> int:
    """Escape chance gained per resolve captured: 5% + 1% per 10 Authority."""
    return (
        ESCAPE_PCT_PER_RESOLVE + max(0, int(authority or 0)) // ESCAPE_AUTHORITY_PER_PCT
    )


def escape_chance(captured_resolves: int | None, authority: int | None = 0) -> int:
    """Escape chance in percent: resolves captured × escape_rate, capped at 80%."""
    resolves = max(0, int(captured_resolves or 0))
    return min(ESCAPE_MAX_PCT, resolves * escape_rate(authority))


def assist_bonus(authority: int | None) -> int:
    """One assister's bonus in percent: Authority × 0.4, capped at +20% (50 Authority)."""
    auth = max(0, int(authority or 0))
    return min(ASSIST_MAX_PCT, auth * ASSIST_MAX_PCT // ASSIST_FULL_AUTHORITY)


def reveal_chance(authority: int | None) -> int:
    """Chance an assister is exposed when the prisoner escapes: 100% − Authority%."""
    return max(0, min(100, 100 - int(authority or 0)))


def guard_reduction(guard_mon: int | None) -> int:
    """Escape-chance reduction in percent for a guard of this many Mon per turn."""
    return GUARD_PCT_PER_STEP * (max(0, int(guard_mon or 0)) // GUARD_MON_PER_STEP)


def eligible_assisters(
    prisoner: dict, assister_ids: list[str], roster: list[dict]
) -> list[dict]:
    """Assisters who still count: free, non-Daimyo players of the captor's clan."""
    wanted = set(assister_ids)
    faction = prisoner.get("capturing_clan") or ""
    return [
        r
        for r in roster
        if str(r.get("discord_id")) in wanted
        and not _is_npc(str(r.get("discord_id", "")))
        and faction
        and r.get("faction") == faction
        and (r.get("status") or "").lower() == "active"
        and (r.get("title") or "") != game().leader_title
    ]


def rescue_bonus(authority: int | None) -> int:
    """One infiltrator's rescue bonus: 25% + 2% per Authority, capped at +75%."""
    auth = max(0, int(authority or 0))
    return min(RESCUE_BONUS_PCT, RESCUE_BASE_PCT + RESCUE_PCT_PER_AUTHORITY * auth)


def eligible_rescuers(prisoner: dict, roster: list[dict]) -> list[dict]:
    """Free members of the prisoner's clan infiltrating the province they're held in."""
    faction = prisoner.get("faction") or ""
    held_at = (prisoner.get("current_location") or "").strip()
    if not faction or not held_at:
        return []
    return [
        r
        for r in roster
        if r.get("faction") == faction
        and str(r.get("discord_id")) != str(prisoner.get("discord_id"))
        and (r.get("status") or "").lower() == "active"
        and r.get("mission") == RESCUE_MISSION
        and (r.get("location") or "").strip() == held_at
    ]


def escape_odds(
    prisoner: dict, assisters: list[dict], rescuers: list[dict] | None = None
) -> dict:
    """Full escape breakdown: base (≤80) + assist (≤20) + rescue (75) − guard, 0–100."""
    base = escape_chance(prisoner.get("captured_resolves"), prisoner.get("authority"))
    assist = min(
        ASSIST_MAX_PCT, sum(assist_bonus(a.get("authority")) for a in assisters)
    )
    guard = guard_reduction(prisoner.get("escape_guard_mon"))
    rescue = max((rescue_bonus(r.get("authority")) for r in rescuers or []), default=0)
    return {
        "base": base,
        "rate": escape_rate(prisoner.get("authority")),
        "assist": assist,
        "assisters": len(assisters),
        "guard": guard,
        "guard_mon": int(prisoner.get("escape_guard_mon") or 0),
        "rescue": rescue,
        "rescuers": len(rescuers or []),
        "final": max(0, min(100, base + assist + rescue - guard)),
    }


def escape_destination(
    character: dict,
    captor: str,
    clans: list[dict],
    provinces: list[dict],
    connections: list[dict],
) -> str | None:
    """Where an escaped prisoner ends up.

    Their own capital, unless the captor controls it; otherwise the nearest
    province (by connections from where they are held) the captor doesn't
    control, preferring ones their own clan controls, then alphabetical.
    """
    controllers = {p.get("province_name"): p.get("controlled_by") for p in provinces}
    faction = character.get("faction") or ""
    capital = next(
        (c.get("capital") for c in clans if c.get("clan_name") == faction), ""
    )
    if capital and controllers.get(capital) != captor:
        return capital

    graph: dict[str, set[str]] = {}
    for edge in connections:
        a, b = edge.get("province_a"), edge.get("province_b")
        if a and b:
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)

    start = (character.get("current_location") or "").strip()
    if not start:
        return None
    seen = {start}
    frontier = deque([start])
    while frontier:
        layer = list(frontier)
        frontier.clear()
        candidates = []
        for province in layer:
            for nxt in graph.get(province, ()):
                if nxt in seen:
                    continue
                seen.add(nxt)
                frontier.append(nxt)
                if controllers.get(nxt) != captor:
                    candidates.append(nxt)
        if candidates:
            return sorted(candidates, key=lambda p: (controllers.get(p) != faction, p))[
                0
            ]
    return None


# ---------------------------------------------------------------------------
# Discord: jail channel and threads
# ---------------------------------------------------------------------------


def _is_npc(discord_id: str) -> bool:
    from bot.cogs.resolvers import is_npc_id

    return is_npc_id(discord_id)


async def get_jail_channel(bot, guild: "discord.Guild"):
    """Return the #jail channel: the configured one, else find or create it."""
    ch_id = bot.config.channels.get(JAIL_CHANNEL_KEY)
    if ch_id:
        channel = bot.get_channel(int(ch_id))
        if channel is not None:
            return channel
        logger.warning("get_jail_channel: configured channel %s not found", ch_id)
    channel = discord.utils.get(guild.text_channels, name=JAIL_CHANNEL_NAME)
    if channel is not None:
        return channel
    # Hiding the channel from @everyone also hides it from the bot unless it has
    # Administrator, so give the bot what it needs to run the threads.
    return await guild.create_text_channel(
        name=JAIL_CHANNEL_NAME,
        overwrites={
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            guild.me: BOT_JAIL_OVERWRITE,
        },
        reason="Jail channel for prisoner threads",
    )


def is_jail_channel(bot, channel) -> bool:
    ch_id = bot.config.channels.get(JAIL_CHANNEL_KEY)
    if ch_id and getattr(channel, "id", None) == int(ch_id):
        return True
    return getattr(channel, "name", None) == JAIL_CHANNEL_NAME


async def fetch_thread(bot, guild: "discord.Guild", thread_id):
    """Resolve a thread by id (cached or archived), or None if it is gone."""
    if not thread_id:
        return None
    try:
        thread = guild.get_thread(int(thread_id))
        if thread is None:
            thread = await bot.fetch_channel(int(thread_id))
        return thread
    except Exception:
        return None


async def close_thread(bot, guild: "discord.Guild", thread_id) -> None:
    """Archive and lock a finished jail thread, keeping its history. Best effort."""
    if not thread_id:
        return
    try:
        thread = guild.get_thread(int(thread_id))
        if thread is None:
            thread = await bot.fetch_channel(int(thread_id))
        await thread.edit(archived=True, locked=True)
    except Exception:
        logger.warning("close_thread: could not close %s", thread_id, exc_info=True)


async def _resolve_member(guild, discord_id: str, absent_member_ids=None):
    """Find a member; a 404 is remembered in absent_member_ids, transient errors skip."""
    if _is_npc(discord_id):
        return None
    try:
        mid = int(discord_id)
    except (TypeError, ValueError):
        return None
    if absent_member_ids is not None and mid in absent_member_ids:
        return None
    member = guild.get_member(mid)
    if member is not None:
        return member
    try:
        return await guild.fetch_member(mid)
    except discord.NotFound:
        logger.warning("jail: member %s not found in guild", discord_id)
        if absent_member_ids is not None:
            absent_member_ids.add(mid)
    except discord.HTTPException as exc:
        logger.warning("jail: transient error fetching member %s (%s)", discord_id, exc)
    return None


async def sync_thread_members(
    bot,
    guild,
    thread,
    prisoner_id: str,
    captor: str,
    held_at: str,
    roster: list[dict],
    absent_member_ids=None,
) -> None:
    """Make the thread's player members exactly: the prisoner + active captors at held_at.

    Only roster players are removed, so umpires who joined the thread stay.
    """
    allowed = {str(prisoner_id)}
    for other in roster:
        other_id = str(other.get("discord_id", ""))
        if (
            not _is_npc(other_id)
            and other.get("faction") == captor
            and (other.get("status") or "").lower() == "active"
            and (other.get("current_location") or "").strip() == held_at
        ):
            allowed.add(other_id)

    # Discord refuses to add or remove members of an archived thread, and an idle
    # jail thread archives itself. Reopen it (a closed, locked one stays closed).
    if getattr(thread, "archived", False) and not getattr(thread, "locked", False):
        try:
            await thread.edit(archived=False)
        except Exception:
            logger.warning("jail: could not unarchive thread %s", thread.id)

    try:
        current = {str(m.id) for m in await thread.fetch_members()}
    except Exception:
        current = set()

    roster_ids = {str(r.get("discord_id", "")) for r in roster}
    for stale in current - allowed:
        if stale in roster_ids:
            try:
                await thread.remove_user(discord.Object(id=int(stale)))
            except Exception:
                logger.warning("jail: could not remove %s from thread", stale)

    parent = getattr(thread, "parent", None)
    for member_id in sorted(allowed):
        member = await _resolve_member(guild, member_id, absent_member_ids)
        if member is None:
            continue
        # Channel access first: Discord won't show (or accept a member into) a
        # private thread whose parent channel they can't view.
        if parent is not None:
            try:
                if member not in parent.overwrites:
                    await parent.set_permissions(
                        member, overwrite=JAIL_ACCESS_OVERWRITE
                    )
            except Exception:
                logger.warning("jail: could not grant #jail access to %s", member_id)
        if member_id in current:
            continue
        try:
            await thread.add_user(member)
        except Exception:
            logger.warning("jail: could not add %s to thread", member_id)


async def open_thread(
    bot,
    guild: "discord.Guild",
    captured_discord_id: str,
    character_name: str,
    capturing_faction: str,
    absent_member_ids: "set[int] | None" = None,
    *,
    held_at: str | None = None,
) -> "str | None":
    """Give a prisoner a working jail thread held by ``capturing_faction``.

    Reuses the prisoner's thread if it is in #jail (reopening it if archived),
    otherwise creates one and archives the old. Persists capturing_clan and
    jail_thread_id, syncs members (captors at ``held_at``, default the captor's
    capital) and tells the captor clan where the thread is.

    Returns the captor's capital, or None on failure (callers retry next resolve).
    """
    from bot.services.queries import characters as char_queries
    from bot.services.queries import clans as clans_queries

    try:
        clan_row = await clans_queries.get_clan(bot.db, capturing_faction)
        capital = (clan_row or {}).get("capital", "")
        if not capital:
            logger.warning("open_thread: clan %r has no capital", capturing_faction)
            return None

        jail = await get_jail_channel(bot, guild)
        if jail is None:
            logger.warning("open_thread: no jail channel")
            return None

        row = await char_queries.get_character(bot.db, captured_discord_id) or {}
        old_id = row.get("jail_thread_id")
        thread = await fetch_thread(bot, guild, old_id)
        if thread is not None and getattr(thread, "parent_id", None) != jail.id:
            await close_thread(bot, guild, old_id)  # legacy colocation thread
            thread = None

        member = await _resolve_member(guild, captured_discord_id, absent_member_ids)
        # The overwrite must exist before Discord accepts the prisoner in the thread.
        if member is not None:
            await jail.set_permissions(member, overwrite=JAIL_ACCESS_OVERWRITE)

        if thread is None:
            thread = await jail.create_thread(
                name=f"{character_name} - Jail"[:100],
                type=discord.ChannelType.private_thread,
                invitable=False,
                auto_archive_duration=THREAD_AUTO_ARCHIVE_MINUTES,
            )
        elif getattr(thread, "archived", False) or getattr(thread, "locked", False):
            await thread.edit(archived=False, locked=False)

        await char_queries.update_character(
            bot.db,
            captured_discord_id,
            capturing_clan=capturing_faction,
            jail_thread_id=thread.id,
        )
        await _announce(
            bot,
            guild,
            thread,
            captured_discord_id,
            held_at or capital,
            character_name,
            capturing_faction,
            absent_member_ids,
        )
        return capital
    except Exception:
        logger.warning(
            "open_thread: failed for %r held by %r",
            captured_discord_id,
            capturing_faction,
            exc_info=True,
        )
        return None


async def _announce(
    bot,
    guild,
    thread,
    prisoner_id: str,
    held_at: str,
    character_name: str,
    captor: str,
    absent_member_ids=None,
) -> None:
    """Sync thread members and tell the captor clan where the thread is. Best effort."""
    from bot.services.queries import characters as char_queries

    try:
        roster = await char_queries.get_all_characters(bot.db)
        await sync_thread_members(
            bot, guild, thread, prisoner_id, captor, held_at, roster, absent_member_ids
        )
        channel_id = bot.config.channels.get(f"{captor.lower()}_orders")
        orders = bot.get_channel(int(channel_id)) if channel_id else None
        if orders is None:
            logger.warning("jail announce: no orders channel for %r", captor)
            return
        await orders.send(
            f"🔒 **{character_name}** is held in **{held_at}**. "
            f"Their jail thread is {thread.mention}.\n"
            f"Clan members in **{held_at}** can see it, and anyone who arrives "
            "there is added at the next resolve."
        )
    except Exception:
        logger.warning(
            "jail announce: failed for %r held by %r",
            character_name,
            captor,
            exc_info=True,
        )
