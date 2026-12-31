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


async def test_get_pending_letters_returns_list():
    from bot.services.queries.letters import get_pending_letters

    db, conn = make_mock_db(
        fetch=[{"id": 1, "status": "pending", "recipient_clan": "Mori"}]
    )
    result = await get_pending_letters(db)
    assert len(result) == 1


async def test_get_pending_letters_returns_empty_list():
    from bot.services.queries.letters import get_pending_letters

    db, conn = make_mock_db(fetch=[])
    result = await get_pending_letters(db)
    assert result == []


async def test_mark_letter_sent_calls_execute():
    from bot.services.queries.letters import mark_letter_sent

    db, conn = make_mock_db()
    await mark_letter_sent(db, 1)
    conn.execute.assert_called_once()


async def test_get_letter_thread_returns_string():
    from bot.services.queries.letters import get_letter_thread

    db, conn = make_mock_db(fetchrow={"letter_thread_id": "12345"})
    result = await get_letter_thread(db, "Oda")
    assert result == "12345"


async def test_get_letter_thread_returns_empty_when_missing():
    from bot.services.queries.letters import get_letter_thread

    db, conn = make_mock_db(fetchrow=None)
    result = await get_letter_thread(db, "Unknown")
    assert result == ""


async def test_set_letter_thread_calls_execute():
    from bot.services.queries.letters import set_letter_thread

    db, conn = make_mock_db()
    await set_letter_thread(db, "Oda", "123456789")
    conn.execute.assert_called_once()


async def test_create_letter_returns_id():
    from bot.services.queries.letters import create_letter

    db, conn = make_mock_db(fetchrow={"id": 42})
    result = await create_letter(db, {"sender_clan": "Oda", "content": "Hello"})
    assert result == 42


async def test_get_character_letter_thread_returns_empty_when_no_row():
    from bot.services.queries.letters import get_character_letter_thread

    db, conn = make_mock_db(fetchrow=None)
    result = await get_character_letter_thread(db, "discord_123")
    assert result == ""


async def test_get_character_letter_thread_returns_stored_id():
    from bot.services.queries.letters import get_character_letter_thread

    db, conn = make_mock_db(fetchrow={"letter_thread_id": "98765"})
    result = await get_character_letter_thread(db, "discord_123")
    assert result == "98765"


async def test_set_character_letter_thread_executes_update():
    from bot.services.queries.letters import set_character_letter_thread

    db, conn = make_mock_db()
    await set_character_letter_thread(db, "discord_123", "55555")
    conn.execute.assert_called_once()
    call_args = conn.execute.call_args[0]
    assert "55555" in call_args
    assert "discord_123" in call_args
