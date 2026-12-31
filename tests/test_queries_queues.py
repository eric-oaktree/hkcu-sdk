from unittest.mock import MagicMock, AsyncMock


def make_mock_db(fetchrow=None, fetch=None, execute=None):
    """Local helper matching conftest pattern"""
    mock_conn = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=fetchrow)
    mock_conn.fetch = AsyncMock(return_value=fetch or [])
    mock_conn.execute = AsyncMock(return_value=execute)
    # transaction context manager
    mock_tx = MagicMock()
    mock_tx.__aenter__ = AsyncMock(return_value=None)
    mock_tx.__aexit__ = AsyncMock(return_value=None)
    mock_conn.transaction = MagicMock(return_value=mock_tx)
    mock_cm = MagicMock()
    mock_cm.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_cm.__aexit__ = AsyncMock(return_value=None)
    mock_db = MagicMock()
    mock_db.acquire = MagicMock(return_value=mock_cm)
    return mock_db, mock_conn


async def test_get_murder_queue_returns_list():
    from bot.services.queries.queues import get_murder_queue

    db, conn = make_mock_db(
        fetch=[{"id": 1, "discord_id": "123", "target_discord_id": "456"}]
    )
    result = await get_murder_queue(db)
    assert len(result) == 1


async def test_get_murder_queue_returns_empty():
    from bot.services.queries.queues import get_murder_queue

    db, conn = make_mock_db(fetch=[])
    result = await get_murder_queue(db)
    assert result == []


async def test_clear_murder_queue_calls_execute():
    from bot.services.queries.queues import clear_murder_queue

    db, conn = make_mock_db()
    await clear_murder_queue(db)
    conn.execute.assert_called_once()


async def test_add_murder_entry_calls_execute():
    from bot.services.queries.queues import add_murder_entry

    db, conn = make_mock_db()
    await add_murder_entry(db, "123", "456", False, "execute")
    conn.execute.assert_called_once()


async def test_add_murder_entry_with_secret():
    from bot.services.queries.queues import add_murder_entry

    db, conn = make_mock_db()
    await add_murder_entry(db, "123", "456", True, "capture_done")
    conn.execute.assert_called_once()
