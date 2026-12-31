"""Knowledge and tech levels per clan.

Tech levels are stored in the ``tech_levels`` JSONB column, keyed by tree slot.
Rows returned here have them flattened (``row["warfare"]``), with 0 for any tree of
the pack that has no level yet. Updates take tree slots as keywords the same way.
"""

from __future__ import annotations

import json

from bot.game import game
from bot.services.db import DatabaseService

_COLUMNS = {"knowledge", "techs_unlocked"}


def _flatten(record) -> dict:
    row = dict(record)
    levels = row.pop("tech_levels", None) or {}
    if isinstance(levels, str):  # asyncpg returns JSONB as text
        levels = json.loads(levels)
    return dict.fromkeys(game().trees, 0) | levels | row


async def get_all_knowledge(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM clan_knowledge")
    return [_flatten(r) for r in rows]


async def get_clan_knowledge(db: DatabaseService, clan: str) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM clan_knowledge WHERE clan = $1", clan)
    return _flatten(row) if row else None


async def create_clan_knowledge(conn, clan: str) -> dict:
    """Make sure a clan has a knowledge row. Returns a blank one, flattened."""
    levels = dict.fromkeys(game().trees, 0)
    await conn.execute(
        "INSERT INTO clan_knowledge (clan, tech_levels) VALUES ($1, $2::jsonb) "
        "ON CONFLICT (clan) DO NOTHING",
        clan,
        json.dumps(levels),
    )
    return {"clan": clan, "knowledge": 0, "techs_unlocked": 0, **levels}


async def update_clan_knowledge(db: DatabaseService, clan: str, **fields) -> None:
    """Set columns and tech levels, e.g. ``knowledge=10, warfare=2``."""
    if not fields:
        return
    levels = {k: v for k, v in fields.items() if k not in _COLUMNS}
    unknown = sorted(set(levels) - set(game().trees))
    if unknown:
        raise ValueError(f"not a knowledge column or tech tree: {', '.join(unknown)}")
    sets, vals = [], []
    for column in fields:
        if column in _COLUMNS:
            vals.append(fields[column])
            sets.append(f"{column} = ${len(vals) + 1}")
    if levels:
        vals.append(json.dumps(levels))
        sets.append(f"tech_levels = tech_levels || ${len(vals) + 1}::jsonb")
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE clan_knowledge SET {', '.join(sets)} WHERE clan = $1",
            clan,
            *vals,
        )
