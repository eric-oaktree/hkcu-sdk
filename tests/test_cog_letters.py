from unittest.mock import AsyncMock, MagicMock, patch

import discord

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.db = MagicMock()
    return bot


def make_mock_thread(thread_id: int = 999) -> MagicMock:
    thread = MagicMock(spec=discord.Thread)
    thread.id = thread_id
    thread.send = AsyncMock()
    return thread


def make_mock_channel() -> MagicMock:
    channel = MagicMock(spec=discord.TextChannel)
    channel.guild = MagicMock()
    channel.guild.roles = []
    channel.create_thread = AsyncMock()
    return channel


# ---------------------------------------------------------------------------
# _get_or_create_clan_thread tests
# ---------------------------------------------------------------------------


async def test_returns_thread_when_stored_id_found():
    from bot.cogs.letters import _get_or_create_clan_thread

    bot = make_bot()
    stored_thread = make_mock_thread(thread_id=12345)
    bot.fetch_channel = AsyncMock(return_value=stored_thread)

    with patch(
        "bot.services.queries.letters.get_letter_thread",
        AsyncMock(return_value="12345"),
    ):
        result = await _get_or_create_clan_thread(bot, "Oda")

    assert result is stored_thread
    bot.fetch_channel.assert_awaited_once_with(12345)


async def test_creates_thread_when_no_stored_id():
    from bot.cogs.letters import _get_or_create_clan_thread

    bot = make_bot()
    new_thread = make_mock_thread(thread_id=99999)
    channel = make_mock_channel()
    channel.create_thread = AsyncMock(return_value=new_thread)

    role = MagicMock(spec=discord.Role)
    role.name = "Oda"
    role.mention = "@Oda"
    channel.guild.roles = [role]

    bot.fetch_channel = AsyncMock(return_value=channel)

    with (
        patch(
            "bot.services.queries.letters.get_letter_thread", AsyncMock(return_value="")
        ),
        patch(
            "bot.services.queries.letters.set_letter_thread", AsyncMock()
        ) as mock_set,
    ):
        result = await _get_or_create_clan_thread(bot, "Oda")

    assert result is new_thread
    channel.create_thread.assert_awaited_once_with(
        name="Oda Letters",
        type=discord.ChannelType.private_thread,
    )
    new_thread.send.assert_awaited_once_with("@Oda")
    mock_set.assert_awaited_once_with(bot.db, "Oda", "99999")


async def test_creates_thread_without_mention_when_role_missing():
    from bot.cogs.letters import _get_or_create_clan_thread

    bot = make_bot()
    new_thread = make_mock_thread(thread_id=99999)
    channel = make_mock_channel()
    channel.create_thread = AsyncMock(return_value=new_thread)
    channel.guild.roles = []

    bot.fetch_channel = AsyncMock(return_value=channel)

    with (
        patch(
            "bot.services.queries.letters.get_letter_thread", AsyncMock(return_value="")
        ),
        patch("bot.services.queries.letters.set_letter_thread", AsyncMock()),
    ):
        result = await _get_or_create_clan_thread(bot, "Oda")

    assert result is new_thread
    new_thread.send.assert_awaited_once_with("**Oda Letters**")


async def test_recreates_thread_when_stored_id_invalid():
    from bot.cogs.letters import _get_or_create_clan_thread

    bot = make_bot()
    new_thread = make_mock_thread(thread_id=77777)
    channel = make_mock_channel()
    channel.create_thread = AsyncMock(return_value=new_thread)

    # fetch_channel: first call (stored ID lookup) raises NotFound, second returns channel
    fetch_calls = [discord.NotFound(MagicMock(), "not found"), channel]
    bot.fetch_channel = AsyncMock(side_effect=fetch_calls)

    with (
        patch(
            "bot.services.queries.letters.get_letter_thread",
            AsyncMock(return_value="11111"),
        ),
        patch(
            "bot.services.queries.letters.set_letter_thread", AsyncMock()
        ) as mock_set,
    ):
        result = await _get_or_create_clan_thread(bot, "Oda")

    assert result is new_thread
    mock_set.assert_awaited_once_with(bot.db, "Oda", "77777")


from datetime import datetime, UTC


def make_interaction(user_id: int = 111111111111111111) -> AsyncMock:
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.send_modal = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


# ---------------------------------------------------------------------------
# LetterModal tests
# ---------------------------------------------------------------------------


async def test_modal_rejects_user_not_on_roster():
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    modal = LetterModal(to_clan="Oda", bot=bot)
    modal.content_input = MagicMock(value="Hello")
    interaction = make_interaction()

    with patch(
        "bot.services.queries.characters.get_character", AsyncMock(return_value=None)
    ):
        await modal.on_submit(interaction)

    interaction.followup.send.assert_awaited_once()
    args = interaction.followup.send.call_args
    msg = args.args[0] if args.args else args.kwargs.get("content", "")
    assert "not on the roster" in msg


async def test_modal_writes_row_and_posts_to_thread():
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Nobunaga",
        "title": "Daimyo",
        "faction": "Oda",
        "status": "active",
    }
    mock_thread = MagicMock()
    mock_thread.send = AsyncMock()

    modal = LetterModal(to_clan="Shimaru", bot=bot)
    modal.content_input = MagicMock(value="Greetings from Oda.")
    interaction = make_interaction(user_id=42)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()) as mock_create,
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=mock_thread),
        ),
    ):
        await modal.on_submit(interaction)

    # Letter written via create_letter with correct field values
    mock_create.assert_awaited_once()
    _, letter_data = mock_create.call_args.args
    assert letter_data["sender_discord_id"] == "42"
    assert letter_data["sender_character"] == "Nobunaga"
    assert letter_data["sender_title"] == "Daimyo"
    assert letter_data["sender_clan"] == "Oda"
    assert letter_data["recipient_clan"] == "Shimaru"
    assert letter_data["content"] == "Greetings from Oda."

    # Non-ephemeral post to thread
    mock_thread.send.assert_awaited_once()

    # Ephemeral confirmation to user
    interaction.followup.send.assert_awaited_once()
    confirm_kwargs = interaction.followup.send.call_args.kwargs
    assert confirm_kwargs.get("ephemeral") is True
    confirm_text = confirm_kwargs.get("content") or (
        interaction.followup.send.call_args.args[0]
        if interaction.followup.send.call_args.args
        else ""
    )
    assert "Shimaru" in confirm_text


# ---------------------------------------------------------------------------
# /letter write command tests
# ---------------------------------------------------------------------------

MOCK_CLAN_CHARACTER = {
    "character_name": "Nobunaga",
    "title": "Daimyo",
    "faction": "Oda",
    "status": "active",
}

MOCK_CLANLESS_CHARACTER = {
    "character_name": "Musashi",
    "title": "Ronin",
    "faction": None,
    "status": "active",
}


async def test_write_rejects_user_not_on_roster():
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    with patch(
        "bot.services.queries.characters.get_character", AsyncMock(return_value=None)
    ):
        await cog.write.callback(cog, interaction, to_clan="Oda")

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.call_args.args[0]
    assert "not on the roster" in msg
    assert interaction.response.send_message.call_args.kwargs.get("ephemeral") is True
    interaction.response.send_modal.assert_not_called()


async def test_write_allows_clanless_ronin():
    """Ronin (no faction) can now send letters."""
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=MOCK_CLANLESS_CHARACTER),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
    ):
        await cog.write.callback(cog, interaction, to_clan="Oda")

    interaction.response.send_modal.assert_awaited_once()
    interaction.response.send_message.assert_not_called()


async def test_write_allows_clanless_empty_string_faction():
    """Ronin with empty-string faction can also send letters."""
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    character = {**MOCK_CLANLESS_CHARACTER, "faction": ""}
    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=character),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
    ):
        await cog.write.callback(cog, interaction, to_clan="Oda")

    interaction.response.send_modal.assert_awaited_once()
    interaction.response.send_message.assert_not_called()


async def test_write_rejects_unknown_clan():
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=MOCK_CLAN_CHARACTER),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(
                return_value=[
                    {"clan_name": "Oda"},
                    {"clan_name": "Shimaru"},
                ]
            ),
        ),
    ):
        await cog.write.callback(cog, interaction, to_clan="UnknownClan")

    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.call_args.kwargs.get("ephemeral") is True
    interaction.response.send_modal.assert_not_called()


async def test_write_sends_modal_for_valid_clan():
    from bot.cogs.letters import LettersCog, LetterModal

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=MOCK_CLAN_CHARACTER),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(
                return_value=[
                    {"clan_name": "Oda"},
                    {"clan_name": "Shimaru"},
                ]
            ),
        ),
    ):
        await cog.write.callback(cog, interaction, to_clan="Oda")

    interaction.response.send_modal.assert_awaited_once()
    modal_arg = interaction.response.send_modal.call_args.args[0]
    assert isinstance(modal_arg, LetterModal)
    assert modal_arg.to_clan == "Oda"


# ---------------------------------------------------------------------------
# send_letters helpers
# ---------------------------------------------------------------------------


def make_pending_letter(
    letter_id: int = 1,
    sender_discord_id: str = "1",
    sender_character: str = "Nobunaga",
    sender_title: str = "Daimyo",
    sender_clan: str = "Oda",
    recipient_clan: str = "Shimaru",
    content: str = "Hello",
    created_at=None,
    letter_type: str = "clan",
    recipient_discord_id: str = "",
):
    if created_at is None:
        created_at = datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC)
    return {
        "id": letter_id,
        "sender_discord_id": sender_discord_id,
        "sender_character": sender_character,
        "sender_title": sender_title,
        "sender_clan": sender_clan,
        "recipient_clan": recipient_clan,
        "content": content,
        "created_at": created_at,
        "status": "pending",
        "letter_type": letter_type,
        "recipient_discord_id": recipient_discord_id,
    }


def make_thread_mock():
    t = MagicMock()
    t.send = AsyncMock()
    return t


def make_knowledge_row(clan: str = "Oda", learning: int = 5):
    return {
        "clan": clan,
        "knowledge": 0,
        "techs_unlocked": 0,
        "expansion": 0,
        "development": 0,
        "warfare": 0,
        "piety": 0,
        "learning": learning,
    }


# ---------------------------------------------------------------------------
# send_letters tests
# ---------------------------------------------------------------------------


async def test_send_letters_no_op_when_no_pending():
    from bot.cogs.letters import send_letters

    bot = make_bot()
    mock_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[]),
        ),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=mock_thread),
        ),
    ):
        await send_letters(bot)

    mock_thread.send.assert_not_called()


async def test_send_letters_selects_daimyo_letter_when_learning_lt_3():
    from bot.cogs.letters import send_letters

    bot = make_bot()

    daimyo_letter = make_pending_letter(
        letter_id=1,
        sender_title="Daimyo",
        recipient_clan="Shimaru",
        created_at=datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC),
    )
    # This vassal letter is *newer* than the daimyo letter but should NOT be chosen
    newer_vassal = make_pending_letter(
        letter_id=2,
        sender_title="Samurai",
        recipient_clan="Arima",
        created_at=datetime(2026, 3, 15, 11, 0, 0, tzinfo=UTC),
    )

    knowledge_rows = [make_knowledge_row("Oda", learning=2)]
    mock_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[daimyo_letter, newer_vassal]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=mock_thread),
        ),
    ):
        await send_letters(bot)

    # Exactly one letter sent: recipient post + sender confirmation = 2 calls
    assert mock_thread.send.await_count == 2
    all_calls_str = [str(c) for c in mock_thread.send.call_args_list]
    # The recipient post contains the daimyo title
    assert any("Daimyo" in s for s in all_calls_str)
    # The sender confirmation mentions the recipient clan of the daimyo letter
    assert any("Shimaru" in s for s in all_calls_str)
    # The vassal's recipient clan was NOT sent
    assert not any("Arima" in s for s in all_calls_str)


async def test_send_letters_falls_back_to_most_recent_when_no_daimyo():
    from bot.cogs.letters import send_letters

    bot = make_bot()

    older = make_pending_letter(
        letter_id=1,
        sender_title="Samurai",
        recipient_clan="Shimaru",
        created_at=datetime(2026, 3, 15, 9, 0, 0, tzinfo=UTC),
    )
    newer = make_pending_letter(
        letter_id=2,
        sender_title="Samurai",
        recipient_clan="Arima",
        created_at=datetime(2026, 3, 15, 11, 0, 0, tzinfo=UTC),
    )

    knowledge_rows = [make_knowledge_row("Oda", learning=1)]
    mock_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[older, newer]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=mock_thread),
        ),
    ):
        await send_letters(bot)

    assert mock_thread.send.await_count == 2
    all_calls_str = [str(c) for c in mock_thread.send.call_args_list]
    # The newer letter (to Arima) was selected
    assert any("Arima" in s for s in all_calls_str)
    # The older letter (to Shimaru) was NOT sent
    assert not any("Shimaru" in s for s in all_calls_str)


async def test_send_letters_sends_all_when_learning_gte_3():
    from bot.cogs.letters import send_letters

    bot = make_bot()

    letter_a = make_pending_letter(
        letter_id=1,
        recipient_clan="Shimaru",
        created_at=datetime(2026, 3, 15, 9, 0, 0, tzinfo=UTC),
    )
    letter_b = make_pending_letter(
        letter_id=2,
        sender_discord_id="2",
        recipient_clan="Arima",
        created_at=datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC),
    )

    knowledge_rows = [make_knowledge_row("Oda", learning=3)]
    mock_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter_a, letter_b]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=mock_thread),
        ),
    ):
        await send_letters(bot)

    # 2 letters × (1 recipient post + 1 sender confirmation) = 4 sends
    assert mock_thread.send.await_count == 4


async def test_send_letters_marks_sent_in_db():
    from bot.cogs.letters import send_letters

    bot = make_bot()

    letter = make_pending_letter(
        letter_id=42,
        sender_discord_id="1",
        recipient_clan="Shimaru",
        created_at=datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC),
    )

    knowledge_rows = [make_knowledge_row("Oda", learning=5)]
    mock_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=knowledge_rows),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch(
            "bot.services.queries.letters.mark_letter_sent", AsyncMock()
        ) as mock_mark,
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=mock_thread),
        ),
    ):
        await send_letters(bot)

    mock_mark.assert_awaited_once_with(bot.db, 42)


# ---------------------------------------------------------------------------
# LetterModal: clanless sender
# ---------------------------------------------------------------------------


async def test_modal_clanless_stores_character_name_as_sender_clan():
    """faction=None: sender_clan stored as character name, not empty/null."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Musashi",
        "title": "Ronin",
        "faction": None,
        "status": "active",
    }
    modal = LetterModal(to_clan="Oda", bot=bot)
    modal.content_input = MagicMock(value="Greetings.")
    interaction = make_interaction(user_id=99)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()) as mock_create,
        patch("bot.cogs.letters._get_or_create_clan_thread", AsyncMock()),
    ):
        await modal.on_submit(interaction)

    _, letter_data = mock_create.call_args.args
    assert letter_data["sender_clan"] == "Musashi"


async def test_modal_clanless_posts_to_personal_thread():
    """faction=None: pending-letter notification goes to the personal thread."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Musashi",
        "title": "Ronin",
        "faction": None,
        "status": "active",
    }
    modal = LetterModal(to_clan="Oda", bot=bot)
    modal.content_input = MagicMock(value="Greetings.")
    interaction = make_interaction(user_id=99)

    personal_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread", AsyncMock()
        ) as mock_clan_thread,
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=personal_thread),
        ) as mock_personal,
    ):
        await modal.on_submit(interaction)

    mock_clan_thread.assert_not_called()
    mock_personal.assert_awaited_once_with(bot, "99", "Musashi")
    personal_thread.send.assert_awaited_once()


async def test_modal_clanless_still_sends_ephemeral_confirmation():
    """faction=None: user still receives ephemeral submission confirmation."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Musashi",
        "title": "Ronin",
        "faction": None,
        "status": "active",
    }
    modal = LetterModal(to_clan="Oda", bot=bot)
    modal.content_input = MagicMock(value="Greetings.")
    interaction = make_interaction(user_id=99)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()),
        patch("bot.cogs.letters._get_or_create_clan_thread", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=make_thread_mock()),
        ),
    ):
        await modal.on_submit(interaction)

    interaction.followup.send.assert_awaited_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True
    text = call_kwargs.get("content") or (
        interaction.followup.send.call_args.args[0]
        if interaction.followup.send.call_args.args
        else ""
    )
    assert "Oda" in text


async def test_modal_empty_string_faction_treated_as_clanless():
    """faction='' is treated identically to None: character name as clan, personal thread."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Musashi",
        "title": "Ronin",
        "faction": "",
        "status": "active",
    }
    modal = LetterModal(to_clan="Oda", bot=bot)
    modal.content_input = MagicMock(value="Greetings.")
    interaction = make_interaction(user_id=99)

    personal_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()) as mock_create,
        patch(
            "bot.cogs.letters._get_or_create_clan_thread", AsyncMock()
        ) as mock_get_thread,
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=personal_thread),
        ),
    ):
        await modal.on_submit(interaction)

    _, letter_data = mock_create.call_args.args
    assert letter_data["sender_clan"] == "Musashi"
    mock_get_thread.assert_not_called()


# ---------------------------------------------------------------------------
# send_letters: clanless sender
# ---------------------------------------------------------------------------


async def test_send_letters_clanless_limited_to_most_recent():
    """Ronin sender: only the most-recent letter is dispatched (1 per turn cap)."""
    from bot.cogs.letters import send_letters

    bot = make_bot()

    letter_a = make_pending_letter(
        letter_id=10,
        sender_character="Musashi",
        sender_clan="Musashi",
        recipient_clan="Oda",
        created_at=datetime(2026, 3, 15, 9, 0, 0, tzinfo=UTC),
    )
    letter_b = make_pending_letter(
        letter_id=11,
        sender_character="Musashi",
        sender_clan="Musashi",
        recipient_clan="Shimaru",
        created_at=datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC),
    )

    recipient_thread = make_thread_mock()
    personal_thread = make_thread_mock()
    marked = []

    async def mock_mark_sent(db, letter_id):
        marked.append(letter_id)

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter_a, letter_b]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(
                return_value=[
                    {"clan_name": "Oda"},
                    {"clan_name": "Shimaru"},
                ]
            ),
        ),
        patch(
            "bot.services.queries.letters.mark_letter_sent", side_effect=mock_mark_sent
        ),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=recipient_thread),
        ),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=personal_thread),
        ),
    ):
        await send_letters(bot)

    # Only the most-recent letter (id=11, Shimaru) should be sent
    assert marked == [11]


async def test_send_letters_clanless_sends_to_personal_thread():
    """Clanless sender: recipient gets clan thread post, sender gets personal thread confirmation."""
    from bot.cogs.letters import send_letters

    bot = make_bot()

    letter = make_pending_letter(
        letter_id=10,
        sender_character="Musashi",
        sender_clan="Musashi",
        recipient_clan="Oda",
        created_at=datetime(2026, 3, 15, 9, 0, 0, tzinfo=UTC),
    )

    recipient_thread = make_thread_mock()
    personal_thread = make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=recipient_thread),
        ),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=personal_thread),
        ) as mock_personal,
    ):
        await send_letters(bot)

    # Recipient gets the letter
    recipient_thread.send.assert_awaited_once()
    # Sender gets a personal thread confirmation
    mock_personal.assert_awaited_once_with(bot, letter["sender_discord_id"], "Musashi")
    personal_thread.send.assert_awaited_once()


# ---------------------------------------------------------------------------
# _get_or_create_personal_thread tests
# ---------------------------------------------------------------------------


async def test_personal_thread_returns_stored_thread():
    from bot.cogs.letters import _get_or_create_personal_thread

    bot = make_bot()
    stored_thread = make_mock_thread(thread_id=77777)
    bot.fetch_channel = AsyncMock(return_value=stored_thread)

    with patch(
        "bot.services.queries.letters.get_character_letter_thread",
        AsyncMock(return_value="77777"),
    ):
        result = await _get_or_create_personal_thread(bot, "discord_1", "Musashi")

    assert result is stored_thread
    bot.fetch_channel.assert_awaited_once_with(77777)


async def test_personal_thread_creates_when_no_stored_id():
    from bot.cogs.letters import _get_or_create_personal_thread

    bot = make_bot()
    new_thread = make_mock_thread(thread_id=88888)
    channel = make_mock_channel()
    channel.create_thread = AsyncMock(return_value=new_thread)
    bot.fetch_channel = AsyncMock(return_value=channel)

    with (
        patch(
            "bot.services.queries.letters.get_character_letter_thread",
            AsyncMock(return_value=""),
        ),
        patch(
            "bot.services.queries.letters.set_character_letter_thread", AsyncMock()
        ) as mock_set,
    ):
        result = await _get_or_create_personal_thread(bot, "discord_1", "Musashi")

    assert result is new_thread
    channel.create_thread.assert_awaited_once_with(
        name="Musashi Letters",
        type=discord.ChannelType.private_thread,
    )
    mock_set.assert_awaited_once_with(bot.db, "discord_1", "88888")


# ---------------------------------------------------------------------------
# LetterModal: personal letter type
# ---------------------------------------------------------------------------


async def test_modal_personal_stores_letter_type_and_recipient_id():
    """Personal modal stores letter_type='personal' and recipient_discord_id."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Nobunaga",
        "title": "Daimyo",
        "faction": "Oda",
        "status": "active",
    }
    modal = LetterModal(
        to_clan="Ieyasu",
        bot=bot,
        letter_type="personal",
        recipient_discord_id="9999",
    )
    modal.content_input = MagicMock(value="Private message.")
    interaction = make_interaction(user_id=42)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()) as mock_create,
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=make_thread_mock()),
        ),
    ):
        await modal.on_submit(interaction)

    _, letter_data = mock_create.call_args.args
    assert letter_data["letter_type"] == "personal"
    assert letter_data["recipient_discord_id"] == "9999"
    assert letter_data["recipient_clan"] == "Ieyasu"


async def test_modal_personal_posts_pending_to_sender_personal_thread():
    """Personal letter: pending preview goes to sender's personal thread, not clan thread."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Nobunaga",
        "title": "Daimyo",
        "faction": "Oda",
        "status": "active",
    }
    personal_thread = make_thread_mock()
    modal = LetterModal(
        to_clan="Ieyasu",
        bot=bot,
        letter_type="personal",
        recipient_discord_id="9999",
    )
    modal.content_input = MagicMock(value="Private message.")
    interaction = make_interaction(user_id=42)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()),
        patch("bot.cogs.letters._get_or_create_clan_thread", AsyncMock()) as mock_clan,
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=personal_thread),
        ) as mock_personal,
    ):
        await modal.on_submit(interaction)

    mock_clan.assert_not_called()
    mock_personal.assert_awaited_once_with(bot, "42", "Nobunaga")
    personal_thread.send.assert_awaited_once()


async def test_modal_clan_type_stores_letter_type_clan():
    """Clan letter default: letter_type='clan' stored."""
    from bot.cogs.letters import LetterModal

    bot = make_bot()
    mock_character = {
        "character_name": "Nobunaga",
        "title": "Daimyo",
        "faction": "Oda",
        "status": "active",
    }
    modal = LetterModal(to_clan="Shimaru", bot=bot)
    modal.content_input = MagicMock(value="Hello.")
    interaction = make_interaction(user_id=42)

    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(return_value=mock_character),
        ),
        patch("bot.services.queries.letters.create_letter", AsyncMock()) as mock_create,
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=make_thread_mock()),
        ),
    ):
        await modal.on_submit(interaction)

    _, letter_data = mock_create.call_args.args
    assert letter_data["letter_type"] == "clan"
    assert letter_data["recipient_discord_id"] == ""


# ---------------------------------------------------------------------------
# send_letters: personal letters
# ---------------------------------------------------------------------------


async def test_send_letters_personal_delivered_to_recipient_thread():
    """Personal letter: delivered to recipient's personal thread."""
    from bot.cogs.letters import send_letters

    bot = make_bot()
    letter = make_pending_letter(
        letter_id=20,
        sender_discord_id="1",
        sender_character="Nobunaga",
        sender_clan="Oda",
        recipient_clan="Ieyasu",
        letter_type="personal",
        recipient_discord_id="2",
    )

    recipient_thread = make_thread_mock()
    sender_thread = make_thread_mock()

    async def personal_thread_factory(bot, discord_id, char_name):
        if discord_id == "2":
            return recipient_thread
        return sender_thread

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[make_knowledge_row("Oda", learning=5)]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", AsyncMock()),
        patch("bot.cogs.letters._get_or_create_clan_thread", AsyncMock()) as mock_clan,
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            side_effect=personal_thread_factory,
        ),
    ):
        await send_letters(bot)

    recipient_thread.send.assert_awaited_once()
    msg = recipient_thread.send.call_args.args[0]
    assert "Letter Received" in msg
    assert "Nobunaga" in msg
    mock_clan.assert_not_called()


async def test_send_letters_personal_confirmation_to_sender_personal_thread():
    """Personal letter: sent confirmation goes to sender's personal thread."""
    from bot.cogs.letters import send_letters

    bot = make_bot()
    letter = make_pending_letter(
        letter_id=21,
        sender_discord_id="1",
        sender_character="Nobunaga",
        sender_clan="Oda",
        recipient_clan="Ieyasu",
        letter_type="personal",
        recipient_discord_id="2",
    )

    recipient_thread = make_thread_mock()
    sender_thread = make_thread_mock()

    async def personal_thread_factory(bot, discord_id, char_name):
        if discord_id == "2":
            return recipient_thread
        return sender_thread

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[make_knowledge_row("Oda", learning=5)]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", AsyncMock()),
        patch("bot.cogs.letters._get_or_create_clan_thread", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            side_effect=personal_thread_factory,
        ),
    ):
        await send_letters(bot)

    sender_thread.send.assert_awaited_once()
    msg = sender_thread.send.call_args.args[0]
    assert "Ieyasu" in msg


async def test_send_letters_personal_quota_independent_of_clan_quota():
    """Clan member sends one clan letter and one personal letter — both dispatched."""
    from bot.cogs.letters import send_letters

    bot = make_bot()

    clan_letter = make_pending_letter(
        letter_id=30,
        sender_discord_id="1",
        sender_character="Nobunaga",
        sender_clan="Oda",
        recipient_clan="Shimaru",
        letter_type="clan",
    )
    personal_letter = make_pending_letter(
        letter_id=31,
        sender_discord_id="1",
        sender_character="Nobunaga",
        sender_clan="Oda",
        recipient_clan="Ieyasu",
        letter_type="personal",
        recipient_discord_id="2",
    )

    clan_thread = make_thread_mock()
    personal_thread = make_thread_mock()
    marked = []

    async def mock_mark(db, letter_id):
        marked.append(letter_id)

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[clan_letter, personal_letter]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[make_knowledge_row("Oda", learning=1)]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", side_effect=mock_mark),
        patch(
            "bot.cogs.letters._get_or_create_clan_thread",
            AsyncMock(return_value=clan_thread),
        ),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=personal_thread),
        ),
    ):
        await send_letters(bot)

    assert sorted(marked) == [30, 31]


async def test_send_letters_personal_missing_recipient_skips_delivery():
    """If recipient thread creation fails, letter is NOT marked sent (will retry next turn)."""
    from bot.cogs.letters import send_letters

    bot = make_bot()
    letter = make_pending_letter(
        letter_id=40,
        sender_discord_id="1",
        sender_character="Nobunaga",
        sender_clan="Oda",
        recipient_clan="Ieyasu",
        letter_type="personal",
        recipient_discord_id="9999",
    )

    marked = []

    async def mock_mark(db, letter_id):
        marked.append(letter_id)

    async def failing_personal_thread(bot, discord_id, char_name):
        if discord_id == "9999":
            raise discord.HTTPException(MagicMock(), "User not found")
        return make_thread_mock()

    with (
        patch(
            "bot.services.queries.letters.get_pending_letters",
            AsyncMock(return_value=[letter]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            AsyncMock(return_value=[make_knowledge_row("Oda", learning=5)]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
        patch("bot.services.queries.letters.mark_letter_sent", side_effect=mock_mark),
        patch("bot.cogs.letters._get_or_create_clan_thread", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            side_effect=failing_personal_thread,
        ),
    ):
        await send_letters(bot)  # must not raise

    assert marked == []


# ---------------------------------------------------------------------------
# /letter write: to_player parameter
# ---------------------------------------------------------------------------

MOCK_RECIPIENT_CHARACTER = {
    "character_name": "Ieyasu",
    "title": "Daimyo",
    "faction": "Tokugawa",
    "status": "active",
    "discord_id": "9999",
}


async def test_write_rejects_both_to_clan_and_to_player():
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    await cog.write.callback(cog, interaction, to_clan="Oda", to_player="Ieyasu")

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.call_args.args[0]
    assert "not both" in msg
    assert interaction.response.send_message.call_args.kwargs.get("ephemeral") is True
    interaction.response.send_modal.assert_not_called()


async def test_write_rejects_neither_to_clan_nor_to_player():
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    await cog.write.callback(cog, interaction, to_clan=None, to_player=None)

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.call_args.args[0]
    assert "clan or a player" in msg
    assert interaction.response.send_message.call_args.kwargs.get("ephemeral") is True
    interaction.response.send_modal.assert_not_called()


async def test_write_rejects_unknown_to_player():
    from bot.cogs.letters import LettersCog

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction()

    # get_character called twice: first for sender check, then for recipient lookup
    with patch(
        "bot.services.queries.characters.get_character",
        AsyncMock(side_effect=[MOCK_CLAN_CHARACTER, None]),
    ):
        await cog.write.callback(cog, interaction, to_clan=None, to_player="99999")

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.call_args.args[0]
    assert "not found" in msg
    interaction.response.send_modal.assert_not_called()


async def test_write_opens_personal_modal_with_correct_args():
    from bot.cogs.letters import LettersCog, LetterModal

    bot = make_bot()
    cog = LettersCog(bot)
    interaction = make_interaction(user_id=42)

    # get_character called twice: first for sender check, then for recipient lookup
    with patch(
        "bot.services.queries.characters.get_character",
        AsyncMock(side_effect=[MOCK_CLAN_CHARACTER, MOCK_RECIPIENT_CHARACTER]),
    ):
        await cog.write.callback(cog, interaction, to_clan=None, to_player="9999")

    interaction.response.send_modal.assert_awaited_once()
    modal_arg = interaction.response.send_modal.call_args.args[0]
    assert isinstance(modal_arg, LetterModal)
    assert modal_arg.letter_type == "personal"
    assert modal_arg.recipient_discord_id == "9999"
    assert modal_arg.to_clan == "Ieyasu"
