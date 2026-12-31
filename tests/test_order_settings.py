"""Packs that change what orders gain and cost (bot/game/orders.py)."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs import (
    _resolvers_army,
    _resolvers_econ,
    _resolvers_social,
)
from bot.cogs._order_effects import OrderEffects
from bot.cogs._resolvers_social import resolve_move, within_reach
from bot.cogs.resolvers import GameState
from bot.game import game, guide, load_pack, use_pack
from bot.game.orders import ORDERS, check, orders_markdown
from bot.game.pack import REPO_ROOT, pack_path
from bot.game.validate import validate

ROADS = [
    {"province_a": a, "province_b": b, "mountain": m}
    for a, b, m in [("A", "B", False), ("B", "C", True), ("C", "D", False)]
]


@contextmanager
def orders(**settings):
    with use_pack(replace(game(), orders=settings)):
        yield


def _char(faction="Oda", authority=5, **more):
    return {
        "discord_id": "1",
        "character_name": "Nobu",
        "faction": faction,
        "authority": authority,
        **more,
    }


def _state(**more):
    state = GameState.__new__(GameState)
    state.clans = [{"clan_name": "Oda", "treasury_mon": 5, "reputation": 0}]
    state.knowledge = [{"clan": "Oda", "knowledge": 1}]
    state.province_connections = ROADS
    state.roster = []
    for key, value in more.items():
        setattr(state, key, value)
    return state


@pytest.fixture
def cog(mocker):
    mocker.patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock())
    mocker.patch(
        "bot.services.queries.knowledge.update_clan_knowledge", new=AsyncMock()
    )
    made = MagicMock()
    made._post_to_channel = AsyncMock()
    made._append_mission_log = AsyncMock()
    made._append_character_log = AsyncMock()
    return made


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def test_every_order_is_resolved_with_its_own_settings():
    source = "".join(
        Path(m.__file__).read_text()
        for m in (_resolvers_army, _resolvers_econ, _resolvers_social)
    )
    for name in ORDERS:
        assert source.count(f'OrderEffects(cog, state, "{name}")') == 1, name


def test_pack_overrides_one_setting_and_keeps_the_rest():
    with orders(travel={"authority": 0, "range": 3}, promote_self={"authority": 4}):
        assert game().order("travel", "authority") == 0
        assert game().order("travel", "knowledge") == 1
        assert game().order("travel", "range") == 3
        assert game().order("promote_self", "authority") == 4
        assert game().order("promote_self", "authority", ronin=True) == 2
    assert game().order("travel", "range") is None
    with orders(travel={"range": "unlimited"}):
        assert game().order("travel", "range") is None


@pytest.mark.parametrize(
    "given, error",
    [
        ({"tax_provinces": {"authority": 1}}, "tax_provinces is not an order"),
        ({"tax_province": {"honour": 1}}, "tax_province.honour is not a setting"),
        ({"tax_province": 2}, "must be false or list settings"),
        ({"tax_province": {"authority": 1.5}}, "whole number"),
        ({"tax_province": {"authority": True}}, "whole number"),
        ({"tax_province": {"authority": "unlimited"}}, "whole number"),
        ({"travel": {"range": 0}}, "from 1 to 1000, or unlimited"),
        ({"infiltrate_province": {"kill_chance": 101}}, "from 0 to 100"),
    ],
)
def test_mistakes_are_reported(given, error):
    assert any(error in e for e in check(given)), check(given)
    errors, _ = validate(replace(load_pack(pack_path("norse")), orders=given))
    assert any(error in e for e in errors)


def test_good_settings_pass():
    good = {
        "require_presence": True,
        "travel": {"range": 3, "mon": -1},
        "counterspy": {"catch_per_authority": 0.5},
    }
    assert check(good) == []
    pack = load_pack(pack_path("norse"))
    _, warnings = validate(replace(pack, orders=good))
    assert not any("orders.travel.range" in w for w in warnings)
    _, warnings = validate(replace(pack, orders={"travel": {"range": 3}}))
    assert any("orders.travel.range" in w for w in warnings)


def test_docs_are_current():
    assert (REPO_ROOT / "docs" / "orders.md").read_text() == orders_markdown()


# ---------------------------------------------------------------------------
# Applying them
# ---------------------------------------------------------------------------


async def test_effects_add_up_and_stop_at_zero(cog, mocker):
    rep = mocker.patch("bot.cogs.resolvers._update_rep_notify", new=AsyncMock())
    state, updates = _state(), []
    changes = {"authority": -3, "reputation": -1, "knowledge": 2, "mon": -4}
    with orders(tax_province=changes):
        fx = OrderEffects(cog, state, "tax_province")
        first, second = _char(), _char(authority=1)
        fx.apply(updates, first)
        fx.apply(updates, second)
        assert state.clans[0]["treasury_mon"] == 5  # clan totals wait for settle
        await fx.settle()
    assert [u[1]["authority"] for u in updates] == [2, 0]
    assert state.clans[0]["treasury_mon"] == 0
    assert state.knowledge[0]["knowledge"] == 5
    assert rep.await_args.args[2] == -2
    told = cog._post_to_channel.await_args.args[1]
    assert "+2 Knowledge, −4 Mon" in told


async def test_ronin_have_no_clan_to_gain_for(cog):
    updates = []
    with orders(promote_self={"mon": 3, "authority_ronin": 7}):
        fx = OrderEffects(cog, _state(), "promote_self")
        fx.apply(updates, _char(faction=""))
        await fx.settle()
    assert updates == [("1", {"authority": 12})]
    cog._post_to_channel.assert_not_awaited()


# ---------------------------------------------------------------------------
# Travel range
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "start, to, reach, ok",
    [
        ("A", "D", None, True),
        ("A", "C", 2, True),  # a mountain border counts like any other
        ("A", "D", 2, False),
        ("D", "B", 2, True),  # roads run both ways
        ("A", "A", 1, True),
        ("", "D", 1, True),
    ],
)
def test_within_reach(start, to, reach, ok):
    assert within_reach(start, to, ROADS, reach) is ok


async def test_travel_stops_at_the_limit(cog):
    near = _char(location="B", current_location="A", mission="move", order_meta="")
    far = dict(near, discord_id="2", location="D")
    with orders(travel={"range": 1}):
        updates, _ = await resolve_move(cog, [near, far], _state())
    went = [u for i, u in updates if i == "1"]
    stayed = [u for i, u in updates if i == "2"]
    assert any(u.get("current_location") == "B" for u in went)
    assert not any("current_location" in u or "authority" in u for u in stayed)
    assert stayed[-1]["mission"] == ""


async def test_following_a_player_obeys_the_limit(cog):
    follower = _char(
        location="", current_location="A", mission="move", order_meta="follow:9"
    )
    state = _state(roster=[{"discord_id": "9", "current_location": "D"}])
    with orders(travel={"range": 2}):
        updates, _ = await resolve_move(cog, [follower], state)
    assert not any("current_location" in u for _, u in updates)
    with orders(travel={"range": 3}):
        updates, _ = await resolve_move(cog, [follower], state)
    assert any(u.get("current_location") == "D" for _, u in updates)


@pytest.mark.parametrize("to, accepted", [("B", True), ("C", False)])
async def test_travel_command_refuses_far_provinces(cog, mocker, to, accepted):
    from bot.cogs.social_orders import SocialOrdersCog

    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=ROADS),
    )
    social = SocialOrdersCog(MagicMock(game_locked=False))
    social._resolve_target = AsyncMock(return_value=_char(current_location="A"))
    social._canonical_province_name = AsyncMock(side_effect=lambda p: p)
    social._set_character_mission = AsyncMock()
    interaction = AsyncMock()
    with orders(travel={"range": 1}):
        await SocialOrdersCog.move.callback(social, interaction, province=to)
    assert social._set_character_mission.await_count == accepted
    if not accepted:
        assert "too far" in interaction.followup.send.await_args.args[0]


async def test_travel_autocomplete_offers_only_reachable_provinces(mocker):
    from bot.cogs._order_base import OrderBase

    queries = "bot.services.queries."
    rows = [{"province_name": n} for n in "ABCD"]
    mocker.patch(
        queries + "provinces.get_all_provinces", new=AsyncMock(return_value=rows)
    )
    mocker.patch(
        queries + "provinces.get_all_connections", new=AsyncMock(return_value=ROADS)
    )
    mocker.patch(
        queries + "characters.get_character",
        new=AsyncMock(return_value=_char(current_location="A")),
    )
    base = OrderBase.__new__(OrderBase)
    base.bot = MagicMock()
    interaction = MagicMock()
    interaction.namespace.set_for = None
    assert len(await base._travel_autocomplete(interaction, "")) == 4
    with orders(travel={"range": 2}):
        found = await base._travel_autocomplete(interaction, "")
    assert [c.value for c in found] == ["A", "B", "C"]


# ---------------------------------------------------------------------------
# Guides
# ---------------------------------------------------------------------------


def test_guides_follow_the_pack():
    pack = replace(
        load_pack(pack_path("norse")),
        orders={
            "travel": {"range": 3, "authority": 0, "knowledge": 0},
            "tax_province": {"authority": 0, "reputation": -7},
            "infiltrate_province": {"capture_chance": 41},
            "promote_clan": {"reputation": 0},
        },
    )
    rules, user = (guide.render(g, pack) for g in ("rules_guide.md", "user_guide.md"))
    assert "up to 3 away" in rules and "within 3 provinces" in user
    assert "| Tax Province | −7 |" in rules
    assert "**Gains and costs:** −7 Reputation." in user
    assert "41% capture chance" in rules and "41% capture" in user
    assert "| Promote Hold | +3 |" not in rules
    assert "Promote Hold builds Reputation" not in user
