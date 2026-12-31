from __future__ import annotations
from bot.services.db import DatabaseService


async def get_all_building_types(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM building_types")
    return [dict(r) for r in rows]


async def get_all_terrain_types(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM terrain_types")
    return [dict(r) for r in rows]


async def get_all_titles(db: DatabaseService) -> list[str]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT title_name FROM titles")
    return [r["title_name"] for r in rows]
