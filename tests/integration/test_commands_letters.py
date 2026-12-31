"""Integration tests for bot/cogs/letters.py — LettersCog command handlers."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs.letters import LetterModal, LettersCog

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cog(bot) -> LettersCog:
    return LettersCog(bot)


def _make_mock_thread(thread_id: int = 111222333444555) -> MagicMock:
    """Return a minimal mock Discord Thread."""
    thread = AsyncMock()
    thread.id = thread_id
    thread.send = AsyncMock()
    return thread


def _make_mock_channel(thread: MagicMock) -> MagicMock:
    """Return a mock TextChannel whose create_thread returns *thread*."""
    channel = AsyncMock()
    channel.create_thread = AsyncMock(return_value=thread)
    channel.guild = MagicMock()
    channel.guild.roles = []
    return channel


# ---------------------------------------------------------------------------
# /letter write — valid clan
# ---------------------------------------------------------------------------


async def test_write_to_valid_clan(db, seed_data, make_bot, make_interaction):
    """Writing to a known clan opens the LetterModal."""
    char = seed_data["first_character"]
    clan = seed_data["first_clan"]
    clan_name = clan["clan_name"]

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.write.callback(cog, interaction, to_clan=clan_name)

    interaction.response.send_modal.assert_called_once()
    modal_arg = interaction.response.send_modal.call_args.args[0]
    assert isinstance(modal_arg, LetterModal)
    assert modal_arg.to_clan == clan_name


# ---------------------------------------------------------------------------
# /letter write — "World" recipient
# ---------------------------------------------------------------------------


async def test_write_to_world(db, seed_data, make_bot, make_interaction):
    """Writing to 'World' opens the LetterModal without a clan lookup."""
    char = seed_data["first_character"]

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.write.callback(cog, interaction, to_clan="World")

    interaction.response.send_modal.assert_called_once()
    modal_arg = interaction.response.send_modal.call_args.args[0]
    assert isinstance(modal_arg, LetterModal)
    assert modal_arg.to_clan == "World"


# ---------------------------------------------------------------------------
# /letter write — unknown clan
# ---------------------------------------------------------------------------


async def test_write_to_unknown_clan(db, seed_data, make_bot, make_interaction):
    """Writing to a non-existent clan name sends an error message."""
    char = seed_data["first_character"]

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.write.callback(cog, interaction, to_clan="NonExistentClan999")

    interaction.response.send_message.assert_called_once()
    msg = interaction.response.send_message.call_args.args[0]
    assert "not found" in msg.lower()
    interaction.response.send_modal.assert_not_called()


# ---------------------------------------------------------------------------
# LetterModal.on_submit — creates a letter in the DB
# ---------------------------------------------------------------------------


async def test_modal_on_submit_creates_letter(
    db, seed_data, make_bot, make_interaction
):
    """Submitting the LetterModal writes a letter row to the DB."""
    char = seed_data["first_character"]
    clan = seed_data["first_clan"]
    to_clan = clan["clan_name"]

    mock_thread = _make_mock_thread()
    mock_channel = _make_mock_channel(mock_thread)

    bot = make_bot()
    bot.game_locked = False
    # Mock fetch_channel: first call may be for thread ID lookup (raises NotFound),
    # second call returns the letters channel (which then creates a thread).
    bot.fetch_channel = AsyncMock(return_value=mock_channel)

    modal = LetterModal(to_clan=to_clan, bot=bot)
    modal.content_input = MagicMock()
    modal.content_input.value = "Test letter content from integration test."

    interaction = make_interaction(char["discord_id"], bot)

    created_id = None
    try:
        await modal.on_submit(interaction)

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called()

        # Verify letter was created in the DB
        async with db.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM letters WHERE sender_discord_id = $1 ORDER BY id DESC LIMIT 1",
                str(char["discord_id"]),
            )
        assert row is not None, "Expected a letter row in the DB"
        assert row["recipient_clan"] == to_clan
        assert row["content"] == "Test letter content from integration test."
        assert row["status"] == "pending"
        created_id = row["id"]
    finally:
        if created_id is not None:
            async with db.acquire() as conn:
                await conn.execute("DELETE FROM letters WHERE id = $1", created_id)


# ---------------------------------------------------------------------------
# LetterModal.on_submit — unregistered user is rejected
# ---------------------------------------------------------------------------


async def test_modal_on_submit_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user submitting the modal gets a friendly error."""
    bot = make_bot()
    bot.game_locked = False
    bot.fetch_channel = AsyncMock()

    modal = LetterModal(to_clan="World", bot=bot)
    modal.content_input = MagicMock()
    modal.content_input.value = "This should not be saved."

    interaction = make_interaction("999000000000009901", bot)

    await modal.on_submit(interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()
