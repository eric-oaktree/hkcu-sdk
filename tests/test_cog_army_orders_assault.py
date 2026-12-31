from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch


def make_bot():
    bot = MagicMock()
    bot.config.admin_user_ids = [111111111111111111]
    bot.db = MagicMock()
    return bot


def make_interaction(user_id: int = 123456789, bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client = bot or make_bot()
    return interaction


_ODA_ARMY = {
    "army_name": "Oda Army 1",
    "clan": "Oda",
    "location": "Kyoto",
    "spear_levies": "10",
    "siege_weapons": "0",
}
_SHIMAZU_ARMY = {"army_name": "Shimazu Army 1", "clan": "Shimazu", "location": "Osaka"}
_CHARACTER = {
    "discord_id": "123456789",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "mission": "",
    "status": "active",
    "authority": 10,
}
_FORTRESS_BESIEGED = {
    "province_name": "Kyoto",
    "siege_status": "Besieged",
    "fortress_level": 2,
}
_PROVINCE_KYOTO = {
    "province_name": "Kyoto",
    "controlled_by": "Shimazu",
    "province_terrain": "Plains",
}


async def test_besieging_armies_autocomplete_returns_own_besieging_armies():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value=_CHARACTER),
        ),
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY, _SHIMAZU_ARMY]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[_PROVINCE_KYOTO]),
        ),
    ):
        result = await cog._besieging_armies_autocomplete(interaction, "")

    assert len(result) == 1
    assert result[0].value == "Oda Army 1"


async def test_besieging_armies_autocomplete_excludes_garrison_armies():
    """If the controlling clan's army is in the besieged province, it should not appear."""
    from bot.cogs.army_orders import ArmyOrdersCog

    shimazu_army_in_fortress = {
        "army_name": "Shimazu Garrison",
        "clan": "Shimazu",
        "location": "Kyoto",
    }
    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value=_CHARACTER),
        ),
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY, shimazu_army_in_fortress]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[_PROVINCE_KYOTO]),
        ),
    ):
        result = await cog._besieging_armies_autocomplete(interaction, "")

    names = [r.value for r in result]
    assert "Shimazu Garrison" not in names


async def test_besieging_armies_autocomplete_excludes_non_besieged_provinces():
    from bot.cogs.army_orders import ArmyOrdersCog

    fortress_not_besieged = {"province_name": "Kyoto", "siege_status": ""}
    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value=_CHARACTER),
        ),
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[fortress_not_besieged]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[_PROVINCE_KYOTO]),
        ),
    ):
        result = await cog._besieging_armies_autocomplete(interaction, "")

    assert result == []


# ---------------------------------------------------------------------------
# assault_management command tests
# ---------------------------------------------------------------------------

_FORTRESS_BESIEGED_STATUS = {
    "province_name": "Kyoto",
    "siege_status": "Besieged",
    "fortress_level": 2,
}
_ODA_ARMY_WITH_SIEGE = {
    "army_name": "Oda Army 1",
    "clan": "Oda",
    "location": "Kyoto",
    "spear_levies": "10",
    "siege_weapons": "3",
}


async def test_assault_management_sets_correct_mission():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY_WITH_SIEGE]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[_CHARACTER]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=True, siege_weapons=0
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "assault",
        "Kyoto",
        order_meta="Oda Army 1;True;0",
        submitted_by="123456789",
        character=_CHARACTER,
    )
    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "assault" in msg.lower()


async def test_assault_management_rejects_siege_weapon_only_army_assault():
    """An army with only siege weapons (no real troops) cannot submit assault=True."""
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    siege_only_army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "siege_weapons": "3",
    }

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[siege_only_army]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[_CHARACTER]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=True, siege_weapons=0
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "no combat troops" in msg.lower()


async def test_assault_management_false_sets_mission_with_false():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY_WITH_SIEGE]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[_CHARACTER]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=False, siege_weapons=2
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "assault",
        "Kyoto",
        order_meta="Oda Army 1;False;2",
        submitted_by="123456789",
        character=_CHARACTER,
    )


async def test_assault_management_set_for_sets_mission_for_target():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    target_character = {**_CHARACTER, "discord_id": "999"}
    cog._resolve_target = AsyncMock(return_value=target_character)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY_WITH_SIEGE]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[target_character]),
        ),
    ):
        await cog.assault_management.callback(
            cog,
            interaction,
            army="Oda Army 1",
            assault=True,
            siege_weapons=0,
            set_for="999",
        )

    cog._resolve_target.assert_awaited_once_with(interaction, "999")
    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "assault",
        "Kyoto",
        order_meta="Oda Army 1;True;0",
        submitted_by="123456789",
        character=target_character,
    )


async def test_assault_management_rejects_if_not_besieged():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY_WITH_SIEGE]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=True, siege_weapons=0
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "no active siege" in msg.lower()


async def test_assault_management_rejects_excess_siege_weapons():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    army_one_weapon = {**_ODA_ARMY_WITH_SIEGE, "siege_weapons": "1"}
    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[army_one_weapon]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=True, siege_weapons=3
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "siege weapon" in msg.lower()


async def test_assault_management_rejects_conflict_with_move_army_order():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    other_char = {
        "discord_id": "999",
        "faction": "Oda",
        "mission": "move_army",
        "order_meta": "Oda Army 1",
    }
    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY_WITH_SIEGE]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[_CHARACTER, other_char]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=True, siege_weapons=0
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "already" in msg.lower()


async def test_assault_management_rejects_conflict():
    from bot.cogs.army_orders import ArmyOrdersCog

    bot = make_bot()
    cog = ArmyOrdersCog(bot)
    interaction = make_interaction(bot=bot)
    cog._resolve_target = AsyncMock(return_value=_CHARACTER)
    cog._set_character_mission = AsyncMock()

    other_char = {
        "discord_id": "999",
        "faction": "Oda",
        "mission": "assault",
        "order_meta": "Oda Army 1;True;0",
    }
    with (
        patch(
            "bot.services.queries.armies.get_all_armies",
            new=AsyncMock(return_value=[_ODA_ARMY_WITH_SIEGE]),
        ),
        patch(
            "bot.services.queries.provinces.get_all_fortress_status",
            new=AsyncMock(return_value=[_FORTRESS_BESIEGED_STATUS]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[_CHARACTER, other_char]),
        ),
    ):
        await cog.assault_management.callback(
            cog, interaction, army="Oda Army 1", assault=True, siege_weapons=0
        )

    cog._set_character_mission.assert_not_awaited()
    msg = interaction.followup.send.call_args.args[0]
    assert "already" in msg.lower()
