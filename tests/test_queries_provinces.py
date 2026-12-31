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


async def test_get_province_returns_dict():
    from bot.services.queries.provinces import get_province

    db, conn = make_mock_db(
        fetchrow={"province_name": "Owari", "province_owner": "Oda"}
    )
    result = await get_province(db, "Owari")
    assert result["province_name"] == "Owari"


async def test_get_province_returns_none_when_missing():
    from bot.services.queries.provinces import get_province

    db, conn = make_mock_db(fetchrow=None)
    assert await get_province(db, "Unknown") is None


async def test_get_all_provinces_returns_list():
    from bot.services.queries.provinces import get_all_provinces

    db, conn = make_mock_db(
        fetch=[{"province_name": "Owari"}, {"province_name": "Mino"}]
    )
    result = await get_all_provinces(db)
    assert len(result) == 2


async def test_get_all_connections_returns_list():
    from bot.services.queries.provinces import get_all_connections

    db, conn = make_mock_db(
        fetch=[{"province_a": "Owari", "province_b": "Mino", "has_river": False}]
    )
    result = await get_all_connections(db)
    assert result[0]["province_a"] == "Owari"


async def test_update_provinces_bulk_calls_execute_per_update():
    from bot.services.queries.provinces import update_provinces_bulk

    db, conn = make_mock_db()
    await update_provinces_bulk(db, [("Owari", {"province_owner": "Oda"})])
    assert conn.execute.call_count == 1
