from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock


@pytest.fixture(autouse=True)
def _capital_under_control(mocker):
    """Default: no capital is lost or besieged. Tests override these as needed."""
    mocker.patch(
        "bot.services.queries.provinces.get_province", new=AsyncMock(return_value=None)
    )
    mocker.patch(
        "bot.services.queries.provinces.get_fortress", new=AsyncMock(return_value=None)
    )


# The capture/execute commands now open panels; their actions live in helpers
# that return the message to show. These shims drive the helpers the way the old
# parameterised commands did, so the rule tests below stay focused on the rules.
async def _old_capture(cog, interaction, target, capture=True, secret=False):
    if capture:
        msg = await cog._attempt_capture(interaction.user.id, target, secret)
    else:
        msg = await cog._release(interaction.user.id, target)
    await interaction.followup.send(msg, ephemeral=True)


async def _old_execute(cog, interaction, target, murder=True, secret=False):
    if murder:
        msg = await cog._queue_execution(interaction.user.id, target, secret)
    else:
        msg = await cog._cancel_execution(interaction.user.id, target)
    await interaction.followup.send(msg, ephemeral=True)


_OLD = {"capture": _old_capture, "execute": _old_execute}


def make_bot():
    bot = MagicMock()
    bot.config.admin_user_ids = [111111111111111111]
    bot.config.guild_id = 999999999
    bot.config.channels = {}
    bot.db = MagicMock()
    bot.webhooks = AsyncMock()
    return bot


def make_interaction(bot=None):
    interaction = AsyncMock()
    interaction.user.id = 123456789
    interaction.user.name = "TestUser"
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client = bot or make_bot()
    return interaction


async def test_time_command_sends_embed(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_turn": 3, "current_year": 1570}),
    )
    mocker.patch(
        "bot.cogs.state._season_for_turn",
        return_value="Winter",
    )

    await cog.time.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True
    embed = call_kwargs.get("embed")
    assert embed is not None
    assert embed.title == "Current Time"
    field_names = [f.name for f in embed.fields]
    assert "Turn" in field_names
    assert "Season" in field_names
    assert "Year" in field_names
    field_values = {f.name: f.value for f in embed.fields}
    assert field_values["Turn"] == "3"
    assert field_values["Season"] == "Winter"
    assert field_values["Year"] == "1570"


async def test_time_command_shows_placeholder_when_no_state(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value=None),
    )

    await cog.time.callback(cog, interaction)

    embed = interaction.followup.send.call_args.kwargs["embed"]
    field_values = {f.name: f.value for f in embed.fields}
    assert field_values["Turn"] == "—"
    assert field_values["Season"] == "—"
    assert field_values["Year"] == "—"


async def test_time_command_handles_db_error(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(side_effect=Exception("db unavailable")),
    )

    await cog.time.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    call_args = interaction.followup.send.call_args
    assert "db unavailable" in call_args.args[0]
    assert call_args.kwargs.get("ephemeral") is True


async def test_clan_mission_status_shows_submitted_and_not_submitted(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 123456789

    invoker_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "mission": "Lead Army",
        "status": "",
    }
    all_chars = [
        {
            "discord_id": "123456789",
            "character_name": "Nobunaga",
            "faction": "Oda",
            "title": "Daimyo",
            "mission": "Lead Army",
            "status": "",
        },
        {
            "discord_id": "987654321",
            "character_name": "Hideyoshi",
            "faction": "Oda",
            "title": "Retainer",
            "mission": "",
            "status": "",
        },
        {
            "discord_id": "111111111",
            "character_name": "Ieyasu",
            "faction": "Oda",
            "title": "Retainer",
            "mission": "Spy",
            "status": "",
        },
        {
            "discord_id": "222222222",
            "character_name": "Kenshin",
            "faction": "Uesugi",
            "title": "Daimyo",
            "mission": "Lead Army",
            "status": "",
        },
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=invoker_row),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=all_chars),
    )

    await cog.clan_mission_status.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True
    embed = call_kwargs.get("embed")
    assert embed is not None
    assert embed.title == "Oda Mission Status"
    field_map = {f.name: f.value for f in embed.fields}
    assert "Nobunaga" in field_map["✅ Submitted"]
    assert "Ieyasu" in field_map["✅ Submitted"]
    assert "Hideyoshi" in field_map["❌ Not Submitted"]
    # foreign clan member must not appear
    assert "Kenshin" not in field_map["✅ Submitted"]
    assert "Kenshin" not in field_map["❌ Not Submitted"]


async def test_clan_mission_status_shows_none_when_all_submitted(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    invoker_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "mission": "Lead Army",
        "status": "",
    }
    all_chars = [
        {
            "discord_id": "123456789",
            "character_name": "Nobunaga",
            "faction": "Oda",
            "title": "Daimyo",
            "mission": "Lead Army",
            "status": "",
        },
        {
            "discord_id": "987654321",
            "character_name": "Hideyoshi",
            "faction": "Oda",
            "title": "Retainer",
            "mission": "Spy",
            "status": "",
        },
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=invoker_row),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=all_chars),
    )

    await cog.clan_mission_status.callback(cog, interaction)

    embed = interaction.followup.send.call_args.kwargs["embed"]
    field_map = {f.name: f.value for f in embed.fields}
    assert field_map["❌ Not Submitted"] == "None"


async def test_clan_mission_status_denied_for_non_daimyo(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    invoker_row = {
        "discord_id": "123456789",
        "character_name": "Hideyoshi",
        "faction": "Oda",
        "title": "Retainer",
        "mission": "",
        "status": "",
    }
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=invoker_row),
    )

    await cog.clan_mission_status.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    call_args = interaction.followup.send.call_args
    assert "Daimyo" in call_args.args[0]
    assert call_args.kwargs.get("ephemeral") is True


async def test_clan_mission_status_denied_when_not_registered(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=None),
    )

    await cog.clan_mission_status.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    call_args = interaction.followup.send.call_args
    assert "not registered" in call_args.args[0]
    assert call_args.kwargs.get("ephemeral") is True


async def test_clan_mission_status_shows_none_when_none_submitted(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    invoker_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "mission": "",
        "status": "",
    }
    all_chars = [
        {
            "discord_id": "123456789",
            "character_name": "Nobunaga",
            "faction": "Oda",
            "title": "Daimyo",
            "mission": "",
            "status": "",
        },
        {
            "discord_id": "987654321",
            "character_name": "Hideyoshi",
            "faction": "Oda",
            "title": "Retainer",
            "mission": "",
            "status": "",
        },
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=invoker_row),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=all_chars),
    )

    await cog.clan_mission_status.callback(cog, interaction)

    embed = interaction.followup.send.call_args.kwargs["embed"]
    field_map = {f.name: f.value for f in embed.fields}
    assert field_map["✅ Submitted"] == "None"


async def test_execute_cancel_deletes_entry(mocker):
    """Cancelling an execute order must delete the entry from the DB."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    roster_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
    }
    existing_entries = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=roster_row),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(return_value=existing_entries),
    )
    delete_mock = mocker.patch(
        "bot.services.queries.queues.delete_murder_entry", new=AsyncMock()
    )

    await _old_execute(cog, interaction, target="222", murder=False, secret=False)

    delete_mock.assert_called_once()
    sent = interaction.followup.send.call_args.args[0]
    assert "cancelled" in sent.lower()


async def test_capture_resolves_immediately_on_success(mocker):
    """capture=True resolves the roll immediately; on success updates character and writes tombstone."""
    import unittest.mock
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.config.channels = {}
    bot.get_channel = MagicMock(return_value=None)
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
        "authority": 5,
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "",
        "title": "Karo",
        "faction": "Oda",
        "authority": 3,
        "current_location": "Kyoto",
    }

    get_char_mock = mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Oda", "capital": "Kyoto"}),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[])
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    add_entry_mock = mocker.patch(
        "bot.services.queries.queues.add_murder_entry", new=AsyncMock()
    )
    mocker.patch(
        "bot.cogs.status._create_jail_thread", new=AsyncMock(return_value="Kyoto")
    )

    with unittest.mock.patch("random.randint", return_value=1):  # guaranteed success
        await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    # update_character called twice: first sets status=captured/authority=0, second sets current_location
    assert update_char_mock.await_count == 2
    first_call_kwargs = update_char_mock.call_args_list[0].kwargs
    assert first_call_kwargs.get("status") == "captured"
    assert "authority" not in first_call_kwargs  # prisoners keep their Authority
    assert first_call_kwargs.get("capturing_clan") == "Oda"

    # tombstone added
    add_entry_mock.assert_called_once()
    assert add_entry_mock.call_args.args[4] == "capture_done"


async def test_capture_resolves_immediately_on_failure(mocker):
    """capture=True on failure writes tombstone and moves target to capital; does not set roster status."""
    import unittest.mock
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.config.channels = {}
    bot.get_channel = MagicMock(return_value=None)
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
        "authority": 1,
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "",
        "title": "Karo",
        "faction": "Oda",
        "authority": 5,
        "current_location": "Kyoto",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Oda", "capital": "Kyoto"}),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[])
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    add_entry_mock = mocker.patch(
        "bot.services.queries.queues.add_murder_entry", new=AsyncMock()
    )

    with unittest.mock.patch("random.randint", return_value=20):  # guaranteed failure
        await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    # tombstone added
    add_entry_mock.assert_called_once()
    assert add_entry_mock.call_args.args[4] == "capture_done"

    # update_character called for target location move (not status)
    update_char_mock.assert_called_once()
    call_kwargs = update_char_mock.call_args.kwargs
    assert "status" not in call_kwargs
    assert call_kwargs.get("current_location") == "Kyoto"


async def test_capture_blocked_if_target_already_in_queue(mocker):
    """Global target check blocks capture if any queue entry already targets this character."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
    }
    existing_entries = [
        {
            "discord_id": "999",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "capture_done",
        }
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=executor_row),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(return_value=existing_entries),
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )

    await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    sent = interaction.followup.send.call_args.args[0]
    assert "already been targeted" in sent.lower()
    update_char_mock.assert_not_called()


async def test_capture_cancel_ignores_tombstone_but_releases_captured_target(mocker):
    """capture=False with only a tombstone falls through to release the captured target."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "captured",
        "title": "Karo",
        "faction": "Oda",
        "capturing_clan": "Oda",
    }
    # Only tombstone (entry_type=capture_done) in queue — not a pending entry
    existing_entries = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "capture_done",
        }
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(return_value=existing_entries),
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )

    await _old_capture(cog, interaction, target="222", capture=False, secret=False)

    update_char_mock.assert_called_once()
    call_kwargs = update_char_mock.call_args.kwargs
    assert call_kwargs.get("status") == "active"


async def test_capture_release_sets_status_active(mocker):
    """capture=False on an already-captured target sets their status to 'active'."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "captured",
        "title": "Karo",
        "faction": "Oda",
        "capturing_clan": "Oda",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )

    await _old_capture(cog, interaction, target="222", capture=False, secret=False)

    update_char_mock.assert_called_once()
    call_kwargs = update_char_mock.call_args.kwargs
    assert call_kwargs.get("status") == "active"


def _release_rows(capturing_clan):
    executor = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "active",
        "title": "Daimyo",
        "faction": "Hojo",
    }
    prisoner = {
        "discord_id": "222",
        "character_name": "Onozaki Yoshimasa",
        "status": "captured",
        "title": "Karo",
        "faction": "Satake",
        "capturing_clan": capturing_clan,
        "jail_thread_id": 555,
    }
    return executor, prisoner


def _mock_release(mocker, executor, prisoner):
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(
            side_effect=lambda _db, did: {"111": executor, "222": prisoner}.get(did)
        ),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[executor, prisoner]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    return mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )


async def test_release_by_captor_clears_prison_state_and_lifts_restrictions(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    resolvers = MagicMock(_lift_prisoner_restrictions=AsyncMock())
    bot.cogs = {"ResolversCog": resolvers}
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows("Hojo")
    update_mock = _mock_release(mocker, executor, prisoner)

    await _old_capture(cog, interaction, target="222", capture=False, secret=False)

    update_mock.assert_awaited_once()
    kwargs = update_mock.call_args.kwargs
    assert kwargs == {
        "status": "active",
        "capturing_clan": None,
        "jail_thread_id": None,
        "captured_resolves": 0,
        "escape_guard_mon": 0,
        "escape_guard_paid": 0,
    }
    resolvers._lift_prisoner_restrictions.assert_awaited_once_with(prisoner)
    assert "released" in interaction.followup.send.call_args.args[0]


async def test_release_accepts_typed_character_name(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.cogs = {"ResolversCog": MagicMock(_lift_prisoner_restrictions=AsyncMock())}
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows("Hojo")
    update_mock = _mock_release(mocker, executor, prisoner)

    await _old_capture(
        cog, interaction, target="onozaki yoshimasa", capture=False, secret=False
    )

    assert update_mock.call_args.args[1] == "222"
    assert update_mock.call_args.kwargs["status"] == "active"


async def test_release_survives_discord_cleanup_failure(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.cogs = {
        "ResolversCog": MagicMock(
            _lift_prisoner_restrictions=AsyncMock(side_effect=RuntimeError("boom"))
        )
    }
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows("Hojo")
    update_mock = _mock_release(mocker, executor, prisoner)

    await _old_capture(cog, interaction, target="222", capture=False, secret=False)

    update_mock.assert_awaited_once()
    sent = interaction.followup.send.call_args.args[0]
    assert "released" in sent and "next resolve" in sent


@pytest.mark.parametrize(
    "captor, expected",
    [("Oda", "not held by your clan"), (None, "no recorded captor")],
)
async def test_release_refused_unless_captor(mocker, captor, expected):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows(captor)
    update_mock = _mock_release(mocker, executor, prisoner)

    await _old_capture(cog, interaction, target="222", capture=False, secret=False)

    update_mock.assert_not_called()
    assert expected in interaction.followup.send.call_args.args[0]


async def test_release_also_cancels_own_pending_execution(mocker):
    """capture=False releases the prisoner rather than only cancelling the execution."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.cogs = {"ResolversCog": MagicMock(_lift_prisoner_restrictions=AsyncMock())}
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows("Hojo")
    update_mock = _mock_release(mocker, executor, prisoner)
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(
            return_value=[
                {
                    "discord_id": "111",
                    "target_discord_id": "222",
                    "secret": False,
                    "entry_type": "execute",
                }
            ]
        ),
    )
    delete_mock = mocker.patch(
        "bot.services.queries.queues.delete_murder_entry", new=AsyncMock()
    )

    await _old_capture(cog, interaction, target="222", capture=False, secret=False)

    delete_mock.assert_awaited_once()
    assert update_mock.call_args.kwargs["status"] == "active"


@pytest.mark.parametrize("command", ["capture", "execute"])
async def test_daimyo_cannot_target_self(mocker, command):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows("Hojo")
    update_mock = _mock_release(mocker, executor, prisoner)

    await _OLD[command](cog, interaction, target="111")

    update_mock.assert_not_called()
    assert "cannot" in interaction.followup.send.call_args.args[0]


async def test_capture_success_clears_target_orders(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, target = _release_rows(None)
    target = {**target, "status": "active", "faction": "Hojo", "mission": "move_army"}
    update_mock = _mock_release(mocker, executor, target)
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"capital": "Musashi"}),
    )
    mocker.patch(
        "bot.cogs.status._create_jail_thread", new=AsyncMock(return_value="Musashi")
    )
    mocker.patch("bot.services.queries.queues.add_murder_entry", new=AsyncMock())
    mocker.patch("random.randint", return_value=1)

    await _old_capture(cog, interaction, target="222")

    first = update_mock.await_args_list[0].kwargs
    assert first["status"] == "captured"
    assert (first["mission"], first["location"], first["order_meta"]) == ("", "", "")


async def test_execute_accepts_own_prisoner_and_typed_name_after_capital_moved(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, prisoner = _release_rows("Hojo")
    prisoner["current_location"] = "Sagami"
    _mock_release(mocker, executor, prisoner)
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"capital": "Musashi"}),
    )
    add_mock = mocker.patch(
        "bot.services.queries.queues.add_murder_entry", new=AsyncMock()
    )

    await _old_execute(cog, interaction, target="Onozaki Yoshimasa")

    add_mock.assert_awaited_once()
    assert add_mock.call_args.args[2] == "222"


async def test_execute_refuses_dead_target(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    executor, target = _release_rows(None)
    _mock_release(mocker, executor, {**target, "status": "dead"})
    add_mock = mocker.patch(
        "bot.services.queries.queues.add_murder_entry", new=AsyncMock()
    )

    await _old_execute(cog, interaction, target="222")

    add_mock.assert_not_called()
    assert "already dead" in interaction.followup.send.call_args.args[0]


async def test_capture_blocked_if_executor_is_captured(mocker):
    """A captured Daimyo cannot issue capture orders."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    captured_executor = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "captured",
        "title": "Daimyo",
        "faction": "Oda",
    }
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=captured_executor),
    )

    await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    call = interaction.followup.send.call_args
    sent = call.kwargs.get("content") or (call.args[0] if call.args else "")
    assert "captured" in sent.lower() or "dead" in sent.lower()


async def test_execute_blocked_if_target_already_in_queue(mocker):
    """Global per-target check: any murder_queue row for the target blocks a new execute."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
    }
    existing_entries = [
        {
            "discord_id": "999",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=executor_row),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(return_value=existing_entries),
    )
    add_mock = mocker.patch(
        "bot.services.queries.queues.add_murder_entry", new=AsyncMock()
    )

    await _old_execute(cog, interaction, target="222", murder=True, secret=False)

    sent = interaction.followup.send.call_args.args[0]
    assert "already been targeted" in sent.lower()
    add_mock.assert_not_called()


async def test_execute_cancel_ignores_capture_done_tombstone(mocker):
    """A capture_done tombstone is not treated as a cancellable execute entry."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
    }
    existing_entries = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "capture_done",
        }
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=executor_row),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(return_value=existing_entries),
    )
    delete_mock = mocker.patch(
        "bot.services.queries.queues.delete_murder_entry", new=AsyncMock()
    )

    await _old_execute(cog, interaction, target="222", murder=False, secret=False)

    sent = interaction.followup.send.call_args.args[0]
    assert "no active" in sent.lower() or "not found" in sent.lower()
    delete_mock.assert_not_called()


async def test_capture_posts_roll_details_to_umpire(mocker):
    """capture=True sends roll details to the umpire channel on both success and failure."""
    import unittest.mock
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.config.channels = {"umpire": "999", "oda_orders": "100"}
    umpire_ch = MagicMock()
    umpire_ch.send = AsyncMock()

    def get_channel(ch_id):
        if int(ch_id) == 999:
            return umpire_ch
        return None

    bot.get_channel = MagicMock(side_effect=get_channel)
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
        "authority": 5,
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "",
        "title": "Karo",
        "faction": "Oda",
        "authority": 3,
        "current_location": "Kyoto",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Oda", "capital": "Kyoto"}),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[])
    )
    mocker.patch("bot.services.queries.characters.update_character", new=AsyncMock())
    mocker.patch("bot.services.queries.queues.add_murder_entry", new=AsyncMock())

    with unittest.mock.patch("random.randint", return_value=5):
        await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    assert umpire_ch.send.await_count == 1
    msg = umpire_ch.send.call_args.args[0]
    assert "Lord A" in msg
    assert "Lord B" in msg
    assert "5" in msg  # roll


async def test_capture_moves_target_to_capital_on_failure(mocker):
    """capture=True failure moves the TARGET's current_location to their clan capital."""
    import unittest.mock
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.config.channels = {}
    bot.get_channel = MagicMock(return_value=None)
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
        "authority": 1,
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "",
        "title": "Karo",
        "faction": "Oda",
        "authority": 5,
        "current_location": "Osaka",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Oda", "capital": "Kyoto"}),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[])
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    mocker.patch("bot.services.queries.queues.add_murder_entry", new=AsyncMock())

    with unittest.mock.patch("random.randint", return_value=20):  # guaranteed failure
        await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    update_char_mock.assert_called_once()
    call_kwargs = update_char_mock.call_args.kwargs
    assert call_kwargs.get("current_location") == "Kyoto"
    # Confirm it was called for the target's discord_id
    assert update_char_mock.call_args.args[1] == "222"


async def test_clan_relations_returns_relation_list(mocker):
    """Lists all diplomatic relations grouped by type in an embed."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    character_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "status": "",
    }
    relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 3,
        },
        {"clan_a": "Date", "clan_b": "Oda", "state": "at_war", "established_turn": 5},
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character_row),
    )
    mocker.patch(
        "bot.services.queries.diplomacy.get_relations_for_clan",
        new=AsyncMock(return_value=relations),
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_turn": 8}),
    )

    await cog.clan_relations.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True
    embed = call_kwargs.get("embed")
    assert embed is not None
    assert "Oda" in embed.title
    field_names = [f.name for f in embed.fields]
    field_values = " ".join(f.value for f in embed.fields)
    assert any("Allied" in n for n in field_names)
    assert any("War" in n for n in field_names)
    assert "Tokugawa" in field_values
    assert "Date" in field_values


async def test_clan_relations_shows_no_relations_when_empty(mocker):
    """Shows a 'No active diplomatic relations' message when the clan has none."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    character_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "status": "",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character_row),
    )
    mocker.patch(
        "bot.services.queries.diplomacy.get_relations_for_clan",
        new=AsyncMock(return_value=[]),
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_turn": 8}),
    )

    await cog.clan_relations.callback(cog, interaction)

    embed = interaction.followup.send.call_args.kwargs["embed"]
    assert "No active" in embed.description


async def test_clan_relations_denied_when_not_registered(mocker):
    """Returns an error if the caller is not on the roster."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=None),
    )

    await cog.clan_relations.callback(cog, interaction)

    call_args = interaction.followup.send.call_args
    assert "not registered" in call_args.args[0]
    assert call_args.kwargs.get("ephemeral") is True


async def test_clan_relations_denied_when_dead_or_captured(mocker):
    """Returns an error if the caller's character is dead or captured."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    character_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "status": "dead",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character_row),
    )

    await cog.clan_relations.callback(cog, interaction)

    call_args = interaction.followup.send.call_args
    assert call_args.kwargs.get("ephemeral") is True
    msg = call_args.args[0]
    assert "dead" in msg.lower() or "captured" in msg.lower()


async def test_capture_success_calls_create_jail_thread_and_posts_capital_in_umpire(
    mocker,
):
    """On successful capture, _create_jail_thread is called with correct args
    and the umpire message includes the capital name."""
    import unittest.mock
    from bot.cogs.status import StatusCog

    bot = make_bot()
    bot.config.channels = {"umpire": "999"}
    bot.config.guild_id = 999999999
    umpire_ch = MagicMock()
    umpire_ch.send = AsyncMock()

    mock_guild = MagicMock()
    bot.get_guild = MagicMock(return_value=mock_guild)

    def get_channel(ch_id):
        if int(ch_id) == 999:
            return umpire_ch
        return None

    bot.get_channel = MagicMock(side_effect=get_channel)
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111

    executor_row = {
        "discord_id": "111",
        "character_name": "Lord A",
        "status": "",
        "title": "Daimyo",
        "faction": "Oda",
        "authority": 5,
    }
    target_row = {
        "discord_id": "222",
        "character_name": "Lord B",
        "status": "",
        "title": "Karo",
        "faction": "Oda",
        "authority": 3,
        "current_location": "Kyoto",
    }

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=[executor_row, target_row]),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Oda", "capital": "Kyoto"}),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[])
    )
    update_char_mock = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    mocker.patch("bot.services.queries.queues.add_murder_entry", new=AsyncMock())

    jail_thread_mock = mocker.patch(
        "bot.cogs.status._create_jail_thread",
        new=AsyncMock(return_value="Kyoto"),
    )

    with unittest.mock.patch("random.randint", return_value=1):  # guaranteed success
        await _old_capture(cog, interaction, target="222", capture=True, secret=False)

    # _create_jail_thread called with (bot, guild, target_discord_id, character_name, faction)
    jail_thread_mock.assert_awaited_once()
    call_args = jail_thread_mock.call_args
    assert call_args.args[0] is bot
    assert call_args.args[1] is mock_guild
    assert call_args.args[2] == "222"
    assert call_args.args[3] == "Lord B"
    assert call_args.args[4] == "Oda"

    # umpire message includes the capital name
    umpire_ch.send.assert_awaited_once()
    umpire_msg = umpire_ch.send.call_args.args[0]
    assert "Kyoto" in umpire_msg

    # update_character called twice: once for status=captured, once for current_location
    assert update_char_mock.await_count == 2
    location_call = update_char_mock.call_args_list[1]
    assert location_call.kwargs.get("current_location") == "Kyoto"


# ---------------------------------------------------------------------------
# /clan transfer-province
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# /clan province-detail
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# /clan titles (grant / revoke helpers)
# ---------------------------------------------------------------------------


async def test_assign_title_strips_title_from_current_holder(mocker):
    """assign_title clears the title from the current holder and assigns it to the target."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    daimyo = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "status": "",
    }
    target = {
        "discord_id": "987654321",
        "character_name": "Katsuie",
        "faction": "Oda",
        "title": "",
        "status": "",
    }
    existing_holder = {
        "discord_id": "111111111",
        "character_name": "Nagahide",
        "faction": "Oda",
        "title": "Hyobu Kyo",
        "status": "",
    }

    def _get_char(db, discord_id):
        return {"123456789": daimyo, "987654321": target}.get(discord_id)

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=_get_char),
    )
    mocker.patch(
        "bot.services.queries.reference.get_all_titles",
        new=AsyncMock(return_value=["Hyobu Kyo", "Okura Kyo", "Shikibu Kyo"]),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[daimyo, target, existing_holder]),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={"warfare": 1}),
    )
    update_char = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    bot.get_guild = MagicMock(return_value=None)

    msg = await cog._grant_title(interaction.user.id, "987654321", "Hyobu Kyo")

    # The existing holder must have their title cleared
    assert any(
        call.args == (bot.db, "111111111") and call.kwargs.get("title") == ""
        for call in update_char.call_args_list
    ), "Expected update_character to clear the title from the existing holder"
    # The target must receive the title
    assert any(
        call.args == (bot.db, "987654321") and call.kwargs.get("title") == "Hyobu Kyo"
        for call in update_char.call_args_list
    ), "Expected update_character to assign the title to the target"
    assert "Katsuie" in msg
    assert "Hyobu Kyo" in msg


async def test_assign_title_succeeds_when_no_one_else_holds_title(mocker):
    """assign_title succeeds when the title is not yet held by any faction member."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    daimyo = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "status": "",
    }
    target = {
        "discord_id": "987654321",
        "character_name": "Katsuie",
        "faction": "Oda",
        "title": "",
        "status": "",
    }
    other_member = {
        "discord_id": "111111111",
        "character_name": "Nagahide",
        "faction": "Oda",
        "title": "",
        "status": "",
    }

    def _get_char(db, discord_id):
        return {"123456789": daimyo, "987654321": target}.get(discord_id)

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=_get_char),
    )
    mocker.patch(
        "bot.services.queries.reference.get_all_titles",
        new=AsyncMock(return_value=["Hyobu Kyo", "Okura Kyo", "Shikibu Kyo"]),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[daimyo, target, other_member]),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={"warfare": 1}),
    )
    update_char = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    bot.get_guild = MagicMock(return_value=None)

    msg = await cog._grant_title(interaction.user.id, "987654321", "Hyobu Kyo")

    update_char.assert_awaited_once_with(bot.db, "987654321", title="Hyobu Kyo")
    assert "Katsuie" in msg
    assert "Hyobu Kyo" in msg


async def test_assign_title_to_npc_does_not_crash_on_role_lookup(mocker):
    """An NPC has no real Discord account — assigning it a title must not try
    to int() its synthetic discord_id when syncing Discord roles."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    daimyo = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "status": "",
    }
    npc_target = {
        "discord_id": "npc:deadbeef",
        "character_name": "Oda Retainer",
        "faction": "Oda",
        "title": "",
        "status": "",
    }

    def _get_char(db, discord_id):
        return {"123456789": daimyo, "npc:deadbeef": npc_target}.get(discord_id)

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=_get_char),
    )
    mocker.patch(
        "bot.services.queries.reference.get_all_titles",
        new=AsyncMock(return_value=["Hyobu Kyo", "Okura Kyo", "Shikibu Kyo"]),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[daimyo, npc_target]),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={"warfare": 1}),
    )
    mocker.patch("bot.services.queries.characters.update_character", new=AsyncMock())
    guild = MagicMock()
    bot.get_guild = MagicMock(return_value=guild)

    msg = await cog._grant_title(interaction.user.id, "npc:deadbeef", "Hyobu Kyo")

    guild.get_member.assert_not_called()
    assert not msg.startswith("Error:"), f"command raised instead of completing: {msg}"
    assert "Oda Retainer" in msg
    assert "Hyobu Kyo" in msg


async def test_title_candidates_include_npcs(mocker):
    """NPC clan members must be offered as title targets; dead/captured,
    Daimyo and other-faction characters must not."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 123456789

    daimyo = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "status": "",
    }
    roster = [
        daimyo,
        {
            "discord_id": "987654321",
            "character_name": "Katsuie",
            "faction": "Oda",
            "title": "",
            "status": "",
        },
        {
            "discord_id": "npc:deadbeef",
            "character_name": "Oda Retainer",
            "faction": "Oda",
            "title": "",
            "status": "",
        },
        {
            "discord_id": "npc:cafef00d",
            "character_name": "Fallen Retainer",
            "faction": "Oda",
            "title": "",
            "status": "dead",
        },
        {
            "discord_id": "npc:0badf00d",
            "character_name": "Takeda Retainer",
            "faction": "Takeda",
            "title": "",
            "status": "",
        },
    ]
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=daimyo),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=roster),
    )

    mocker.patch(
        "bot.services.queries.reference.get_all_titles",
        new=AsyncMock(return_value=["Daimyo", "Hyobu Kyo"]),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={}),
    )
    court = await cog._court("Oda")

    assert {m["id"] for m in court["members"]} == {"987654321", "npc:deadbeef"}


async def test_province_detail_shows_embed_for_controlled_province(mocker):
    """Province controlled by the user's faction returns an embed."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    character = {"discord_id": "123456789", "faction": "Oda"}
    province = {
        "province_name": "Owari",
        "province_owner": "Oda",
        "controlled_by": "Oda",
    }
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_province",
        new=AsyncMock(return_value=province),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_fortress", new=AsyncMock(return_value=None)
    )

    await cog.province_detail.callback(cog, interaction, province="Owari")

    embed = interaction.followup.send.call_args.kwargs.get("embed")
    assert embed is not None
    assert embed.title == "Owari"


async def test_clan_check_knowledge_shows_fortress_points(mocker):
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    character = {"discord_id": "123456789", "faction": "Oda", "status": ""}
    k_row = {
        "clan": "Oda",
        "knowledge": 6,
        "expansion": 1,
        "development": 0,
        "warfare": 1,
        "piety": 0,
        "learning": 0,
    }
    clan_row = {"clan_name": "Oda", "fortress_points": 3}

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value=k_row),
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan", new=AsyncMock(return_value=clan_row)
    )

    await cog.clan_check_knowledge.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True
    embed = call_kwargs.get("embed")
    assert embed is not None
    field_map = {f.name: f.value for f in embed.fields}
    assert "fortress_points" in field_map, "fortress_points field missing from embed"
    assert field_map["fortress_points"] == "3"


async def test_province_detail_rejects_province_not_controlled_by_faction(mocker):
    """Province controlled by a different faction is rejected with an error."""
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)

    character = {"discord_id": "123456789", "faction": "Oda"}
    province = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Tokugawa",
    }
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_province",
        new=AsyncMock(return_value=province),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_fortress", new=AsyncMock(return_value=None)
    )

    await cog.province_detail.callback(cog, interaction, province="Kyoto")

    msg = interaction.followup.send.call_args.args[0]
    assert "not controlled by your clan" in msg.lower()


def _capture_setup(mocker, target_overrides=None, armies=None):
    """Hojo's Daimyo at Musashi targeting a foreign character standing there."""
    executor, target = _release_rows(None)
    target = {
        **target,
        "status": "active",
        "current_location": "Musashi",
        **(target_overrides or {}),
    }
    update_mock = _mock_release(mocker, executor, target)
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"capital": "Musashi"}),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies",
        new=AsyncMock(return_value=armies or []),
    )
    mocker.patch(
        "bot.cogs.status._create_jail_thread", new=AsyncMock(return_value="Musashi")
    )
    add_mock = mocker.patch(
        "bot.services.queries.queues.add_murder_entry", new=AsyncMock()
    )
    mocker.patch("random.randint", return_value=1)
    return update_mock, add_mock


def _status_cog():
    from bot.cogs.status import StatusCog

    bot = make_bot()
    cog = StatusCog(bot)
    interaction = make_interaction(bot)
    interaction.user.id = 111
    return cog, interaction


@pytest.mark.parametrize("command", ["capture", "execute"])
async def test_lost_capital_blocks_capture_and_execute(mocker, command):
    cog, interaction = _status_cog()
    update_mock, add_mock = _capture_setup(mocker)
    mocker.patch(
        "bot.services.queries.provinces.get_province",
        new=AsyncMock(return_value={"controlled_by": "Miyoshi"}),
    )

    await _OLD[command](cog, interaction, target="222")

    update_mock.assert_not_called()
    add_mock.assert_not_called()
    assert "does not control its capital" in interaction.followup.send.call_args.args[0]


@pytest.mark.parametrize("controller", ["Hojo", "", None])
async def test_controlled_capital_allows_capture(mocker, controller):
    cog, interaction = _status_cog()
    update_mock, _ = _capture_setup(mocker)
    mocker.patch(
        "bot.services.queries.provinces.get_province",
        new=AsyncMock(return_value={"controlled_by": controller}),
    )

    await _old_capture(cog, interaction, target="222")

    assert update_mock.await_args_list[0].kwargs["status"] == "captured"


async def test_release_still_works_after_capital_is_lost(mocker):
    cog, interaction = _status_cog()
    cog.bot.cogs = {"ResolversCog": MagicMock(_lift_prisoner_restrictions=AsyncMock())}
    executor, prisoner = _release_rows("Hojo")
    update_mock = _mock_release(mocker, executor, prisoner)
    mocker.patch(
        "bot.services.queries.provinces.get_province",
        new=AsyncMock(return_value={"controlled_by": "Miyoshi"}),
    )

    await _old_capture(cog, interaction, target="222", capture=False)

    assert update_mock.call_args.kwargs["status"] == "active"


_SIEGE_ARMY = {
    "army_name": "Besiegers",
    "leader_id": "222",
    "location": "Musashi",
    "clan": "Satake",
    "samurai": 5,
}


async def test_leader_of_besieging_army_cannot_be_captured(mocker):
    cog, interaction = _status_cog()
    update_mock, add_mock = _capture_setup(mocker, armies=[_SIEGE_ARMY])
    mocker.patch(
        "bot.services.queries.provinces.get_fortress",
        new=AsyncMock(return_value={"siege_status": "Besieged"}),
    )

    await _old_capture(cog, interaction, target="222")

    update_mock.assert_not_called()
    add_mock.assert_not_called()
    assert "cannot be captured" in interaction.followup.send.call_args.args[0]


@pytest.mark.parametrize(
    "siege_status, army_overrides",
    [
        ("", {}),  # no siege
        ("Besieged", {"leader_id": "333"}),  # someone else leads it
        ("Besieged", {"location": "Sagami"}),  # their army is elsewhere
        ("Besieged", {"clan": "Hojo"}),  # leads the capturing clan's own army
        ("Besieged", {"samurai": 0}),  # no combat units, so not besieging
    ],
)
async def test_capture_allowed_when_target_is_not_leading_the_siege(
    mocker, siege_status, army_overrides
):
    cog, interaction = _status_cog()
    update_mock, _ = _capture_setup(mocker, armies=[{**_SIEGE_ARMY, **army_overrides}])
    mocker.patch(
        "bot.services.queries.provinces.get_fortress",
        new=AsyncMock(return_value={"siege_status": siege_status}),
    )

    await _old_capture(cog, interaction, target="222")

    assert update_mock.await_args_list[0].kwargs["status"] == "captured"


async def test_leader_of_besieging_army_cannot_be_executed(mocker):
    cog, interaction = _status_cog()
    _, add_mock = _capture_setup(mocker, armies=[_SIEGE_ARMY])
    mocker.patch(
        "bot.services.queries.provinces.get_fortress",
        new=AsyncMock(return_value={"siege_status": "Besieged"}),
    )

    await _old_execute(cog, interaction, target="222")

    add_mock.assert_not_called()
    assert "cannot be executed" in interaction.followup.send.call_args.args[0]


@pytest.mark.parametrize(
    "siege_status, army_overrides",
    [
        ("", {}),  # no siege
        ("Besieged", {"leader_id": "333"}),  # someone else leads it
        ("Besieged", {"clan": "Hojo"}),  # leads the executing clan's own army
    ],
)
async def test_execute_allowed_when_target_is_not_leading_the_siege(
    mocker, siege_status, army_overrides
):
    cog, interaction = _status_cog()
    _, add_mock = _capture_setup(mocker, armies=[{**_SIEGE_ARMY, **army_overrides}])
    mocker.patch(
        "bot.services.queries.provinces.get_fortress",
        new=AsyncMock(return_value={"siege_status": siege_status}),
    )

    await _old_execute(cog, interaction, target="222")

    add_mock.assert_awaited_once()


async def test_cancelling_execution_of_besieging_leader_still_works(mocker):
    cog, interaction = _status_cog()
    _capture_setup(mocker, armies=[_SIEGE_ARMY])
    mocker.patch(
        "bot.services.queries.provinces.get_fortress",
        new=AsyncMock(return_value={"siege_status": "Besieged"}),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(
            return_value=[
                {
                    "discord_id": "111",
                    "target_discord_id": "222",
                    "secret": False,
                    "entry_type": "execute",
                }
            ]
        ),
    )
    delete_mock = mocker.patch(
        "bot.services.queries.queues.delete_murder_entry", new=AsyncMock()
    )

    await _old_execute(cog, interaction, target="222", murder=False)

    delete_mock.assert_awaited_once()
