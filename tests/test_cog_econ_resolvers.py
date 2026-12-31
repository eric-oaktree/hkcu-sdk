from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.db = MagicMock()
    return bot


def make_cog(bot=None):
    from bot.cogs.resolvers import ResolversCog

    cog = MagicMock(spec=ResolversCog)
    cog.bot = bot or make_bot()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._post_to_channel = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=MagicMock())
    return cog


def make_state(
    sender_mon: int = 10,
    receiver_mon: int = 5,
    sender_faction: str = "Oda",
    receiver_faction: str = "Tokugawa",
):
    from bot.cogs.resolvers import GameState

    state = MagicMock(spec=GameState)
    state.current_year = 1560
    state.current_turn = 1

    state.clans = [
        {"clan_name": sender_faction, "treasury_mon": str(sender_mon)},
        {"clan_name": receiver_faction, "treasury_mon": str(receiver_mon)},
    ]
    return state


SENDER_CHARACTER = {
    "discord_id": "123",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "location": "Edo",  # target capital set at order time
    "current_location": "Kyoto",  # where they actually are
    "mission": "transfer",
    "order_meta": "Tokugawa;5",
    "authority": "3",
    "title": "",
}


# ---------------------------------------------------------------------------
# resolve_transfer tests
# ---------------------------------------------------------------------------


async def test_resolve_transfer_success():
    from bot.cogs._resolvers_econ import resolve_transfer

    bot = make_bot()
    cog = make_cog(bot)
    state = make_state(sender_mon=10, receiver_mon=5)

    with patch(
        "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, messages = await resolve_transfer(cog, [SENDER_CHARACTER], state)

    # Clan treasury bulk update should be called once
    mock_bulk.assert_awaited_once()
    # Should have called _append_mission_log and _append_character_log
    cog._append_mission_log.assert_awaited_once()
    cog._append_character_log.assert_awaited_once()
    # Should post to both orders channels
    assert cog._post_to_channel.await_count == 2
    # No authority update (transfer grants no authority)
    authority_update = next((u for _, u in updates if "authority" in u), None)
    assert authority_update is None


async def test_resolve_transfer_insufficient_funds():
    from bot.cogs._resolvers_econ import resolve_transfer

    bot = make_bot()
    cog = make_cog(bot)
    # Sender only has 3 Mon but trying to send 5
    state = make_state(sender_mon=3, receiver_mon=5)

    with patch(
        "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, messages = await resolve_transfer(cog, [SENDER_CHARACTER], state)

    # No treasury update
    mock_bulk.assert_not_awaited()
    # Posts failure message to sender's channel only
    cog._post_to_channel.assert_awaited_once()
    # Mission log still written
    cog._append_mission_log.assert_awaited_once()
    # Character log NOT written on failure
    cog._append_character_log.assert_not_awaited()
    # Character reset to original location, mission cleared
    location_update = next((u for _, u in updates if "location" in u), None)
    assert location_update is not None
    assert location_update["location"] == SENDER_CHARACTER["current_location"]
    assert location_update.get("mission") == ""


async def test_resolve_transfer_invalid_meta():
    from bot.cogs._resolvers_econ import resolve_transfer

    bot = make_bot()
    cog = make_cog(bot)
    state = make_state()

    bad_char = {**SENDER_CHARACTER, "order_meta": "bad_meta_no_semicolon"}

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        updates, messages = await resolve_transfer(cog, [bad_char], state)

    # Skips gracefully
    cog._append_mission_log.assert_awaited_once()
    cog._post_to_channel.assert_not_awaited()


# ---------------------------------------------------------------------------
# resolve_transfer guns tests
# ---------------------------------------------------------------------------

SENDER_CHARACTER_GUNS = {
    **SENDER_CHARACTER,
    "order_meta": "Tokugawa;3;guns",
    "mission": "transfer",
}


def make_state_with_guns(
    sender_guns: int = 10,
    receiver_guns: int = 5,
    sender_faction: str = "Oda",
    receiver_faction: str = "Tokugawa",
):
    from bot.cogs.resolvers import GameState

    state = MagicMock(spec=GameState)
    state.current_year = 1560
    state.current_turn = 1
    state.clans = [
        {
            "clan_name": sender_faction,
            "treasury_mon": "100",
            "gun_stockpile": str(sender_guns),
        },
        {
            "clan_name": receiver_faction,
            "treasury_mon": "100",
            "gun_stockpile": str(receiver_guns),
        },
    ]
    return state


async def test_resolve_transfer_guns_success():
    """Transferring guns deducts from sender and adds to receiver gun_stockpile."""
    from bot.cogs._resolvers_econ import resolve_transfer

    cog = make_cog()
    state = make_state_with_guns(sender_guns=10, receiver_guns=5)

    with patch(
        "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, messages = await resolve_transfer(cog, [SENDER_CHARACTER_GUNS], state)

    mock_bulk.assert_awaited_once()
    # Sender gun_stockpile decremented, receiver incremented
    clan_updates = mock_bulk.call_args.args[1]
    sender_update = next((u for name, u in clan_updates if name == "Oda"), None)
    receiver_update = next((u for name, u in clan_updates if name == "Tokugawa"), None)
    assert sender_update is not None
    assert sender_update.get("gun_stockpile") == 7  # 10 - 3
    assert receiver_update is not None
    assert receiver_update.get("gun_stockpile") == 8  # 5 + 3
    # Posts to both orders channels
    assert cog._post_to_channel.await_count == 2


async def test_resolve_transfer_guns_insufficient():
    """Guns transfer fails when sender has fewer guns than requested."""
    from bot.cogs._resolvers_econ import resolve_transfer

    cog = make_cog()
    state = make_state_with_guns(sender_guns=2, receiver_guns=5)  # only 2, need 3

    with patch(
        "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, messages = await resolve_transfer(cog, [SENDER_CHARACTER_GUNS], state)

    mock_bulk.assert_not_awaited()
    cog._post_to_channel.assert_awaited_once()  # failure message to sender only
    # Character reset to original location
    location_update = next((u for _, u in updates if "location" in u), None)
    assert location_update is not None
    assert location_update["location"] == SENDER_CHARACTER_GUNS["current_location"]
    assert location_update.get("mission") == ""


async def test_resolve_transfer_mon_with_explicit_resource_type():
    """order_meta with 3 parts and 'mon' resource type works like the original 2-part format."""
    from bot.cogs._resolvers_econ import resolve_transfer

    cog = make_cog()
    state = make_state(sender_mon=10, receiver_mon=5)

    mon_char = {**SENDER_CHARACTER, "order_meta": "Tokugawa;5;mon"}

    with patch(
        "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, messages = await resolve_transfer(cog, [mon_char], state)

    mock_bulk.assert_awaited_once()
    clan_updates = mock_bulk.call_args.args[1]
    sender_update = next((u for name, u in clan_updates if name == "Oda"), None)
    assert sender_update is not None
    assert sender_update.get("treasury_mon") == 5  # 10 - 5


# ---------------------------------------------------------------------------
# resolve_oversee_construction — dual-demolish path
# ---------------------------------------------------------------------------


def make_construction_state(dev: int = 0, treasury_mon: int = 20):
    """Minimal GameState for oversee_construction tests."""
    from bot.cogs.resolvers import GameState

    state = MagicMock(spec=GameState)
    state.current_turn = 1  # turn 1 → Spring (no summer discount)
    state.current_year = 1560
    state.clans = [{"clan_name": "Oda", "treasury_mon": str(treasury_mon)}]
    state.knowledge = [{"clan": "Oda", "development": dev, "expansion": 0, "piety": 0}]
    state.buildings = [{"name": "Castle", "cost": "5", "building_type": "Universal"}]
    state.fortress_status = []
    state.provinces = []  # populated per test
    return state


DUAL_DEMOLISH_CHARACTER = {
    "discord_id": "123",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "location": "Kyoto",
    "current_location": "Kyoto",
    "mission": "oversee_construction",
    "order_meta": "Castle;replace:Shrine,Market",
    "authority": "0",
    "title": "",
}


async def test_resolve_oversee_construction_dual_demolish_places_building_and_clears_both():
    """Dual demolish: both chosen buildings are cleared and the new building occupies
    the first freed slot. The province ends up with 4 buildings."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    cog = make_cog()
    state = make_construction_state(dev=0, treasury_mon=20)
    state.provinces = [
        {
            "province_name": "Kyoto",
            "province_owner": "Oda",
            "controlled_by": "Oda",
            "province_type": "Urban",
            "building_slot_1": "Workshops",
            "building_slot_2": "Shrine",  # first demolish target
            "building_slot_3": "Forge",
            "building_slot_4": "Barracks",
            "building_slot_5": "Market",  # second demolish target
        }
    ]

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_prov,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.cogs.resolvers._movement_update", return_value={}),
        patch("bot.cogs.resolvers._season_for_turn", return_value="Spring"),
    ):
        updates, _ = await resolve_oversee_construction(
            cog, [DUAL_DEMOLISH_CHARACTER], state
        )

    # Province updates must include: Castle in slot 2, empty slot 5, and NOT touch slots 1/3/4
    prov_update_args = mock_prov.call_args.args[1]  # list of (province_name, fields)
    all_fields: dict = {}
    for _prov, fields in prov_update_args:
        all_fields.update(fields)

    assert (
        all_fields.get("building_slot_2") == "Castle"
    ), "Slot 2 (Shrine) should now hold Castle"
    assert all_fields.get("building_slot_5") == "", "Slot 5 (Market) should be cleared"
    assert "building_slot_1" not in all_fields, "Slot 1 should be untouched"
    assert "building_slot_3" not in all_fields, "Slot 3 should be untouched"
    assert "building_slot_4" not in all_fields, "Slot 4 should be untouched"


async def test_resolve_oversee_construction_dual_demolish_target_not_found_posts_error():
    """If a dual-demolish target is not present in the province, post an error and skip."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    cog = make_cog()
    state = make_construction_state(dev=0, treasury_mon=20)
    state.provinces = [
        {
            "province_name": "Kyoto",
            "province_owner": "Oda",
            "controlled_by": "Oda",
            "province_type": "Urban",
            "building_slot_1": "Workshops",
            "building_slot_2": "Shrine",
            "building_slot_3": "Forge",
            "building_slot_4": "Barracks",
            "building_slot_5": "",  # Market is NOT here
        }
    ]

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_prov,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.cogs.resolvers._movement_update", return_value={}),
        patch("bot.cogs.resolvers._season_for_turn", return_value="Spring"),
    ):
        await resolve_oversee_construction(cog, [DUAL_DEMOLISH_CHARACTER], state)

    cog._post_to_channel.assert_awaited_once()
    mock_prov.assert_not_awaited()  # no province changes on failure
