"""Packs with orders.require_presence: characters must be where they act."""

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs._order_base import OrderBase, missing_from
from bot.cogs.resolvers import GameState, _build_dry_run_report, _drop_absent_orders
from bot.game import game, guide, load_pack, use_pack
from bot.game.pack import pack_path
from bot.game.validate import validate


@pytest.fixture
def presence():
    with use_pack(replace(game(), orders={"require_presence": True})):
        yield


@pytest.fixture
def update(mocker):
    return mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )


def _char(mission="", location="", here="Owari", meta="", **more):
    return {
        "discord_id": "1",
        "character_name": "Nobu",
        "faction": "Oda",
        "mission": mission,
        "location": location,
        "current_location": here,
        "order_meta": meta,
        **more,
    }


def _cog(cls=OrderBase):
    cog = cls.__new__(cls)
    cog.bot = MagicMock()
    return cog


ARMIES = [{"army_name": "First", "clan": "Oda", "location": "Mino", "leader_id": ""}]


async def test_off_by_default(update):
    assert not game().require_presence
    await _cog()._set_character_mission("1", "tax_province", "Omi", character=_char())
    update.assert_awaited_once()
    char = _char("tax_province", "Omi")
    assert _drop_absent_orders([char], [], []) == []
    assert char["mission"] == "tax_province"


async def test_order_elsewhere_is_refused(presence, update):
    with pytest.raises(RuntimeError, match=r"must be in \*\*Omi\*\*.*in \*\*Owari\*\*"):
        await _cog()._set_character_mission(
            "1", "tax_province", "Omi", character=_char()
        )
    update.assert_not_awaited()


@pytest.mark.parametrize(
    "mission, location", [("tax_province", "Owari"), ("move", "Omi"), ("move", "")]
)
async def test_order_here_or_travel_is_accepted(presence, update, mission, location):
    await _cog()._set_character_mission("1", mission, location, character=_char())
    update.assert_awaited_once()


async def test_no_location_yet_counts_as_absent(presence):
    assert missing_from(_char(here=None), "Omi", "tax_province", [])
    with pytest.raises(RuntimeError, match="isn't in any province yet"):
        await _cog()._require_presence(_char(here=""), "Omi", "tax_province")


@pytest.mark.parametrize(
    "char, dropped",
    [
        (_char("tax_province", "Omi"), True),
        (_char("tax_province", "Owari"), False),
        (_char("move", "Omi"), False),
        (_char("move", "", meta="follow:2"), False),
        (_char("praise_self", "Owari"), False),
        # An army is led from where it stands, not from where it is going.
        (_char("move_army", "Omi", here="Mino", meta="First"), False),
        (_char("move_army", "Omi", here="Omi", meta="First"), True),
        (_char("move_army", "Omi", meta="Gone"), False),
    ],
)
def test_absent_orders_are_dropped_at_resolution(presence, char, dropped):
    assert bool(_drop_absent_orders([char], ARMIES, [])) is dropped
    assert (char["mission"] == "") is dropped


def test_dry_run_lists_cancelled_orders(presence):
    state = GameState(roster=[_char("tax_province", "Omi")], current_turn=1)
    report = "\n".join(_build_dry_run_report(state, [], []))
    assert "CANCELLED" in report and "not in **Omi**" in report
    assert "[tax_province]" not in report


@pytest.mark.parametrize("on, ends_in", [(False, "Omi"), (True, "Mino")])
async def test_winter_keeps_the_leader_with_the_army(mocker, on, ends_in):
    from bot.cogs._resolvers_army import resolve_move_army

    mocker.patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock())
    cog = MagicMock(_post_to_channel=AsyncMock(), _append_mission_log=AsyncMock())
    char = _char("move_army", "Omi", here="Mino", meta="First")
    state = GameState(roster=[char], armies=[dict(ARMIES[0])], winter=True)
    with use_pack(replace(game(), orders={"require_presence": on})):
        updates, _ = await resolve_move_army(cog, [char], state)
    assert updates[0][1]["current_location"] == ends_in


@pytest.mark.parametrize("known, starts", [(None, True), ({"discord_id": "1"}, False)])
async def test_new_players_start_in_the_capital(presence, mocker, known, starts):
    from bot.cogs.status import StatusCog

    q = "bot.services.queries."
    mocker.patch(
        q + "clans.get_all_clans",
        new=AsyncMock(return_value=[{"clan_name": "Oda", "capital": "Owari"}]),
    )
    mocker.patch(q + "reference.get_all_titles", new=AsyncMock(return_value=[]))
    mocker.patch(q + "characters.get_character", new=AsyncMock(return_value=known))
    upsert = mocker.patch(q + "characters.upsert_character", new=AsyncMock())
    interaction = AsyncMock()
    role = MagicMock()
    role.name = "Oda"
    interaction.user.roles = [role]
    await StatusCog.player_register.callback(_cog(StatusCog), interaction)
    fields = upsert.await_args.kwargs
    assert fields.get("current_location") == ("Owari" if starts else None)


@pytest.mark.parametrize(
    "orders, problem",
    [
        ({}, None),
        ({"require_presence": True}, None),
        ({"require_presence": "yes"}, "must be true, false or letter"),
        ({"presence": True}, "is not an order"),
    ],
)
def test_validator_checks_the_setting(orders, problem):
    errors, _ = validate(replace(load_pack(pack_path("norse")), orders=orders))
    assert (not errors) if problem is None else any(problem in e for e in errors)


def test_guides_say_which_rule_applies():
    pack = load_pack(pack_path("norse"))
    strict = replace(pack, orders={"require_presence": True})
    for name in guide.GUIDES:
        assert "must already be" not in guide.render(name, pack)
        assert "must already be" in guide.render(name, strict)
    assert "Your character moves to the selected province.\n" not in guide.render(
        "user_guide.md", strict
    )
