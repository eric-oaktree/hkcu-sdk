from __future__ import annotations
from bot.services.db import DatabaseService


async def get_all_knowledge(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM clan_knowledge")
    return [dict(r) for r in rows]


async def get_clan_knowledge(db: DatabaseService, clan: str) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM clan_knowledge WHERE clan = $1", clan)
    return dict(row) if row else None


async def update_clan_knowledge(db: DatabaseService, clan: str, **fields) -> None:
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE clan_knowledge SET {set_clause} WHERE clan = $1",
            clan,
            *vals,
        )
