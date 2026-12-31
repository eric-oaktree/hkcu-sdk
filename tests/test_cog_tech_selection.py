# tests/test_cog_tech_selection.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.admin_user_ids = [111111111111111111]
    bot.config.channels = {"oda_orders": 555555555, "takeda_orders": 666666666}
    bot.db = MagicMock()
    bot.webhooks = AsyncMock()
    return bot


def make_interaction(user_id: int = 123456789, bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client = bot or make_bot()
    return interaction


def make_button_interaction(msg_id: int = 1001, user_id: int = 123456789, bot=None):
    interaction = make_interaction(user_id=user_id, bot=bot)
    interaction.message = MagicMock()
    interaction.message.id = msg_id
    interaction.message.edit = AsyncMock()
    return interaction


# Shared fixtures — snake_case column names matching clan_knowledge table
KNOWLEDGE_ROWS_NO_PENDING = [
    {
        "clan": "Oda",
        "knowledge": 2,  # _calc_techs_unlocked(2) == 2; allocated == 2 → remaining 0
        "expansion": 1,
        "development": 1,
        "warfare": 0,
        "piety": 0,
        "learning": 0,
    }
]

KNOWLEDGE_ROWS_WITH_PENDING = [
    {
        "clan": "Oda",
        "knowledge": 4,  # _calc_techs_unlocked(4) == 3; allocated == 1 → remaining 2
        "expansion": 1,
        "development": 0,
        "warfare": 0,
        "piety": 0,
        "learning": 0,
    }
]

KNOWLEDGE_ROWS_NEGATIVE = [
    {
        "clan": "Oda",
        "knowledge": 2,  # _calc_techs_unlocked(2) == 2; allocated == 3 → remaining -1
        "expansion": 2,
        "development": 1,
        "warfare": 0,
        "piety": 0,
        "learning": 0,
    }
]

ROSTER_DAIMYO = {
    "discord_id": "123456789",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "title": "Daimyo",
    "mission": "",
}

ROSTER_SHIKIBU = {
    "discord_id": "123456789",
    "character_name": "Kyo",
    "faction": "Oda",
    "title": "Shikibu Kyo",
    "mission": "",
}

ROSTER_RETAINER = {
    "discord_id": "999",
    "character_name": "Retainer",
    "faction": "Oda",
    "title": "Retainer",
    "mission": "",
}


# ---------------------------------------------------------------------------
# check_and_prompt_all tests
# ---------------------------------------------------------------------------


async def test_no_pending_techs_posts_no_message():
    """Clan with remaining == 0 should not trigger a prompt."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)
    bot.get_channel = MagicMock(return_value=MagicMock())

    with patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        AsyncMock(return_value=KNOWLEDGE_ROWS_NO_PENDING),
    ):
        result = await cog.check_and_prompt_all()

    assert result == 0
    bot.get_channel.return_value.send.assert_not_called()


async def test_negative_remaining_skipped(caplog):
    """Clan with Techs Unlocked < sum(trees) logs warning, no prompt."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)
    bot.get_channel = MagicMock(return_value=MagicMock())

    import logging

    with (
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=KNOWLEDGE_ROWS_NEGATIVE),
        ),
        caplog.at_level(logging.WARNING, logger="bot.cogs.tech_selection"),
    ):
        result = await cog.check_and_prompt_all()

    assert result == 0
    assert any("negative" in r.message.lower() for r in caplog.records)
    bot.get_channel.return_value.send.assert_not_called()


async def test_prompts_clan_with_pending():
    """Clan with remaining == 2 gets a prompt; entry stored in _pending."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)

    mock_channel = AsyncMock()
    mock_msg = MagicMock()
    mock_msg.id = 9001
    mock_channel.send = AsyncMock(return_value=mock_msg)
    bot.get_channel = MagicMock(return_value=mock_channel)

    with patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        AsyncMock(return_value=KNOWLEDGE_ROWS_WITH_PENDING),
    ):
        result = await cog.check_and_prompt_all()

    assert result == 1
    mock_channel.send.assert_called_once()
    assert 9001 in cog._pending
    assert cog._pending[9001].clan == "Oda"
    assert cog._pending[9001].remaining == 2


async def test_check_and_prompt_all_db_error_returns_zero():
    """DB fetch failure logs error and returns 0 without raising."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)

    with patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        AsyncMock(side_effect=RuntimeError("DB error")),
    ):
        result = await cog.check_and_prompt_all()

    assert result == 0


async def test_prompt_clan_channel_not_found_skips_silently(caplog):
    """_prompt_clan logs warning and returns without posting when channel not in cache."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)
    bot.get_channel = MagicMock(return_value=None)

    import logging

    with caplog.at_level(logging.WARNING, logger="bot.cogs.tech_selection"):
        await cog._prompt_clan("Oda", 12345, 1, KNOWLEDGE_ROWS_WITH_PENDING[0])

    assert any("channel" in r.message.lower() for r in caplog.records)
    assert len(cog._pending) == 0


# ---------------------------------------------------------------------------
# _handle_tech_button tests
# ---------------------------------------------------------------------------


async def test_orphaned_view_click():
    """Click on message not in _pending → ephemeral 'no longer active', no DB write."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)
    interaction = make_button_interaction(msg_id=9999)
    view = MagicMock()
    view.children = []

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=None),
        ),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()
        ) as mock_update,
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    sent_text = interaction.followup.send.call_args[0][0]
    assert "no longer active" in sent_text.lower()
    mock_update.assert_not_called()


async def test_interaction_deferred_before_db_fetch():
    """Defer must be called before any DB fetch."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 888
    cog._pending[msg_id] = PendingSelection(clan="Oda", channel_id=12345, remaining=1)

    call_order: list[str] = []

    interaction = make_button_interaction(msg_id=msg_id)
    interaction.response.defer = AsyncMock(
        side_effect=lambda **kw: call_order.append("defer")
    )

    async def fake_get_character(db, discord_id):
        call_order.append("db")
        return None

    view = MagicMock()
    view.children = []

    with patch(
        "bot.services.queries.characters.get_character", side_effect=fake_get_character
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    assert call_order.index("defer") < call_order.index("db")


async def test_unauthorized_click_wrong_title():
    """User with non-authorizing title gets ephemeral error; no DB write."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 777
    cog._pending[msg_id] = PendingSelection(clan="Oda", channel_id=12345, remaining=1)

    interaction = make_button_interaction(msg_id=msg_id, user_id=999)
    view = MagicMock()
    view.children = []

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=ROSTER_RETAINER),
        ),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()
        ) as mock_update,
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    interaction.followup.send.assert_called_once()
    sent_text = interaction.followup.send.call_args[0][0]
    assert "daimyo" in sent_text.lower() or "shikibu" in sent_text.lower()
    mock_update.assert_not_called()
    # pending entry NOT removed
    assert msg_id in cog._pending


async def test_unauthorized_click_wrong_faction():
    """User with right title but wrong faction gets ephemeral error."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 776
    cog._pending[msg_id] = PendingSelection(
        clan="Takeda", channel_id=12345, remaining=1
    )

    wrong_clan_daimyo = {**ROSTER_DAIMYO, "faction": "Oda"}

    interaction = make_button_interaction(msg_id=msg_id)
    view = MagicMock()
    view.children = []

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=wrong_clan_daimyo),
        ),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()
        ) as mock_update,
    ):
        await cog._handle_tech_button(interaction, "Takeda", "warfare", view)

    mock_update.assert_not_called()
    assert msg_id in cog._pending


async def test_authorized_click_increments_tree():
    """Daimyo clicks warfare → buttons disabled, update_clan_knowledge called, confirmation posted."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 1001
    cog._pending[msg_id] = PendingSelection(
        clan="Oda", channel_id=555555555, remaining=1
    )

    knowledge_row = {
        "clan": "Oda",
        "knowledge": 1,  # _calc_techs_unlocked(1) == 1; after click allocated 1 → remaining 0
        "expansion": 0,
        "development": 0,
        "warfare": 0,
        "piety": 0,
        "learning": 0,
    }

    mock_channel = AsyncMock()
    bot.get_channel = MagicMock(return_value=mock_channel)

    interaction = make_button_interaction(msg_id=msg_id)
    view = MagicMock()
    view.children = [MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()]

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=ROSTER_DAIMYO),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            AsyncMock(return_value=knowledge_row),
        ),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()
        ) as mock_update,
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    # Buttons disabled
    for btn in view.children:
        assert btn.disabled is True
    interaction.message.edit.assert_called_once()

    # DB updated with incremented warfare
    mock_update.assert_called_once()
    call_kwargs = mock_update.call_args.kwargs
    assert call_kwargs.get("warfare") == 1

    # Confirmation embed sent to channel
    mock_channel.send.assert_called_once()

    # Pending entry removed
    assert msg_id not in cog._pending


async def test_loop_continues_if_remaining():
    """After authorized click, if remaining > 0, a new prompt embed is posted."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 1002
    cog._pending[msg_id] = PendingSelection(
        clan="Oda", channel_id=555555555, remaining=2
    )

    # After click, remaining is still 1 (2 unlocked, 1 allocated after increment)
    knowledge_row = {
        "clan": "Oda",
        "knowledge": 2,  # _calc_techs_unlocked(2) == 2; after click allocated 1 → remaining 1
        "expansion": 0,
        "development": 0,
        "warfare": 0,
        "piety": 0,
        "learning": 0,
    }

    mock_channel = AsyncMock()
    mock_new_msg = MagicMock()
    mock_new_msg.id = 1003
    mock_channel.send = AsyncMock(return_value=mock_new_msg)
    bot.get_channel = MagicMock(return_value=mock_channel)

    interaction = make_button_interaction(msg_id=msg_id)
    view = MagicMock()
    view.children = [MagicMock() for _ in range(5)]

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=ROSTER_DAIMYO),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            AsyncMock(return_value=knowledge_row),
        ),
        patch("bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()),
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    # channel.send called twice: confirmation + new prompt
    assert mock_channel.send.call_count == 2
    # New pending entry created for the new prompt
    assert 1003 in cog._pending
    assert cog._pending[1003].clan == "Oda"


async def test_knowledge_row_missing_after_click_sends_error():
    """If knowledge row not found after authorized click, sends error and returns."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 1005
    cog._pending[msg_id] = PendingSelection(
        clan="Oda", channel_id=555555555, remaining=1
    )

    interaction = make_button_interaction(msg_id=msg_id)
    view = MagicMock()
    view.children = [MagicMock() for _ in range(5)]

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=ROSTER_DAIMYO),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            AsyncMock(return_value=None),
        ),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()
        ) as mock_update,
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    mock_update.assert_not_called()
    interaction.followup.send.assert_called_once()
    assert "error" in interaction.followup.send.call_args[0][0].lower()


async def test_loop_stops_when_done():
    """After authorized click that empties remaining, only confirmation is posted."""
    from bot.cogs.tech_selection import TechSelectionCog, PendingSelection

    bot = make_bot()
    cog = TechSelectionCog(bot)
    msg_id = 1004
    cog._pending[msg_id] = PendingSelection(
        clan="Oda", channel_id=555555555, remaining=1
    )

    # After click remaining is 0 (1 unlocked, 1 allocated after increment)
    knowledge_row = {
        "clan": "Oda",
        "knowledge": 1,  # _calc_techs_unlocked(1) == 1; after click allocated 1 → remaining 0
        "expansion": 0,
        "development": 0,
        "warfare": 0,
        "piety": 0,
        "learning": 0,
    }

    mock_channel = AsyncMock()
    mock_msg = MagicMock()
    mock_msg.id = 9999
    mock_channel.send = AsyncMock(return_value=mock_msg)
    bot.get_channel = MagicMock(return_value=mock_channel)

    interaction = make_button_interaction(msg_id=msg_id)
    view = MagicMock()
    view.children = [MagicMock() for _ in range(5)]

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=ROSTER_DAIMYO),
        ),
        patch(
            "bot.services.queries.knowledge.get_clan_knowledge",
            AsyncMock(return_value=knowledge_row),
        ),
        patch("bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()),
    ):
        await cog._handle_tech_button(interaction, "Oda", "warfare", view)

    # Only one send: the confirmation embed (no new prompt)
    assert mock_channel.send.call_count == 1
    assert msg_id not in cog._pending


# ---------------------------------------------------------------------------
# /tech-check command tests
# ---------------------------------------------------------------------------


async def test_admin_command_prompts_pending_clans():
    """tech-check with 1 clan pending → posts prompt, reports count."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)

    mock_channel = AsyncMock()
    mock_msg = MagicMock()
    mock_msg.id = 5001
    mock_channel.send = AsyncMock(return_value=mock_msg)
    bot.get_channel = MagicMock(return_value=mock_channel)

    interaction = make_interaction()

    with patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        AsyncMock(return_value=KNOWLEDGE_ROWS_WITH_PENDING),
    ):
        await cog.tech_check.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once_with(
        "Prompted 1 clan(s) with pending tech selections.", ephemeral=True
    )


async def test_admin_command_no_pending():
    """tech-check with no pending clans → correct 'none' message."""
    from bot.cogs.tech_selection import TechSelectionCog

    bot = make_bot()
    cog = TechSelectionCog(bot)
    bot.get_channel = MagicMock()

    interaction = make_interaction()

    with patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        AsyncMock(return_value=KNOWLEDGE_ROWS_NO_PENDING),
    ):
        await cog.tech_check.callback(cog, interaction)

    interaction.followup.send.assert_called_once_with(
        "No clans have pending technology selections.", ephemeral=True
    )
