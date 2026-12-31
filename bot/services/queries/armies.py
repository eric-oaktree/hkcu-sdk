from __future__ import annotations
from bot.services.db import DatabaseService
from bot.services.queries._units import flatten, insert_sql, update_sql

_COLUMNS = {"army_name", "location", "leader_id", "clan", "retreated"}


async def get_all_armies(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM armies")
    return [flatten(r) for r in rows]


async def get_clan_army_at_province(
    db: DatabaseService, clan: str, province_name: str
) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM armies WHERE clan = $1 AND location = $2",
            clan,
            province_name,
        )
    return flatten(row) if row else None


async def update_army(db: DatabaseService, army_name: str, **fields) -> None:
    if not fields:
        return
    sql, vals = update_sql("armies", "army_name", fields, _COLUMNS)
    async with db.acquire() as conn:
        await conn.execute(sql, army_name, *vals)


async def update_armies_bulk(
    db: DatabaseService, updates: list[tuple[str, dict]]
) -> None:
    async with db.acquire() as conn:
        async with conn.transaction():
            for army_name, fields in updates:
                if not fields:
                    continue
                sql, vals = update_sql("armies", "army_name", fields, _COLUMNS)
                await conn.execute(sql, army_name, *vals)


async def create_army(db: DatabaseService, army_data: dict) -> None:
    sql, vals = insert_sql("armies", army_data, _COLUMNS)
    async with db.acquire() as conn:
        await conn.execute(f"{sql} ON CONFLICT (army_name) DO NOTHING", *vals)


async def delete_army(db: DatabaseService, army_name: str) -> None:
    async with db.acquire() as conn:
        await conn.execute("DELETE FROM armies WHERE army_name = $1", army_name)
