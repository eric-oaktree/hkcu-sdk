"""Make an invite code for the admin site, whose own invite page needs an account."""

from __future__ import annotations

import secrets

import asyncpg

# As in the admin site's createInviteCode: no 0, O, 1 or I
_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DAYS = 7


class InviteError(RuntimeError):
    pass


async def create_invite(database_url: str) -> str:
    """Save and return a single-use super admin code that expires in DAYS days."""
    code = "-".join("".join(secrets.choice(_CHARS) for _ in range(4)) for _ in range(4))
    conn = await asyncpg.connect(database_url)
    try:
        await conn.execute(
            "INSERT INTO invite_codes (code, role, expires_at) "
            "VALUES ($1, 'super_admin', NOW() + make_interval(days => $2))",
            code,
            DAYS,
        )
    except asyncpg.UndefinedTableError:
        raise InviteError(
            "This database has no tables yet. Run `python -m bot.game seed` first."
        ) from None
    finally:
        await conn.close()
    return code
