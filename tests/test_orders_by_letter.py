"""Packs with orders.require_presence: letter."""

from contextlib import contextmanager
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs._order_base import OrderBase
from bot.cogs.resolvers import (
    _RESOLVER_REGISTRY,
    _clear_stale_leaders,
    _drop_absent_orders,
    _ends_turn_at,
    _movement_update,
)
from bot.game import game, guide, load_pack, use_pack
from bot.game.orders import IN_PERSON
from bot.game.pack import pack_path
from bot.game.validate import validate

ROADS = [
    {"province_a": a, "province_b": b, "mountain": False} for a, b in ("AB", "BC", "CD")
]


@contextmanager
def letters(reach="unlimited"):
    orders = {"require_presence": "letter", "letter_range": reach}
    with use_pack(replace(game(), orders=orders)):
        yield


def _char(mission="", location="", here="A", meta=""):
    return {
        "discord_id": "1",
        "character_name": "Nobu",
        "faction": "Oda",
        "mission": mission,
        "location": location,
        "current_location": here,
        "order_meta": meta,
    }


CASES = [
    # reach, mission, here, province, allowed
    ("unlimited", "tax_province", "A", "D", True),
    (2, "tax_province", "A", "C", True),
    (2, "tax_province", "A", "D", False),
    (2, "tax_province", "D", "B", True),
    (1, "tax_province", "A", "A", True),
    (2, "tax_province", "", "A", False),
    (2, "tax_province", "A", "", False),
    ("unlimited", "infiltrate_province", "A", "B", False),
    ("unlimited", "infiltrate_province", "B", "B", True),
    ("unlimited", "counterspy", "A", "B", False),
]


@pytest.mark.parametrize("reach, mission, here, province, allowed", CASES)
async def test_who_may_order(mocker, reach, mission, here, province, allowed):
    q = "bot.services.queries."
    mocker.patch(q + "provinces.get_all_connections", new=AsyncMock(return_value=ROADS))
    update = mocker.patch(q + "characters.update_character", new=AsyncMock())
    cog = OrderBase.__new__(OrderBase)
    cog.bot = MagicMock()
    char = _char(here=here)
    with letters(reach):
        if allowed:
            await cog._set_character_mission("1", mission, province, character=char)
        else:
            with pytest.raises(RuntimeError, match="must be"):
                await cog._set_character_mission("1", mission, province, character=char)
        assert update.await_count == allowed
        # The same rule applies again at resolution.
        stored = _char(mission, province, here)
        assert bool(_drop_absent_orders([stored], [], ROADS)) is not allowed


def test_the_army_leader_must_be_there():
    armies = [{"army_name": "First", "location": "B"}]
    with letters():
        away = _char("move_army", "C", here="A", meta="First")
        assert _drop_absent_orders([away], armies, ROADS)
        there = _char("move_army", "C", here="B", meta="First")
        assert not _drop_absent_orders([there], armies, ROADS)


def test_out_of_range_says_so():
    with letters(2):
        ((_, _, problem),) = _drop_absent_orders(
            [_char("tax_province", "D")], [], ROADS
        )
    assert problem == "more than 2 province(s) from **D**, too far for a letter"


def test_a_letter_leaves_the_character_and_their_army():
    char = _char("tax_province", "D")
    armies = [{"army_name": "First", "location": "A", "leader_id": "1"}]
    with letters():
        assert "current_location" not in _movement_update(char)
        assert _ends_turn_at(char) == "A"
        assert _clear_stale_leaders([char], armies) == []
        assert _movement_update(_char("move", "D"))["current_location"] == "D"
        assert _movement_update(_char("move_army", "D"))["current_location"] == "D"
    assert _movement_update(char)["current_location"] == "D"
    assert _clear_stale_leaders([char], armies)


def test_in_person_orders_exist():
    assert IN_PERSON <= set(_RESOLVER_REGISTRY)


@pytest.mark.parametrize(
    "orders, error, warning",
    [
        ({"require_presence": "letter"}, None, None),
        ({"require_presence": "letter", "letter_range": 3}, None, None),
        ({"require_presence": "letter", "letter_range": "unlimited"}, None, None),
        ({"require_presence": "letter", "letter_range": 0}, "letter_range must", None),
        (
            {"require_presence": "letter", "letter_range": True},
            "letter_range must",
            None,
        ),
        ({"require_presence": "letters"}, "true, false or letter", None),
        ({"letter_range": 3}, None, "letter_range does nothing"),
    ],
)
def test_validator(orders, error, warning):
    errors, warnings = validate(replace(load_pack(pack_path("norse")), orders=orders))
    assert any(error in e for e in errors) if error else not errors
    assert any("letter_range" in w for w in warnings) is bool(warning)


def test_guides():
    pack = load_pack(pack_path("norse"))
    for reach, says in (("unlimited", "any distance away"), (3, "up to 3 provinces")):
        orders = {"require_presence": "letter", "letter_range": reach}
        for name in guide.GUIDES:
            assert says in guide.render(name, replace(pack, orders=orders))
    user = guide.render("user_guide.md", replace(pack, orders=orders))
    assert "or by letter from up to 3 provinces away" in user
    assert "Your character must already be at the target province." in user
    assert "by letter" not in guide.render("user_guide.md", pack)
