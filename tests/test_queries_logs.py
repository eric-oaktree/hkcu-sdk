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


async def test_append_mission_log_calls_execute():
    from bot.services.queries.logs import append_mission_log

    db, conn = make_mock_db()
    await append_mission_log(
        db,
        discord_id="123",
        character_name="Nobunaga",
        faction="Oda",
        location="Owari",
        mission="tax_province",
        title="Daimyo",
        order_meta="",
        year=1560,
        turn=1,
    )
    conn.execute.assert_called_once()


async def test_append_character_log_calls_execute():
    from bot.services.queries.logs import append_character_log

    db, conn = make_mock_db()
    await append_character_log(
        db,
        discord_id="123",
        character_name="Nobunaga",
        year=1560,
        turn=1,
        authority=10,
        authority_delta=2,
        mon_earned=500,
        buildings_built=1,
        knowledge_gained=5,
        units_killed=50,
        battles_won=2,
        units_lost=10,
        battles_lost=0,
    )
    conn.execute.assert_called_once()


async def test_append_clan_log_calls_execute():
    from bot.services.queries.logs import append_clan_log

    db, conn = make_mock_db()
    await append_clan_log(
        db,
        clan="Oda",
        year=1560,
        turn=1,
        mon=500,
        provinces=3,
        armies=1,
        units=100,
        knowledge=5,
        battles=2,
        kills=50,
        letters_sent=1,
        letters_received=2,
        guns=10,
        murders=0,
    )
    conn.execute.assert_called_once()


async def test_append_mission_log_with_order_meta():
    from bot.services.queries.logs import append_mission_log

    db, conn = make_mock_db()
    await append_mission_log(
        db,
        discord_id="123",
        character_name="Nobunaga",
        faction="Oda",
        location="Owari",
        mission="lead_trade_mission",
        title="Daimyo",
        order_meta="Mori;500",
        year=1560,
        turn=1,
    )
    conn.execute.assert_called_once()


async def test_append_order_log_calls_execute():
    from bot.services.queries.logs import append_order_log

    db, conn = make_mock_db()
    await append_order_log(
        db,
        turn=3,
        year=1562,
        submitter_discord_id="111",
        target_discord_id="222",
        target_character_name="Nobunaga",
        target_faction="Oda",
        is_proxy=True,
        order_data={
            "mission": "move_army",
            "location": "Owari",
            "order_meta": "Army A",
        },
    )
    conn.execute.assert_called_once()
    sql, *args = conn.execute.call_args.args
    assert "pit_order_log" in sql
    # order_data should be serialised as a JSON string
    assert any(isinstance(a, str) and "move_army" in a for a in args)


async def test_append_order_log_self_order():
    from bot.services.queries.logs import append_order_log

    db, conn = make_mock_db()
    await append_order_log(
        db,
        turn=1,
        year=1560,
        submitter_discord_id="123",
        target_discord_id="123",
        target_character_name="Hideyoshi",
        target_faction="Toyotomi",
        is_proxy=False,
        order_data={
            "mission": "tax_province",
            "location": "Yamashiro",
            "order_meta": "",
        },
    )
    conn.execute.assert_called_once()


async def test_append_diplo_log_calls_execute():
    from bot.services.queries.logs import append_diplo_log

    db, conn = make_mock_db()
    await append_diplo_log(
        db,
        turn=5,
        year=1562,
        clan="Oda",
        target="Tokugawa",
        action_type="declare_war",
        event="submitted",
        discord_id="111",
    )
    conn.execute.assert_called_once()
    sql, *args = conn.execute.call_args.args
    assert "diplo_log" in sql
    assert "Oda" in args
    assert "Tokugawa" in args
    assert "declare_war" in args
    assert "submitted" in args
    assert "111" in args


async def test_append_diplo_log_defaults():
    from bot.services.queries.logs import append_diplo_log

    db, conn = make_mock_db()
    await append_diplo_log(
        db,
        turn=5,
        year=1562,
        clan="Oda",
        target="Tokugawa",
        action_type="propose_alliance",
        event="accepted",
    )
    conn.execute.assert_called_once()
    sql, *args = conn.execute.call_args.args
    # action_meta and discord_id default to ""
    assert args.count("") == 2


async def test_has_order_log_mission_queries_faction_turn_and_mission():
    from bot.services.queries.logs import has_order_log_mission

    db, conn = make_mock_db()
    conn.fetchval = AsyncMock(return_value=True)
    result = await has_order_log_mission(
        db, faction="Nanbu", year=1567, turn=6, mission="clear_clan_orders"
    )

    assert result is True
    sql, *args = conn.fetchval.call_args.args
    assert "pit_order_log" in sql
    assert args == ["Nanbu", 1567, 6, "clear_clan_orders"]
