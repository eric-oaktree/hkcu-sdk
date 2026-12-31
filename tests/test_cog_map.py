from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
import discord

from bot.cogs.map_cog import MapCog


def make_cog():
    bot = MagicMock()
    bot.db = AsyncMock()
    return MapCog(bot)


def make_interaction():
    interaction = MagicMock(spec=discord.Interaction)
    interaction.response = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


async def test_map_command_defers_non_ephemeral(mocker):
    cog = make_cog()
    interaction = make_interaction()
    mocker.patch("bot.cogs.map_cog.render_map_png", new=AsyncMock(return_value=b"png"))

    await cog.map_command.callback(cog, interaction)

    interaction.response.defer.assert_awaited_once_with()  # no ephemeral=True


async def test_map_command_sends_file(mocker):
    cog = make_cog()
    interaction = make_interaction()
    mocker.patch(
        "bot.cogs.map_cog.render_map_png", new=AsyncMock(return_value=b"png_bytes")
    )

    await cog.map_command.callback(cog, interaction)

    interaction.followup.send.assert_awaited_once()
    call_args, call_kwargs = interaction.followup.send.call_args
    sent_file = call_kwargs.get("file") or (call_args[0] if call_args else None)
    assert isinstance(sent_file, discord.File)


async def test_map_command_sends_ephemeral_error_on_failure(mocker):
    cog = make_cog()
    interaction = make_interaction()
    mocker.patch(
        "bot.cogs.map_cog.render_map_png",
        new=AsyncMock(side_effect=RuntimeError("playwright failed")),
    )

    await cog.map_command.callback(cog, interaction)

    interaction.followup.send.assert_awaited_once()
    _, kwargs = interaction.followup.send.call_args
    assert kwargs.get("ephemeral") is True


async def test_post_map_sends_to_channel(mocker):
    cog = make_cog()
    channel = AsyncMock(spec=discord.TextChannel)
    mocker.patch("bot.cogs.map_cog.render_map_png", new=AsyncMock(return_value=b"png"))

    await cog.post_map(channel)

    channel.send.assert_awaited_once()
    _, kwargs = channel.send.call_args
    assert isinstance(kwargs["file"], discord.File)


async def test_post_map_logs_warning_and_does_not_raise_on_failure(mocker):
    cog = make_cog()
    channel = AsyncMock(spec=discord.TextChannel)
    mocker.patch(
        "bot.cogs.map_cog.render_map_png",
        new=AsyncMock(side_effect=RuntimeError("oops")),
    )
    mock_logger = mocker.patch("bot.cogs.map_cog.logger")

    await cog.post_map(channel)  # must not raise

    mock_logger.warning.assert_called_once()
    channel.send.assert_not_awaited()
