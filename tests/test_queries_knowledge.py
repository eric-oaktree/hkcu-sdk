from unittest.mock import MagicMock, AsyncMock

import pytest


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


async def test_tech_levels_are_flattened():
    from bot.services.queries.knowledge import get_clan_knowledge

    db, _ = make_mock_db(
        fetchrow={"clan": "Oda", "knowledge": 5, "tech_levels": '{"warfare": 2}'}
    )
    row = await get_clan_knowledge(db, "Oda")
    assert (row["warfare"], row["piety"]) == (2, 0)
    assert "tech_levels" not in row


async def test_update_mixes_columns_and_tech_levels():
    from bot.services.queries.knowledge import update_clan_knowledge

    db, conn = make_mock_db()
    await update_clan_knowledge(db, "Oda", warfare=3, knowledge=10)
    conn.execute.assert_awaited_once_with(
        "UPDATE clan_knowledge SET knowledge = $2, "
        "tech_levels = tech_levels || $3::jsonb WHERE clan = $1",
        "Oda",
        10,
        '{"warfare": 3}',
    )


async def test_update_rejects_unknown_trees():
    from bot.services.queries.knowledge import update_clan_knowledge

    db, conn = make_mock_db()
    with pytest.raises(ValueError, match="warfair"):
        await update_clan_knowledge(db, "Oda", warfair=1)
    conn.execute.assert_not_called()
