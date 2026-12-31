"""Escape assists (who is helping which prisoner escape)."""

from __future__ import annotations

from bot.services.db import DatabaseService


async def get_assists(db: DatabaseService, prisoner_id: str) -> list[str]:
    """Discord ids of everyone assisting this prisoner's escape."""
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT assister_id FROM escape_assists WHERE prisoner_id = $1"
            " ORDER BY assister_id",
            prisoner_id,
        )
    return [r["assister_id"] for r in rows]


async def get_all_assists(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT prisoner_id, assister_id FROM escape_assists")
    return [dict(r) for r in rows]


async def add_assist(db: DatabaseService, prisoner_id: str, assister_id: str) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "INSERT INTO escape_assists (prisoner_id, assister_id) VALUES ($1, $2)"
            " ON CONFLICT DO NOTHING",
            prisoner_id,
            assister_id,
        )


async def remove_assist(
    db: DatabaseService, prisoner_id: str, assister_id: str
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "DELETE FROM escape_assists WHERE prisoner_id = $1 AND assister_id = $2",
            prisoner_id,
            assister_id,
        )


async def clear_assists(db: DatabaseService, prisoner_id: str) -> None:
    """Drop every assist for a prisoner (they were freed, escaped or died)."""
    async with db.acquire() as conn:
        await conn.execute(
            "DELETE FROM escape_assists WHERE prisoner_id = $1", prisoner_id
        )
