"""Nudge Framework — extensible polling-based system for time-triggered checks.

Adding a new nudge:
    1. Define an async function with signature: async def my_check(bot) -> bool
       Return True if the check fired, False otherwise.
    2. Append it to NUDGE_REGISTRY (or use the @register_nudge decorator).

The NudgeCog loop runs every 5 minutes after the bot is ready and executes all
registered checks in order. Each check is responsible for its own idempotency
(e.g., tracking "already sent" flags in the database).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Awaitable

import aiohttp
import datetime
import discord
from discord.ext import commands, tasks
from zoneinfo import ZoneInfo

from bot.game import game
from bot.services import railway_backup
from bot.services.railway_backup import create_backup

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

NUDGE_REGISTRY: list[Callable[..., Awaitable[bool]]] = []


def register_nudge(
    fn: Callable[..., Awaitable[bool]],
) -> Callable[..., Awaitable[bool]]:
    """Decorator that appends a nudge check to NUDGE_REGISTRY."""
    NUDGE_REGISTRY.append(fn)
    return fn


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _orders_channel(bot: commands.Bot, faction: str) -> discord.TextChannel | None:
    """Return the orders channel for a faction, or None if not configured."""
    channel_id = bot.config.channels.get(f"{faction.lower()}_orders")
    if not channel_id:
        return None
    return bot.get_channel(channel_id)


async def _get_unsubmitted_by_faction(bot: commands.Bot) -> dict[str, list[dict]]:
    """Return active, non-captured characters with no mission, grouped by faction."""
    from bot.services.queries import characters as char_queries

    all_chars = await char_queries.get_all_characters(bot.db)
    by_faction: dict[str, list[dict]] = {}
    for char in all_chars:
        if char.get("status") in ("dead", "captured"):
            continue
        if char.get("mission"):
            continue
        faction = char.get("faction", "")
        if not faction:
            continue
        by_faction.setdefault(faction, []).append(char)
    return by_faction


async def _send_invalid_location_warnings(bot: commands.Bot, label: str) -> None:
    """Warn per-player in their orders channel if their location is not a valid province."""
    from bot.services.queries import (
        characters as char_queries,
        provinces as prov_queries,
    )
    from bot.cogs.resolvers import is_npc_id

    all_provinces = await prov_queries.get_all_provinces(bot.db)
    valid_names: set[str] = {
        p["province_name"] for p in all_provinces if p.get("province_name")
    }

    all_chars = await char_queries.get_all_characters(bot.db)
    by_faction: dict[str, list[dict]] = {}
    for char in all_chars:
        if char.get("status") in ("dead", "captured"):
            continue
        location = char.get("location")
        if not location:
            continue
        if location in valid_names:
            continue
        faction = char.get("faction", "")
        if not faction:
            continue
        by_faction.setdefault(faction, []).append(char)

    for faction, chars in by_faction.items():
        channel = _orders_channel(bot, faction)
        if channel is None:
            logger.warning(
                "nudge: no orders channel for faction %r, skipping location check",
                faction,
            )
            continue
        for char in chars:
            discord_id = char.get("discord_id")
            char_name = char.get("character_name", "Unknown")
            location = char.get("location", "")
            if is_npc_id(discord_id):
                continue
            try:
                await channel.send(
                    f"<@{discord_id}> (**{char_name}**) has an invalid location **{location!r}** "
                    f"— please correct this before the deadline. ({label} reminder)"
                )
            except Exception:
                logger.exception(
                    "nudge: failed to send location warning to %s channel", faction
                )


async def _send_invalid_army_warnings(bot: commands.Bot, label: str) -> None:
    """Warn per-player in their orders channel if their order references an army that doesn't exist."""
    from bot.services.queries import characters as char_queries, armies as army_queries
    from bot.cogs.resolvers import is_npc_id

    all_armies = await army_queries.get_all_armies(bot.db)
    valid_army_names: set[str] = {
        a["army_name"] for a in all_armies if a.get("army_name")
    }

    all_chars = await char_queries.get_all_characters(bot.db)
    by_faction: dict[str, list[tuple[dict, str]]] = {}
    for char in all_chars:
        if char.get("status") in ("dead", "captured"):
            continue
        mission = char.get("mission", "")
        if mission not in ("move_army", "firearm_drill"):
            continue
        order_meta = char.get("order_meta", "")
        army_name = (
            order_meta.split(";")[0] if mission == "firearm_drill" else order_meta
        )
        if not army_name or army_name in valid_army_names:
            continue
        faction = char.get("faction", "")
        if not faction:
            continue
        by_faction.setdefault(faction, []).append((char, army_name))

    for faction, entries in by_faction.items():
        channel = _orders_channel(bot, faction)
        if channel is None:
            logger.warning(
                "nudge: no orders channel for faction %r, skipping army check", faction
            )
            continue
        for char, army_name in entries:
            discord_id = char.get("discord_id")
            char_name = char.get("character_name", "Unknown")
            if is_npc_id(discord_id):
                continue
            try:
                await channel.send(
                    f"<@{discord_id}> (**{char_name}**) has an order referencing army **{army_name!r}** "
                    f"which does not exist — please correct this before the deadline. ({label} reminder)"
                )
            except Exception:
                logger.exception(
                    "nudge: failed to send army warning to %s channel", faction
                )


async def _get_daimyo_by_faction(bot: commands.Bot) -> dict[str, dict]:
    """Return the active, player-controlled Daimyo of each faction."""
    from bot.services.queries import characters as char_queries
    from bot.cogs.resolvers import is_npc_id

    daimyos: dict[str, dict] = {}
    for char in await char_queries.get_all_characters(bot.db):
        if (char.get("title") or "").strip().lower() != "daimyo":
            continue
        if char.get("status") in ("dead", "captured"):
            continue
        if is_npc_id(char.get("discord_id")):
            continue
        faction = char.get("faction", "")
        if faction:
            daimyos.setdefault(faction, char)
    return daimyos


async def _send_order_reminders(bot: commands.Bot, label: str) -> None:
    """Post per-player reminder messages to each faction's orders channel.

    NPCs have no player to ping, so the faction's Daimyo (who sets NPC orders
    via `set_for`) is reminded about any NPC still without a mission.
    """
    from bot.cogs.resolvers import is_npc_id

    by_faction = await _get_unsubmitted_by_faction(bot)
    daimyos: dict[str, dict] | None = None
    for faction, chars in by_faction.items():
        channel = _orders_channel(bot, faction)
        if channel is None:
            logger.warning("nudge: no orders channel for faction %r, skipping", faction)
            continue
        mentions = " ".join(
            f"<@{c['discord_id']}>" for c in chars if not is_npc_id(c.get("discord_id"))
        )
        if mentions:
            try:
                await channel.send(
                    f"{mentions} please submit your orders for the turn. "
                    f"({label} reminder)"
                )
            except Exception:
                logger.exception(
                    "nudge: failed to send reminder to %s channel", faction
                )

        npc_names = [
            c.get("character_name") or "Unknown"
            for c in chars
            if is_npc_id(c.get("discord_id"))
        ]
        if not npc_names:
            continue
        if daimyos is None:
            daimyos = await _get_daimyo_by_faction(bot)
        daimyo = daimyos.get(faction)
        if daimyo is None:
            logger.info(
                "nudge: no player Daimyo for faction %r, skipping NPC reminder",
                faction,
            )
            continue
        names = ", ".join(f"**{n}**" for n in sorted(npc_names))
        try:
            await channel.send(
                f"<@{daimyo['discord_id']}> these NPCs have no orders yet: {names}. "
                f"Use the `set_for` option on an order command to assign them. "
                f"({label} reminder)"
            )
        except Exception:
            logger.exception(
                "nudge: failed to send NPC reminder to %s channel", faction
            )


# ---------------------------------------------------------------------------
# Built-in deadline nudge checks
# ---------------------------------------------------------------------------


async def _fire_reminder(
    bot: commands.Bot, key: str, offset: int, label: str, next_offset: int
) -> bool:
    """Send the `key` reminder once we're within `offset` seconds of the deadline.

    If we're already inside the next, tighter window (`next_offset`; 0 means the
    deadline itself) — e.g. the bot was down across this reminder's window — the
    reminder is marked sent without posting, so an outage never produces a burst
    of stale 24h/6h/1h pings at once. Only the tightest applicable one fires.
    """
    from bot.services.queries import game_state as gs_queries

    state = await gs_queries.get_game_state(bot.db)
    if not state:
        return False
    deadline_ts = state.get("deadline_ts")
    if not deadline_ts:
        return False
    if state.get(f"deadline_{key}_sent"):
        return False
    now = time.time()
    if now < deadline_ts - offset:
        return False
    if now >= deadline_ts - next_offset:
        logger.info("nudge: %s reminder window missed — marking sent, not posting", key)
        await gs_queries.set_deadline_reminder_sent(bot.db, key)
        return False

    logger.info("nudge: firing %s deadline reminder", key)
    await _send_order_reminders(bot, label)
    await _send_invalid_location_warnings(bot, label)
    await _send_invalid_army_warnings(bot, label)
    await gs_queries.set_deadline_reminder_sent(bot.db, key)
    return True


@register_nudge
async def _check_24h_reminder(bot: commands.Bot) -> bool:
    return await _fire_reminder(bot, "24h", 86400, "24-hour", 21600)


@register_nudge
async def _check_6h_reminder(bot: commands.Bot) -> bool:
    return await _fire_reminder(bot, "6h", 21600, "6-hour", 3600)


@register_nudge
async def _check_1h_reminder(bot: commands.Bot) -> bool:
    return await _fire_reminder(bot, "1h", 3600, "1-hour", 0)


@register_nudge
async def _check_deadline_lock(bot: commands.Bot) -> bool:
    from bot.services.queries import game_state as gs_queries

    state = await gs_queries.get_game_state(bot.db)
    if not state:
        return False
    deadline_ts = state.get("deadline_ts")
    if not deadline_ts:
        return False
    if time.time() < deadline_ts:
        return False

    already_locked = bool(state.get("locked"))
    deadlines_channel_id = bot.config.channels.get("deadlines")

    # Only lock and announce on first fire — skip if game is already locked
    # (re-fire can happen if clear_deadline failed on a prior poll).
    if not already_locked:
        logger.info("nudge: deadline reached — locking game")
        await gs_queries.set_locked(bot.db, True)
        bot.game_locked = True

        if deadlines_channel_id:
            channel = bot.get_channel(deadlines_channel_id)
            if channel:
                turn = state.get("current_turn", "?")
                try:
                    await channel.send(
                        f"Turn {turn} orders are now closed — Game Locked"
                    )
                except Exception:
                    logger.exception("nudge: failed to post deadline lock announcement")

    # If auto-resolve is enabled and not yet scheduled, schedule resolution
    # 5 minutes from now. Write res_scheduled_ts BEFORE clearing the deadline
    # so that a clear_deadline failure leaves the deadline set, allowing the
    # nudge to re-fire and retry the schedule write rather than leaving the
    # game permanently locked with no scheduled resolution.
    # The announcement is posted whenever the schedule is first written (even if
    # an admin had already locked early); a retry after a failed clear_deadline
    # finds res_scheduled_ts set and skips this block, so it never repeats.
    if state.get("auto_res") and state.get("res_scheduled_ts") is None:
        await gs_queries.set_res_scheduled_ts(bot.db, int(time.time()) + 300)
        logger.info("nudge: auto_res enabled — resolution scheduled in 5 minutes")
        if deadlines_channel_id:
            channel = bot.get_channel(deadlines_channel_id)
            if channel:
                try:
                    await channel.send(
                        "Resolution will run automatically in 5 minutes."
                    )
                except Exception:
                    logger.exception("nudge: failed to post auto-res scheduled message")

    # Clear deadline so this doesn't re-fire
    await gs_queries.clear_deadline(bot.db)

    return True


def _next_deadline_ts() -> int:
    """Current time + 2 days, at 19:00 in the pack's time zone."""
    now = datetime.datetime.now(tz=ZoneInfo(game().timezone))
    next_dt = (now + datetime.timedelta(days=2)).replace(
        hour=19, minute=0, second=0, microsecond=0
    )
    return int(next_dt.timestamp())


def _get_channels(bot: commands.Bot):
    umpire_ch_id = bot.config.channels.get("umpire")
    if not umpire_ch_id:
        logger.warning(
            "nudge: auto-resolve: no 'umpire' channel configured — operator notifications suppressed"
        )
    umpire_ch = bot.get_channel(umpire_ch_id) if umpire_ch_id else None
    if umpire_ch_id and umpire_ch is None:
        logger.error(
            "nudge: auto-resolve: umpire channel %s not in cache", umpire_ch_id
        )
    deadlines_ch_id = bot.config.channels.get("deadlines")
    deadlines_ch = bot.get_channel(deadlines_ch_id) if deadlines_ch_id else None
    return umpire_ch, deadlines_ch


async def _notify_operators(bot: commands.Bot, message: str) -> None:
    """Send to #umpire; fall back to #deadlines if umpire is unavailable."""
    umpire_ch, deadlines_ch = _get_channels(bot)
    for ch in (umpire_ch, deadlines_ch):
        if ch is None:
            continue
        try:
            await ch.send(message)
            return
        except Exception:
            logger.exception(
                "nudge: failed to send operator notification to channel %s", ch.id
            )


def _turn_key(state: dict | None) -> tuple:
    state = state or {}
    return (state.get("current_year"), state.get("current_turn"))


@register_nudge
async def _check_auto_resolve(bot: commands.Bot) -> bool:
    """Run the automated resolution pipeline when res_scheduled_ts has passed."""
    from bot.cogs.resolvers import ResolutionInProgressError
    from bot.services.queries import game_state as gs_queries

    state = await gs_queries.get_game_state(bot.db)
    if not state:
        return False
    if not state.get("auto_res"):
        return False
    res_scheduled_ts = state.get("res_scheduled_ts")
    if res_scheduled_ts is None:
        return False
    if time.time() < res_scheduled_ts:
        return False

    # Never resolve an open turn. A schedule surviving into an unlocked game is
    # stale (e.g. auto-res toggled off/on around a manual unlock) — discard it.
    if not state.get("locked"):
        logger.warning(
            "nudge: auto-resolve: res_scheduled_ts set but game is unlocked — discarding stale schedule"
        )
        try:
            await gs_queries.clear_res_scheduled_ts(bot.db)
        except Exception:
            logger.exception("nudge: auto-resolve: failed to clear stale schedule")
            return False
        await _notify_operators(
            bot,
            "Auto-resolve: discarded a stale resolution schedule because the game "
            "is unlocked. Nothing was resolved.",
        )
        return False

    # Atomically claim the schedule. Only one caller can win, so overlapping
    # bot instances (a redeploy) can't both resolve the same turn.
    try:
        claimed = await gs_queries.claim_res_scheduled(bot.db, int(time.time()))
    except Exception:
        logger.exception(
            "nudge: auto-resolve: failed to claim res_scheduled_ts — aborting to allow retry"
        )
        return False
    if not claimed:
        logger.info("nudge: auto-resolve: schedule already claimed elsewhere")
        return False

    umpire_ch, deadlines_ch = _get_channels(bot)

    resolvers_cog = bot.cogs.get("ResolversCog")
    if resolvers_cog is None:
        logger.error("nudge: auto-resolve: ResolversCog not loaded")
        await _notify_operators(
            bot,
            "Auto-resolve: **ResolversCog not loaded** — resolution cancelled. Game remains locked.",
        )
        return True
    if resolvers_cog.resolution_running:
        await _notify_operators(
            bot,
            "Auto-resolve: a resolution is already running (manual `/resolve`?) — "
            "auto-resolve skipped. Unlock and set the next deadline manually when it finishes.",
        )
        return True

    # --- Step 1: Backup, where one is set up ---
    backup_id = None
    try:
        if railway_backup.configured():
            async with aiohttp.ClientSession() as session:
                backup = await create_backup(session)
            backup_id = backup.get("id", "unknown")
            logger.info("nudge: auto-resolve backup complete: %r", backup_id)
    except Exception as e:
        logger.exception("nudge: auto-resolve backup failed")
        await _notify_operators(
            bot,
            f"Auto-resolve: **backup failed** — resolution cancelled. "
            f"Game remains locked.\nError: {e}",
        )
        return True

    # Notify umpire outside the backup try block so that
    # a Discord send error doesn't misclassify a successful backup as failed.
    if umpire_ch:
        try:
            await umpire_ch.send(
                f"Auto-resolve: backup complete (`{backup_id}`). Starting resolution..."
                if backup_id
                else "Auto-resolve: starting resolution. The bot made no backup first, "
                "because none is set up."
            )
        except Exception:
            logger.exception("nudge: failed to send resolution start message")

    # --- Step 2: Resolution ---
    turn_before = _turn_key(state)
    try:
        await resolvers_cog.run_resolution_exclusive()
        logger.info("nudge: auto-resolve resolution complete")
    except ResolutionInProgressError:
        await _notify_operators(
            bot,
            "Auto-resolve: a resolution started concurrently (manual `/resolve`?) — "
            "auto-resolve skipped. Unlock and set the next deadline manually when it finishes.",
        )
        return True
    except Exception as e:
        logger.exception("nudge: auto-resolve resolution failed")
        try:
            turn_after = _turn_key(await gs_queries.get_game_state(bot.db))
        except Exception:
            logger.exception(
                "nudge: auto-resolve: failed to re-read turn after failure"
            )
            turn_after = None

        year_b, turn_b = turn_before
        if turn_after is None:
            guidance = (
                "Could not read the turn counter — **check it before re-running anything**: "
                f"it was Turn {turn_b} {year_b} before resolution."
            )
        elif turn_after != turn_before:
            year_a, turn_a = turn_after
            guidance = (
                f"The failure happened **after** the turn advanced (Turn {turn_b} {year_b} → "
                f"Turn {turn_a} {year_a}). **Do NOT run `/resolve` or `/resolve-finish`** — "
                "both would re-apply the turn. Re-run only the remaining cosmetic steps "
                "(clan reports, `/tech-check`) if needed, then unlock and set the deadline."
            )
        else:
            restore = (
                f"restore backup `{backup_id}`"
                if backup_id
                else ("restore your own database backup, if you have one,")
            )
            guidance = (
                f"The turn counter did **not** advance (still Turn {turn_b} {year_b}). "
                "If missions/battles already committed, use `/resolve-finish`; otherwise "
                f"{restore} and re-run `/resolve`."
            )
        await _notify_operators(
            bot,
            f"Auto-resolve: **resolution failed** — game remains locked. "
            f"Admin intervention required.\nError: {e}\n{guidance}",
        )
        return True

    # --- Step 3: Set next deadline, then unlock ---
    # Deadline first: if it fails the game stays locked (safe) rather than
    # being open with no deadline to ever lock it again.
    try:
        new_ts = _next_deadline_ts()
        await gs_queries.set_deadline(bot.db, new_ts)
        await gs_queries.set_locked(bot.db, False)
        bot.game_locked = False
    except Exception as e:
        logger.exception("nudge: auto-resolve: failed to set deadline / unlock")
        await _notify_operators(
            bot,
            "Auto-resolve: resolution **completed**, but setting the next deadline or "
            f"unlocking failed. Do NOT re-resolve. Run `/admin set-deadline` and "
            f"`/state lock false` manually.\nError: {e}",
        )
        return True

    # Announce in #deadlines
    if deadlines_ch:
        try:
            state2 = await gs_queries.get_game_state(bot.db)
            turn = (state2 or {}).get("current_turn", "?")
            year = (state2 or {}).get("current_year", "?")
            await deadlines_ch.send(
                f"**Turn {turn} {year} Deadline:** <t:{new_ts}:F> (<t:{new_ts}:R>)"
            )
        except Exception:
            logger.exception("nudge: failed to post new deadline announcement")

    # Notify umpire
    if umpire_ch:
        try:
            await umpire_ch.send(
                f"Auto-resolve: resolution complete. Game unlocked. "
                f"Next deadline: <t:{new_ts}:F> (<t:{new_ts}:R>)"
            )
        except Exception:
            logger.exception("nudge: failed to send auto-resolve complete message")

    logger.info("nudge: auto-resolve complete — game unlocked, deadline %d", new_ts)
    return True


async def _warn_interrupted_resolution(bot: commands.Bot) -> None:
    """On startup: if res_started_ts is still set, a resolution was interrupted
    (crash, redeploy, cancellation). Tell the operators; never auto-retry."""
    from bot.services.queries import game_state as gs_queries

    resolvers_cog = bot.cogs.get("ResolversCog")
    if resolvers_cog is not None and getattr(
        resolvers_cog, "resolution_running", False
    ):
        return  # running in this process right now (e.g. this cog was reloaded)
    try:
        state = await gs_queries.get_game_state(bot.db)
    except Exception:
        logger.exception("nudge: failed to check for interrupted resolution")
        return
    started = (state or {}).get("res_started_ts")
    if not started:
        return
    logger.error("nudge: resolution started at %s never finished", started)
    await _notify_operators(
        bot,
        f"⚠️ A turn resolution started <t:{started}:F> (<t:{started}:R>) never finished — "
        f"the bot likely restarted mid-run (if another instance is still resolving during "
        f"a deploy, ignore this until it finishes). Game lock: "
        f"{'locked' if (state or {}).get('locked') else 'unlocked'}. Check the turn "
        f"counter, then use `/resolve-finish` or restore a backup and `/resolve`.",
    )


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------


class NudgeCog(commands.Cog):
    """Runs all registered nudge checks on a 5-minute polling loop."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def cog_load(self) -> None:
        self._loop.start()

    def cog_unload(self) -> None:
        self._loop.cancel()

    @tasks.loop(minutes=5)
    async def _loop(self) -> None:
        for check in NUDGE_REGISTRY:
            try:
                await check(self.bot)
            except Exception:
                logger.exception(
                    "nudge: check %s raised an unexpected error", check.__name__
                )

    @_loop.before_loop
    async def _before_loop(self) -> None:
        await self.bot.wait_until_ready()
        await _warn_interrupted_resolution(self.bot)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(NudgeCog(bot))
