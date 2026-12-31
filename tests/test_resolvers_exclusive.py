"""Tests for ResolversCog's resolution lock and in-progress marker."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.conftest import make_mock_db


def _make_cog():
    from bot.cogs.resolvers import ResolversCog

    db, conn = make_mock_db()
    bot = MagicMock()
    bot.db = db
    return ResolversCog(bot), conn


def _executed(conn):
    return [c.args[0] for c in conn.execute.call_args_list]


async def test_exclusive_sets_and_clears_marker_on_success():
    cog, conn = _make_cog()
    cog.run_resolution = AsyncMock()
    await cog.run_resolution_exclusive()
    sql = _executed(conn)
    assert "res_started_ts = $1" in sql[0]
    assert "res_started_ts = NULL" in sql[-1]
    assert not cog.resolution_running


async def test_exclusive_clears_marker_on_handled_failure():
    cog, conn = _make_cog()
    cog.run_resolution = AsyncMock(side_effect=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        await cog.run_resolution_exclusive()
    assert "res_started_ts = NULL" in _executed(conn)[-1]
    assert not cog.resolution_running


async def test_exclusive_leaves_marker_on_cancellation():
    cog, conn = _make_cog()
    cog.run_resolution = AsyncMock(side_effect=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await cog.run_resolution_exclusive()
    assert not any("res_started_ts = NULL" in s for s in _executed(conn))


async def test_exclusive_rejects_concurrent_run():
    from bot.cogs.resolvers import ResolutionInProgressError

    cog, _ = _make_cog()
    started = asyncio.Event()
    release = asyncio.Event()

    async def _slow():
        started.set()
        await release.wait()

    cog.run_resolution = _slow
    first = asyncio.create_task(cog.run_resolution_exclusive())
    await started.wait()
    assert cog.resolution_running
    with pytest.raises(ResolutionInProgressError):
        await cog.run_resolution_exclusive()
    release.set()
    await first


async def test_resolve_command_refuses_while_running():
    cog, _ = _make_cog()
    cog.run_resolution = AsyncMock()
    interaction = MagicMock()
    interaction.response = AsyncMock()
    interaction.followup = AsyncMock()

    async with cog._resolution_lock:
        await cog.resolve.callback(cog, interaction)

    cog.run_resolution.assert_not_called()
    assert "already running" in interaction.followup.send.call_args.args[0]
