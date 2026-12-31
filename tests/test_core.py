from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def make_bot():
    """Instantiate GameBot with all external calls patched out."""
    with patch("bot.core.load_config") as mock_cfg:
        mock_cfg.return_value = MagicMock()
        mock_cfg.return_value.guild_id = 999
        from bot.core import GameBot

        bot = GameBot()
        # Replace db with a pure mock so tests control it
        bot.db = MagicMock()
        return bot


# ---------------------------------------------------------------------------
# _load_game_locked
# ---------------------------------------------------------------------------


async def test_load_game_locked_true():
    bot = make_bot()
    with patch(
        "bot.services.queries.game_state.get_game_state", new_callable=AsyncMock
    ) as mock_gs:
        mock_gs.return_value = {"locked": True}
        await bot._load_game_locked()
    assert bot.game_locked is True


async def test_load_game_locked_false():
    bot = make_bot()
    with patch(
        "bot.services.queries.game_state.get_game_state", new_callable=AsyncMock
    ) as mock_gs:
        mock_gs.return_value = {"locked": False}
        await bot._load_game_locked()
    assert bot.game_locked is False


async def test_load_game_locked_none_result():
    bot = make_bot()
    with patch(
        "bot.services.queries.game_state.get_game_state", new_callable=AsyncMock
    ) as mock_gs:
        mock_gs.return_value = None
        await bot._load_game_locked()
    assert bot.game_locked is False


async def test_load_game_locked_defaults_false_on_exception():
    bot = make_bot()
    with patch(
        "bot.services.queries.game_state.get_game_state", new_callable=AsyncMock
    ) as mock_gs:
        mock_gs.side_effect = RuntimeError("db error")
        await bot._load_game_locked()
    assert bot.game_locked is False


def test_game_locked_initializes_false():
    """Verify __init__ sets game_locked=False before _load_game_locked is called."""
    bot = make_bot()
    assert bot.game_locked is False


# ---------------------------------------------------------------------------
# setup_hook ordering
# ---------------------------------------------------------------------------


async def test_setup_hook_calls_load_game_locked_before_sync():
    """_load_game_locked must be called after _load_cogs and before tree.sync."""
    bot = make_bot()
    call_order = []

    bot._load_cogs = AsyncMock(side_effect=lambda: call_order.append("load_cogs"))
    bot._load_game_locked = AsyncMock(
        side_effect=lambda: call_order.append("load_game_locked")
    )

    bot._sync_unit_types = AsyncMock()

    mock_tree = MagicMock()
    mock_tree.error = MagicMock()
    mock_tree.copy_global_to = MagicMock()
    mock_tree.clear_commands = MagicMock()
    synced_cmds = []
    mock_tree.sync = AsyncMock(
        side_effect=lambda **kw: call_order.append("sync") or synced_cmds
    )

    with (
        patch("asyncpg.create_pool", new_callable=AsyncMock) as mock_pool,
        patch("os.environ", {"DATABASE_URL": "postgresql://fake"}),
        patch.object(
            type(bot), "tree", new_callable=lambda: property(lambda self: mock_tree)
        ),
    ):
        mock_pool.return_value = MagicMock()
        await bot.setup_hook()

    assert "load_cogs" in call_order
    assert "load_game_locked" in call_order
    assert "sync" in call_order
    assert call_order.index("load_cogs") < call_order.index("load_game_locked")
    assert call_order.index("load_game_locked") < call_order.index("sync")


# ---------------------------------------------------------------------------
# _load_dynamic_clan_channels
# ---------------------------------------------------------------------------


async def test_load_dynamic_clan_channels_registers_rally_clans():
    bot = make_bot()
    bot.config.channels = {"oda_orders": 111}
    bot.db.fetch = AsyncMock(
        return_value=[
            {
                "clan_name": "Ikko Rebels",
                "orders_channel_id": 222,
                "team_chat_channel_id": 333,
            },
            {
                "clan_name": "Oda",
                "orders_channel_id": 999,
                "team_chat_channel_id": None,
            },
        ]
    )
    await bot._load_dynamic_clan_channels()
    assert bot.config.channels["ikko rebels_orders"] == 222
    assert bot.config.channels["ikko rebels_team_chat"] == 333
    assert bot.config.channels["oda_orders"] == 111  # config.yaml wins


async def test_load_dynamic_clan_channels_survives_db_error():
    bot = make_bot()
    bot.config.channels = {}
    bot.db.fetch = AsyncMock(side_effect=RuntimeError("boom"))
    await bot._load_dynamic_clan_channels()
    assert bot.config.channels == {}


# ---------------------------------------------------------------------------
# _on_app_command_error (tree error handler)
# ---------------------------------------------------------------------------


async def test_error_handler_sends_check_failure_message_when_not_deferred():
    from discord.app_commands import CheckFailure

    bot = make_bot()
    interaction = MagicMock()
    interaction.response.is_done.return_value = False
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()

    await bot._on_app_command_error(
        interaction, CheckFailure("The game is currently locked.")
    )

    interaction.response.send_message.assert_called_once_with(
        "The game is currently locked.", ephemeral=True
    )
    interaction.followup.send.assert_not_called()


async def test_error_handler_uses_followup_when_already_deferred():
    from discord.app_commands import CheckFailure

    bot = make_bot()
    interaction = MagicMock()
    interaction.response.is_done.return_value = True
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()

    await bot._on_app_command_error(
        interaction, CheckFailure("The game is currently locked.")
    )

    interaction.followup.send.assert_called_once_with(
        "The game is currently locked.", ephemeral=True
    )
    interaction.response.send_message.assert_not_called()


async def test_error_handler_sends_message_for_non_check_failure():
    bot = make_bot()
    interaction = MagicMock()
    interaction.response.is_done.return_value = False
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()

    await bot._on_app_command_error(interaction, ValueError("some other error"))

    interaction.response.send_message.assert_called_once()
    args, kwargs = interaction.response.send_message.call_args
    assert "some other error" in args[0]
    assert kwargs.get("ephemeral") is True


async def test_run_resolution_resets_cross_turn_sets():
    """Sets read across resolvers must not leak from a previous turn."""
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.cogs.get.side_effect = RuntimeError("stop after reset")
    cog = ResolversCog(bot)
    cog._counterspy_caught_spy_ids = {"stale"}
    cog._undeclared_war_applied = {("A", "B")}
    with pytest.raises(RuntimeError):
        await cog.run_resolution()
    assert cog._counterspy_caught_spy_ids == set()
    assert cog._undeclared_war_applied == set()
