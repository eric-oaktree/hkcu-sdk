from tests.conftest import make_mock_db


async def test_get_game_state_returns_dict():
    from bot.services.queries.game_state import get_game_state

    db, conn = make_mock_db(
        fetchrow={
            "current_turn": 3,
            "current_year": 1565,
            "shogun_clan": "Oda",
            "locked": False,
        }
    )
    result = await get_game_state(db)
    assert result["current_turn"] == 3
    assert result["shogun_clan"] == "Oda"


async def test_get_game_state_returns_none_when_empty():
    from bot.services.queries.game_state import get_game_state

    db, conn = make_mock_db(fetchrow=None)
    result = await get_game_state(db)
    assert result is None


async def test_set_turn_year_calls_execute():
    from bot.services.queries.game_state import set_turn_year

    db, conn = make_mock_db()
    await set_turn_year(db, new_turn=4, new_year=1566)
    conn.execute.assert_called_once()
    sql, turn, year = conn.execute.call_args.args
    assert "current_turn" in sql
    assert turn == 4
    assert year == 1566


async def test_set_auto_res_calls_execute():
    from bot.services.queries.game_state import set_auto_res

    db, conn = make_mock_db()
    await set_auto_res(db, True)
    conn.execute.assert_called_once()
    sql, val = conn.execute.call_args.args
    assert "auto_res" in sql
    assert val is True


async def test_set_res_scheduled_ts_calls_execute():
    from bot.services.queries.game_state import set_res_scheduled_ts

    db, conn = make_mock_db()
    await set_res_scheduled_ts(db, 9999999)
    conn.execute.assert_called_once()
    sql, val = conn.execute.call_args.args
    assert "res_scheduled_ts" in sql
    assert val == 9999999


async def test_clear_res_scheduled_ts_calls_execute():
    from bot.services.queries.game_state import clear_res_scheduled_ts

    db, conn = make_mock_db()
    await clear_res_scheduled_ts(db)
    conn.execute.assert_called_once()
    sql = conn.execute.call_args.args[0]
    assert "res_scheduled_ts" in sql
    assert "NULL" in sql


async def test_claim_res_scheduled_true_when_row_returned():
    from bot.services.queries.game_state import claim_res_scheduled

    db, conn = make_mock_db(fetchrow={"?column?": 1})
    assert await claim_res_scheduled(db, 1000) is True
    sql, now = conn.fetchrow.call_args.args
    assert "res_scheduled_ts <= $1" in sql and "RETURNING" in sql
    assert now == 1000


async def test_claim_res_scheduled_false_when_no_row():
    from bot.services.queries.game_state import claim_res_scheduled

    db, _ = make_mock_db(fetchrow=None)
    assert await claim_res_scheduled(db, 1000) is False


async def test_set_deadline_clears_res_scheduled_ts():
    from bot.services.queries.game_state import set_deadline

    db, conn = make_mock_db()
    await set_deadline(db, 123)
    assert "res_scheduled_ts = NULL" in conn.execute.call_args.args[0]


async def test_res_started_ts_set_and_clear():
    from bot.services.queries.game_state import (
        clear_res_started_ts,
        set_res_started_ts,
    )

    db, conn = make_mock_db()
    await set_res_started_ts(db, 55)
    assert conn.execute.call_args.args == (
        "UPDATE game_state SET res_started_ts = $1",
        55,
    )
    await clear_res_started_ts(db)
    assert "res_started_ts = NULL" in conn.execute.call_args.args[0]
