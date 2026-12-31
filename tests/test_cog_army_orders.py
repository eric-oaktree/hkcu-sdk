from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _no_siege_by_default():
    """lead-army looks up the origin fortress for the siege-lock; default to none."""
    with patch(
        "bot.services.queries.provinces.get_fortress", new=AsyncMock(return_value=None)
    ):
        yield


@pytest.fixture(autouse=True)
def _no_techs_by_default():
    """known-armies asks for the clan's techs, which can extend its sight."""
    with patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value=None),
    ):
        yield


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
    "status": "active",
    "authority": 10,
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
# lead-army tests
# ---------------------------------------------------------------------------


async def test_lead_army_not_on_roster():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.lead_army.callback(cog, interaction, army="Oda Army 1", province="Kyoto")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_lead_army_army_wrong_faction():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    with patch(
        "bot.services.queries.armies.get_all_armies",
        new=AsyncMock(
            return_value=[
                {"army_name": "Oda Army 1", "clan": "Shimazu", "location": "Kyoto"},
            ]
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Osaka"
        )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not found or does not belong" in msg


async def test_lead_army_success():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
    ]
    game_state_row = {"shogun_clan": "Shimazu", "current_turn": 1}
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Osaka"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move_army",
        "Osaka",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "Lead Army" in msg


async def test_lead_army_rejects_conflict_with_assault_order():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
    ]
    game_state_row = {"shogun_clan": "Shimazu", "current_turn": 1}
    other_char = {
        "discord_id": "999",
        "faction": "Oda",
        "mission": "assault",
        "order_meta": "Oda Army 1;True;0",
    }
    all_chars = [INVOKER_CHARACTER, other_char]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Osaka"
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "already commanding" in msg.lower()


async def test_lead_army_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
    ]
    game_state_row = {"shogun_clan": "Shimazu", "current_turn": 1}
    all_chars = [INVOKER_CHARACTER, TARGET_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Osaka", set_for="999"
        )

    # Mission should be set for target (discord_id "999"), not invoker
    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "move_army",
        "Osaka",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# hire-samurai tests
# ---------------------------------------------------------------------------


async def test_hire_samurai_not_on_roster():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.hire_samurai.callback(cog, interaction, province="Kyoto", count=2)

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_hire_samurai_success():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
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
        await cog.hire_samurai.callback(cog, interaction, province="Kyoto", count=2)

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "hire_samurai",
        "Kyoto",
        order_meta="2",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Hire Samurai" in msg


async def test_hire_samurai_not_controlled():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
        ),
    ):
        await cog.hire_samurai.callback(cog, interaction, province="Kyoto", count=2)

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_hire_samurai_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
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
        await cog.hire_samurai.callback(
            cog, interaction, province="Kyoto", count=2, set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "hire_samurai",
        "Kyoto",
        order_meta="2",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


async def test_hire_samurai_with_attach_sets_extended_order_meta():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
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
        await cog.hire_samurai.callback(
            cog, interaction, province="Kyoto", count=2, attach="Oda Army 1"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "hire_samurai",
        "Kyoto",
        order_meta="2;Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Oda Army 1" in msg


# ---------------------------------------------------------------------------
# produce-siege-weapons tests
# ---------------------------------------------------------------------------


async def test_produce_siege_weapons_not_on_roster():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.produce_siege_weapons.callback(cog, interaction, province="Kyoto")

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_produce_siege_weapons_success():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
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
        await cog.produce_siege_weapons.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "produce_siege_weapons",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Produce Siege Weapons" in msg


async def test_produce_siege_weapons_not_controlled():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
        ),
    ):
        await cog.produce_siege_weapons.callback(cog, interaction, province="Kyoto")

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_produce_siege_weapons_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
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
        await cog.produce_siege_weapons.callback(
            cog, interaction, province="Kyoto", set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "produce_siege_weapons",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


async def test_produce_siege_weapons_with_attach_sets_order_meta():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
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
        await cog.produce_siege_weapons.callback(
            cog, interaction, province="Kyoto", attach="Oda Army 1"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "produce_siege_weapons",
        "Kyoto",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Oda Army 1" in msg


# ---------------------------------------------------------------------------
# firearm-drill tests
# ---------------------------------------------------------------------------


async def test_firearm_drill_not_on_roster():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.firearm_drill.callback(
        cog, interaction, army="Oda Army 1", spear_levies=3
    )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_firearm_drill_success():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.firearm_drill.callback(
            cog, interaction, army="Oda Army 1", spear_levies=3, archer_levies=2
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "firearm_drill",
        "Kyoto",
        order_meta="Oda Army 1;firearm_levies;spear_levies=3,archer_levies=2",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Firearm Drill" in msg
    assert "Spear Levies" in msg
    assert "Archer Levies" in msg


async def test_firearm_drill_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    all_chars = [INVOKER_CHARACTER, TARGET_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.firearm_drill.callback(
            cog, interaction, army="Oda Army 1", spear_levies=5, set_for="999"
        )

    # Mission should be set for target (discord_id "999"), not invoker
    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "firearm_drill",
        "Kyoto",
        order_meta="Oda Army 1;firearm_levies;spear_levies=5",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


async def test_firearm_drill_all_zero_counts_rejected():
    """Submitting the command with all counts at zero is rejected before setting a mission."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.firearm_drill.callback(
        cog,
        interaction,
        army="Oda Army 1",
        # all counts default to 0
    )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "at least one" in msg.lower()
    cog._set_character_mission.assert_not_awaited()


# ---------------------------------------------------------------------------
# bribe-hostile-army tests
# ---------------------------------------------------------------------------


async def test_bribe_hostile_army_not_on_roster():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.bribe_hostile_army.callback(
        cog, interaction, province="Kyushu", bribe_amount=50
    )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_bribe_hostile_army_success():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.bribe_hostile_army.callback(
        cog, interaction, province="Kyushu", bribe_amount=50
    )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "bribe_army",
        "Kyushu",
        order_meta="Kyushu;50",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Bribe Hostile Army" in msg


async def test_bribe_hostile_army_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.bribe_hostile_army.callback(
        cog, interaction, province="Kyushu", bribe_amount=50, set_for="999"
    )

    # Mission should be set for target (discord_id "999"), not invoker
    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "bribe_army",
        "Kyushu",
        order_meta="Kyushu;50",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# rally-samurai tests
# ---------------------------------------------------------------------------


async def test_rally_samurai_not_on_roster():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)

    await cog.rally_samurai.callback(cog, interaction, province="Kyoto", count=3)

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg


async def test_rally_samurai_not_shogunate():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)

    with patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"shogun_clan": "Shimazu"}),
    ):
        await cog.rally_samurai.callback(cog, interaction, province="Kyoto", count=3)

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "Shogunate" in msg


async def test_rally_samurai_success():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "Oda"}),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(
                return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
            ),
        ),
    ):
        await cog.rally_samurai.callback(cog, interaction, province="Kyoto", count=3)

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "rally_samurai",
        "Kyoto",
        order_meta="3",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Rally Samurai" in msg


async def test_rally_samurai_not_controlled():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "Oda"}),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(
                return_value=[{"province_name": "Kyoto", "controlled_by": "Shimazu"}]
            ),
        ),
    ):
        await cog.rally_samurai.callback(cog, interaction, province="Kyoto", count=3)

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled" in msg


async def test_rally_samurai_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "Oda"}),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(
                return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
            ),
        ),
    ):
        await cog.rally_samurai.callback(
            cog, interaction, province="Kyoto", count=3, set_for="999"
        )

    # Mission should be set for target (discord_id "999"), not invoker
    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "rally_samurai",
        "Kyoto",
        order_meta="3",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


async def test_rally_samurai_with_attach_sets_extended_order_meta():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "Oda"}),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(
                return_value=[{"province_name": "Kyoto", "controlled_by": "Oda"}]
            ),
        ),
    ):
        await cog.rally_samurai.callback(
            cog, interaction, province="Kyoto", count=3, attach="Oda Army 1"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "rally_samurai",
        "Kyoto",
        order_meta="3;Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "Oda Army 1" in msg


# ---------------------------------------------------------------------------
# lead-army expansion 4 two-hop movement tests
# ---------------------------------------------------------------------------


async def test_lead_army_base_range_allows_two_hop_through_any_territory():
    """The base range (no Expansion needed) reaches two hops with no ownership requirement."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    # Kyoto (Oda) -> Osaka (Shimazu/enemy) -> Nara (Oda) — 2 hops, no expansion.
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Osaka",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
        {"province_name": "Nara", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 0, "warfare": 0}]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Nara"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move_army",
        "Nara",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )


async def test_lead_army_expansion4_allows_third_hop_through_own_territory():
    """With expansion >= 4, a third-hop move through own territory succeeds."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    # Kyoto -> Osaka -> Nara -> Sakai (chain). Oda owns all four.
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Nara", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Sakai", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
        {"province_a": "Nara", "province_b": "Sakai", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Sakai"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move_army",
        "Sakai",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )


async def test_lead_army_expansion4_allows_third_hop_through_ally_territory():
    """With expansion >= 4, a third-hop move through mutual ally territory succeeds."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    # Kyoto (Oda) -> Osaka (Oda) -> Nara (Tokugawa, mutual ally) -> Sakai (Oda)
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Nara",
            "province_owner": "Tokugawa",
            "controlled_by": "Tokugawa",
        },
        {"province_name": "Sakai", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
        {"province_a": "Nara", "province_b": "Sakai", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    # Mutual alliance: Oda->Tokugawa and Tokugawa->Oda both exist
    alliance_rows = [
        {"clan": "Oda", "target": "Tokugawa"},
        {"clan": "Tokugawa", "target": "Oda"},
    ]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=alliance_rows),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Sakai"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move_army",
        "Sakai",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )


async def test_lead_army_expansion4_allows_third_hop_through_conquered_territory():
    """With expansion >= 4, a third-hop through a province controlled_by the clan (but owned by another) succeeds."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    # Nara is conquered: Oda controls it but Shimazu still shows as province_owner
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Nara", "province_owner": "Shimazu", "controlled_by": "Oda"},
        {"province_name": "Sakai", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
        {"province_a": "Nara", "province_b": "Sakai", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Sakai"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move_army",
        "Sakai",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )


async def test_lead_army_expansion4_blocks_third_hop_through_enemy_occupied_own_province():
    """With expansion 4, transit through an Oda-owned but enemy-controlled province is blocked."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    # Nara: Oda owns it but Shimazu has captured it
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Nara", "province_owner": "Oda", "controlled_by": "Shimazu"},
        {"province_name": "Sakai", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
        {"province_a": "Nara", "province_b": "Sakai", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Sakai"
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not connected" in msg


async def test_lead_army_without_expansion4_blocks_third_hop_move():
    """Without expansion 4, a third-hop move is rejected even through own territory."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Nara", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Sakai", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
        {"province_a": "Nara", "province_b": "Sakai", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 3, "warfare": 0}]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Sakai"
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not connected" in msg


async def test_lead_army_expansion4_blocks_third_hop_through_enemy_territory():
    """With expansion 4, a third hop through enemy territory is still rejected."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    # Kyoto (Oda) -> Osaka (Oda) -> Nara (Shimazu/enemy) -> Sakai (Oda)
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Nara",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
        {"province_name": "Sakai", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Osaka", "province_b": "Nara", "mountain": False},
        {"province_a": "Nara", "province_b": "Sakai", "mountain": False},
    ]
    knowledge_rows = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Sakai"
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "not connected" in msg


# ---------------------------------------------------------------------------
# lead-army hold-position tests
# ---------------------------------------------------------------------------


async def test_lead_army_hold_position_success():
    """Selecting the army's current province succeeds and shows hold-position message."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = []  # no edges — Kyoto has no adjacent provinces
    game_state_row = {"shogun_clan": "", "current_turn": 1}
    all_chars = [INVOKER_CHARACTER]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Kyoto"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move_army",
        "Kyoto",
        order_meta="Oda Army 1",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    msg = interaction.followup.send.call_args.args[0]
    assert "holding position" in msg
    assert "Kyoto" in msg


async def test_lead_army_hold_position_skips_shogunate_gate():
    """Holding position in a Shogunate province does not require authority check."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    daimyo_low_authority = {**INVOKER_CHARACTER, "authority": 1}
    cog._resolve_target = AsyncMock(return_value=daimyo_low_authority)
    cog._set_character_mission = AsyncMock()

    # Army is sitting in a Shogunate-controlled province
    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {
            "province_name": "Kyoto",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
    ]
    connections = []
    shogun_daimyo = {
        "discord_id": "777",
        "faction": "Shimazu",
        "title": "Daimyo",
        "authority": 10,
        "status": "active",
    }
    game_state_row = {"shogun_clan": "Shimazu", "current_turn": 1}
    all_chars = [daimyo_low_authority, shogun_daimyo]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value=game_state_row),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=all_chars),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province="Kyoto"
        )

    # Should succeed (not blocked by authority check)
    cog._set_character_mission.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "holding position" in msg


# ---------------------------------------------------------------------------
# Shogun War gate extensions — MOVED TO RESOLVER ARMY
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# set-levy-mode tests
#
# These tests describe a command that allows Daimyos to configure where
# "bonus levies" (levies generated by buildings or development bonuses that
# aren't explicitly attached to an army by the character's order) are
# deposited each turn. The two modes are:
#   "largest_army" — add bonus levies to the largest existing army in the province
#   "new_army"     — always create a new army (current default behaviour)
# ---------------------------------------------------------------------------


async def test_set_levy_mode_command_exists_in_army_group():
    """ArmyOrdersCog must expose a 'set-levy-mode' command inside army_group."""
    from bot.cogs.army_orders import ArmyOrdersCog

    cog = ArmyOrdersCog(make_bot())
    cmd_names = {cmd.name for cmd in cog.army_group.commands}
    assert "set-levy-mode" in cmd_names, (
        "Expected a 'set-levy-mode' subcommand in /army. "
        "Add it to ArmyOrdersCog.army_group."
    )


async def test_set_levy_mode_not_on_roster():
    """set-levy-mode reports an error when the invoker has no roster entry."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._get_character = AsyncMock(return_value=None)

    await cog.set_levy_mode.callback(cog, interaction, mode="largest_army")

    msg = interaction.followup.send.call_args.args[0]
    assert "roster" in msg.lower()


async def test_set_levy_mode_rejects_non_daimyo():
    """Only Daimyo characters may change the clan levy mode."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    non_daimyo = {**INVOKER_CHARACTER, "title": "Retainer"}
    cog._get_character = AsyncMock(return_value=non_daimyo)

    await cog.set_levy_mode.callback(cog, interaction, mode="largest_army")

    msg = interaction.followup.send.call_args.args[0]
    assert any(
        word in msg.lower() for word in ("daimyo", "permission", "only")
    ), f"Expected a permission-denied message for non-Daimyo, got: {msg!r}"


async def test_set_levy_mode_stores_largest_army_preference():
    """Daimyo setting 'largest_army' mode persists the preference to the clan record."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    daimyo = {**INVOKER_CHARACTER, "title": "Daimyo", "faction": "Oda"}
    cog._get_character = AsyncMock(return_value=daimyo)

    with patch(
        "bot.services.queries.clans.update_clan", new=AsyncMock()
    ) as mock_update:
        await cog.set_levy_mode.callback(cog, interaction, mode="largest_army")

    mock_update.assert_awaited_once()
    call_args = mock_update.call_args
    # update_clan(db, clan_name, **fields) — clan_name is positional arg[1]
    assert call_args.args[1] == "Oda"
    assert call_args.kwargs.get("levy_mode") == "largest_army"

    msg = interaction.followup.send.call_args.args[0]
    assert "largest" in msg.lower()


async def test_set_levy_mode_stores_new_army_preference():
    """Daimyo setting 'new_army' mode persists the preference to the clan record."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    daimyo = {**INVOKER_CHARACTER, "title": "Daimyo", "faction": "Oda"}
    cog._get_character = AsyncMock(return_value=daimyo)

    with patch(
        "bot.services.queries.clans.update_clan", new=AsyncMock()
    ) as mock_update:
        await cog.set_levy_mode.callback(cog, interaction, mode="new_army")

    mock_update.assert_awaited_once()
    call_args = mock_update.call_args
    assert call_args.args[1] == "Oda"
    assert call_args.kwargs.get("levy_mode") == "new_army"

    msg = interaction.followup.send.call_args.args[0]
    assert "new" in msg.lower()


# ---------------------------------------------------------------------------
# /army known-armies — besieged fortress section
# ---------------------------------------------------------------------------

_BESIEGED_PROVINCE = {
    "province_name": "Yamato",
    "province_owner": "Takeda",
    "controlled_by": "Takeda",
}
_BESIEGED_FORTRESS = {
    "province_name": "Yamato",
    "fortress_level": 2,
    "siege_timer": 3,
    "siege_status": "Besieged",
    "spear_levies": 5,
    "sword_levies": 0,
    "archer_levies": 0,
    "cavalry": 0,
    "firearm_levies": 0,
    "samurai": 3,
}
_BESIEGING_ARMY = {
    "army_name": "Oda Army 1",
    "clan": "Oda",
    "location": "Yamato",
    "spear_levies": 10,
    "sword_levies": 0,
    "archer_levies": 0,
    "cavalry": 0,
    "firearm_levies": 0,
    "samurai": 0,
    "siege_weapons": 0,
    "leader": "",
}
_TAKEDA_CHARACTER = {
    "discord_id": "111",
    "character_name": "Shingen",
    "faction": "Takeda",
    "status": "active",
    "current_location": "Kai",
    "mission": "",
}
_ODA_CHARACTER = {
    "discord_id": "222",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "status": "active",
    "current_location": "Yamato",
    "mission": "",
}
_SHIMAZU_CHARACTER = {
    "discord_id": "333",
    "character_name": "Yoshihisa",
    "faction": "Shimazu",
    "status": "active",
    "current_location": "Satsuma",
    "mission": "",
}


def _make_known_armies_patches(all_provinces, all_armies, all_fortresses, invoker_char):
    """Return a context manager stack that patches all known-armies DB calls."""
    return [
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value=invoker_char),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=all_provinces),
        ),
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=all_armies),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(
                return_value=[_TAKEDA_CHARACTER, _ODA_CHARACTER, _SHIMAZU_CHARACTER]
            ),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=all_fortresses),
        ),
        patch(
            "bot.cogs.army_orders.render_army_map_png",
            new=AsyncMock(return_value=b""),
        ),
    ]


def _get_embed_field_names(interaction) -> list[str]:
    embeds = interaction.followup.send.call_args.kwargs.get("embeds")
    assert embeds, "Expected embeds in followup.send"
    return [f.name for embed in embeds for f in embed.fields]


async def test_known_armies_attaches_map_image(mocker):
    """known_armies sends a discord.File alongside the embed when render succeeds."""
    from bot.cogs.army_orders import ArmyOrdersCog
    from contextlib import ExitStack
    import discord

    bot = make_bot()
    bot.game_locked = False
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(
        user_id=int(_TAKEDA_CHARACTER["discord_id"]), bot=bot
    )

    mocker.patch(
        "bot.cogs.army_orders.render_army_map_png",
        new=AsyncMock(return_value=b"fake_png"),
    )

    with ExitStack() as stack:
        for p in _make_known_armies_patches([], [], [], _TAKEDA_CHARACTER):
            stack.enter_context(p)
        await cog.known_armies.callback(cog, interaction)

    call_kwargs = interaction.followup.send.call_args.kwargs
    assert "file" in call_kwargs, "Expected a file= kwarg in followup.send"
    f = call_kwargs["file"]
    assert isinstance(f, discord.File)
    assert f.filename == "army_intel.png"


async def test_known_armies_sends_embed_only_when_render_fails():
    """known_armies falls back to embed-only when render_army_map_png raises."""
    from bot.cogs.army_orders import ArmyOrdersCog
    from contextlib import ExitStack

    bot = make_bot()
    bot.game_locked = False
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(
        user_id=int(_TAKEDA_CHARACTER["discord_id"]), bot=bot
    )

    with ExitStack() as stack:
        for p in _make_known_armies_patches([], [], [], _TAKEDA_CHARACTER):
            stack.enter_context(p)
        # Apply render failure patch last so it overrides the successful stub in _make_known_armies_patches
        stack.enter_context(
            patch(
                "bot.cogs.army_orders.render_army_map_png",
                new=AsyncMock(side_effect=RuntimeError("playwright failed")),
            )
        )
        await cog.known_armies.callback(cog, interaction)

    call_kwargs = interaction.followup.send.call_args.kwargs
    assert "file" not in call_kwargs or call_kwargs.get("file") is None
    assert "embeds" in call_kwargs


async def test_known_armies_shows_besieged_fortress_to_province_owner():
    """Province owner sees a besieged fortress section in known-armies."""
    from bot.cogs.army_orders import ArmyOrdersCog
    from contextlib import ExitStack

    bot = make_bot()
    bot.game_locked = False
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(
        user_id=int(_TAKEDA_CHARACTER["discord_id"]), bot=bot
    )

    provinces = [_BESIEGED_PROVINCE]
    armies = [_BESIEGING_ARMY]
    fortresses = [_BESIEGED_FORTRESS]

    with ExitStack() as stack:
        for p in _make_known_armies_patches(
            provinces, armies, fortresses, _TAKEDA_CHARACTER
        ):
            stack.enter_context(p)
        await cog.known_armies.callback(cog, interaction)

    field_names = _get_embed_field_names(interaction)
    assert any(
        "besieg" in n.lower() or "fortress" in n.lower() for n in field_names
    ), f"Expected a besieged fortress field for province owner; got fields: {field_names}"


async def test_known_armies_shows_besieged_fortress_to_besieger():
    """Besieging faction sees a besieged fortress section in known-armies."""
    from bot.cogs.army_orders import ArmyOrdersCog
    from contextlib import ExitStack

    bot = make_bot()
    bot.game_locked = False
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(user_id=int(_ODA_CHARACTER["discord_id"]), bot=bot)

    # Oda owns no provinces, but their army is at Yamato which is visible via current_location
    provinces = [_BESIEGED_PROVINCE]
    armies = [_BESIEGING_ARMY]
    fortresses = [_BESIEGED_FORTRESS]

    with ExitStack() as stack:
        for p in _make_known_armies_patches(
            provinces, armies, fortresses, _ODA_CHARACTER
        ):
            stack.enter_context(p)
        await cog.known_armies.callback(cog, interaction)

    field_names = _get_embed_field_names(interaction)
    assert any(
        "besieg" in n.lower() or "fortress" in n.lower() for n in field_names
    ), f"Expected a besieged fortress field for besieging faction; got fields: {field_names}"


async def test_known_armies_hides_besieged_fortress_from_unrelated_faction():
    """An unrelated faction does not see the besieged fortress section."""
    from bot.cogs.army_orders import ArmyOrdersCog
    from contextlib import ExitStack

    bot = make_bot()
    bot.game_locked = False
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(
        user_id=int(_SHIMAZU_CHARACTER["discord_id"]), bot=bot
    )

    # Shimazu owns Satsuma — not adjacent to Yamato (no connections)
    satsuma = {
        "province_name": "Satsuma",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
    }
    provinces = [_BESIEGED_PROVINCE, satsuma]
    armies = [_BESIEGING_ARMY]
    fortresses = [_BESIEGED_FORTRESS]

    with ExitStack() as stack:
        for p in _make_known_armies_patches(
            provinces, armies, fortresses, _SHIMAZU_CHARACTER
        ):
            stack.enter_context(p)
        await cog.known_armies.callback(cog, interaction)

    field_names = _get_embed_field_names(interaction)
    assert not any(
        "besieg" in n.lower() for n in field_names
    ), f"Unrelated faction should not see besieged fortress; got fields: {field_names}"


# ---------------------------------------------------------------------------
# lead-army siege-lock tests
# ---------------------------------------------------------------------------


async def _run_lead_army_from_besieged(target: str, siege_status: str = "Besieged"):
    """Oda army sits in Kyoto (besieged). Osaka is Oda-controlled, Nara is a
    mutual ally's province, Sakai a defensive-pact partner's, Iga neutral.
    Returns (cog, interaction)."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_row = {"army_name": "Oda Army 1", "clan": "Oda", "location": "Kyoto"}
    province_rows = [
        {
            "province_name": "Kyoto",
            "province_owner": "Ashikaga",
            "controlled_by": "Ashikaga",
        },
        {"province_name": "Osaka", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Nara",
            "province_owner": "Tokugawa",
            "controlled_by": "Tokugawa",
        },
        {
            "province_name": "Sakai",
            "province_owner": "Asakura",
            "controlled_by": "Asakura",
        },
        {"province_name": "Iga", "province_owner": "Hatano", "controlled_by": "Hatano"},
    ]
    connections = [
        {"province_a": "Kyoto", "province_b": "Osaka", "mountain": False},
        {"province_a": "Kyoto", "province_b": "Nara", "mountain": False},
        {"province_a": "Kyoto", "province_b": "Sakai", "mountain": False},
        {"province_a": "Kyoto", "province_b": "Iga", "mountain": False},
    ]
    # get_all_allied_and_pacts returns both allied and defensive_pact relations
    alliance_rows = [
        {"clan": "Oda", "target": "Tokugawa"},
        {"clan": "Asakura", "target": "Oda"},
    ]

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=province_rows),
        ),
        patch(
            "bot.services.queries.provinces.get_all_connections",
            new=AsyncMock(return_value=connections),
        ),
        patch(
            "bot.services.queries.provinces.get_fortress",
            new=AsyncMock(
                return_value={"province_name": "Kyoto", "siege_status": siege_status}
            ),
        ),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": "", "current_turn": 1}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[INVOKER_CHARACTER]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=[{"clan": "Oda", "expansion": 0, "warfare": 0}]),
        ),
        patch(
            "bot.services.queries.clans.get_all_allied_and_pacts",
            new=AsyncMock(return_value=alliance_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_alliances",
            new=AsyncMock(return_value=[{"clan": "Oda", "target": "Tokugawa"}]),
        ),
    ):
        await cog.lead_army.callback(
            cog, interaction, army="Oda Army 1", province=target
        )
    return cog, interaction


async def test_lead_army_siege_lock_blocks_move_to_neutral_province():
    cog, interaction = await _run_lead_army_from_besieged("Iga")
    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args[0][0]
    assert "locked in a siege" in msg


async def test_lead_army_siege_lock_allows_move_to_ally_province():
    cog, _ = await _run_lead_army_from_besieged("Nara")
    cog._set_character_mission.assert_awaited_once()
    assert cog._set_character_mission.call_args[0][2] == "Nara"


async def test_lead_army_siege_lock_blocks_move_to_defensive_pact_province():
    cog, interaction = await _run_lead_army_from_besieged("Sakai")
    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args[0][0]
    assert "locked in a siege" in msg


async def test_lead_army_siege_lock_allows_move_to_own_province():
    cog, _ = await _run_lead_army_from_besieged("Osaka")
    cog._set_character_mission.assert_awaited_once()
    assert cog._set_character_mission.call_args[0][2] == "Osaka"


async def test_lead_army_siege_lock_allows_hold_position():
    cog, _ = await _run_lead_army_from_besieged("Kyoto")
    cog._set_character_mission.assert_awaited_once()
    assert cog._set_character_mission.call_args[0][2] == "Kyoto"


async def test_lead_army_no_siege_allows_move_to_ally_province():
    cog, _ = await _run_lead_army_from_besieged("Nara", siege_status="Intact")
    cog._set_character_mission.assert_awaited_once()


async def test_known_armies_shows_own_army_leader_name(mocker):
    from bot.cogs.army_orders import ArmyOrdersCog
    from contextlib import ExitStack

    bot = make_bot()
    bot.game_locked = False
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(
        user_id=int(_TAKEDA_CHARACTER["discord_id"]), bot=bot
    )
    mocker.patch(
        "bot.cogs.army_orders.render_army_map_png",
        new=AsyncMock(return_value=b"fake_png"),
    )
    army = {
        "army_name": "Takeda Army 1",
        "clan": "Takeda",
        "location": "Kai",
        "leader_id": _TAKEDA_CHARACTER["discord_id"],
        "spear_levies": 5,
    }

    with ExitStack() as stack:
        for p in _make_known_armies_patches([], [army], [], _TAKEDA_CHARACTER):
            stack.enter_context(p)
        await cog.known_armies.callback(cog, interaction)

    embeds = interaction.followup.send.call_args.kwargs["embeds"]
    assert any("Shingen" in str(embed.to_dict()) for embed in embeds)


# ---------------------------------------------------------------------------
# sally-out: the garrison belongs to the province's controller (occupier)
# ---------------------------------------------------------------------------

_SALLY_FORTRESS = {
    "province_name": "Etchu",
    "siege_status": "Besieged",
    "sword_levies": 11,
    "samurai": 1,
}


async def _run_sally(province_row: dict):
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock(return_value=None)
    cog._post_to_orders_channel = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province_row]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_SALLY_FORTRESS]),
        ),
    ):
        await cog.sally_out.callback(cog, interaction, province="Etchu")
    return cog, interaction.followup.send.call_args_list[0].args[0]


async def test_sally_out_allowed_for_controller_of_occupied_province():
    cog, msg = await _run_sally(
        {"province_name": "Etchu", "province_owner": "Hojo", "controlled_by": "Oda"}
    )
    cog._set_character_mission.assert_awaited_once()
    assert "Sally Out" in msg


async def test_sally_out_rejected_for_owner_who_lost_control():
    cog, msg = await _run_sally(
        {"province_name": "Etchu", "province_owner": "Oda", "controlled_by": "Hojo"}
    )
    cog._set_character_mission.assert_not_awaited()
    assert "does not hold the fortress" in msg


async def test_sally_out_falls_back_to_owner_when_uncontrolled():
    cog, msg = await _run_sally(
        {"province_name": "Etchu", "province_owner": "Oda", "controlled_by": ""}
    )
    cog._set_character_mission.assert_awaited_once()


async def test_besieged_owned_provinces_autocomplete_uses_controller():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    provinces = [
        {"province_name": "Etchu", "province_owner": "Hojo", "controlled_by": "Oda"},
        {"province_name": "Owari", "province_owner": "Oda", "controlled_by": "Hojo"},
    ]
    fortresses = [
        {"province_name": "Etchu", "siege_status": "Besieged"},
        {"province_name": "Owari", "siege_status": "Besieged"},
    ]
    with (
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value=INVOKER_CHARACTER),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=provinces),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=fortresses),
        ),
    ):
        choices = await cog._besieged_owned_provinces_autocomplete(interaction, "")
    assert [c.value for c in choices] == ["Etchu"]
