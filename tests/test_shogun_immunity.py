from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bot.cogs.resolvers import GameState

# ---------------------------------------------------------------------------
# Shared test helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.db = MagicMock()
    return bot


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._army_previous_locations = {}
    cog._assaulting_armies = set()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    return cog


def make_state(**kwargs) -> GameState:
    defaults = dict(
        roster=[],
        provinces=[],
        province_connections=[],
        armies=[],
        clans=[],
        knowledge=[],
        buildings=[],
        diplo_grid=[],
        fortress_status=[],
        clan_relations=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="",
    )
    defaults.update(kwargs)
    return GameState(**defaults)


def make_army(name: str, clan: str, location: str, units: int = 5) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": units,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }


def make_character(discord_id: str, faction: str, army: str, target: str) -> dict:
    return {
        "discord_id": discord_id,
        "character_name": f"Leader of {faction}",
        "faction": faction,
        "title": "Daimyo",
        "mission": "move_army",
        "order_meta": army,
        "location": target,
        "current_location": "origin",
        "status": "active",
        "authority": 10,
    }


# ---------------------------------------------------------------------------
# _create_shogun_aggression_opportunity
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_shogun_aggression_opportunity_grants_victim_row():
    from bot.cogs._resolvers_army import _create_shogun_aggression_opportunity

    cog = make_cog()
    state = make_state(shogun_clan="Shimazu", current_turn=3, current_year=1560)

    with patch(
        "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
    ) as create_opp:
        await _create_shogun_aggression_opportunity(cog, state, "Oda")

    create_opp.assert_any_call(
        cog.bot.db,
        "Oda",
        "Oda",
        "Shimazu",
        "shogun_aggression",
        created_turn=3,
        expires_turn=4,
    )
    cog._post_to_channel.assert_awaited()


@pytest.mark.asyncio
async def test_create_shogun_aggression_opportunity_does_not_cascade_to_allies():
    """Allies are NOT granted an opportunity at aggression time — only once the
    actual victim declares war on the Shogun (resolvers.py's declare_war
    handling) do their allies get pulled in. This stops a bystander ally from
    declaring against the Shogun before the real victim has acted."""
    from bot.cogs._resolvers_army import _create_shogun_aggression_opportunity

    cog = make_cog()
    state = make_state(
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Date", "state": "allied"},
            {"clan_a": "Oda", "clan_b": "Mori", "state": "defensive_pact"},
        ],
    )

    with patch(
        "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
    ) as create_opp:
        await _create_shogun_aggression_opportunity(cog, state, "Oda")

    create_opp.assert_called_once()
    assert create_opp.call_args.args[1] == "Oda"


# ---------------------------------------------------------------------------
# Shogun aggression → war opportunity — resolve_move_army
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_shogun_move_into_unowned_province_creates_opportunity_for_owner():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Kyoto")
    shogun_character = make_character("100", "Shimazu", "Shimazu Army 1", "Osaka")
    osaka = {
        "province_name": "Osaka",
        "province_owner": "Oda",
        "controlled_by": "Oda",
    }
    state = make_state(
        shogun_clan="Shimazu",
        armies=[shimazu_army],
        provinces=[osaka],
        clans=[
            {"clan_name": "Shimazu"},
            {"clan_name": "Oda"},
        ],
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": ""},
            {"Clan": "Oda", "Shimazu": ""},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
    ):
        await resolve_move_army(cog, [shogun_character], state)

    create_opp.assert_any_call(
        cog.bot.db,
        "Oda",
        "Oda",
        "Shimazu",
        "shogun_aggression",
        created_turn=1,
        expires_turn=2,
    )


@pytest.mark.asyncio
async def test_shogun_move_into_own_territory_no_opportunity():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Kyoto")
    shogun_character = make_character("100", "Shimazu", "Shimazu Army 1", "Osaka")
    osaka = {
        "province_name": "Osaka",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
    }
    state = make_state(
        shogun_clan="Shimazu",
        armies=[shimazu_army],
        provinces=[osaka],
        clans=[{"clan_name": "Shimazu"}],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
    ):
        await resolve_move_army(cog, [shogun_character], state)

    create_opp.assert_not_called()


@pytest.mark.asyncio
async def test_shogun_move_into_mutual_ally_territory_no_opportunity():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Kyoto")
    shogun_character = make_character("100", "Shimazu", "Shimazu Army 1", "Osaka")
    osaka = {
        "province_name": "Osaka",
        "province_owner": "Oda",
        "controlled_by": "Oda",
    }
    state = make_state(
        shogun_clan="Shimazu",
        armies=[shimazu_army],
        provinces=[osaka],
        clans=[{"clan_name": "Shimazu"}, {"clan_name": "Oda"}],
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "x"},
            {"Clan": "Oda", "Shimazu": "x"},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
    ):
        await resolve_move_army(cog, [shogun_character], state)

    create_opp.assert_not_called()


@pytest.mark.asyncio
async def test_shogun_move_into_province_with_enemy_army_creates_opportunity():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Kyoto")
    date_army = make_army("Date Army 1", "Date", "Osaka")
    shogun_character = make_character("100", "Shimazu", "Shimazu Army 1", "Osaka")
    osaka = {
        "province_name": "Osaka",
        "province_owner": "",
        "controlled_by": "",
    }
    state = make_state(
        shogun_clan="Shimazu",
        armies=[shimazu_army, date_army],
        provinces=[osaka],
        clans=[{"clan_name": "Shimazu"}, {"clan_name": "Date"}],
        diplo_grid=[
            {"Clan": "Shimazu", "Date": ""},
            {"Clan": "Date", "Shimazu": ""},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
    ):
        await resolve_move_army(cog, [shogun_character], state)

    create_opp.assert_any_call(
        cog.bot.db,
        "Date",
        "Date",
        "Shimazu",
        "shogun_aggression",
        created_turn=1,
        expires_turn=2,
    )


@pytest.mark.asyncio
async def test_non_shogun_army_move_does_not_create_opportunity():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto")
    character = make_character("100", "Oda", "Oda Army 1", "Osaka")
    osaka = {
        "province_name": "Osaka",
        "province_owner": "Date",
        "controlled_by": "Date",
    }
    state = make_state(
        shogun_clan="Shimazu",
        armies=[oda_army],
        provinces=[osaka],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Date"}, {"clan_name": "Shimazu"}],
        diplo_grid=[
            {"Clan": "Oda", "Date": ""},
            {"Clan": "Date", "Oda": ""},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
    ):
        await resolve_move_army(cog, [character], state)

    create_opp.assert_not_called()


@pytest.mark.asyncio
async def test_shogun_aggression_does_not_duplicate_within_same_pass():
    """Case A (move) and the passive check can both target the same victim in one
    resolution pass — the victim should only get one opportunity grant, not two."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    shimazu_mover = make_army("Shimazu Army 1", "Shimazu", "Kyoto")
    shimazu_stationed = make_army("Shimazu Army 2", "Shimazu", "Osaka")
    shogun_character = make_character("100", "Shimazu", "Shimazu Army 1", "Osaka")
    osaka = {
        "province_name": "Osaka",
        "province_owner": "Oda",
        "controlled_by": "Oda",
    }
    state = make_state(
        shogun_clan="Shimazu",
        armies=[shimazu_mover, shimazu_stationed],
        provinces=[osaka],
        clans=[{"clan_name": "Shimazu"}, {"clan_name": "Oda"}],
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": ""},
            {"Clan": "Oda", "Shimazu": ""},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
    ):
        await resolve_move_army(cog, [shogun_character], state)

    oda_calls = [c for c in create_opp.call_args_list if c.args[1] == "Oda"]
    assert len(oda_calls) == 1


# ---------------------------------------------------------------------------
# Territory entry — resolve_move_army
# ---------------------------------------------------------------------------


def _entry_state(**overrides):
    kyoto = {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"}
    osaka = {
        "province_name": "Osaka",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
    }
    defaults = dict(
        shogun_clan="Shimazu",
        provinces=[kyoto, osaka],
        clans=[{"clan_name": "Shimazu"}, {"clan_name": "Oda"}],
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": ""},
            {"Clan": "Oda", "Shimazu": ""},
        ],
        clan_relations=[],
    )
    defaults.update(overrides)
    return make_state(**defaults)


def _army_location_writes(mock_update_bulk, army_name: str) -> list[str]:
    """Extract the 'location' values written for `army_name` via the mocked
    update_armies_bulk call. Needed because update_armies_bulk is mocked in
    these tests, so the in-memory army dict is never mutated in-place — the
    only reliable signal of the resolved outcome is what would have been
    written to the DB.
    """
    if not mock_update_bulk.call_args_list:
        return []
    army_updates = mock_update_bulk.call_args.args[1]
    return [
        fields["location"]
        for name, fields in army_updates
        if name == army_name and "location" in fields
    ]


@pytest.mark.asyncio
async def test_entry_allowed_without_access_or_alliance():
    """Shogun territory has no special movement immunity — entry is allowed
    the same as into any other clan's territory."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto")
    character = make_character("100", "Oda", "Oda Army 1", "Osaka")
    state = _entry_state(armies=[oda_army])

    mock_update_bulk = AsyncMock()
    with patch("bot.services.queries.armies.update_armies_bulk", new=mock_update_bulk):
        await resolve_move_army(cog, [character], state)

    assert _army_location_writes(mock_update_bulk, "Oda Army 1") == ["Osaka"]


@pytest.mark.asyncio
async def test_entry_allowed_when_mutual_allied():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto")
    character = make_character("100", "Oda", "Oda Army 1", "Osaka")
    state = _entry_state(
        armies=[oda_army],
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "x"},
            {"Clan": "Oda", "Shimazu": "x"},
        ],
    )

    mock_update_bulk = AsyncMock()
    with patch("bot.services.queries.armies.update_armies_bulk", new=mock_update_bulk):
        await resolve_move_army(cog, [character], state)

    assert _army_location_writes(mock_update_bulk, "Oda Army 1") == ["Osaka"]


@pytest.mark.asyncio
async def test_entry_allowed_when_at_war_with_shogun():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto")
    character = make_character("100", "Oda", "Oda Army 1", "Osaka")
    state = _entry_state(
        armies=[oda_army],
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Shimazu", "state": "at_war"},
        ],
    )

    mock_update_bulk = AsyncMock()
    with patch("bot.services.queries.armies.update_armies_bulk", new=mock_update_bulk):
        await resolve_move_army(cog, [character], state)

    assert _army_location_writes(mock_update_bulk, "Oda Army 1") == ["Osaka"]
