from __future__ import annotations
from bot.services.db import DatabaseService


async def get_character(db: DatabaseService, discord_id: str) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM characters WHERE discord_id = $1", discord_id
        )
    return dict(row) if row else None


async def get_all_characters(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM characters")
    return [dict(r) for r in rows]


async def get_active_characters(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM characters WHERE status != 'dead'")
    return [dict(r) for r in rows]


async def update_character(db: DatabaseService, discord_id: str, **fields) -> None:
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE characters SET {set_clause} WHERE discord_id = $1",
            discord_id,
            *vals,
        )


async def upsert_character(db: DatabaseService, discord_id: str, **fields) -> None:
    """Insert or update a character row (upsert by discord_id)."""
    all_fields = {"discord_id": discord_id, **fields}
    cols = list(all_fields.keys())
    vals = list(all_fields.values())
    placeholders = ", ".join(f"${i+1}" for i in range(len(cols)))
    col_list = ", ".join(cols)
    update_clause = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "discord_id")
    async with db.acquire() as conn:
        await conn.execute(
            f"INSERT INTO characters ({col_list}) VALUES ({placeholders})"
            f" ON CONFLICT (discord_id) DO UPDATE SET {update_clause}",
            *vals,
        )


async def update_characters_bulk(
    db: DatabaseService, updates: list[tuple[str, dict]]
) -> None:
    """updates = list of (discord_id, {col: val}) pairs."""
    async with db.acquire() as conn:
        async with conn.transaction():
            for discord_id, fields in updates:
                if not fields:
                    continue
                cols = list(fields.keys())
                vals = list(fields.values())
                set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
                await conn.execute(
                    f"UPDATE characters SET {set_clause} WHERE discord_id = $1",
                    discord_id,
                    *vals,
                )


async def clear_faction_missions(db: DatabaseService, faction: str) -> list[dict]:
    """Clear mission/location/order_meta for every character in faction with an order.

    Returns the cleared characters with their previous order fields.
    """
    async with db.acquire() as conn:
        rows = await conn.fetch(
            """WITH old AS (
                   SELECT discord_id, mission, location, order_meta
                   FROM characters
                   WHERE faction = $1 AND mission <> ''
                   FOR UPDATE
               )
               UPDATE characters c
               SET mission = '', location = '', order_meta = ''
               FROM old
               WHERE c.discord_id = old.discord_id
               RETURNING c.discord_id, c.character_name,
                         old.mission, old.location, old.order_meta""",
            faction,
        )
    return [dict(r) for r in rows]


async def increment_captured_resolves(db: DatabaseService) -> None:
    """Add one resolve of captivity to every captured character (drives escape odds)."""
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE characters SET captured_resolves = captured_resolves + 1"
            " WHERE status = 'captured'"
        )
