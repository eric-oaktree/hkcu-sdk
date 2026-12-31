from __future__ import annotations
from bot.services.db import DatabaseService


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
    return dict(row) if row else None


async def get_all_fortress_status(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM fortress_status")
    return [dict(r) for r in rows]


async def update_fortress(db: DatabaseService, province_name: str, **fields) -> None:
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE fortress_status SET {set_clause} WHERE province_name = $1",
            province_name,
            *vals,
        )


async def upsert_fortress(db: DatabaseService, province_name: str, **fields) -> None:
    """Insert a new fortress_status row or update it if one already exists."""
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    col_list = ", ".join(["province_name"] + cols)
    placeholder_list = ", ".join(f"${i + 1}" for i in range(len(cols) + 1))
    set_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols)
    async with db.acquire() as conn:
        await conn.execute(
            f"INSERT INTO fortress_status ({col_list}) VALUES ({placeholder_list}) "
            f"ON CONFLICT (province_name) DO UPDATE SET {set_clause}",
            province_name,
            *vals,
        )
