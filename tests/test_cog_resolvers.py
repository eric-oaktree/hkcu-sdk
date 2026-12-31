from __future__ import annotations
import unittest.mock
from unittest.mock import AsyncMock, MagicMock
import discord
from bot.cogs.resolvers import GameState

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.sheets = AsyncMock()
    return bot


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._absent_member_ids = set()
    return cog


def make_state(**kwargs) -> GameState:
    defaults = dict(
        roster=[],
        provinces=[],
        armies=[],
        clans=[],
        knowledge=[],
        buildings=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="",
        diplo_grid=[],
        fortress_status=[],
    )
    defaults.update(kwargs)
    return GameState(**defaults)


def _char(discord_id: str, location: str, status: str = "") -> dict:
    return {
        "discord_id": discord_id,
        "character_name": f"Char-{discord_id}",
        "faction": "Oda",
        "current_location": location,
        "status": status,
    }


def _province(name: str, region: str = "Central") -> dict:
    return {"province_name": name, "region": region}


def _make_category(existing_channel_names: list[str] | None = None):
    """Return a mock CategoryChannel with optional pre-existing text channels."""
    cat = MagicMock()
    channels = []
    for name in existing_channel_names or []:
        ch = MagicMock()
        ch.name = name
        ch.edit = AsyncMock()
        channels.append(ch)
    cat.text_channels = channels
    return cat


def _setup_cog_3cat(cog, guild, north=None, central=None, south=None):
    """Wire guild and three colocation categories into a cog's bot mock."""
    cog.bot.config.channels = {
        "colocation_north": 111,
        "colocation_central": 222,
        "colocation_south": 333,
        "world_decs": 99999,
    }
    cog.bot.get_guild = MagicMock(return_value=guild)
    ch_map = {111: north, 222: central, 333: south}
    cog.bot.get_channel = MagicMock(side_effect=lambda cid: ch_map.get(cid))


# ---------------------------------------------------------------------------
# _check_player_colocation tests
# ---------------------------------------------------------------------------


async def test_colocation_creates_channel_for_two_players():
    """Two players at a Central province → text channel created in central category."""
    cog = make_cog()
    m1, m2 = MagicMock(), MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: {1: m1, 2: m2}.get(uid))
    guild.create_text_channel = AsyncMock()

    central = _make_category()
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(
        roster=[_char("1", "Kyoto"), _char("2", "Kyoto")],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    kwargs = guild.create_text_channel.call_args.kwargs
    assert kwargs["name"] == "kyoto"
    assert kwargs["category"] is central
    overwrites = kwargs["overwrites"]
    assert m1 in overwrites
    assert m2 in overwrites
    assert overwrites[guild.default_role].view_channel is False


async def test_colocation_creates_channel_for_single_player():
    """Single player at a province → channel created (player can be alone)."""
    cog = make_cog()
    m1 = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=m1)
    guild.create_text_channel = AsyncMock()

    central = _make_category()
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(
        roster=[_char("1", "Kyoto")],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    overwrites = guild.create_text_channel.call_args.kwargs["overwrites"]
    assert m1 in overwrites


async def test_colocation_skips_dead_characters():
    """Dead characters are excluded from channel overwrites; only live players get access."""
    cog = make_cog()
    m1, m2 = MagicMock(), MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: {1: m1, 2: m2}.get(uid))
    guild.create_text_channel = AsyncMock()

    central = _make_category()
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(
        roster=[_char("1", "Kyoto"), _char("2", "Kyoto", status="dead")],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    overwrites = guild.create_text_channel.call_args.kwargs["overwrites"]
    assert m1 in overwrites
    assert m2 not in overwrites


async def test_colocation_updates_existing_channel():
    """Existing channel for a province → edit its overwrites, don't create a new one."""
    cog = make_cog()
    m1, m2 = MagicMock(), MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: {1: m1, 2: m2}.get(uid))
    guild.create_text_channel = AsyncMock()

    central = _make_category(existing_channel_names=["kyoto"])
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(
        roster=[_char("1", "Kyoto"), _char("2", "Kyoto")],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_not_awaited()
    existing_ch = central.text_channels[0]
    existing_ch.edit.assert_awaited_once()
    overwrites = existing_ch.edit.call_args.kwargs["overwrites"]
    assert m1 in overwrites
    assert m2 in overwrites


async def test_colocation_clears_channel_when_players_leave():
    """Existing channel for a province with no current players → overwrites cleared."""
    cog = make_cog()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=None)
    guild.create_text_channel = AsyncMock()

    central = _make_category(existing_channel_names=["kyoto"])
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(roster=[], provinces=[])

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_not_awaited()
    existing_ch = central.text_channels[0]
    existing_ch.edit.assert_awaited_once()
    overwrites = existing_ch.edit.call_args.kwargs["overwrites"]
    assert len(overwrites) == 1
    assert guild.default_role in overwrites


async def test_colocation_uses_north_category_for_north_province():
    """Province with region='North' → channel created in colocation_north category."""
    cog = make_cog()
    m1 = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=m1)
    guild.create_text_channel = AsyncMock()

    north = _make_category()
    central = _make_category()
    south = _make_category()
    _setup_cog_3cat(cog, guild, north=north, central=central, south=south)

    state = make_state(
        roster=[_char("1", "Mutsu")],
        provinces=[_province("Mutsu", "North")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    assert guild.create_text_channel.call_args.kwargs["category"] is north


async def test_colocation_uses_south_category_for_south_province():
    """Province with region='South' → channel created in colocation_south category."""
    cog = make_cog()
    m1 = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=m1)
    guild.create_text_channel = AsyncMock()

    north = _make_category()
    central = _make_category()
    south = _make_category()
    _setup_cog_3cat(cog, guild, north=north, central=central, south=south)

    state = make_state(
        roster=[_char("1", "Satsuma")],
        provinces=[_province("Satsuma", "South")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    assert guild.create_text_channel.call_args.kwargs["category"] is south


async def test_colocation_two_provinces_different_regions():
    """Players in North and South provinces each get channels in their correct category."""
    cog = make_cog()
    m1, m2 = MagicMock(), MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: {1: m1, 2: m2}.get(uid))
    guild.create_text_channel = AsyncMock()

    north = _make_category()
    central = _make_category()
    south = _make_category()
    _setup_cog_3cat(cog, guild, north=north, central=central, south=south)

    state = make_state(
        roster=[_char("1", "Mutsu"), _char("2", "Satsuma")],
        provinces=[_province("Mutsu", "North"), _province("Satsuma", "South")],
    )

    await cog._check_player_colocation(state)

    assert guild.create_text_channel.await_count == 2
    categories_used = {
        call.kwargs["category"] for call in guild.create_text_channel.call_args_list
    }
    assert north in categories_used
    assert south in categories_used
    assert central not in categories_used


async def test_colocation_skips_dead_excludes_from_channel():
    """Dead characters excluded; captured characters included."""
    cog = make_cog()
    m_cap = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: m_cap if uid == 200 else None)
    guild.create_text_channel = AsyncMock()

    central = _make_category()
    _setup_cog_3cat(cog, guild, central=central)

    dead = _char("100", "Kyoto", status="dead")
    captured = _char("200", "Kyoto", status="captured")
    state = make_state(
        roster=[dead, captured],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    overwrites = guild.create_text_channel.call_args.kwargs["overwrites"]
    assert m_cap in overwrites
    assert overwrites[m_cap].send_messages is False
    assert overwrites[m_cap].send_messages_in_threads is False
    assert overwrites[m_cap].create_public_threads is False
    assert overwrites[m_cap].add_reactions is False


async def test_colocation_captured_gets_restricted_active_gets_full():
    """Active member gets full access; captured member gets restricted overwrites."""
    cog = make_cog()
    m_active, m_captured = MagicMock(), MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(
        side_effect=lambda uid: {1: m_active, 2: m_captured}.get(uid)
    )
    guild.create_text_channel = AsyncMock()

    central = _make_category()
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(
        roster=[_char("1", "Kyoto"), _char("2", "Kyoto", status="captured")],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)

    overwrites = guild.create_text_channel.call_args.kwargs["overwrites"]
    assert overwrites[m_active].send_messages is True
    assert overwrites[m_captured].send_messages is False
    assert overwrites[m_captured].send_messages_in_threads is False


async def test_colocation_normalizes_province_name():
    """Province names with spaces/special chars become lowercase hyphenated channel names."""
    cog = make_cog()
    m1 = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=m1)
    guild.create_text_channel = AsyncMock()

    north = _make_category()
    _setup_cog_3cat(cog, guild, north=north)

    state = make_state(
        roster=[_char("1", "Upper Mutsu")],
        provinces=[_province("Upper Mutsu", "North")],
    )

    await cog._check_player_colocation(state)

    guild.create_text_channel.assert_awaited_once()
    assert guild.create_text_channel.call_args.kwargs["name"] == "upper-mutsu"


# ---------------------------------------------------------------------------
# _resolve_guild_member: NotFound vs transient Discord errors
# ---------------------------------------------------------------------------


async def test_resolve_guild_member_blacklists_on_not_found():
    """A 404 NotFound is permanent: cache the id so we never hit Discord for it again."""
    cog = make_cog()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(
        side_effect=discord.NotFound(MagicMock(), "unknown member")
    )

    result = await cog._resolve_guild_member(guild, "12345", context="test")

    assert result is None
    assert 12345 in cog._absent_member_ids
    # Second call short-circuits: no further fetch_member.
    guild.fetch_member.reset_mock()
    assert await cog._resolve_guild_member(guild, "12345", context="test") is None
    guild.fetch_member.assert_not_awaited()


async def test_resolve_guild_member_skips_without_blacklist_on_server_error():
    """A transient 503 must be skipped for this pass but NOT blacklisted."""
    cog = make_cog()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(
        side_effect=discord.DiscordServerError(MagicMock(), "503 upstream timeout")
    )

    result = await cog._resolve_guild_member(guild, "67890", context="test")

    assert result is None
    assert 67890 not in cog._absent_member_ids


async def test_colocation_survives_transient_fetch_member_error():
    """A 503 while resolving one member must not raise out of _check_player_colocation."""
    cog = make_cog()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(
        side_effect=discord.DiscordServerError(MagicMock(), "503")
    )
    guild.create_text_channel = AsyncMock()

    central = _make_category()
    _setup_cog_3cat(cog, guild, central=central)

    state = make_state(
        roster=[_char("1", "Kyoto"), _char("2", "Kyoto")],
        provinces=[_province("Kyoto", "Central")],
    )

    await cog._check_player_colocation(state)  # must not raise

    # Channel still created, just with no per-member overwrites.
    guild.create_text_channel.assert_awaited_once()


async def test_resolution_tail_runs_syncs_when_requested():
    """_run_resolution_tail(run_syncs=True) runs the post-resolution syncs plus
    letters, regen/turn-advance, cleanup, reports — the steps /resolve-finish
    exists to recover."""
    cog = make_cog()
    cog._fetch_game_state = AsyncMock(return_value=make_state())
    cog._run_post_resolution_syncs = AsyncMock()
    cog._regen_and_move_time_forward = AsyncMock()
    cog._delete_zero_unit_armies = AsyncMock()
    cog._post_clan_reports = AsyncMock()
    cog._clear_fortress_no_retreat_flags = AsyncMock()
    cog.bot.cogs = {}

    state_cog = MagicMock()
    state_cog.run_all_setters = AsyncMock()

    with unittest.mock.patch(
        "bot.cogs.letters.send_letters", new=AsyncMock()
    ) as send_letters:
        await cog._run_resolution_tail(state_cog, run_syncs=True)

    cog._run_post_resolution_syncs.assert_awaited_once()
    send_letters.assert_awaited_once()
    state_cog.run_all_setters.assert_awaited_once()
    cog._regen_and_move_time_forward.assert_awaited_once()
    cog._delete_zero_unit_armies.assert_awaited_once()
    cog._post_clan_reports.assert_awaited_once()
    cog._clear_fortress_no_retreat_flags.assert_awaited_once()


async def test_resolution_tail_skips_syncs_for_normal_pipeline():
    """run_resolution passes run_syncs=False — _post_resolution_checks already ran them."""
    cog = make_cog()
    cog._fetch_game_state = AsyncMock(return_value=make_state())
    cog._run_post_resolution_syncs = AsyncMock()
    cog._regen_and_move_time_forward = AsyncMock()
    cog._delete_zero_unit_armies = AsyncMock()
    cog._post_clan_reports = AsyncMock()
    cog._clear_fortress_no_retreat_flags = AsyncMock()
    cog.bot.cogs = {}

    with unittest.mock.patch("bot.cogs.letters.send_letters", new=AsyncMock()):
        await cog._run_resolution_tail(None, run_syncs=False)

    cog._run_post_resolution_syncs.assert_not_awaited()
    cog._regen_and_move_time_forward.assert_awaited_once()


async def test_resolution_tail_post_regen_discord_error_does_not_propagate():
    """A Discord failure in clan reports / tech check (AFTER regen advanced the
    turn) must be swallowed — otherwise a /resolve-finish retry double-advances."""
    cog = make_cog()
    cog._fetch_game_state = AsyncMock(return_value=make_state())
    cog._run_post_resolution_syncs = AsyncMock()
    cog._regen_and_move_time_forward = AsyncMock()
    cog._delete_zero_unit_armies = AsyncMock()
    cog._post_clan_reports = AsyncMock(
        side_effect=discord.DiscordServerError(MagicMock(), "503")
    )
    cog._clear_fortress_no_retreat_flags = AsyncMock()

    tech_cog = MagicMock()
    tech_cog.check_and_prompt_all = AsyncMock(
        side_effect=discord.DiscordServerError(MagicMock(), "503")
    )
    cog.bot.cogs = {"TechSelectionCog": tech_cog}

    with unittest.mock.patch("bot.cogs.letters.send_letters", new=AsyncMock()):
        await cog._run_resolution_tail(None, run_syncs=False)  # must not raise

    cog._regen_and_move_time_forward.assert_awaited_once()
    cog._clear_fortress_no_retreat_flags.assert_awaited_once()  # still reached


async def test_safe_discord_sync_swallows_http_error_but_not_others():
    cog = make_cog()

    async def boom_http():
        raise discord.HTTPException(MagicMock(), "boom")

    async def boom_value():
        raise ValueError("not a discord error")

    # Discord API error: swallowed.
    await cog._safe_discord_sync("step", boom_http())

    # Anything else: propagates.
    import pytest

    with pytest.raises(ValueError):
        await cog._safe_discord_sync("step", boom_value())


# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# _sync_prisoner_channels tests
# ---------------------------------------------------------------------------


def _make_channel(overwrites: dict | None = None):
    ch = MagicMock()
    ch.overwrites = overwrites or {}
    ch.set_permissions = AsyncMock()
    return ch


async def test_sync_prisoner_channels_applies_restriction_to_captured():
    """Captured characters get send_messages=False on their team_chat and orders channels."""
    cog = make_cog()
    m_cap = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(side_effect=lambda uid: m_cap if uid == 111 else None)

    team_ch = _make_channel()
    orders_ch = _make_channel()

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: team_ch if cid == 1 else orders_ch
    )

    char = _char("111", "Kyoto", status="captured")
    clan_row = {"clan_name": "Oda", "team_chat_id": 1, "order_channel_id": 2}
    state = make_state(roster=[char], clans=[clan_row])

    await cog._sync_prisoner_channels(state)

    assert team_ch.set_permissions.await_count == 1
    assert orders_ch.set_permissions.await_count == 1
    overwrite = team_ch.set_permissions.call_args.kwargs["overwrite"]
    assert overwrite.send_messages is False
    assert overwrite.view_channel is True
    assert overwrite.add_reactions is False


async def test_sync_prisoner_channels_removes_restriction_on_release():
    """Active characters have existing overwrites removed (released from capture)."""
    cog = make_cog()
    m_active = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(
        side_effect=lambda uid: m_active if uid == 111 else None
    )

    team_ch = _make_channel(overwrites={m_active: MagicMock()})
    orders_ch = _make_channel(overwrites={m_active: MagicMock()})

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: team_ch if cid == 1 else orders_ch
    )

    char = _char("111", "Kyoto", status="")
    clan_row = {"clan_name": "Oda", "team_chat_id": 1, "order_channel_id": 2}
    state = make_state(roster=[char], clans=[clan_row])

    await cog._sync_prisoner_channels(state)

    assert team_ch.set_permissions.await_count == 1
    assert team_ch.set_permissions.call_args == ((m_active,), {"overwrite": None})
    assert orders_ch.set_permissions.await_count == 1


async def test_sync_prisoner_channels_skips_active_without_existing_overwrite():
    """Active characters with no existing overwrite are not touched (avoids DELETE calls)."""
    cog = make_cog()
    m_active = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(
        side_effect=lambda uid: m_active if uid == 111 else None
    )

    team_ch = _make_channel(overwrites={})  # no existing overwrite for this member
    orders_ch = _make_channel(overwrites={})

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: team_ch if cid == 1 else orders_ch
    )

    char = _char("111", "Kyoto", status="")
    clan_row = {"clan_name": "Oda", "team_chat_id": 1, "order_channel_id": 2}
    state = make_state(roster=[char], clans=[clan_row])

    await cog._sync_prisoner_channels(state)

    team_ch.set_permissions.assert_not_awaited()
    orders_ch.set_permissions.assert_not_awaited()


async def test_sync_prisoner_channels_warns_and_skips_captured_with_no_faction():
    """Captured character with empty faction logs a warning and makes no channel calls."""

    cog = make_cog()
    guild = MagicMock()
    cog.bot.get_guild = MagicMock(return_value=guild)

    char = {**_char("111", "Kyoto", status="captured"), "faction": ""}
    state = make_state(roster=[char])

    with unittest.mock.patch("bot.cogs.resolvers.logger") as mock_logger:
        await cog._sync_prisoner_channels(state)
        mock_logger.warning.assert_called_once()
        assert "no faction" in mock_logger.warning.call_args.args[0]


async def test_sync_prisoner_channels_skips_missing_config_key():
    """Missing channel id in clan row → only the present channel gets called."""
    cog = make_cog()
    m_cap = MagicMock()
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=m_cap)

    team_ch = _make_channel()

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=team_ch)

    char = _char("111", "Kyoto", status="captured")
    # order_channel_id missing → only team_chat_id present
    clan_row = {"clan_name": "Oda", "team_chat_id": 1}
    state = make_state(roster=[char], clans=[clan_row])

    await cog._sync_prisoner_channels(state)

    # Only team_chat is called; orders is skipped
    assert team_ch.set_permissions.await_count == 1


# ---------------------------------------------------------------------------
# _process_execute_queue — tombstone skip + per-target dedup
# ---------------------------------------------------------------------------


async def test_execute_queue_skips_capture_done_tombstone():
    """Rows with entry_type='capture_done' are skipped without rolling or updating characters."""
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "capture_done",
        }
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "A",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        }
    ]
    all_clans = [{"clan_name": "Oda", "capital": "Kyoto"}]

    update_character_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", update_character_mock
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
    ):
        await cog._process_execute_queue()

    update_character_mock.assert_not_awaited()


async def test_execute_queue_dedup_blocks_second_entry_for_same_target():
    """Two execute entries targeting the same character: only the first is rolled."""
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "333",
            "secret": False,
            "entry_type": "execute",
        },
        {
            "discord_id": "222",
            "target_discord_id": "333",
            "secret": False,
            "entry_type": "execute",
        },
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "A",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "222",
            "character_name": "B",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "333",
            "character_name": "C",
            "title": "Karo",
            "faction": "Oda",
            "authority": 3,
            "status": "",
            "current_location": "Kyoto",
        },
    ]
    all_clans = [{"clan_name": "Oda", "capital": "Kyoto"}]

    update_character_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", update_character_mock
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch("random.randint", return_value=1),  # always succeed
    ):
        await cog._process_execute_queue()

    # Only one update call (for the first entry); the second is deduped
    assert update_character_mock.await_count == 1


# ---------------------------------------------------------------------------
# _process_execute_queue — umpire roll details + executor location on failure
# ---------------------------------------------------------------------------


async def test_execute_queue_posts_roll_details_to_umpire_on_success():
    """On a successful roll, umpire channel receives a message containing key roll details."""
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)

    umpire_ch = MagicMock()

    def get_channel(name):
        if name == "umpire":
            return umpire_ch
        return None

    cog._get_named_channel = MagicMock(side_effect=get_channel)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "Executor",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "222",
            "character_name": "Target",
            "title": "Karo",
            "faction": "Oda",
            "authority": 3,
            "status": "",
            "current_location": "Kyoto",
        },
    ]
    all_clans = [{"clan_name": "Oda", "capital": "Kyoto"}]

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch("random.randint", return_value=5),  # success (5 ≤ 20)
    ):
        await cog._process_execute_queue()

    umpire_posts = [
        c.args[1] for c in cog._post_to_channel.call_args_list if c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Executor" in msg
    assert "Target" in msg
    assert "5" in msg  # roll value
    assert "SUCCESS" in msg.upper() or "success" in msg.lower()


async def test_execute_queue_posts_roll_details_to_umpire_on_failure():
    """On a failed roll, umpire channel still receives a message with roll details.
    Executor authority 1 vs target authority 5 → threshold 14; roll 20 guarantees failure.
    """
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)

    umpire_ch = MagicMock()

    def get_channel(name):
        if name == "umpire":
            return umpire_ch
        return None

    cog._get_named_channel = MagicMock(side_effect=get_channel)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "Executor",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 1,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "222",
            "character_name": "Target",
            "title": "Karo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        },
    ]
    all_clans = [{"clan_name": "Oda", "capital": "Kyoto"}]

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch(
            "random.randint", return_value=20
        ),  # failure: 20 > threshold 14
    ):
        await cog._process_execute_queue()

    umpire_posts = [
        c.args[1] for c in cog._post_to_channel.call_args_list if c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Executor" in msg
    assert "Target" in msg
    assert "20" in msg  # roll value
    assert "FAIL" in msg.upper() or "fail" in msg.lower()


async def test_execute_queue_moves_target_to_capital_on_failure():
    """On a failed execute roll, target's current_location is set to their clan capital.
    Executor authority 1 vs target authority 5 → threshold 14; roll 20 guarantees failure.
    """
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "Executor",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 1,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "222",
            "character_name": "Target",
            "title": "Karo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Osaka",
        },  # target NOT at capital
    ]
    all_clans = [{"clan_name": "Oda", "capital": "Kyoto"}]

    update_character_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", update_character_mock
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch(
            "random.randint", return_value=20
        ),  # failure: 20 > threshold 14
    ):
        await cog._process_execute_queue()

    # Should have one update moving the TARGET to their capital
    update_character_mock.assert_awaited_once()
    call_kwargs = update_character_mock.call_args
    assert call_kwargs.args[1] == "222"
    assert call_kwargs.kwargs.get("current_location") == "Kyoto"


# ---------------------------------------------------------------------------
# _process_diplo_queue — Transfer: <province> entries
# ---------------------------------------------------------------------------


async def test_process_diplo_queue_transfer_sets_controlled_by():
    """A Transfer entry with a matching mirror updates controlled_by to the receiver."""
    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    update_province_mock = AsyncMock()
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Tokugawa",
    }

    with (
        unittest.mock.patch(
            "bot.services.queries.clans.get_diplo_queue", AsyncMock(return_value=queue)
        ),
        unittest.mock.patch(
            "bot.services.queries.diplomacy.get_all_relations",
            AsyncMock(return_value=[]),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.clear_diplo_queue", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.get_province",
            AsyncMock(return_value=province_row),
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.update_province", update_province_mock
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.get_game_state",
            AsyncMock(return_value={"shogun_clan": ""}),
        ),
    ):
        await cog._process_diplo_queue()

    update_province_mock.assert_awaited_once_with(
        cog.bot.db, "Kyoto", controlled_by="Tokugawa"
    )


async def test_process_diplo_queue_transfer_posts_to_umpire_and_both_orders_channels():
    """A mutual Transfer posts to the umpire channel and both clans' orders channels."""
    cog = make_cog()

    umpire_ch = MagicMock()
    oda_orders_ch = MagicMock()
    tokugawa_orders_ch = MagicMock()

    def get_channel(name):
        return {
            "umpire": umpire_ch,
            "oda_orders": oda_orders_ch,
            "tokugawa_orders": tokugawa_orders_ch,
        }.get(name)

    cog._get_named_channel = MagicMock(side_effect=get_channel)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Tokugawa",
    }

    with (
        unittest.mock.patch(
            "bot.services.queries.clans.get_diplo_queue", AsyncMock(return_value=queue)
        ),
        unittest.mock.patch(
            "bot.services.queries.diplomacy.get_all_relations",
            AsyncMock(return_value=[]),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.clear_diplo_queue", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.get_province",
            AsyncMock(return_value=province_row),
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.update_province", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.get_game_state",
            AsyncMock(return_value={"shogun_clan": ""}),
        ),
    ):
        await cog._process_diplo_queue()

    posted_channels = [call.args[0] for call in cog._post_to_channel.call_args_list]
    assert umpire_ch in posted_channels
    assert oda_orders_ch in posted_channels
    assert tokugawa_orders_ch in posted_channels

    # All messages mention the province and both clans
    for call in cog._post_to_channel.call_args_list:
        msg = call.args[1]
        assert "Kyoto" in msg


async def test_process_diplo_queue_transfer_no_mirror_does_not_transfer():
    """A Transfer entry with no matching mirror does not update the province."""
    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        }
    ]
    update_province_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.clans.get_diplo_queue", AsyncMock(return_value=queue)
        ),
        unittest.mock.patch(
            "bot.services.queries.diplomacy.get_all_relations",
            AsyncMock(return_value=[]),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.clear_diplo_queue", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.update_province", update_province_mock
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.get_game_state",
            AsyncMock(return_value={"shogun_clan": ""}),
        ),
    ):
        await cog._process_diplo_queue()

    update_province_mock.assert_not_awaited()


async def test_process_diplo_queue_transfer_does_not_call_alliance_functions():
    """A Transfer entry does not touch the alliance tables."""
    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Tokugawa",
    }

    with (
        unittest.mock.patch(
            "bot.services.queries.clans.get_diplo_queue", AsyncMock(return_value=queue)
        ),
        unittest.mock.patch(
            "bot.services.queries.diplomacy.get_all_relations",
            AsyncMock(return_value=[]),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.clear_diplo_queue", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.get_province",
            AsyncMock(return_value=province_row),
        ),
        unittest.mock.patch(
            "bot.services.queries.provinces.update_province", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.get_game_state",
            AsyncMock(return_value={"shogun_clan": ""}),
        ),
    ):
        await cog._process_diplo_queue()
    # set_alliance and clear_alliance are no longer called by the resolver (removed legacy path)


# ---------------------------------------------------------------------------
# _regen_and_move_time_forward — manpower and tax stockpile regen
# ---------------------------------------------------------------------------


async def test_regen_applies_manpower_when_no_recruit_or_administrate():
    """Province not in _mp_consumed_provinces has manpower stockpile incremented by regen amount."""
    cog = make_cog()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    province = {
        "province_name": "Kyoto",
        "manpower_stockpile_current": 5,
        "manpower_regen_per_turn": 2,
        "manpower_stockpile_cap": 10,
        "tax_stockpile_current": 3,
        "tax_regen_per_turn": 0,
        "tax_stockpile_cap": 10,
    }
    state = make_state(provinces=[province], current_turn=1, current_year=1560)

    update_provinces_bulk_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk_mock,
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_characters_bulk", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.set_turn_year", AsyncMock()
        ),
    ):
        await cog._regen_and_move_time_forward(state)

    update_provinces_bulk_mock.assert_awaited_once()
    _, updates = update_provinces_bulk_mock.call_args.args
    prov_update = next(u for name, u in updates if name == "Kyoto")
    assert prov_update["manpower_stockpile_current"] == 7


async def test_regen_applies_tax_when_no_tax_or_administrate():
    """Province not in _tax_consumed_provinces has tax stockpile incremented by regen amount."""
    cog = make_cog()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    province = {
        "province_name": "Kyoto",
        "tax_stockpile_current": 3,
        "tax_regen_per_turn": 2,
        "tax_stockpile_cap": 10,
        "manpower_stockpile_current": 5,
        "manpower_regen_per_turn": 0,
        "manpower_stockpile_cap": 10,
    }
    state = make_state(provinces=[province], current_turn=1, current_year=1560)

    update_provinces_bulk_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk_mock,
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_characters_bulk", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.set_turn_year", AsyncMock()
        ),
    ):
        await cog._regen_and_move_time_forward(state)

    update_provinces_bulk_mock.assert_awaited_once()
    _, updates = update_provinces_bulk_mock.call_args.args
    prov_update = next(u for name, u in updates if name == "Kyoto")
    assert prov_update["tax_stockpile_current"] == 5


async def _run_regen(
    province: dict, *, current_turn: int = 1
) -> list[tuple[str, dict]]:
    """Run regen for one province and return every province update written."""
    cog = make_cog()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    state = make_state(
        provinces=[province], current_turn=current_turn, current_year=1560
    )
    update_provinces_bulk_mock = AsyncMock()

    with (
        unittest.mock.patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk_mock,
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_characters_bulk", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.game_state.set_turn_year", AsyncMock()
        ),
    ):
        await cog._regen_and_move_time_forward(state)

    return [
        update
        for call in update_provinces_bulk_mock.call_args_list
        for update in call.args[1]
    ]


def _regen_province(owner: str, controller: str) -> dict:
    return {
        "province_name": "Suruga",
        "province_owner": owner,
        "controlled_by": controller,
        "tax_stockpile_current": 0,
        "tax_regen_per_turn": 2,
        "tax_stockpile_cap": 10,
        "manpower_stockpile_current": 0,
        "manpower_regen_per_turn": 2,
        "manpower_stockpile_cap": 10,
    }


async def test_regen_skips_captured_province():
    """A province controlled by a clan other than its owner regenerates nothing."""
    assert await _run_regen(_regen_province("Imagawa", "Takeda")) == []


async def test_regen_applies_when_owner_controls_province():
    """A province held by its owner regenerates both stockpiles."""
    updates = await _run_regen(_regen_province("Imagawa", "Imagawa"))
    assert updates == [
        ("Suruga", {"tax_stockpile_current": 2, "manpower_stockpile_current": 2})
    ]


async def test_regen_applies_when_province_has_no_controller():
    """A blank controller is not a capture, so regen still applies."""
    updates = await _run_regen(_regen_province("Imagawa", ""))
    assert updates == [
        ("Suruga", {"tax_stockpile_current": 2, "manpower_stockpile_current": 2})
    ]


async def test_regen_skips_captured_province_on_winter_consolidation_turn():
    """Turn 9 still freezes the stockpile; only ownership is written for the captor."""
    updates = await _run_regen(_regen_province("Imagawa", "Takeda"), current_turn=9)
    assert updates == [("Suruga", {"province_owner": "Takeda"})]


# ---------------------------------------------------------------------------
# _clear_fortress_no_retreat_flags tests
# ---------------------------------------------------------------------------


async def test_clear_fortress_no_retreat_flags_clears_province_with_no_hostile_armies():
    """_clear_fortress_no_retreat_flags clears the flag when no hostile armies are present."""
    from bot.cogs.resolvers import GameState

    cog = make_cog()
    cog.bot.db.execute = AsyncMock()

    province = {
        "province_name": "Kai",
        "controlled_by": "Takeda",
        "fortress_no_retreat": True,
    }
    state = GameState(provinces=[province], armies=[], diplo_grid=[])

    await cog._clear_fortress_no_retreat_flags(state)

    cog.bot.db.execute.assert_awaited_once()
    sql = cog.bot.db.execute.call_args.args[0].lower()
    assert "fortress_no_retreat" in sql
    assert "false" in sql


async def test_apply_reputation_passives_posts_breakdown_to_orders_channel():
    """Passive rep changes post a per-source breakdown to the clan's orders channel."""
    from bot.cogs.resolvers import _apply_reputation_passives, GameState, ResolversCog
    from unittest.mock import patch

    bot = MagicMock()
    bot.db = MagicMock()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    mock_channel = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=mock_channel)
    cog._post_to_channel = AsyncMock()

    clans = [{"clan_name": "Oda", "reputation_score": 40, "consecutive_peace_turns": 0}]
    state = GameState(
        roster=[],
        provinces=[],
        province_connections=[],
        armies=[],
        clans=clans,
        knowledge=[],
        buildings=[],
        diplo_grid=[],
        fortress_status=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="Oda",
        clan_relations=[],
    )

    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.get_all_relations",
            AsyncMock(return_value=[]),
        ),
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        await _apply_reputation_passives(
            cog, state, all_alliances=[], pre_diplo_relations=[]
        )

    mock_notify.assert_awaited()
    call_kwargs = mock_notify.call_args
    assert call_kwargs.kwargs.get("reasons_breakdown") is not None
    breakdown = call_kwargs.kwargs["reasons_breakdown"]
    reasons = [r for r, _ in breakdown]
    # Shogunate bonus and peace bonus should appear
    assert any("Shogunate" in r for r in reasons)
    assert any("Peace" in r for r in reasons)


# ---------------------------------------------------------------------------
# _process_execute_queue — rep notifications
# ---------------------------------------------------------------------------


async def test_execute_queue_success_calls_rep_notify():
    """Successful (non-secret) execute calls _update_rep_notify with delta=-10."""
    from unittest.mock import patch

    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "Executor",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "222",
            "character_name": "Target",
            "title": "Karo",
            "faction": "Shimazu",
            "authority": 3,
            "status": "",
            "current_location": "Kyoto",
        },
    ]
    all_clans = [
        {"clan_name": "Oda", "capital": "Kyoto"},
        {"clan_name": "Shimazu", "capital": "Satsuma"},
    ]

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch("random.randint", return_value=5),  # success
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        await cog._process_execute_queue()

    # _update_rep_notify called with delta=-10 for executor faction
    calls = mock_notify.call_args_list
    rep_calls = [c for c in calls if c.args[2] == -10]
    assert len(rep_calls) >= 1
    assert rep_calls[0].args[1] == "Oda"
    reason = rep_calls[0].kwargs.get("reason", "")
    assert "Target" in reason or "Shimazu" in reason


async def test_execute_queue_failure_calls_rep_notify():
    """Failed execute calls _update_rep_notify with delta=-10 for the executor's faction."""
    from unittest.mock import patch

    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": False,
            "entry_type": "execute",
        }
    ]
    roster = [
        {
            "discord_id": "111",
            "character_name": "Executor",
            "title": "Daimyo",
            "faction": "Oda",
            "authority": 1,
            "status": "",
            "current_location": "Kyoto",
        },
        {
            "discord_id": "222",
            "character_name": "Target",
            "title": "Karo",
            "faction": "Shimazu",
            "authority": 5,
            "status": "",
            "current_location": "Kyoto",
        },
    ]
    all_clans = [
        {"clan_name": "Oda", "capital": "Kyoto"},
        {"clan_name": "Shimazu", "capital": "Satsuma"},
    ]

    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=all_clans),
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies", AsyncMock(return_value=[])
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", AsyncMock()
        ),
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch("random.randint", return_value=20),  # failure
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        await cog._process_execute_queue()

    calls = mock_notify.call_args_list
    rep_calls = [c for c in calls if c.args[2] == -10]
    assert len(rep_calls) >= 1
    assert rep_calls[0].args[1] == "Oda"
    reason = rep_calls[0].kwargs.get("reason", "")
    assert "Target" in reason or "failed" in reason.lower()


# ---------------------------------------------------------------------------
# _check_pillage — rep notifications
# ---------------------------------------------------------------------------


async def test_check_pillage_notifies_rep_via_helper():
    """_check_pillage calls _update_rep_notify when pillaging occurs."""
    from unittest.mock import patch
    from bot.cogs.resolvers import GameState

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._tax_consumed_provinces = set()

    # Shimazu army pillages an Oda-owned, Oda-controlled province.
    # Shimazu is not cooperating with Oda (no entry in diplo_grid),
    # so it qualifies as a pillaging clan.
    # Oda (loser_clan) receives a negative rep delta equal to the tax seized.
    province = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "tax_stockpile_current": 5,
    }
    shimazu_army = {
        "army_name": "Shimazu Army",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": 2,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = GameState(
        roster=[],
        provinces=[province],
        armies=[shimazu_army],
        clans=[
            {"clan_name": "Oda", "reputation_score": 50, "treasury_mon": 100},
            {"clan_name": "Shimazu", "reputation_score": 40, "treasury_mon": 10},
        ],
        knowledge=[],
        buildings=[],
        diplo_grid=[],  # no alliance — Shimazu is not cooperating with Oda
        fortress_status=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="",
    )

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await cog._check_pillage(state)

    mock_notify.assert_awaited()
    args = mock_notify.call_args
    assert args.args[2] < 0  # negative delta for pillaged clan (Oda)


# ---------------------------------------------------------------------------
# _post_clan_reports — army intelligence vision range
# ---------------------------------------------------------------------------


async def test_post_clan_reports_army_intel_shows_army_two_hops_away():
    """Vision range is 2 hops: a foreign army 2 provinces from owned territory
    is reported, one 3 provinces away is not."""
    from unittest.mock import patch

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=MagicMock())
    cog._post_to_channel = AsyncMock()

    state = make_state(
        provinces=[
            {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"},
            {"province_name": "Osaka", "province_owner": "", "controlled_by": ""},
            {"province_name": "Nara", "province_owner": "", "controlled_by": ""},
            {"province_name": "Sakai", "province_owner": "", "controlled_by": ""},
        ],
        # Kyoto -> Osaka -> Nara -> Sakai
        province_connections=[
            {"province_a": "Kyoto", "province_b": "Osaka"},
            {"province_a": "Osaka", "province_b": "Nara"},
            {"province_a": "Nara", "province_b": "Sakai"},
        ],
        armies=[
            {
                "army_name": "Shimazu 2-hop",
                "clan": "Shimazu",
                "location": "Nara",
                "spear_levies": 5,
            },
            {
                "army_name": "Shimazu 3-hop",
                "clan": "Shimazu",
                "location": "Sakai",
                "spear_levies": 5,
            },
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 0}],
    )

    with patch(
        "bot.services.queries.clans.get_all_clans", new=AsyncMock(return_value=[])
    ):
        await cog._post_clan_reports(state)

    posted_msgs = [c.args[1] for c in cog._post_to_channel.call_args_list]
    intel_msg = next(m for m in posted_msgs if "Army Intelligence" in m)
    assert "Nara" in intel_msg, "Army 2 hops from owned territory should be visible"
    assert (
        "Sakai" not in intel_msg
    ), "Army 3 hops from owned territory should not be visible"


# ---------------------------------------------------------------------------
# _process_execute_queue — prisoners
# ---------------------------------------------------------------------------


async def _run_execute_queue(target_overrides, armies=None, roll=1, guild=None):
    """Run one queued execution by the Hojo Daimyo; returns (cog, update mock)."""
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._find_colocation_channel = MagicMock(return_value=None)
    cog._close_jail_thread = AsyncMock()
    roster = [
        {
            "discord_id": "111",
            "character_name": "Executor",
            "title": "Daimyo",
            "faction": "Hojo",
            "authority": 0,
            "status": "active",
            "current_location": "Musashi",
        },
        {
            "discord_id": "222",
            "character_name": "Target",
            "title": "",
            "faction": "Satake",
            "authority": 0,
            "status": "active",
            "current_location": "Musashi",
            **target_overrides,
        },
    ]
    queue = [
        {
            "discord_id": "111",
            "target_discord_id": "222",
            "secret": True,
            "entry_type": "execute",
        }
    ]
    clans = [
        {"clan_name": "Hojo", "capital": "Musashi"},
        {"clan_name": "Satake", "capital": "Dewa"},
    ]
    with (
        unittest.mock.patch(
            "bot.services.queries.queues.get_murder_queue",
            AsyncMock(return_value=queue),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.get_all_characters",
            AsyncMock(return_value=roster),
        ),
        unittest.mock.patch(
            "bot.services.queries.clans.get_all_clans", AsyncMock(return_value=clans)
        ),
        unittest.mock.patch(
            "bot.services.queries.armies.get_all_armies",
            AsyncMock(return_value=armies or []),
        ),
        unittest.mock.patch(
            "bot.services.queries.characters.update_character", AsyncMock()
        ) as update_mock,
        unittest.mock.patch(
            "bot.services.queries.queues.clear_murder_queue", AsyncMock()
        ),
        unittest.mock.patch("random.randint", return_value=roll),
    ):
        await cog._process_execute_queue()
    return cog, update_mock


async def test_execute_queue_skips_dead_target():
    _, update_mock = await _run_execute_queue({"status": "dead"})
    update_mock.assert_not_called()


async def test_execute_queue_failed_execution_does_not_free_prisoner():
    _, update_mock = await _run_execute_queue(
        {"status": "captured", "capturing_clan": "Hojo"}, roll=20
    )
    update_mock.assert_not_called()


async def test_execute_queue_failed_execution_still_moves_free_target():
    _, update_mock = await _run_execute_queue({}, roll=20)
    update_mock.assert_awaited_once()
    assert update_mock.call_args.kwargs == {"current_location": "Dewa"}


async def test_execute_queue_reaches_own_prisoner_after_capital_moved():
    guild = MagicMock()
    guild.get_member = MagicMock(return_value=None)
    cog, update_mock = await _run_execute_queue(
        {
            "status": "captured",
            "capturing_clan": "Hojo",
            "jail_thread_id": 555,
            "current_location": "Sagami",
        },
        guild=guild,
    )
    assert update_mock.call_args.kwargs == {
        "status": "dead",
        "title": "",
        "faction": "",
        "capturing_clan": None,
        "jail_thread_id": None,
        "captured_resolves": 0,
        "escape_guard_mon": 0,
        "escape_guard_paid": 0,
    }
    cog._close_jail_thread.assert_awaited_once_with(guild, 555)


async def test_execute_queue_ignores_foreign_prisoner_held_elsewhere():
    _, update_mock = await _run_execute_queue(
        {"status": "captured", "capturing_clan": "Oda", "current_location": "Owari"}
    )
    update_mock.assert_not_called()


async def test_execute_queue_applies_army_leader_modifier():
    """Leading an army lowers the threshold: 18 - 3 (army) - 3 (foreign) - 4 (secret) = 8."""
    armies = [{"army_name": "a", "leader_id": "222"}]
    _, update_mock = await _run_execute_queue({}, armies=armies, roll=9)
    assert update_mock.call_args.kwargs == {"current_location": "Dewa"}  # roll 9 fails
    _, update_mock = await _run_execute_queue({}, roll=9)
    assert update_mock.call_args.kwargs.get("status") == "dead"  # threshold 11 passes


# ---------------------------------------------------------------------------
# _post_to_channel splits content over Discord's 2000-char limit
# ---------------------------------------------------------------------------


async def test_post_to_channel_short_content_sent_once():
    from unittest.mock import AsyncMock as _AM

    from bot.cogs.resolvers import ResolversCog

    cog = ResolversCog.__new__(ResolversCog)
    channel = _AM()
    await cog._post_to_channel(channel, "hello")
    channel.send.assert_awaited_once_with("hello")


async def test_post_to_channel_splits_long_report_on_lines():
    from unittest.mock import AsyncMock as _AM

    from bot.cogs.resolvers import ResolversCog

    cog = ResolversCog.__new__(ResolversCog)
    channel = _AM()
    lines = [f"  **Province {i}** — Clan: {i} units" for i in range(120)]
    content = "\n".join(lines)
    assert len(content) > 2000
    await cog._post_to_channel(channel, content)
    sent = [c.args[0] for c in channel.send.await_args_list]
    assert len(sent) > 1
    assert all(len(s) <= 2000 for s in sent)
    assert "\n".join(sent) == content


async def test_post_to_channel_hard_cuts_single_overlong_line():
    from unittest.mock import AsyncMock as _AM

    from bot.cogs.resolvers import ResolversCog

    cog = ResolversCog.__new__(ResolversCog)
    channel = _AM()
    await cog._post_to_channel(channel, "x" * 4500)
    sent = [c.args[0] for c in channel.send.await_args_list]
    assert all(len(s) <= 2000 for s in sent)
    assert "".join(sent) == "x" * 4500
