from __future__ import annotations
from bot.services.db import DatabaseService
from bot.services.queries._units import flatten, insert_sql, update_sql

_FORTRESS_COLUMNS = {"province_name", "fortress_level", "siege_timer", "siege_status"}


async def get_province(db: DatabaseService, province_name: str) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM provinces WHERE province_name = $1", province_name
        )
    return dict(row) if row else None


async def get_all_provinces(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM provinces")
    return [dict(r) for r in rows]


async def update_province(db: DatabaseService, province_name: str, **fields) -> None:
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE provinces SET {set_clause} WHERE province_name = $1",
            province_name,
            *vals,
        )


async def update_provinces_bulk(
    db: DatabaseService, updates: list[tuple[str, dict]]
) -> None:
    async with db.acquire() as conn:
        async with conn.transaction():
            for province_name, fields in updates:
                if not fields:
                    continue
                cols = list(fields.keys())
                vals = list(fields.values())
                set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
                await conn.execute(
                    f"UPDATE provinces SET {set_clause} WHERE province_name = $1",
                    province_name,
                    *vals,
                )


async def get_all_connections(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM province_connections")
    return [dict(r) for r in rows]


async def get_fortress(db: DatabaseService, province_name: str) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM fortress_status WHERE province_name = $1", province_name
        )
    return flatten(row) if row else None


async def get_all_fortress_status(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM fortress_status")
    return [flatten(r) for r in rows]


async def update_fortress(db: DatabaseService, province_name: str, **fields) -> None:
    if not fields:
        return
    sql, vals = update_sql(
        "fortress_status", "province_name", fields, _FORTRESS_COLUMNS
    )
    async with db.acquire() as conn:
        await conn.execute(sql, province_name, *vals)


async def upsert_fortress(db: DatabaseService, province_name: str, **fields) -> None:
    """Insert a new fortress_status row or update it if one already exists."""
    if not fields:
        return
    sql, vals = insert_sql(
        "fortress_status",
        {"province_name": province_name, **fields},
        _FORTRESS_COLUMNS,
    )
    changed = [c for c in fields if c in _FORTRESS_COLUMNS]
    sets = [f"{c} = EXCLUDED.{c}" for c in changed]
    if len(changed) < len(fields):
        sets.append("units = fortress_status.units || EXCLUDED.units")
    async with db.acquire() as conn:
        await conn.execute(
            f"{sql} ON CONFLICT (province_name) DO UPDATE SET {', '.join(sets)}", *vals
        )
