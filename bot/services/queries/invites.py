"""Clan invitations (lapse at each resolve)."""

from __future__ import annotations

from bot.services.db import DatabaseService


async def add_invite(
    db: DatabaseService, clan: str, target_id: str, invited_by: str
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "INSERT INTO clan_invites (clan, target_id, invited_by) VALUES ($1, $2, $3)"
            " ON CONFLICT (clan, target_id) DO UPDATE SET invited_by = EXCLUDED.invited_by",
            clan,
            target_id,
            invited_by,
        )


async def remove_invite(db: DatabaseService, clan: str, target_id: str) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "DELETE FROM clan_invites WHERE clan = $1 AND target_id = $2",
            clan,
            target_id,
        )


async def get_invites_for(db: DatabaseService, target_id: str) -> list[str]:
    """Clans that have invited this player, alphabetically."""
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT clan FROM clan_invites WHERE target_id = $1 ORDER BY clan",
            target_id,
        )
    return [r["clan"] for r in rows]


async def get_invites_from(db: DatabaseService, clan: str) -> list[str]:
    """Discord ids this clan has invited."""
    async with db.acquire() as conn:
        rows = await conn.fetch(
            "SELECT target_id FROM clan_invites WHERE clan = $1", clan
        )
    return [r["target_id"] for r in rows]


async def clear_invites_for(db: DatabaseService, target_id: str) -> None:
    async with db.acquire() as conn:
        await conn.execute("DELETE FROM clan_invites WHERE target_id = $1", target_id)


async def clear_all_invites(db: DatabaseService) -> None:
    async with db.acquire() as conn:
        await conn.execute("DELETE FROM clan_invites")
