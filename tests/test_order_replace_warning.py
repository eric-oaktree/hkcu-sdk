from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock


def make_cog():
    from bot.cogs._order_base import OrderBase

    cog = OrderBase.__new__(OrderBase)
    cog.bot = MagicMock()
    return cog


def make_interaction():
    interaction = AsyncMock()
    interaction.user.id = 123456789
    interaction.followup.send = AsyncMock()
    interaction.extras = {}
    return interaction


def test_replace_warning_none_when_no_previous_order():
    from bot.cogs._order_base import replace_warning

    assert replace_warning({"mission": ""}, "research", "Aomori", "") is None
    assert replace_warning(None, "research", "Aomori", "") is None


def test_replace_warning_none_when_order_identical():
    from bot.cogs._order_base import replace_warning

    char = {"mission": "move_army", "location": "Omi", "order_meta": "Army A"}
    assert replace_warning(char, "move_army", "Omi", "Army A") is None


def test_replace_warning_describes_previous_order():
    from bot.cogs._order_base import replace_warning

    char = {
        "character_name": "Ogasawara",
        "mission": "move_army",
        "location": "Yamashiro",
        "order_meta": "Ruthless Umamusume",
    }
    warning = replace_warning(char, "praise_self", "Hitachi", "")
    assert warning is not None
    assert "Ogasawara" in warning
    assert "**Move Army** at **Yamashiro** (Ruthless Umamusume)" in warning


async def test_set_character_mission_returns_and_queues_warning(mocker):
    from bot.cogs._order_base import REPLACE_WARNING_KEY

    mocker.patch("bot.services.queries.characters.update_character", new=AsyncMock())
    cog = make_cog()
    interaction = make_interaction()
    assert await cog.interaction_check(interaction) is True

    char = {"character_name": "Nobunaga", "mission": "research", "location": "Owari"}
    warning = await cog._set_character_mission(
        "123", "praise_self", "Owari", character=char
    )

    assert warning and "**Research** at **Owari**" in warning
    assert interaction.extras[REPLACE_WARNING_KEY] == warning


async def test_set_character_mission_no_warning_for_fresh_order(mocker):
    mocker.patch("bot.services.queries.characters.update_character", new=AsyncMock())
    cog = make_cog()
    interaction = make_interaction()
    await cog.interaction_check(interaction)

    warning = await cog._set_character_mission(
        "123", "praise_self", "Owari", character={"mission": ""}
    )

    assert warning is None
    assert interaction.extras == {}


async def test_completion_listener_posts_queued_warning():
    from bot.cogs._order_base import REPLACE_WARNING_KEY

    cog = make_cog()
    interaction = make_interaction()
    interaction.extras[REPLACE_WARNING_KEY] = "careful"
    command = MagicMock()
    command.binding = cog

    await cog.on_app_command_completion(interaction, command)

    interaction.followup.send.assert_awaited_once_with("careful", ephemeral=True)
    assert REPLACE_WARNING_KEY not in interaction.extras


async def test_completion_listener_ignores_other_cogs_commands():
    from bot.cogs._order_base import REPLACE_WARNING_KEY

    cog = make_cog()
    interaction = make_interaction()
    interaction.extras[REPLACE_WARNING_KEY] = "careful"
    command = MagicMock()
    command.binding = object()

    await cog.on_app_command_completion(interaction, command)

    interaction.followup.send.assert_not_awaited()
