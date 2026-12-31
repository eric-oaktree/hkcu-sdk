import pytest
from unittest.mock import MagicMock
from bot.checks import is_admin, is_unlocked


def make_interaction(user_id: int) -> MagicMock:
    interaction = MagicMock()
    interaction.user.id = user_id
    interaction.client.config.admin_user_ids = [111111111111111111]
    return interaction


async def test_admin_user_passes():
    interaction = make_interaction(111111111111111111)
    result = await is_admin(interaction)
    assert result is True


async def test_non_admin_user_fails():
    from discord.app_commands import CheckFailure

    interaction = make_interaction(999999999999999999)
    with pytest.raises(CheckFailure):
        await is_admin(interaction)


def make_unlocked_interaction():
    interaction = MagicMock()
    interaction.client.game_locked = False
    return interaction


def make_locked_interaction():
    interaction = MagicMock()
    interaction.client.game_locked = True
    return interaction


async def test_is_unlocked_passes_when_game_not_locked():
    interaction = make_unlocked_interaction()
    result = await is_unlocked(interaction)
    assert result is True


async def test_is_unlocked_raises_when_game_locked():
    from discord.app_commands import CheckFailure

    interaction = make_locked_interaction()
    with pytest.raises(CheckFailure) as exc_info:
        await is_unlocked(interaction)
    assert "locked" in str(exc_info.value).lower()


def test_require_unlocked_returns_check_decorator():
    from bot.checks import require_unlocked

    decorator = require_unlocked()
    # app_commands.check returns an _AppCommandCheckDecorator; it is callable
    assert callable(decorator)
