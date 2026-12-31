"""Tests for the _check_auto_resolve nudge."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch


import pytest

from tests.conftest import make_mock_db


@pytest.fixture(autouse=True)
def railway(monkeypatch):
    """Most tests here are of a game with backups set up."""
    monkeypatch.setenv("RAILWAY_API_TOKEN", "token")


def _make_bot(state: dict, resolvers_cog=None, fail_resolve=False):
    """Build a minimal mock bot for nudge tests."""
    bot = MagicMock()

    state = {"locked": True, **state}
    db, conn = make_mock_db(fetchrow=state)
    bot.db = db
    bot.game_locked = True

    umpire_ch = AsyncMock()
    deadlines_ch = AsyncMock()
    bot.config.channels = {"umpire": 111, "deadlines": 222}

    def _get_channel(ch_id):
        return umpire_ch if ch_id == 111 else deadlines_ch

    bot.get_channel = MagicMock(side_effect=_get_channel)

    if resolvers_cog is None:
        resolvers_cog = MagicMock()
        resolvers_cog.resolution_running = False
        if fail_resolve:
            resolvers_cog.run_resolution_exclusive = AsyncMock(
                side_effect=RuntimeError("boom")
            )
        else:
            resolvers_cog.run_resolution_exclusive = AsyncMock()

    bot.cogs = {"ResolversCog": resolvers_cog}
    bot._conn = conn
    return bot, umpire_ch, deadlines_ch


async def test_check_auto_resolve_skips_when_no_scheduled_ts():
    """Does nothing if res_scheduled_ts is None."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, _, _ = _make_bot({"auto_res": True, "res_scheduled_ts": None})
    result = await _check_auto_resolve(bot)
    assert result is False


async def test_check_auto_resolve_skips_when_auto_res_false():
    """Does nothing if auto_res is False."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, _, _ = _make_bot({"auto_res": False, "res_scheduled_ts": int(time.time()) - 1})
    result = await _check_auto_resolve(bot)
    assert result is False


async def test_check_auto_resolve_skips_when_not_yet_time():
    """Does nothing if res_scheduled_ts is in the future."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, _, _ = _make_bot(
        {"auto_res": True, "res_scheduled_ts": int(time.time()) + 9999}
    )
    result = await _check_auto_resolve(bot)
    assert result is False


async def test_check_auto_resolve_backup_failure_leaves_game_locked():
    """If backup raises, game stays locked, umpire notified, returns True."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(
        {
            "auto_res": True,
            "res_scheduled_ts": int(time.time()) - 1,
            "current_turn": 5,
            "current_year": 1565,
        }
    )

    mock_create_backup = AsyncMock(side_effect=RuntimeError("backup failed"))

    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        result = await _check_auto_resolve(bot)

    assert result is True
    assert bot.game_locked is True  # not unlocked
    umpire_ch.send.assert_called_once()
    assert "backup failed" in umpire_ch.send.call_args.args[0]


async def test_check_auto_resolve_resolution_failure_leaves_game_locked():
    """If run_resolution raises, game stays locked, umpire notified."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(
        {
            "auto_res": True,
            "res_scheduled_ts": int(time.time()) - 1,
            "current_turn": 5,
            "current_year": 1565,
        },
        fail_resolve=True,
    )

    mock_create_backup = AsyncMock(return_value={"id": "bk1"})

    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        result = await _check_auto_resolve(bot)

    assert result is True
    assert bot.game_locked is True
    # umpire notified at least once about resolution failure
    assert any(
        "resolution failed" in str(call) for call in umpire_ch.send.call_args_list
    )


async def test_check_auto_resolve_success_unlocks_and_sets_deadline():
    """On full success: unlocks game, sets new deadline 2 days out."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, deadlines_ch = _make_bot(
        {
            "auto_res": True,
            "res_scheduled_ts": int(time.time()) - 1,
            "current_turn": 5,
            "current_year": 1565,
        }
    )

    mock_create_backup = AsyncMock(return_value={"id": "bk1"})

    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        result = await _check_auto_resolve(bot)

    assert result is True
    assert bot.game_locked is False  # unlocked
    # deadline channel got a message
    assert deadlines_ch.send.called


def _due_state(**overrides):
    return {
        "auto_res": True,
        "res_scheduled_ts": int(time.time()) - 1,
        "current_turn": 5,
        "current_year": 1565,
        **overrides,
    }


async def test_check_auto_resolve_discards_stale_schedule_when_unlocked():
    """A due schedule on an unlocked game is cleared, never resolved."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(_due_state(locked=False))
    mock_create_backup = AsyncMock()
    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        result = await _check_auto_resolve(bot)

    assert result is False
    mock_create_backup.assert_not_called()
    bot.cogs["ResolversCog"].run_resolution_exclusive.assert_not_called()
    executed = [c.args[0] for c in bot._conn.execute.call_args_list]
    assert any("res_scheduled_ts = NULL" in sql for sql in executed)
    assert "stale" in umpire_ch.send.call_args.args[0]


async def test_check_auto_resolve_not_claimed_does_nothing():
    """If another instance already claimed the schedule, do nothing."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, _, _ = _make_bot(_due_state())
    # First fetchrow = game state; second = claim UPDATE ... RETURNING → no row.
    bot._conn.fetchrow.side_effect = [{"locked": True, **_due_state()}, None]
    mock_create_backup = AsyncMock()
    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        result = await _check_auto_resolve(bot)

    assert result is False
    mock_create_backup.assert_not_called()


async def test_check_auto_resolve_skips_when_resolution_already_running():
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(_due_state())
    bot.cogs["ResolversCog"].resolution_running = True
    mock_create_backup = AsyncMock()
    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        result = await _check_auto_resolve(bot)

    assert result is True
    mock_create_backup.assert_not_called()
    bot.cogs["ResolversCog"].run_resolution_exclusive.assert_not_called()
    assert "already running" in umpire_ch.send.call_args.args[0]


async def test_check_auto_resolve_failure_after_turn_advance_warns_not_to_rerun():
    """If the turn counter advanced before the failure, tell the admin not to re-resolve."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(_due_state(), fail_resolve=True)
    before = {"locked": True, **_due_state()}
    after = {**before, "current_turn": 6}
    bot._conn.fetchrow.side_effect = [before, {"?column?": 1}, after]
    with patch("bot.cogs.nudge.create_backup", AsyncMock(return_value={"id": "bk1"})):
        await _check_auto_resolve(bot)

    msgs = " ".join(str(c) for c in umpire_ch.send.call_args_list)
    assert "Do NOT run `/resolve`" in msgs
    assert bot.game_locked is True


async def test_check_auto_resolve_failure_before_turn_advance_suggests_recovery():
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(_due_state(), fail_resolve=True)
    with patch("bot.cogs.nudge.create_backup", AsyncMock(return_value={"id": "bk1"})):
        await _check_auto_resolve(bot)

    msgs = " ".join(str(c) for c in umpire_ch.send.call_args_list)
    assert "did **not** advance" in msgs
    assert "bk1" in msgs


async def test_check_auto_resolve_deadline_failure_keeps_game_locked():
    """If setting the next deadline fails, the game is NOT unlocked."""
    from bot.cogs.nudge import _check_auto_resolve

    bot, umpire_ch, _ = _make_bot(_due_state())

    async def _execute(sql, *args):
        if "deadline_ts = $1" in sql:
            raise RuntimeError("db down")

    bot._conn.execute.side_effect = _execute
    with patch("bot.cogs.nudge.create_backup", AsyncMock(return_value={"id": "bk1"})):
        result = await _check_auto_resolve(bot)

    assert result is True
    assert bot.game_locked is True
    executed = [c.args[0] for c in bot._conn.execute.call_args_list]
    assert not any("SET locked" in sql for sql in executed)
    msgs = " ".join(str(c) for c in umpire_ch.send.call_args_list)
    assert "Do NOT re-resolve" in msgs


async def test_warn_interrupted_resolution_notifies_when_marker_set():
    from bot.cogs.nudge import _warn_interrupted_resolution

    bot, umpire_ch, _ = _make_bot({"res_started_ts": 1_700_000_000})
    await _warn_interrupted_resolution(bot)
    assert "never finished" in umpire_ch.send.call_args.args[0]


async def test_warn_interrupted_resolution_silent_when_no_marker():
    from bot.cogs.nudge import _warn_interrupted_resolution

    bot, umpire_ch, _ = _make_bot({"res_started_ts": None})
    await _warn_interrupted_resolution(bot)
    umpire_ch.send.assert_not_called()


async def test_warn_interrupted_resolution_silent_when_running_in_process():
    from bot.cogs.nudge import _warn_interrupted_resolution

    bot, umpire_ch, _ = _make_bot({"res_started_ts": 1_700_000_000})
    bot.cogs["ResolversCog"].resolution_running = True
    await _warn_interrupted_resolution(bot)
    umpire_ch.send.assert_not_called()


# ---------------------------------------------------------------------------
# Reminders
# ---------------------------------------------------------------------------


async def test_reminder_skipped_silently_when_tighter_window_reached():
    """24h reminder inside the 6h window is marked sent without posting."""
    from bot.cogs import nudge

    deadline = int(time.time()) + 3 * 3600  # 3h out: past 24h and 6h marks
    bot, _, _ = _make_bot({"deadline_ts": deadline, "deadline_24h_sent": False})
    with patch.object(nudge, "_send_order_reminders", AsyncMock()) as send:
        result = await nudge._check_24h_reminder(bot)

    assert result is False
    send.assert_not_called()
    executed = [c.args[0] for c in bot._conn.execute.call_args_list]
    assert any("deadline_24h_sent = TRUE" in sql for sql in executed)


async def test_reminder_fires_inside_its_own_window():
    from bot.cogs import nudge

    deadline = int(time.time()) + 3 * 3600
    bot, _, _ = _make_bot({"deadline_ts": deadline, "deadline_6h_sent": False})
    with (
        patch.object(nudge, "_send_order_reminders", AsyncMock()) as send,
        patch.object(nudge, "_send_invalid_location_warnings", AsyncMock()),
        patch.object(nudge, "_send_invalid_army_warnings", AsyncMock()),
    ):
        result = await nudge._check_6h_reminder(bot)

    assert result is True
    send.assert_awaited_once_with(bot, "6-hour")


async def test_1h_reminder_skipped_after_deadline():
    from bot.cogs import nudge

    bot, _, _ = _make_bot(
        {"deadline_ts": int(time.time()) - 10, "deadline_1h_sent": False}
    )
    with patch.object(nudge, "_send_order_reminders", AsyncMock()) as send:
        result = await nudge._check_1h_reminder(bot)

    assert result is False
    send.assert_not_called()


@pytest.mark.parametrize("fail_resolve", [False, True])
async def test_check_auto_resolve_works_without_railway(monkeypatch, fail_resolve):
    """No backups set up: the turn still resolves, and the umpire is told."""
    from bot.cogs.nudge import _check_auto_resolve

    monkeypatch.delenv("RAILWAY_API_TOKEN")
    bot, umpire_ch, _ = _make_bot(
        {
            "auto_res": True,
            "res_scheduled_ts": int(time.time()) - 1,
            "current_turn": 5,
            "current_year": 1565,
        },
        fail_resolve=fail_resolve,
    )
    mock_create_backup = AsyncMock()
    with patch("bot.cogs.nudge.create_backup", mock_create_backup):
        assert await _check_auto_resolve(bot) is True

    mock_create_backup.assert_not_called()
    bot.cogs["ResolversCog"].run_resolution_exclusive.assert_awaited_once()
    assert bot.game_locked is fail_resolve
    said = " ".join(c.args[0] for c in umpire_ch.send.call_args_list)
    assert "made no backup" in said
    assert ("restore your own database backup" in said) is fail_resolve
    assert "None" not in said


async def test_backup_command_explains_itself_without_railway(monkeypatch):
    from bot.cogs.admin import AdminCog

    monkeypatch.delenv("RAILWAY_API_TOKEN")
    interaction = AsyncMock()
    with patch("bot.cogs.admin.create_backup", AsyncMock()) as create:
        await AdminCog.backup.callback(MagicMock(), interaction)
    create.assert_not_called()
    assert "pg_dump" in interaction.followup.send.call_args.args[0]
