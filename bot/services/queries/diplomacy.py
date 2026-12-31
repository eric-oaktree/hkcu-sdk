from __future__ import annotations

from bot.services.db import DatabaseService


async def get_all_relations(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM clan_relations")
    return [dict(r) for r in rows]


async def get_relations_for_clan(db: DatabaseService, clan_name: str) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM clan_relations WHERE clan_a = $1 OR clan_b = $1",
            clan_name,
        )
    return [dict(r) for r in rows]


async def set_relation(
    db: DatabaseService,
    clan_a: str,
    clan_b: str,
    state: str,
    established_turn: int = 0,
    declared_by: str | None = None,
) -> None:
    a, b = sorted([clan_a, clan_b])
    async with db.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO clan_relations (clan_a, clan_b, state, established_turn, combats_fought, declared_by)
            VALUES ($1, $2, $3, $4, 0, $5)
            ON CONFLICT (clan_a, clan_b) DO UPDATE
              SET state = EXCLUDED.state,
                  established_turn = CASE
                    WHEN clan_relations.state = EXCLUDED.state THEN clan_relations.established_turn
                    ELSE EXCLUDED.established_turn
                  END,
                  combats_fought = CASE
                    WHEN clan_relations.state = EXCLUDED.state THEN clan_relations.combats_fought
                    ELSE 0
                  END,
                  alliance_milestone_awarded = CASE
                    WHEN clan_relations.state = EXCLUDED.state THEN clan_relations.alliance_milestone_awarded
                    ELSE FALSE
                  END,
                  declared_by = CASE
                    WHEN clan_relations.state = EXCLUDED.state THEN clan_relations.declared_by
                    ELSE EXCLUDED.declared_by
                  END
            """,
            a,
            b,
            state,
            established_turn,
            declared_by,
        )


async def delete_relation(db: DatabaseService, clan_a: str, clan_b: str) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "DELETE FROM clan_relations WHERE (clan_a = $1 AND clan_b = $2) OR (clan_a = $2 AND clan_b = $1)",
            clan_a,
            clan_b,
        )


async def increment_war_combats(db: DatabaseService, clan_a: str, clan_b: str) -> None:
    """Increment combats_fought for an at_war relation between the two clans."""
    a, b = sorted([clan_a, clan_b])
    async with db.acquire() as conn:
        await conn.execute(
            """
            UPDATE clan_relations
            SET combats_fought = COALESCE(combats_fought, 0) + 1
            WHERE clan_a = $1 AND clan_b = $2 AND state = 'at_war'
            """,
            a,
            b,
        )


async def mark_alliance_milestone(
    db: DatabaseService, clan_a: str, clan_b: str
) -> None:
    """Set alliance_milestone_awarded = TRUE for the (clan_a, clan_b) alliance pair."""
    async with db.acquire() as conn:
        await conn.execute(
            """
            UPDATE clan_relations
            SET alliance_milestone_awarded = TRUE
            WHERE ((clan_a = $1 AND clan_b = $2) OR (clan_a = $2 AND clan_b = $1))
              AND state = 'allied'
            """,
            clan_a,
            clan_b,
        )


async def create_war_opportunity(
    db: DatabaseService,
    clan: str,
    ally_clan: str,
    enemy_clan: str,
    bond_type: str,
    created_turn: int,
    expires_turn: int,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO pending_war_opportunities
                (clan, ally_clan, enemy_clan, bond_type, created_turn, expires_turn)
            VALUES ($1, $2, $3, $4, $5, $6)
            ON CONFLICT (clan, ally_clan, enemy_clan) DO UPDATE
              SET bond_type = EXCLUDED.bond_type,
                  created_turn = EXCLUDED.created_turn,
                  expires_turn = EXCLUDED.expires_turn
            """,
            clan,
            ally_clan,
            enemy_clan,
            bond_type,
            created_turn,
            expires_turn,
        )


async def get_war_opportunities_for_clan(db: DatabaseService, clan: str) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM pending_war_opportunities WHERE clan = $1", clan
        )
    return [dict(r) for r in rows]


async def get_all_war_opportunities(db: DatabaseService) -> list[dict]:
    async with db.acquire() as conn:
        rows = await conn.fetch("SELECT * FROM pending_war_opportunities")
    return [dict(r) for r in rows]


async def delete_war_opportunities(
    db: DatabaseService, clan: str, other_clans: list[str]
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """
            DELETE FROM pending_war_opportunities
            WHERE clan = $1 AND (ally_clan = ANY($2) OR enemy_clan = ANY($2))
            """,
            clan,
            other_clans,
        )
