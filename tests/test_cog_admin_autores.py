"""Tests for /admin auto-res command."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord

from tests.conftest import make_mock_db


def _make_interaction(user_id: int = 123):
    interaction = MagicMock(spec=discord.Interaction)
    interaction.response = AsyncMock()
    interaction.followup = AsyncMock()
    interaction.user = MagicMock()
    interaction.user.id = user_id
    return interaction


async def test_set_auto_res_enabled():
    """Sets auto_res=True and confirms to caller and umpire channel."""
    from bot.cogs.admin import AdminCog

    db, conn = make_mock_db()
    bot = MagicMock()
    bot.db = db
    umpire_ch = AsyncMock()
    bot.config.channels = {"umpire": 555}
    bot.get_channel = MagicMock(return_value=umpire_ch)

    cog = AdminCog(bot)
    interaction = _make_interaction(user_id=42)

    with patch("bot.cogs.admin.require_admin", lambda: lambda f: f):
        await cog.set_auto_res.callback(cog, interaction, enabled=True)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    assert "enabled" in interaction.followup.send.call_args.args[0]
    umpire_ch.send.assert_called_once()
    assert "enabled" in umpire_ch.send.call_args.args[0]


async def test_set_auto_res_disabled():
    """Sets auto_res=False and says 'disabled'."""
    from bot.cogs.admin import AdminCog

    db, conn = make_mock_db()
    bot = MagicMock()
    bot.db = db
    bot.config.channels = {"umpire": 555}
    bot.get_channel = MagicMock(return_value=AsyncMock())

    cog = AdminCog(bot)
    interaction = _make_interaction()

    with patch("bot.cogs.admin.require_admin", lambda: lambda f: f):
        await cog.set_auto_res.callback(cog, interaction, enabled=False)

    msg = interaction.followup.send.call_args.args[0]
    assert "disabled" in msg


async def test_set_auto_res_disabled_clears_pending_schedule():
    from bot.cogs.admin import AdminCog

    db, conn = make_mock_db()
    bot = MagicMock()
    bot.db = db
    bot.config.channels = {}
    cog = AdminCog(bot)
    interaction = _make_interaction()

    await cog.set_auto_res.callback(cog, interaction, enabled=False)

    executed = [c.args[0] for c in conn.execute.call_args_list]
    assert any("res_scheduled_ts = NULL" in sql for sql in executed)


async def test_set_auto_res_enabled_after_deadline_warns_nothing_scheduled():
    from bot.cogs.admin import AdminCog

    db, conn = make_mock_db(
        fetchrow={"locked": True, "deadline_ts": None, "res_scheduled_ts": None}
    )
    bot = MagicMock()
    bot.db = db
    bot.config.channels = {}
    cog = AdminCog(bot)
    interaction = _make_interaction()

    await cog.set_auto_res.callback(cog, interaction, enabled=True)

    assert "/resolve" in interaction.followup.send.call_args.args[0]


async def test_set_auto_res_enabled_mid_turn_no_note():
    from bot.cogs.admin import AdminCog

    db, conn = make_mock_db(
        fetchrow={"locked": False, "deadline_ts": 999, "res_scheduled_ts": None}
    )
    bot = MagicMock()
    bot.db = db
    bot.config.channels = {}
    cog = AdminCog(bot)
    interaction = _make_interaction()

    await cog.set_auto_res.callback(cog, interaction, enabled=True)

    assert "Note" not in interaction.followup.send.call_args.args[0]
