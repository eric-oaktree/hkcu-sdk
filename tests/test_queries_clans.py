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


async def test_get_clan_returns_dict():
    from bot.services.queries.clans import get_clan

    db, conn = make_mock_db(fetchrow={"clan_name": "Oda", "treasury_mon": 100})
    result = await get_clan(db, "Oda")
    assert result["clan_name"] == "Oda"


async def test_get_clan_returns_none_when_missing():
    from bot.services.queries.clans import get_clan

    db, conn = make_mock_db(fetchrow=None)
    assert await get_clan(db, "Unknown") is None


async def test_get_all_clans_returns_list():
    from bot.services.queries.clans import get_all_clans

    db, conn = make_mock_db(fetch=[{"clan_name": "Oda"}, {"clan_name": "Mori"}])
    result = await get_all_clans(db)
    assert len(result) == 2


async def test_update_clans_bulk_calls_execute_per_update():
    from bot.services.queries.clans import update_clans_bulk

    db, conn = make_mock_db()
    await update_clans_bulk(
        db, [("Oda", {"treasury_mon": 200}), ("Mori", {"treasury_mon": 150})]
    )
    assert conn.execute.call_count == 2


async def test_get_all_alliances_returns_list():
    from bot.services.queries.clans import get_all_alliances

    db, conn = make_mock_db(fetch=[{"clan": "Oda", "target": "Mori"}])
    result = await get_all_alliances(db)
    assert result[0]["clan"] == "Oda"


async def test_get_all_allied_and_pacts_includes_defensive_pacts():
    from bot.services.queries.clans import get_all_allied_and_pacts

    db, conn = make_mock_db(fetch=[{"clan": "Asakura", "target": "Chosokabe"}])
    result = await get_all_allied_and_pacts(db)
    assert result == [{"clan": "Asakura", "target": "Chosokabe"}]
    sql = conn.fetch.call_args[0][0]
    assert "'allied'" in sql and "'defensive_pact'" in sql


async def test_clear_diplo_queue_calls_execute():
    from bot.services.queries.clans import clear_diplo_queue

    db, conn = make_mock_db()
    await clear_diplo_queue(db)
    conn.execute.assert_called_once()
