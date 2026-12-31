"""Tests for /admin clear-orders."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

GS = {"current_turn": 6, "current_year": 1567}

DAIMYO = {
    "discord_id": "100",
    "character_name": "Ogasawara",
    "faction": "Nanbu",
    "mission": "praise_self",
    "location": "Hitachi",
    "order_meta": "",
}
RETAINER = {
    "discord_id": "200",
    "character_name": "Sasao",
    "faction": "Nanbu",
    "mission": "move_army",
    "location": "Yamashiro",
    "order_meta": "Ruthless Umamusume",
}
OTHER = {
    "discord_id": "300",
    "character_name": "Takeda",
    "faction": "Takeda",
    "mission": "praise_self",
    "location": "Kai",
    "order_meta": "",
}
CLEARED = [
    {
        "discord_id": "200",
        "character_name": "Sasao",
        "mission": "move_army",
        "location": "Yamashiro",
        "order_meta": "Ruthless Umamusume",
    }
]


def make_bot():
    bot = MagicMock()
    bot.config.channels = {"nanbu_orders": 555}
    bot.db = MagicMock()
    bot.get_channel = MagicMock(return_value=AsyncMock())
    return bot


def make_interaction(user_id: int = 42):
    interaction = AsyncMock()
    interaction.user.id = user_id
    return interaction


def patch_state(mocker, clan_row={"clan_name": "Nanbu"}):
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value=clan_row),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[DAIMYO, RETAINER, OTHER]),
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value=GS),
    )


async def test_admin_clear_orders_unknown_clan(mocker):
    from bot.cogs.admin import AdminCog

    patch_state(mocker, clan_row=None)
    cog = AdminCog(make_bot())
    interaction = make_interaction()

    await cog.admin_clear_orders.callback(cog, interaction, clan="Nope")

    assert "Unknown clan" in interaction.followup.send.call_args.args[0]


async def test_admin_clear_orders_shows_confirmation_for_clan_only(mocker):
    from bot.cogs.admin import AdminCog, AdminClearOrdersConfirmView

    patch_state(mocker)
    cog = AdminCog(make_bot())
    interaction = make_interaction()

    await cog.admin_clear_orders.callback(cog, interaction, clan="Nanbu")

    call = interaction.followup.send.call_args
    assert "Sasao" in call.args[0] and "Ogasawara" in call.args[0]
    assert "Takeda" not in call.args[0]
    assert isinstance(call.kwargs["view"], AdminClearOrdersConfirmView)


async def test_admin_clear_clan_orders_clears_logs_and_notifies(mocker):
    from bot.cogs.admin import AdminCog, ADMIN_CLEAR_ORDERS_MISSION

    patch_state(mocker)
    clear = mocker.patch(
        "bot.services.queries.characters.clear_faction_missions",
        new=AsyncMock(return_value=CLEARED),
    )
    log = mocker.patch("bot.services.queries.logs.append_order_log", new=AsyncMock())
    bot = make_bot()
    cog = AdminCog(bot)

    msg = await cog._admin_clear_clan_orders("Nanbu", 42)

    clear.assert_awaited_once_with(bot.db, "Nanbu")
    kwargs = log.call_args.kwargs
    assert kwargs["order_data"]["mission"] == ADMIN_CLEAR_ORDERS_MISSION
    assert kwargs["submitter_discord_id"] == "42"
    assert kwargs["target_faction"] == "Nanbu"
    bot.get_channel.assert_called_once_with(555)
    bot.get_channel.return_value.send.assert_awaited_once()
    assert "Cleared 1 order(s)" in msg


async def test_admin_clear_orders_does_not_consume_daimyo_use():
    from bot.cogs.admin import ADMIN_CLEAR_ORDERS_MISSION
    from bot.cogs.status import CLEAR_ORDERS_MISSION

    assert ADMIN_CLEAR_ORDERS_MISSION != CLEAR_ORDERS_MISSION
