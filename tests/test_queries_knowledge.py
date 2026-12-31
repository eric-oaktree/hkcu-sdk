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


async def test_get_all_knowledge_returns_list():
    from bot.services.queries.knowledge import get_all_knowledge

    db, conn = make_mock_db(fetch=[{"clan": "Oda", "knowledge": 5}])
    result = await get_all_knowledge(db)
    assert len(result) == 1


async def test_get_clan_knowledge_returns_dict():
    from bot.services.queries.knowledge import get_clan_knowledge

    db, conn = make_mock_db(
        fetchrow={"clan": "Oda", "knowledge": 5, "techs_unlocked": 1}
    )
    result = await get_clan_knowledge(db, "Oda")
    assert result["clan"] == "Oda"


async def test_get_clan_knowledge_returns_none_when_missing():
    from bot.services.queries.knowledge import get_clan_knowledge

    db, conn = make_mock_db(fetchrow=None)
    assert await get_clan_knowledge(db, "Unknown") is None


async def test_update_clan_knowledge_calls_execute():
    from bot.services.queries.knowledge import update_clan_knowledge

    db, conn = make_mock_db()
    await update_clan_knowledge(db, "Oda", knowledge=10)
    conn.execute.assert_called_once()
