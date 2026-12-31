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


async def test_get_all_building_types_returns_list():
    from bot.services.queries.reference import get_all_building_types

    db, conn = make_mock_db(fetch=[{"building_key": "castle", "name": "Castle"}])
    result = await get_all_building_types(db)
    assert len(result) == 1


async def test_get_all_building_types_returns_empty():
    from bot.services.queries.reference import get_all_building_types

    db, conn = make_mock_db(fetch=[])
    result = await get_all_building_types(db)
    assert result == []


async def test_get_all_terrain_types_returns_list():
    from bot.services.queries.reference import get_all_terrain_types

    db, conn = make_mock_db(fetch=[{"terrain_key": "plains", "name": "Plains"}])
    result = await get_all_terrain_types(db)
    assert len(result) == 1


async def test_get_all_titles_returns_strings():
    from bot.services.queries.reference import get_all_titles

    db, conn = make_mock_db(fetch=[{"title_name": "Daimyo"}, {"title_name": "Samurai"}])
    result = await get_all_titles(db)
    assert result == ["Daimyo", "Samurai"]


async def test_get_all_titles_returns_empty():
    from bot.services.queries.reference import get_all_titles

    db, conn = make_mock_db(fetch=[])
    result = await get_all_titles(db)
    assert result == []
