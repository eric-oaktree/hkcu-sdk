from __future__ import annotations
from bot.services.db import DatabaseService


async def get_all_armies(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM armies")
    return [dict(r) for r in rows]


async def get_clan_army_at_province(
    db: DatabaseService, clan: str, province_name: str
) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM armies WHERE clan = $1 AND location = $2",
            clan,
            province_name,
        )
    return dict(row) if row else None


async def update_army(db: DatabaseService, army_name: str, **fields) -> None:
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE armies SET {set_clause} WHERE army_name = $1",
            army_name,
            *vals,
        )


async def update_armies_bulk(
    db: DatabaseService, updates: list[tuple[str, dict]]
) -> None:
    async with db.acquire() as conn:
        async with conn.transaction():
            for army_name, fields in updates:
                if not fields:
                    continue
                cols = list(fields.keys())
                vals = list(fields.values())
                set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
                await conn.execute(
                    f"UPDATE armies SET {set_clause} WHERE army_name = $1",
                    army_name,
                    *vals,
                )


async def create_army(db: DatabaseService, army_data: dict) -> None:
    cols = list(army_data.keys())
    vals = list(army_data.values())
    placeholders = ", ".join(f"${i + 1}" for i in range(len(cols)))
    col_list = ", ".join(cols)
    async with db.acquire() as conn:
        await conn.execute(
            f"INSERT INTO armies ({col_list}) VALUES ({placeholders})"
            " ON CONFLICT (army_name) DO NOTHING",
            *vals,
        )


async def delete_army(db: DatabaseService, army_name: str) -> None:
    async with db.acquire() as conn:
        await conn.execute("DELETE FROM armies WHERE army_name = $1", army_name)
