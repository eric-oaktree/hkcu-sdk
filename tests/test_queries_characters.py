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


async def test_get_character_returns_dict():
    from bot.services.queries.characters import get_character

    db, conn = make_mock_db(
        fetchrow={
            "discord_id": "123",
            "character_name": "Oda",
            "faction": "Oda",
            "status": "active",
        }
    )
    result = await get_character(db, "123")
    assert result["character_name"] == "Oda"


async def test_get_character_returns_none_when_missing():
    from bot.services.queries.characters import get_character

    db, conn = make_mock_db(fetchrow=None)
    assert await get_character(db, "999") is None


async def test_get_all_characters_returns_list():
    from bot.services.queries.characters import get_all_characters

    db, conn = make_mock_db(
        fetch=[
            {"discord_id": "1", "character_name": "A"},
            {"discord_id": "2", "character_name": "B"},
        ]
    )
    result = await get_all_characters(db)
    assert len(result) == 2


async def test_update_character_bulk_calls_execute_per_update():
    from bot.services.queries.characters import update_characters_bulk

    db, conn = make_mock_db()
    await update_characters_bulk(
        db, [("123", {"authority": 5}), ("456", {"status": "dead"})]
    )
    assert conn.execute.call_count == 2


async def test_clear_faction_missions_returns_previous_orders():
    from bot.services.queries.characters import clear_faction_missions

    db, conn = make_mock_db(
        fetch=[
            {
                "discord_id": "1",
                "character_name": "Sasao",
                "mission": "move_army",
                "location": "Yamashiro",
                "order_meta": "Army A",
            }
        ]
    )
    result = await clear_faction_missions(db, "Nanbu")

    sql, *args = conn.fetch.call_args.args
    assert "UPDATE characters" in sql
    assert args == ["Nanbu"]
    assert result[0]["mission"] == "move_army"
