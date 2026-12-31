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


async def test_get_all_armies_returns_list():
    from bot.services.queries.armies import get_all_armies

    db, conn = make_mock_db(fetch=[{"army_name": "Oda Army", "clan": "Oda"}])
    result = await get_all_armies(db)
    assert len(result) == 1


async def test_get_clan_army_at_province_returns_dict():
    from bot.services.queries.armies import get_clan_army_at_province

    db, conn = make_mock_db(
        fetchrow={"army_name": "Oda Army", "clan": "Oda", "location": "Owari"}
    )
    result = await get_clan_army_at_province(db, "Oda", "Owari")
    assert result["army_name"] == "Oda Army"


async def test_get_clan_army_at_province_returns_none():
    from bot.services.queries.armies import get_clan_army_at_province

    db, conn = make_mock_db(fetchrow=None)
    assert await get_clan_army_at_province(db, "Oda", "Unknown") is None


async def test_update_armies_bulk_calls_execute_per_update():
    from bot.services.queries.armies import update_armies_bulk

    db, conn = make_mock_db()
    await update_armies_bulk(
        db, [("Oda Army", {"location": "Mino"}), ("Mori Army", {"retreated": True})]
    )
    assert conn.execute.call_count == 2


async def test_create_army_calls_execute():
    from bot.services.queries.armies import create_army

    db, conn = make_mock_db()
    await create_army(db, {"army_name": "New Army", "clan": "Oda", "location": "Owari"})
    conn.execute.assert_called_once()
