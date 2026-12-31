from __future__ import annotations
from bot.services.db import DatabaseService


async def get_clan(db: DatabaseService, clan_name: str) -> dict | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM clans WHERE clan_name = $1", clan_name)
    return dict(row) if row else None


async def get_all_clans(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM clans")
    return [dict(r) for r in rows]


async def update_clan_reputation(
    db: DatabaseService, clan_name: str, delta: int
) -> None:
    """Add delta to reputation_score for clan_name (clamped to [-100, 100])."""
    async with db.acquire() as conn:
        await conn.execute(
            """
            UPDATE clans
            SET reputation_score = GREATEST(-100, LEAST(100,
                COALESCE(reputation_score, 0) + $2))
            WHERE clan_name = $1
            """,
            clan_name,
            delta,
        )


async def update_clan(db: DatabaseService, clan_name: str, **fields) -> None:
    if not fields:
        return
    cols = list(fields.keys())
    vals = list(fields.values())
    set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
    async with db.acquire() as conn:
        await conn.execute(
            f"UPDATE clans SET {set_clause} WHERE clan_name = $1",
            clan_name,
            *vals,
        )


async def update_clans_bulk(
    db: DatabaseService, updates: list[tuple[str, dict]]
) -> None:
    async with db.acquire() as conn:
        async with conn.transaction():
            for clan_name, fields in updates:
                if not fields:
                    continue
                cols = list(fields.keys())
                vals = list(fields.values())
                set_clause = ", ".join(f"{c} = ${i + 2}" for i, c in enumerate(cols))
                await conn.execute(
                    f"UPDATE clans SET {set_clause} WHERE clan_name = $1",
                    clan_name,
                    *vals,
                )


async def get_all_allied_and_pacts(db: DatabaseService) -> list[dict]:
    """Return all allied and defensive_pact relations as (clan, target) pairs."""
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT clan_a AS clan, clan_b AS target FROM clan_relations WHERE state IN ('allied', 'defensive_pact')"
        )
    return [dict(r) for r in rows]


async def get_all_alliances(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT clan_a AS clan, clan_b AS target FROM clan_relations WHERE state = 'allied'"
        )
    return [dict(r) for r in rows]


async def get_all_alliances_with_turn(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("""
            SELECT clan_a AS clan, clan_b AS target, established_turn,
                   alliance_milestone_awarded
            FROM clan_relations WHERE state = 'allied'
            """)
    return [dict(r) for r in rows]


async def set_alliance(
    db: DatabaseService, clan: str, target: str, established_turn: int = 0
) -> None:
    from bot.services.queries.diplomacy import set_relation

    await set_relation(db, clan, target, "allied", established_turn=established_turn)


async def clear_alliance(db: DatabaseService, clan: str, target: str) -> None:
    from bot.services.queries.diplomacy import delete_relation

    await delete_relation(db, clan, target)


async def get_diplo_queue(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM diplo_queue")
    return [dict(r) for r in rows]


async def add_diplo_entry(
    db: DatabaseService,
    clan: str,
    target: str,
    change: str,
    action_type: str | None = None,
    action_meta: str | None = None,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO diplo_queue (clan, target, change, action_type, action_meta)
            VALUES ($1, $2, $3, $4, $5)
            """,
            clan,
            target,
            change,
            action_type,
            action_meta,
        )


async def cancel_diplo_entry(
    db: DatabaseService,
    clan: str,
    action_type: str,
    target: str,
) -> int:
    """Delete a pending diplo queue entry. Returns rowcount (0 if nothing matched)."""
    async with db.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM diplo_queue WHERE clan = $1 AND action_type = $2 AND target = $3",
            clan,
            action_type,
            target,
        )
    return int(result.split()[-1]) if result else 0


async def clear_diplo_queue(db: DatabaseService) -> None:
    async with db.acquire() as conn:
        await conn.execute("DELETE FROM diplo_queue")
