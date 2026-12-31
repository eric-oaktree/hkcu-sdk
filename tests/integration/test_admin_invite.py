"""The command that makes the admin site's first account possible."""

from datetime import timedelta

import asyncpg
import pytest

from bot.game import scratch_db
from bot.game.admin_invite import DAYS, InviteError, create_invite
from migrations.runner import run_migrations


async def test_code_registers_one_super_admin_for_a_week(server_url):
    async with scratch_db.database(server_url) as url:
        with pytest.raises(InviteError, match="seed"):
            await create_invite(url)

        await run_migrations(url)
        code = await create_invite(url)
        conn = await asyncpg.connect(url)
        try:
            row = await conn.fetchrow(
                "SELECT *, expires_at - NOW() AS left FROM invite_codes"
            )
        finally:
            await conn.close()

    assert row["code"] == code
    assert row["role"] == "super_admin"
    assert row["used_at"] is None and row["created_by"] is None
    assert timedelta(days=DAYS - 1) < row["left"] <= timedelta(days=DAYS)
