import pytest

"""Tests for _relocate_captured_capitals — auto-move a clan capital when captured."""

from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.resolvers import GameState, _relocate_captured_capitals


@pytest.fixture(autouse=True)
def _no_assist_table(mocker):
    """Freed prisoners drop their escape assists; no real DB here."""
    mocker.patch("bot.services.queries.captivity.clear_assists", new=AsyncMock())


def _cog():
    cog = MagicMock()
    cog.bot.db = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    return cog


def _prov(name, owner, controller, ptype="Village", tax=1, mp=1):
    return {
        "province_name": name,
        "province_owner": owner,
        "controlled_by": controller,
        "province_type": ptype,
        "tax_regen_per_turn": tax,
        "manpower_regen_per_turn": mp,
        "tax_stockpile_cap": 0,
        "manpower_stockpile_cap": 0,
    }


async def _run(provinces, clans):
    cog = _cog()
    state = GameState(provinces=provinces, clans=clans)
    with patch("bot.services.queries.clans.update_clan", new=AsyncMock()) as upd:
        await _relocate_captured_capitals(cog, state)
    return cog, state, upd


async def test_moves_capital_to_largest_owned_controlled_province():
    provinces = [
        _prov("Kyoto", "Oda", "Takeda", "City", 5, 5),
        _prov("Owari", "Oda", "Oda", "Village", 9, 9),
        _prov("Mino", "Oda", "Oda", "City", 2, 2),
        _prov("Ise", "Oda", "Oda", "City", 4, 4),
        _prov("Omi", "Takeda", "Oda", "City", 10, 10),  # controlled, not owned
    ]
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    cog, state, upd = await _run(provinces, clans)

    upd.assert_awaited_once_with(cog.bot.db, "Oda", capital="Ise")
    assert state.clans[0]["capital"] == "Ise"
    cog._post_to_channel.assert_awaited()


async def test_falls_back_to_controlled_only_province():
    provinces = [
        _prov("Kyoto", "Oda", "Takeda"),
        _prov("Omi", "Takeda", "Oda"),
    ]
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    _, _, upd = await _run(provinces, clans)
    upd.assert_awaited_once()
    assert upd.await_args.kwargs["capital"] == "Omi"


async def test_no_change_when_capital_still_controlled():
    provinces = [_prov("Kyoto", "Oda", "Oda"), _prov("Owari", "Oda", "Oda", "City")]
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    _, _, upd = await _run(provinces, clans)
    upd.assert_not_awaited()


async def test_no_change_when_no_other_province():
    provinces = [_prov("Kyoto", "Oda", "Takeda")]
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    _, state, upd = await _run(provinces, clans)
    upd.assert_not_awaited()
    assert state.clans[0]["capital"] == "Kyoto"


async def test_skips_eliminated_clan():
    provinces = [_prov("Kyoto", "Oda", "Takeda"), _prov("Owari", "Oda", "Oda")]
    clans = [{"clan_name": "Oda", "capital": "Kyoto", "eliminated": True}]
    _, _, upd = await _run(provinces, clans)
    upd.assert_not_awaited()


async def test_tie_breaks_alphabetically():
    provinces = [
        _prov("Kyoto", "Oda", "Takeda"),
        _prov("Zeta", "Oda", "Oda"),
        _prov("Alpha", "Oda", "Oda"),
    ]
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    _, _, upd = await _run(provinces, clans)
    assert upd.await_args.kwargs["capital"] == "Alpha"


def _prisoner(captor="Oda", where="Kyoto", faction="Satake", thread=555):
    return {
        "discord_id": "9",
        "character_name": "Onozaki",
        "faction": faction,
        "status": "captured",
        "capturing_clan": captor,
        "current_location": where,
        "jail_thread_id": thread,
    }


def _prison_cog():
    cog = _cog()
    cog._close_jail_thread = AsyncMock()
    cog._lift_prisoner_restrictions = AsyncMock()
    cog._absent_member_ids = set()
    return cog


async def _run_fall(prisoner, conqueror="Takeda"):
    cog = _prison_cog()
    state = GameState(
        provinces=[
            _prov("Kyoto", "Oda", conqueror),
            _prov("Owari", "Oda", "Oda"),
        ],
        clans=[
            {"clan_name": "Oda", "capital": "Kyoto"},
            {"clan_name": "Takeda", "capital": "Kai"},
            {"clan_name": "Satake", "capital": "Dewa"},
        ],
        roster=[prisoner],
    )
    with (
        patch("bot.services.queries.clans.update_clan", new=AsyncMock()),
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as update_char,
    ):
        await _relocate_captured_capitals(cog, state)
    return cog, update_char


async def test_captured_capital_transfers_its_prisoners_to_conqueror():
    prisoner = _prisoner()
    cog, update_char = await _run_fall(prisoner)

    update_char.assert_awaited_once_with(
        cog.bot.db,
        "9",
        capturing_clan="Takeda",
        escape_guard_mon=0,
        escape_guard_paid=0,
    )
    assert prisoner["capturing_clan"] == "Takeda"
    assert prisoner["status"] == "captured"
    # The prisoner keeps their #jail thread; the jail sync swaps its members.
    assert prisoner["jail_thread_id"] == 555
    cog._close_jail_thread.assert_not_called()


async def test_captured_capital_frees_prisoners_of_the_conquering_clan():
    prisoner = _prisoner(faction="Takeda")
    cog, update_char = await _run_fall(prisoner)

    assert update_char.await_args.kwargs == {
        "status": "active",
        "capturing_clan": None,
        "jail_thread_id": None,
        "captured_resolves": 0,
        "escape_guard_mon": 0,
        "escape_guard_paid": 0,
    }
    assert prisoner["status"] == "active"
    cog._lift_prisoner_restrictions.assert_awaited_once()
    assert cog._lift_prisoner_restrictions.await_args.args[0]["jail_thread_id"] == 555


async def test_captured_capital_frees_prisoners_when_conqueror_is_not_a_clan():
    prisoner = _prisoner()
    await _run_fall(prisoner, conqueror="NPC")
    assert prisoner["status"] == "active"


async def test_prisoner_held_elsewhere_is_not_transferred():
    prisoner = _prisoner(where="Owari")
    _, update_char = await _run_fall(prisoner)
    update_char.assert_not_called()
    assert prisoner["capturing_clan"] == "Oda"


async def test_capital_fall_transfers_prisoners_even_if_clan_has_no_other_province():
    prisoner = _prisoner()
    cog = _prison_cog()
    state = GameState(
        provinces=[_prov("Kyoto", "Oda", "Takeda")],
        clans=[
            {"clan_name": "Oda", "capital": "Kyoto"},
            {"clan_name": "Takeda", "capital": "Kai"},
        ],
        roster=[prisoner],
    )
    with (
        patch("bot.services.queries.clans.update_clan", new=AsyncMock()) as update_clan,
        patch("bot.services.queries.characters.update_character", new=AsyncMock()),
    ):
        await _relocate_captured_capitals(cog, state)

    update_clan.assert_not_called()
    assert prisoner["capturing_clan"] == "Takeda"


JAIL_ID = 4242


def _jail_thread(parent_id=JAIL_ID):
    return MagicMock(parent_id=parent_id, archived=False, locked=False)


async def _run_move(
    prisoner,
    capital_controller="Oda",
    jail_result="Owari",
    thread=None,
):
    from bot.cogs.resolvers import _sync_jails

    cog = _prison_cog()
    cog.bot.get_guild = MagicMock(return_value=MagicMock())
    state = GameState(
        provinces=[_prov("Owari", "Oda", capital_controller)],
        clans=[{"clan_name": "Oda", "capital": "Owari"}],
        roster=[prisoner],
    )
    jail = MagicMock(id=JAIL_ID)
    with (
        patch("bot.cogs._jail.get_jail_channel", new=AsyncMock(return_value=jail)),
        patch(
            "bot.cogs._jail.fetch_thread",
            new=AsyncMock(
                return_value=thread if thread is not None else _jail_thread()
            ),
        ),
        patch("bot.cogs._jail.sync_thread_members", new=AsyncMock()) as sync_members,
        patch(
            "bot.cogs.resolvers._create_jail_thread",
            new=AsyncMock(return_value=jail_result),
        ) as create,
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as update_char,
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value={"jail_thread_id": 777}),
        ),
    ):
        await _sync_jails(cog, state)
    return cog, create, update_char, sync_members


async def test_prisoner_follows_captor_to_new_capital():
    prisoner = _prisoner(where="Kyoto")
    cog, create, update_char, _ = await _run_move(prisoner)

    assert create.await_args.args[2:5] == ("9", "Onozaki", "Oda")
    assert create.await_args.kwargs["held_at"] == "Owari"
    update_char.assert_awaited_once_with(cog.bot.db, "9", current_location="Owari")
    assert prisoner["current_location"] == "Owari"
    assert prisoner["jail_thread_id"] == 777


async def test_prisoner_already_in_place_only_gets_member_sync():
    _, create, _, sync_members = await _run_move(_prisoner(where="Owari"))
    create.assert_not_called()
    sync_members.assert_awaited_once()
    assert sync_members.await_args.args[4:6] == ("Oda", "Owari")


async def test_prisoner_in_legacy_colocation_thread_moves_to_jail():
    prisoner = _prisoner(where="Owari")
    _, create, update_char, _ = await _run_move(
        prisoner, thread=_jail_thread(parent_id=1)
    )
    create.assert_awaited_once()
    update_char.assert_not_called()  # already at the capital
    assert prisoner["jail_thread_id"] == 777


async def test_prisoner_not_moved_into_capital_held_by_enemy():
    prisoner = _prisoner(where="Kyoto")
    _, create, update_char, sync_members = await _run_move(
        prisoner, capital_controller="Takeda"
    )
    create.assert_not_called()
    update_char.assert_not_called()
    # Still held where they are, with captors there in the thread.
    assert sync_members.await_args.args[5] == "Kyoto"


async def test_failed_jail_thread_leaves_prisoner_to_retry():
    prisoner = _prisoner(where="Kyoto")
    _, _, update_char, _ = await _run_move(prisoner, jail_result=None)
    update_char.assert_not_called()
    assert prisoner["current_location"] == "Kyoto"


async def test_eliminated_captor_frees_prisoners():
    from bot.cogs.resolvers import _check_faction_elimination

    prisoner = _prisoner()
    cog = _prison_cog()
    cog.bot.guilds = []
    state = GameState(
        provinces=[_prov("Kyoto", "Takeda", "Takeda")],
        clans=[
            {"clan_name": "Oda", "capital": "Kyoto"},
            {"clan_name": "Takeda", "capital": "Kyoto"},
        ],
        roster=[prisoner],
    )
    with (
        patch("bot.services.queries.clans.update_clan", new=AsyncMock()),
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as update_char,
    ):
        await _check_faction_elimination(cog, state)

    assert prisoner["status"] == "active"
    assert update_char.await_args.kwargs["capturing_clan"] is None
    messages = [c.args[1] for c in cog._post_to_channel.await_args_list]
    assert any("freed" in m and "eliminated" in m for m in messages)
