from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.admin_user_ids = [111111111111111111]
    bot.db = MagicMock()
    bot.webhooks = AsyncMock()
    return bot


def make_interaction(user_id: int = 123456789, bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.user.name = "TestUser"
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client = bot or make_bot()
    return interaction


# Common character rows used in tests — snake_case keys as returned by DB queries
INVOKER_CHARACTER = {
    "discord_id": "123456789",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "title": "Daimyo",
    "mission": "",
    "current_location": "Kyoto",
}

TARGET_CHARACTER = {
    "discord_id": "999",
    "character_name": "Hideyoshi",
    "faction": "Oda",
    "title": "Retainer",
    "mission": "",
    "status": "active",
}


# ---------------------------------------------------------------------------
# tax-province tests
# ---------------------------------------------------------------------------


async def test_tax_province_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.tax_province.callback(cog, interaction, province="Kyoto")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_tax_province_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.tax_province.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "tax_province",
        "Kyoto",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Tax Province" in msg


async def test_tax_province_not_controlled():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
        ),
    ):
        await cog.tax_province.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_tax_province_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.tax_province.callback(
            cog, interaction, province="Kyoto", set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "tax_province",
        "Kyoto",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# recruit-levies tests
# ---------------------------------------------------------------------------


async def test_recruit_levies_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.recruit_levies.callback(cog, interaction, province="Kyoto")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_recruit_levies_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.recruit_levies.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "recruit_levies",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Recruit Levies" in msg


async def test_recruit_levies_not_controlled():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
        ),
    ):
        await cog.recruit_levies.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_recruit_levies_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.recruit_levies.callback(
            cog, interaction, province="Kyoto", set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "recruit_levies",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


async def test_recruit_levies_with_attach_sets_order_meta():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.recruit_levies.callback(
            cog, interaction, province="Kyoto", attach="Oda Army 1"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "recruit_levies",
        "Kyoto",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Oda Army 1" in msg


# ---------------------------------------------------------------------------
# lead-trade-mission tests
# ---------------------------------------------------------------------------


async def test_lead_trade_mission_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.lead_trade_mission.callback(
        cog, interaction, province="Osaka", trade_target="China"
    )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_lead_trade_mission_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    await cog.lead_trade_mission.callback(
        cog, interaction, province="Osaka", trade_target="China"
    )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "lead_trade_mission",
        "Osaka",
        order_meta="0;;China",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Lead Trade Mission" in msg


async def test_lead_trade_mission_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    await cog.lead_trade_mission.callback(
        cog, interaction, province="Osaka", trade_target="China", set_for="999"
    )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "lead_trade_mission",
        "Osaka",
        order_meta="0;;China",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# oversee-construction tests
# ---------------------------------------------------------------------------


async def test_oversee_construction_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.oversee_construction.callback(
        cog, interaction, province="Kyoto", building="Castle"
    )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_oversee_construction_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
    }
    building_row = {
        "name": "Castle",
        "building_type": "Universal",
        "resource_locked": "",
    }

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value={"clan": "Oda", "development": 0}),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "oversee_construction",
        "Kyoto",
        order_meta="Castle",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Oversee Construction" in msg


async def test_oversee_construction_not_controlled():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Shimazu",
    }

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=[province_row]),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle"
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_oversee_construction_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
    }
    building_row = {
        "name": "Castle",
        "building_type": "Universal",
        "resource_locked": "",
    }

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value={"clan": "Oda", "development": 0}),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle", set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "oversee_construction",
        "Kyoto",
        order_meta="Castle",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# oversee-construction — full-slots replacement flow
# ---------------------------------------------------------------------------


async def test_oversee_construction_full_slots_sends_replacement_select():
    """When all building slots are occupied the command sends a Select menu and does NOT set the mission."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    # Province has 4 occupied slots (default slot cap) and no empty slots
    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
        "building_slot_1": "Workshops",
        "building_slot_2": "Shrine",
        "building_slot_3": "Forge",
        "building_slot_4": "Barracks",
        "building_slot_5": "",
    }
    building_row = {
        "name": "Castle",
        "building_type": "Universal",
        "resource_locked": "",
    }

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value={"clan": "Oda", "development": 0}),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle"
        )

    # Mission must NOT be set yet — user still needs to pick which building to demolish
    cog._set_character_mission.assert_not_awaited()

    # Response must include a discord View (the Select menu)
    assert interaction.followup.send.call_count == 1
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert (
        "view" in call_kwargs
    ), "Expected a discord View with the replacement Select to be sent"
    assert call_kwargs["view"] is not None


async def test_oversee_construction_full_slots_select_options_contain_existing_buildings():
    """The replacement Select menu lists each occupied building as an option."""
    from bot.cogs.econ_orders import EconOrdersCog, BuildingReplaceView

    bot = make_bot()
    cog = EconOrdersCog(bot)

    existing_buildings = ["Workshops", "Shrine", "Forge", "Barracks"]
    view = BuildingReplaceView(
        cog=cog,
        discord_id="123456789",
        province="Kyoto",
        new_building="Castle",
        existing_buildings=existing_buildings,
        character=INVOKER_CHARACTER,
    )

    # The view must contain at least one Select item
    select_items = [child for child in view.children if hasattr(child, "options")]
    assert len(select_items) == 1, "Expected exactly one Select in the replacement view"

    select = select_items[0]
    option_labels = [opt.label for opt in select.options]
    assert set(option_labels) == set(
        existing_buildings
    ), f"Select options should match existing buildings. Got: {option_labels}"
    option_values = [opt.value for opt in select.options]
    assert len(set(option_values)) == len(
        option_values
    ), f"Select option values must be unique. Got: {option_values}"


async def test_oversee_construction_replacement_select_callback_sets_mission():
    """Selecting a building to demolish from the view calls _set_character_mission with the replacement encoded in order_meta."""
    from bot.cogs.econ_orders import EconOrdersCog, BuildingReplaceView

    bot = make_bot()
    cog = EconOrdersCog(bot)
    cog._set_character_mission = AsyncMock()

    view = BuildingReplaceView(
        cog=cog,
        discord_id="123456789",
        province="Kyoto",
        new_building="Castle",
        existing_buildings=["Workshops", "Shrine", "Forge", "Barracks"],
        character=INVOKER_CHARACTER,
    )

    select_items = [child for child in view.children if hasattr(child, "options")]
    select = select_items[0]

    # Simulate the user picking "Shrine" to demolish
    shrine_value = next(opt.value for opt in select.options if opt.label == "Shrine")
    select_interaction = AsyncMock()
    select_interaction.user.id = 123456789
    select_interaction.data = {"values": [shrine_value]}
    select_interaction.response.defer = AsyncMock()
    select_interaction.followup.send = AsyncMock()

    await select.callback(select_interaction)

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "oversee_construction",
        "Kyoto",
        order_meta="Castle;replace:Shrine",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    # Confirmation message sent to user
    assert (
        select_interaction.followup.send.call_count == 1
        or select_interaction.response.send_message.call_count == 1
    )


# ---------------------------------------------------------------------------
# oversee-construction — Fortress bypasses slot-full check
# ---------------------------------------------------------------------------


async def test_oversee_construction_fortress_sets_mission_even_when_all_slots_occupied():
    """Building a Fortress should succeed even if all regular building slots are full (no replacement select)."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    # Province has all 4 default building slots occupied — no room for a regular building
    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
        "building_slot_1": "Workshops",
        "building_slot_2": "Shrine",
        "building_slot_3": "Forge",
        "building_slot_4": "Barracks",
        "building_slot_5": "",
    }
    # Fortress is a Universal building of type "Fortress" (or Universal — just needs to pass type checks)
    building_row = {
        "name": "Fortress",
        "building_type": "Universal",
        "resource_locked": "",
    }

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Fortress"
        )

    # Mission MUST be set — Fortress does not use a building slot so "all slots full" doesn't apply
    cog._set_character_mission.assert_awaited_once_with(
        str(INVOKER_CHARACTER.get("discord_id", "")),
        "oversee_construction",
        "Kyoto",
        order_meta="Fortress",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )

    # Must NOT send a replacement Select view
    call_kwargs = (
        interaction.followup.send.call_args.kwargs
        if interaction.followup.send.called
        else {}
    )
    assert (
        "view" not in call_kwargs or call_kwargs.get("view") is None
    ), "Fortress construction must not trigger the building-replacement Select menu"


async def test_oversee_construction_fortress_upgrade_sets_mission_without_demolish_dialog():
    """Selecting Fortress on a province that already has one (upgrade path) must set the mission
    directly and must NOT show a BuildingReplaceView or BuildingDualDemolishView."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    # Province has a full set of regular buildings AND a Fortress already exists
    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
        "building_slot_1": "Workshops",
        "building_slot_2": "Shrine",
        "building_slot_3": "Forge",
        "building_slot_4": "Barracks",
        "building_slot_5": "",
    }
    building_row = {
        "name": "Fortress",
        "building_type": "Universal",
        "resource_locked": "",
    }

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Fortress"
        )

    # Mission must be set — upgrade path goes straight through like initial construction
    cog._set_character_mission.assert_awaited_once_with(
        str(INVOKER_CHARACTER.get("discord_id", "")),
        "oversee_construction",
        "Kyoto",
        order_meta="Fortress",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )

    # No demolish/replace dialog — the Fortress slot is independent of regular building slots
    call_kwargs = (
        interaction.followup.send.call_args.kwargs
        if interaction.followup.send.called
        else {}
    )
    assert (
        "view" not in call_kwargs or call_kwargs.get("view") is None
    ), "Fortress upgrade must not trigger the building-replacement Select menu"


# ---------------------------------------------------------------------------
# research tests
# ---------------------------------------------------------------------------


async def test_research_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.research.callback(cog, interaction, province="Kyoto")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_research_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    await cog.research.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "research",
        "Kyoto",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Research" in msg


async def test_research_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    await cog.research.callback(cog, interaction, province="Kyoto", set_for="999")

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "research",
        "Kyoto",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# administrate-province tests
# ---------------------------------------------------------------------------


async def test_administrate_province_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.administrate_province.callback(cog, interaction, province="Kyoto")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_administrate_province_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    province_row = {"province_name": "Kyoto", "controlled_by": "Oda"}
    knowledge_row = {"clan": "Oda", "development": 2}

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
    ):
        await cog.administrate_province.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "administrate_province",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Administrate Province" in msg


async def test_administrate_province_not_controlled():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
        ),
    ):
        await cog.administrate_province.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_administrate_province_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    province_row = {"province_name": "Kyoto", "controlled_by": "Oda"}
    knowledge_row = {"clan": "Oda", "development": 2}

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
    ):
        await cog.administrate_province.callback(
            cog, interaction, province="Kyoto", set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "administrate_province",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# conduct-experiments tests
# ---------------------------------------------------------------------------


async def test_conduct_experiments_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.conduct_experiments.callback(cog, interaction, province="Kyoto", mon=3)

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_conduct_experiments_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.conduct_experiments.callback(
            cog, interaction, province="Kyoto", mon=3
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "conduct_experiments",
        "Kyoto",
        order_meta="3",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Conduct Experiments" in msg


async def test_conduct_experiments_not_controlled():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
        ),
    ):
        await cog.conduct_experiments.callback(
            cog, interaction, province="Kyoto", mon=3
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_conduct_experiments_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
        ),
    ):
        await cog.conduct_experiments.callback(
            cog, interaction, province="Kyoto", mon=3, set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "conduct_experiments",
        "Kyoto",
        order_meta="3",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# recruit-character tests
# ---------------------------------------------------------------------------


async def test_recruit_character_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.recruit_character.callback(cog, interaction)

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_recruit_character_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()
    cog._get_own_capital = AsyncMock(return_value="Nagoya")

    knowledge_row = {"clan": "Oda", "learning": 4, "expansion": 0}
    game_state_row = {"shogun_clan": "Shimazu"}  # Oda is not Shogun
    roster_rows = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.clans.get_clan",
            new=AsyncMock(return_value={"reputation_score": 0}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=roster_rows),
        ),
    ):
        await cog.recruit_character.callback(cog, interaction)

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "recruit_character",
        "Nagoya",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Recruit Character" in msg


async def test_recruit_character_set_for_sets_mission_for_target():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()
    cog._get_own_capital = AsyncMock(return_value="Nagoya")

    knowledge_row = {"clan": "Oda", "learning": 4, "expansion": 0}
    game_state_row = {"shogun_clan": "Shimazu"}  # Oda is not Shogun
    roster_rows = [INVOKER_CHARACTER, TARGET_CHARACTER]

    with (
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.clans.get_clan",
            new=AsyncMock(return_value={"reputation_score": 0}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=roster_rows),
        ),
    ):
        await cog.recruit_character.callback(cog, interaction, set_for="999")

    # Mission should be set for target (discord_id "999"), not invoker
    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "recruit_character",
        "Nagoya",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# transfer tests
# ---------------------------------------------------------------------------


async def test_transfer_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.transfer.callback(cog, interaction, target_clan="Tokugawa", amount=5)

    interaction.followup.send.assert_awaited_once()
    assert "not on the roster" in interaction.followup.send.call_args.args[0]


async def test_transfer_target_clan_not_found():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    with patch("bot.services.queries.clans.get_clan", new=AsyncMock(return_value=None)):
        await cog.transfer.callback(cog, interaction, target_clan="Tokugawa", amount=5)

    interaction.followup.send.assert_awaited_once()
    assert "not found" in interaction.followup.send.call_args.args[0]


async def test_transfer_insufficient_funds():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    # get_clan called twice: first for target, then for sender
    call_count = 0

    async def get_clan_side_effect(db, clan_name):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"clan_name": "Tokugawa", "capital": "Edo"}
        return {"clan_name": "Oda", "treasury_mon": 3}

    with patch("bot.services.queries.clans.get_clan", new=get_clan_side_effect):
        await cog.transfer.callback(cog, interaction, target_clan="Tokugawa", amount=5)

    interaction.followup.send.assert_awaited_once()
    assert "insufficient" in interaction.followup.send.call_args.args[0].lower()


async def test_transfer_faction_conflict():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=True)

    call_count = 0

    async def get_clan_side_effect(db, clan_name):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"clan_name": "Tokugawa", "capital": "Edo"}
        return {"clan_name": "Oda", "treasury_mon": 10}

    with patch("bot.services.queries.clans.get_clan", new=get_clan_side_effect):
        await cog.transfer.callback(cog, interaction, target_clan="Tokugawa", amount=5)

    interaction.followup.send.assert_awaited_once()
    assert "already" in interaction.followup.send.call_args.args[0].lower()


async def test_transfer_success():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    call_count = 0

    async def get_clan_side_effect(db, clan_name):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"clan_name": "Tokugawa", "capital": "Edo"}
        return {"clan_name": "Oda", "treasury_mon": 10}

    with patch("bot.services.queries.clans.get_clan", new=get_clan_side_effect):
        await cog.transfer.callback(cog, interaction, target_clan="Tokugawa", amount=5)

    cog._set_character_mission.assert_awaited_once_with(
        INVOKER_CHARACTER["discord_id"],
        "transfer",
        "Kyoto",
        order_meta="Tokugawa;5;mon",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "Transfer" in msg
    assert "5 Mon" in msg
    assert "Tokugawa" in msg


async def test_transfer_mon_order_meta_includes_resource_type():
    """order_meta for mon transfers must include ;mon suffix."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    call_count = 0

    async def get_clan_side_effect(db, clan_name):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"clan_name": "Tokugawa", "capital": "Edo"}
        return {"clan_name": "Oda", "treasury_mon": 10}

    with patch("bot.services.queries.clans.get_clan", new=get_clan_side_effect):
        await cog.transfer.callback(
            cog, interaction, target_clan="Tokugawa", amount=5, resource_type="mon"
        )

    cog._set_character_mission.assert_awaited_once_with(
        INVOKER_CHARACTER["discord_id"],
        "transfer",
        "Kyoto",
        order_meta="Tokugawa;5;mon",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )


async def test_transfer_guns_success():
    """Transferring guns sets order_meta with ;guns and checks gun_stockpile."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    call_count = 0

    async def get_clan_side_effect(db, clan_name):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"clan_name": "Tokugawa", "capital": "Edo"}
        return {"clan_name": "Oda", "treasury_mon": 0, "gun_stockpile": 10}

    with patch("bot.services.queries.clans.get_clan", new=get_clan_side_effect):
        await cog.transfer.callback(
            cog, interaction, target_clan="Tokugawa", amount=3, resource_type="guns"
        )

    cog._set_character_mission.assert_awaited_once_with(
        INVOKER_CHARACTER["discord_id"],
        "transfer",
        "Kyoto",
        order_meta="Tokugawa;3;guns",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "3 Gun" in msg
    assert "Tokugawa" in msg


async def test_transfer_guns_insufficient_stockpile():
    """Transfer guns fails when clan gun_stockpile is below the requested amount."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    call_count = 0

    async def get_clan_side_effect(db, clan_name):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return {"clan_name": "Tokugawa", "capital": "Edo"}
        return {"clan_name": "Oda", "treasury_mon": 100, "gun_stockpile": 2}

    with patch("bot.services.queries.clans.get_clan", new=get_clan_side_effect):
        await cog.transfer.callback(
            cog, interaction, target_clan="Tokugawa", amount=5, resource_type="guns"
        )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0].lower()
    assert "insufficient" in msg


# ---------------------------------------------------------------------------
# oversee-construction — development-level-aware slot cap
# ---------------------------------------------------------------------------


async def test_oversee_construction_dev3_all_five_slots_full_shows_five_building_selector():
    """With Development >= 3, a clan can use all 5 building slots.
    When all 5 are occupied the selector should offer all 5 buildings as demolish options.
    """
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
        "building_slot_1": "Workshops",
        "building_slot_2": "Shrine",
        "building_slot_3": "Forge",
        "building_slot_4": "Barracks",
        "building_slot_5": "Market",
    }
    building_row = {
        "name": "Castle",
        "building_type": "Universal",
        "resource_locked": "",
    }
    knowledge_row = {"clan": "Oda", "development": 3}

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle"
        )

    cog._set_character_mission.assert_not_awaited()

    call_kwargs = interaction.followup.send.call_args.kwargs
    assert (
        "view" in call_kwargs
    ), "Expected a discord View with the replacement Select to be sent"
    view = call_kwargs["view"]
    select_items = [child for child in view.children if hasattr(child, "options")]
    assert len(select_items) == 1
    option_labels = {opt.label for opt in select_items[0].options}
    assert option_labels == {
        "Workshops",
        "Shrine",
        "Forge",
        "Barracks",
        "Market",
    }, f"Selector should offer all 5 existing buildings; got {option_labels}"


async def test_oversee_construction_no_dev3_five_buildings_sends_dual_demolish_view():
    """Without Development 3, the slot cap is 4.
    If the province has 5 buildings (over limit), the command must send a view that forces
    the player to choose 2 buildings to demolish."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
        "building_slot_1": "Workshops",
        "building_slot_2": "Shrine",
        "building_slot_3": "Forge",
        "building_slot_4": "Barracks",
        "building_slot_5": "Market",
    }
    building_row = {
        "name": "Castle",
        "building_type": "Universal",
        "resource_locked": "",
    }
    knowledge_row = {"clan": "Oda", "development": 0}

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle"
        )

    cog._set_character_mission.assert_not_awaited()

    call_kwargs = interaction.followup.send.call_args.kwargs
    assert "view" in call_kwargs, "Expected a dual-demolish view to be sent"
    view = call_kwargs["view"]
    select_items = [child for child in view.children if hasattr(child, "options")]
    assert len(select_items) == 1
    select = select_items[0]
    # Must require exactly 2 selections
    assert select.min_values == 2, f"min_values should be 2, got {select.min_values}"
    assert select.max_values == 2, f"max_values should be 2, got {select.max_values}"
    option_labels = {opt.label for opt in select.options}
    assert option_labels == {"Workshops", "Shrine", "Forge", "Barracks", "Market"}


async def test_oversee_construction_no_dev3_slot5_overflow_shows_single_select_with_slot5_building():
    """Without Development 3, if only slot 5 is the overfill (total buildings < 5),
    the player must demolish 1 building. The selector must include the slot 5 building as an option.
    """
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    # 3 buildings in slots 1-3, slot 4 empty, slot 5 occupied — total 4 buildings, one in slot 5
    province_row = {
        "province_name": "Kyoto",
        "province_type": "Urban",
        "rgo_type": "",
        "controlled_by": "Oda",
        "building_slot_1": "Workshops",
        "building_slot_2": "Shrine",
        "building_slot_3": "Forge",
        "building_slot_4": "",
        "building_slot_5": "Market",
    }
    building_row = {
        "name": "Castle",
        "building_type": "Universal",
        "resource_locked": "",
    }
    knowledge_row = {"clan": "Oda", "development": 0}

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.reference.get_all_building_types",
            new=AsyncMock(return_value=[building_row]),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            new=AsyncMock(return_value=knowledge_row),
        ),
    ):
        await cog.oversee_construction.callback(
            cog, interaction, province="Kyoto", building="Castle"
        )

    cog._set_character_mission.assert_not_awaited()

    call_kwargs = interaction.followup.send.call_args.kwargs
    assert "view" in call_kwargs, "Expected a replacement select view to be sent"
    view = call_kwargs["view"]
    select_items = [child for child in view.children if hasattr(child, "options")]
    assert len(select_items) == 1
    select = select_items[0]
    # Must be a single-select (pick 1)
    assert select.max_values == 1, f"max_values should be 1, got {select.max_values}"
    option_labels = {opt.label for opt in select.options}
    assert "Market" in option_labels, "Slot 5 building must appear in selector options"


async def test_building_dual_demolish_view_callback_sets_mission_with_two_demolitions():
    """When the player picks 2 buildings from the dual-demolish selector the mission
    is set with both encoded in order_meta as '{new};replace:{b1},{b2}'."""
    from bot.cogs.econ_orders import EconOrdersCog, BuildingDualDemolishView

    bot = make_bot()
    cog = EconOrdersCog(bot)
    cog._set_character_mission = AsyncMock()

    view = BuildingDualDemolishView(
        cog=cog,
        discord_id="123456789",
        province="Kyoto",
        new_building="Castle",
        existing_buildings=["Workshops", "Shrine", "Forge", "Barracks", "Market"],
        character=INVOKER_CHARACTER,
    )

    select_items = [child for child in view.children if hasattr(child, "options")]
    select = select_items[0]

    shrine_value = next(opt.value for opt in select.options if opt.label == "Shrine")
    market_value = next(opt.value for opt in select.options if opt.label == "Market")
    select_interaction = AsyncMock()
    select_interaction.user.id = 123456789
    select_interaction.data = {"values": [shrine_value, market_value]}
    select_interaction.response.send_message = AsyncMock()

    await select.callback(select_interaction)

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "oversee_construction",
        "Kyoto",
        order_meta="Castle;replace:Shrine,Market",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )


# ---------------------------------------------------------------------------
# remove-building tests
# ---------------------------------------------------------------------------


async def test_remove_building_not_on_roster():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.remove_building.callback(cog, interaction, province="Nara")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_remove_building_province_not_controlled():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[
                {
                    "province_name": "Nara",
                    "controlled_by": "Shimazu",
                    "building_slot_1": "Shrine",
                    "building_slot_2": "",
                    "building_slot_3": "",
                    "building_slot_4": "",
                    "building_slot_5": "",
                }
            ]
        ),
    ):
        await cog.remove_building.callback(cog, interaction, province="Nara")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_remove_building_no_demolishable_buildings():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[
                {
                    "province_name": "Nara",
                    "controlled_by": "Oda",
                    "building_slot_1": "",
                    "building_slot_2": "",
                    "building_slot_3": "",
                    "building_slot_4": "",
                    "building_slot_5": "",
                }
            ]
        ),
    ):
        await cog.remove_building.callback(cog, interaction, province="Nara")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "no buildings" in msg.lower()


async def test_remove_building_faction_conflict():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=True)

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[
                {
                    "province_name": "Nara",
                    "controlled_by": "Oda",
                    "building_slot_1": "Shrine",
                    "building_slot_2": "",
                    "building_slot_3": "",
                    "building_slot_4": "",
                    "building_slot_5": "",
                }
            ]
        ),
    ):
        await cog.remove_building.callback(cog, interaction, province="Nara")

    cog._check_faction_conflict.assert_awaited_once()
    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "already" in msg.lower()


async def test_remove_building_happy_path_sends_view():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[
                {
                    "province_name": "Nara",
                    "controlled_by": "Oda",
                    "building_slot_1": "Shrine",
                    "building_slot_2": "Forge",
                    "building_slot_3": "",
                    "building_slot_4": "",
                    "building_slot_5": "",
                }
            ]
        ),
    ):
        await cog.remove_building.callback(cog, interaction, province="Nara")

    interaction.followup.send.assert_awaited_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert "view" in call_kwargs


async def test_remove_building_fortress_excluded_from_view():
    """Fortress slot is never included in the demolish dropdown."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[
                {
                    "province_name": "Nara",
                    "controlled_by": "Oda",
                    "building_slot_1": "Fortress",
                    "building_slot_2": "",
                    "building_slot_3": "",
                    "building_slot_4": "",
                    "building_slot_5": "",
                }
            ]
        ),
    ):
        await cog.remove_building.callback(cog, interaction, province="Nara")

    msg = interaction.followup.send.call_args.args[0]
    assert "no buildings" in msg.lower()


async def test_recruit_character_pariah_gets_extra_slot():
    from bot.cogs.econ_orders import EconOrdersCog

    bot = make_bot()
    cog = EconOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()
    cog._get_own_capital = AsyncMock(return_value="Nagoya")
    faction = INVOKER_CHARACTER["faction"]
    roster = [dict(INVOKER_CHARACTER, status="active") for _ in range(5)]

    async def run(score):
        interaction.followup.send.reset_mock()
        cog._set_character_mission.reset_mock()
        with (
            patch(
                "bot.services.queries.knowledge.get_clan_knowledge",
                new=AsyncMock(return_value={"clan": faction, "learning": 4}),
            ),
            patch(
                "bot.services.queries.game_state.get_game_state",
                new=AsyncMock(return_value={"shogun_clan": "Other"}),
            ),
            patch(
                "bot.services.queries.clans.get_clan",
                new=AsyncMock(return_value={"reputation_score": score}),
            ),
            patch(
                "bot.services.queries.characters.get_all_characters",
                new=AsyncMock(return_value=roster),
            ),
        ):
            await cog.recruit_character.callback(cog, interaction)

    await run(0)
    assert "character limit" in interaction.followup.send.call_args.args[0]
    await run(-100)
    cog._set_character_mission.assert_awaited_once()
