import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from tests.conftest import make_mock_db


@pytest.mark.asyncio
async def test_research_awards_plus1_reputation():
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel = MagicMock(return_value=None)
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._post_to_channel = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Owari",
        "current_location": "Owari",
        "title": "",
        "mission": "research",
    }
    state = MagicMock()
    state.provinces = [
        {
            "province_name": "Owari",
            "province_owner": "Oda",
            "controlled_by": "Oda",
            "building_slot_1": "",
            "building_slot_2": "",
            "building_slot_3": "",
            "building_slot_4": "",
            "building_slot_5": "",
        }
    ]
    state.clans = [{"clan_name": "Oda", "reputation_score": 10}]
    state.knowledge = [{"clan": "Oda", "knowledge": 5}]

    with (
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ) as mock_rep,
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        from bot.cogs._resolvers_econ import resolve_research

        await resolve_research(cog, [character], state)

    mock_rep.assert_called_once()
    call = mock_rep.call_args
    assert call.args[1] == "Oda"
    delta = call.kwargs.get("delta", call.args[2] if len(call.args) > 2 else None)
    assert delta == 1


@pytest.mark.asyncio
async def test_administrate_province_awards_plus1_reputation():
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel = MagicMock(return_value=None)
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._post_to_channel = AsyncMock()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "999",
        "character_name": "Hideyoshi",
        "faction": "Toyotomi",
        "location": "Yamashiro",
        "current_location": "Yamashiro",
        "title": "",
        "mission": "administrate_province",
        "order_meta": "",
    }
    state = MagicMock()
    state.current_turn = 4
    state.winter = False
    state.provinces = [
        {
            "province_name": "Yamashiro",
            "province_owner": "Toyotomi",
            "controlled_by": "Toyotomi",
            "tax_stockpile_current": 3,
            "manpower_stockpile_current": 2,
            "mon_bonus": 0,
            "levy_bonus": 0,
            "unit_produced_type": "spear_levies",
            "province_type": "town",
            "building_slot_1": "",
            "building_slot_2": "",
            "building_slot_3": "",
            "building_slot_4": "",
            "building_slot_5": "",
        }
    ]
    state.clans = [{"clan_name": "Toyotomi", "reputation_score": 5}]
    state.knowledge = [{"clan": "Toyotomi", "knowledge": 0, "piety": 0}]

    with (
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ) as mock_rep,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        from bot.cogs._resolvers_econ import resolve_administrate_province

        await resolve_administrate_province(cog, [character], state)

    mock_rep.assert_called_once()
    call = mock_rep.call_args
    assert call.args[1] == "Toyotomi"
    delta = call.kwargs.get("delta", call.args[2] if len(call.args) > 2 else None)
    assert delta == 1
