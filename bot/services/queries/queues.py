from __future__ import annotations
from bot.services.db import DatabaseService


async def get_murder_queue(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM murder_queue")
    return [dict(r) for r in rows]


async def add_murder_entry(
    db: DatabaseService,
    discord_id: str,
    target_discord_id: str,
    secret: bool,
    entry_type: str,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "INSERT INTO murder_queue (discord_id, target_discord_id, secret, entry_type)"
            " VALUES ($1, $2, $3, $4)",
            discord_id,
            target_discord_id,
            secret,
            entry_type,
        )


async def delete_murder_entry(
    db: DatabaseService, discord_id: str, target_discord_id: str
) -> None:
    """Delete the first non-tombstone murder queue entry for executor+target."""
    async with db.acquire() as conn:
        await conn.execute(
            "DELETE FROM murder_queue WHERE discord_id = $1 AND target_discord_id = $2"
            " AND entry_type != 'capture_done'",
            discord_id,
            target_discord_id,
        )


async def clear_murder_queue(db: DatabaseService) -> None:
    async with db.acquire() as conn:
        await conn.execute("DELETE FROM murder_queue")
