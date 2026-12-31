from __future__ import annotations
from bot.services.db import DatabaseService


async def get_game_state(db: DatabaseService) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM game_state")
    return dict(row) if row else None


async def set_turn_year(db: DatabaseService, *, new_turn: int, new_year: int) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE game_state SET current_turn = $1, current_year = $2",
            new_turn,
            new_year,
        )


async def set_shogun(db: DatabaseService, clan_name: str) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET shogun_clan = $1", clan_name)


async def set_locked(db: DatabaseService, locked: bool) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET locked = $1", locked)


async def set_deadline(db: DatabaseService, ts: int) -> None:
    """Set the turn deadline (Unix timestamp) and reset reminder-sent flags.

    Also clears any stale res_scheduled_ts: a new deadline means a new turn is
    open, so a leftover schedule from a previous lock must not fire mid-turn.
    """
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE game_state SET deadline_ts = $1, deadline_24h_sent = FALSE, deadline_6h_sent = FALSE, deadline_1h_sent = FALSE, res_scheduled_ts = NULL",
            ts,
        )


async def clear_deadline(db: DatabaseService) -> None:
    """Clear the deadline and reset reminder-sent flags."""
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE game_state SET deadline_ts = NULL, deadline_24h_sent = FALSE, deadline_6h_sent = FALSE, deadline_1h_sent = FALSE"
        )


async def set_deadline_reminder_sent(db: DatabaseService, which: str) -> None:
    """Mark a reminder as sent. `which` must be '24h', '6h', or '1h'."""
    sql = {
        "24h": "UPDATE game_state SET deadline_24h_sent = TRUE",
        "6h": "UPDATE game_state SET deadline_6h_sent = TRUE",
        "1h": "UPDATE game_state SET deadline_1h_sent = TRUE",
    }[which]
    async with db.acquire() as conn:
        await conn.execute(sql)


async def set_auto_res(db: DatabaseService, enabled: bool) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET auto_res = $1", enabled)


async def set_res_scheduled_ts(db: DatabaseService, ts: int) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET res_scheduled_ts = $1", ts)


async def clear_res_scheduled_ts(db: DatabaseService) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET res_scheduled_ts = NULL")


async def claim_res_scheduled(db: DatabaseService, now: int) -> bool:
    """Atomically clear res_scheduled_ts if it is due. Returns True if this
    caller claimed it — only one concurrent caller (e.g. overlapping bot
    instances during a redeploy) can ever get True for a given schedule.
    """
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE game_state SET res_scheduled_ts = NULL "
            "WHERE res_scheduled_ts IS NOT NULL AND res_scheduled_ts <= $1 "
            "RETURNING 1",
            now,
        )
    return row is not None


async def set_res_started_ts(db: DatabaseService, ts: int) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET res_started_ts = $1", ts)


async def clear_res_started_ts(db: DatabaseService) -> None:
    async with db.acquire() as conn:
        await conn.execute("UPDATE game_state SET res_started_ts = NULL")
