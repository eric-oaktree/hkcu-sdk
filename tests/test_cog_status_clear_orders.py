from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock

GS = {"current_turn": 6, "current_year": 1567}

DAIMYO = {
    "discord_id": "100",
    "character_name": "Ogasawara",
    "faction": "Nanbu",
    "title": "Daimyo",
    "status": "active",
    "mission": "praise_self",
    "location": "Hitachi",
    "order_meta": "",
}
RETAINER = {
    "discord_id": "200",
    "character_name": "Sasao",
    "faction": "Nanbu",
    "title": "",
    "status": "active",
    "mission": "move_army",
    "location": "Yamashiro",
    "order_meta": "Ruthless Umamusume",
}


def make_bot():
    bot = MagicMock()
    bot.config.channels = {"nanbu_orders": 555}
    bot.db = MagicMock()
    bot.game_locked = False
    bot.get_channel = MagicMock(return_value=AsyncMock())
    return bot


def make_interaction(user_id: int = 100):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def patch_state(mocker, *, already_cleared=False, character=DAIMYO):
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value=GS),
    )
    mocker.patch(
        "bot.services.queries.logs.has_order_log_mission",
        new=AsyncMock(return_value=already_cleared),
    )
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[DAIMYO, RETAINER]),
    )


async def test_clear_orders_rejects_non_daimyo(mocker):
    from bot.cogs.status import StatusCog

    patch_state(mocker, character=RETAINER)
    cog = StatusCog(make_bot())
    interaction = make_interaction(200)

    await cog.clan_clear_orders.callback(cog, interaction)

    msg = interaction.followup.send.call_args.args[0]
    assert "Only the **Daimyo**" in msg


async def test_clear_orders_rejects_second_use_in_turn(mocker):
    from bot.cogs.status import StatusCog

    patch_state(mocker, already_cleared=True)
    cog = StatusCog(make_bot())
    interaction = make_interaction()

    await cog.clan_clear_orders.callback(cog, interaction)

    msg = interaction.followup.send.call_args.args[0]
    assert "already been cleared once this turn" in msg


async def test_clear_orders_shows_confirmation_with_pending_orders(mocker):
    from bot.cogs.status import StatusCog, ClearOrdersConfirmView

    patch_state(mocker)
    cog = StatusCog(make_bot())
    interaction = make_interaction()

    await cog.clan_clear_orders.callback(cog, interaction)

    call = interaction.followup.send.call_args
    assert "Sasao" in call.args[0] and "Ruthless Umamusume" in call.args[0]
    assert isinstance(call.kwargs["view"], ClearOrdersConfirmView)


async def test_clear_clan_orders_clears_logs_and_notifies(mocker):
    from bot.cogs.status import StatusCog, CLEAR_ORDERS_MISSION

    patch_state(mocker)
    clear = mocker.patch(
        "bot.services.queries.characters.clear_faction_missions",
        new=AsyncMock(
            return_value=[
                {
                    "discord_id": "200",
                    "character_name": "Sasao",
                    "mission": "move_army",
                    "location": "Yamashiro",
                    "order_meta": "Ruthless Umamusume",
                }
            ]
        ),
    )
    log = mocker.patch("bot.services.queries.logs.append_order_log", new=AsyncMock())
    bot = make_bot()
    cog = StatusCog(bot)

    result = await cog._clear_clan_orders(DAIMYO)

    clear.assert_awaited_once_with(bot.db, "Nanbu")
    kwargs = log.call_args.kwargs
    assert kwargs["order_data"]["mission"] == CLEAR_ORDERS_MISSION
    assert (kwargs["turn"], kwargs["year"], kwargs["target_faction"]) == (
        6,
        1567,
        "Nanbu",
    )
    bot.get_channel.return_value.send.assert_awaited_once()
    assert "Cleared 1 order(s)" in result


async def test_clear_clan_orders_does_not_consume_use_when_nothing_to_clear(mocker):
    from bot.cogs.status import StatusCog

    patch_state(mocker)
    mocker.patch(
        "bot.services.queries.characters.clear_faction_missions",
        new=AsyncMock(return_value=[]),
    )
    log = mocker.patch("bot.services.queries.logs.append_order_log", new=AsyncMock())
    cog = StatusCog(make_bot())

    result = await cog._clear_clan_orders(DAIMYO)

    log.assert_not_awaited()
    assert "No one in your clan" in result
