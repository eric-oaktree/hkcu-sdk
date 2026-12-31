from __future__ import annotations
from bot.services.db import DatabaseService


async def get_pending_letters(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM letters WHERE status = 'pending'")
    return [dict(r) for r in rows]


async def create_letter(db: DatabaseService, letter_data: dict) -> int:
    cols = list(letter_data.keys())
    vals = list(letter_data.values())
    placeholders = ", ".join(f"${i + 1}" for i in range(len(cols)))
    col_list = ", ".join(cols)
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            f"INSERT INTO letters ({col_list}) VALUES ({placeholders}) RETURNING id",
            *vals,
        )
    return row["id"]


async def mark_letter_sent(db: DatabaseService, letter_id: int) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE letters SET status = 'sent' WHERE id = $1", letter_id
        )


async def mark_letter_skipped(db: DatabaseService, letter_id: int) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE letters SET status = 'skipped' WHERE id = $1", letter_id
        )


async def get_letter_thread(db: DatabaseService, clan: str) -> str:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT letter_thread_id FROM clans WHERE clan_name = $1", clan
        )
    return row["letter_thread_id"] if row else ""


async def set_letter_thread(db: DatabaseService, clan: str, thread_id: str) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE clans SET letter_thread_id = $1 WHERE clan_name = $2",
            thread_id,
            clan,
        )


async def get_character_letter_thread(db: DatabaseService, discord_id: str) -> str:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT letter_thread_id FROM characters WHERE discord_id = $1", discord_id
        )
    return row["letter_thread_id"] if row else ""


async def set_character_letter_thread(
    db: DatabaseService, discord_id: str, thread_id: str
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE characters SET letter_thread_id = $1 WHERE discord_id = $2",
            thread_id,
            discord_id,
        )
