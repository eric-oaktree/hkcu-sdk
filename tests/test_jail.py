"""Tests for bot/cogs/_jail.py: odds, escape rules and #jail thread handling."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs import _jail

# ---------------------------------------------------------------------------
# Odds
# ---------------------------------------------------------------------------


def test_roll_threshold_matches_rules():
    threshold, parts = _jail.roll_threshold(
        5, 3, secret=True, leads_army=True, foreign=True
    )
    # 18 + 2 − 4 − 3 − 3
    assert threshold == 10
    assert parts == ["authority +2", "secret −4", "leads army −3", "foreign −3"]


def test_roll_threshold_clamps_authority_and_range():
    assert (
        _jail.roll_threshold(20, 0, secret=False, leads_army=False, foreign=False)[0]
        == 20
    )  # 18 + 5 capped at 20
    assert (
        _jail.roll_threshold(0, 20, secret=True, leads_army=True, foreign=True)[0] == 3
    )  # 18 − 5 − 10


@pytest.mark.parametrize(
    "secret, army, foreign, expected",
    [
        (False, False, False, 65),
        (True, False, False, 45),
        (False, True, True, 35),
        (True, True, True, 15),
    ],
)
def test_min_chance_assumes_worst_case_authority(secret, army, foreign, expected):
    assert (
        _jail.min_chance_pct(secret=secret, leads_army=army, foreign=foreign)
        == expected
    )
    # The real threshold is never below the shown minimum.
    for target_authority in range(0, 30):
        real, _ = _jail.roll_threshold(
            0, target_authority, secret=secret, leads_army=army, foreign=foreign
        )
        assert real * 5 >= expected


@pytest.mark.parametrize(
    "resolves, expected", [(None, 0), (0, 0), (1, 5), (7, 35), (16, 80), (40, 80)]
)
def test_escape_chance(resolves, expected):
    assert _jail.escape_chance(resolves) == expected


# ---------------------------------------------------------------------------
# Escape destination
# ---------------------------------------------------------------------------

_CLANS = [
    {"clan_name": "Oda", "capital": "Owari"},
    {"clan_name": "Satake", "capital": "Hitachi"},
]
_EDGES = [
    {"province_a": "Hitachi", "province_b": "Shimosa"},
    {"province_a": "Hitachi", "province_b": "Shimotsuke"},
    {"province_a": "Shimosa", "province_b": "Musashi"},
]


def _provs(**controllers):
    return [{"province_name": k, "controlled_by": v} for k, v in controllers.items()]


def test_escape_goes_home_when_captor_does_not_hold_it():
    who = {"faction": "Oda", "current_location": "Hitachi"}
    dest = _jail.escape_destination(
        who, "Satake", _CLANS, _provs(Owari="Oda", Hitachi="Satake"), _EDGES
    )
    assert dest == "Owari"


def test_escape_goes_to_nearest_free_province_when_captor_holds_capital():
    who = {"faction": "Oda", "current_location": "Hitachi"}
    provinces = _provs(
        Owari="Satake",
        Hitachi="Satake",
        Shimosa="Hojo",
        Shimotsuke="Oda",
        Musashi="Oda",
    )
    # Both neighbours are free; the one the escapee's own clan holds wins.
    assert (
        _jail.escape_destination(who, "Satake", _CLANS, provinces, _EDGES)
        == "Shimotsuke"
    )


def test_escape_searches_beyond_neighbours():
    who = {"faction": "Oda", "current_location": "Hitachi"}
    provinces = _provs(
        Owari="Satake",
        Hitachi="Satake",
        Shimosa="Satake",
        Shimotsuke="Satake",
        Musashi="Hojo",
    )
    assert (
        _jail.escape_destination(who, "Satake", _CLANS, provinces, _EDGES) == "Musashi"
    )


def test_escape_destination_none_when_everything_is_held():
    who = {"faction": "Oda", "current_location": "Hitachi"}
    provinces = _provs(
        Owari="Satake",
        Hitachi="Satake",
        Shimosa="Satake",
        Shimotsuke="Satake",
        Musashi="Satake",
    )
    assert _jail.escape_destination(who, "Satake", _CLANS, provinces, _EDGES) is None


# ---------------------------------------------------------------------------
# #jail channel and threads
# ---------------------------------------------------------------------------


def _bot(channels=None):
    bot = MagicMock()
    bot.config.channels = channels or {}
    bot.config.guild_id = 999
    bot.db = MagicMock()
    bot.get_channel = MagicMock(return_value=None)
    bot.fetch_channel = AsyncMock(side_effect=discord.NotFound(MagicMock(), "gone"))
    return bot


def _jail_channel(call_order=None):
    jail = MagicMock(id=4242)
    jail.name = "jail"

    async def _set_perms(*a, **kw):
        if call_order is not None:
            call_order.append("set_permissions")

    async def _create_thread(**kw):
        if call_order is not None:
            call_order.append("create_thread")
        thread = MagicMock(id=9001, parent_id=4242, mention="<#9001>")
        thread.add_user = AsyncMock()
        thread.remove_user = AsyncMock()
        thread.fetch_members = AsyncMock(return_value=[])
        jail.created = kw
        return thread

    jail.set_permissions = AsyncMock(side_effect=_set_perms)
    jail.create_thread = AsyncMock(side_effect=_create_thread)
    return jail


def _guild(jail, member=None):
    guild = MagicMock()
    guild.text_channels = [jail]
    guild.get_member = MagicMock(return_value=member)
    guild.get_thread = MagicMock(return_value=None)
    guild.fetch_member = AsyncMock(
        side_effect=discord.NotFound(MagicMock(), "unknown member")
    )
    guild.create_text_channel = AsyncMock()
    return guild


def _db_patches(row=None, roster=None):
    return (
        patch(
            "bot.services.queries.clans.get_clan",
            new=AsyncMock(return_value={"capital": "Kyoto"}),
        ),
        patch(
            "bot.services.queries.characters.get_character",
            new=AsyncMock(return_value=row or {}),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=roster or []),
        ),
        patch("bot.services.queries.characters.update_character", new=AsyncMock()),
    )


async def test_get_jail_channel_creates_private_channel_when_missing():
    bot = _bot()
    guild = MagicMock(text_channels=[])
    guild.create_text_channel = AsyncMock(return_value="new-jail")
    assert await _jail.get_jail_channel(bot, guild) == "new-jail"
    kwargs = guild.create_text_channel.call_args.kwargs
    assert kwargs["name"] == "jail"
    assert kwargs["overwrites"][guild.default_role].view_channel is False
    # Without its own overwrite the bot can't see the channel it just hid.
    bot_ow = kwargs["overwrites"][guild.me]
    assert bot_ow.view_channel is True and bot_ow.manage_threads is True
    assert bot_ow.create_private_threads is True


async def test_get_jail_channel_prefers_configured_channel():
    bot = _bot({"jail": 77})
    bot.get_channel = MagicMock(return_value="configured")
    assert await _jail.get_jail_channel(bot, MagicMock()) == "configured"


async def test_open_thread_sets_overwrite_before_creating_private_thread():
    order: list[str] = []
    jail = _jail_channel(order)
    member = MagicMock(id=42)
    guild = _guild(jail, member)
    p1, p2, p3, p4 = _db_patches()
    with p1, p2, p3, p4 as update:
        capital = await _jail.open_thread(_bot(), guild, "42", "Test", "Oda")

    assert capital == "Kyoto"
    assert order == ["set_permissions", "create_thread"]
    assert jail.created["type"] == discord.ChannelType.private_thread
    assert jail.created["invitable"] is False
    assert jail.created["auto_archive_duration"] == 10080
    assert "Test - Jail" in jail.created["name"]
    update.assert_awaited_once_with(
        update.await_args.args[0], "42", capturing_clan="Oda", jail_thread_id=9001
    )


async def test_open_thread_reuses_existing_jail_thread_and_reopens_it():
    jail = _jail_channel()
    guild = _guild(jail, MagicMock(id=42))
    existing = MagicMock(id=555, parent_id=4242, archived=True, locked=True)
    existing.edit = AsyncMock()
    existing.add_user = AsyncMock()
    existing.fetch_members = AsyncMock(return_value=[])
    guild.get_thread = MagicMock(return_value=existing)
    p1, p2, p3, p4 = _db_patches(row={"jail_thread_id": 555})
    with p1, p2, p3, p4 as update:
        await _jail.open_thread(_bot(), guild, "42", "Test", "Hojo")

    jail.create_thread.assert_not_called()
    existing.edit.assert_awaited_once_with(archived=False, locked=False)
    assert update.await_args.kwargs == {"capturing_clan": "Hojo", "jail_thread_id": 555}


async def test_open_thread_replaces_legacy_colocation_thread():
    jail = _jail_channel()
    guild = _guild(jail, MagicMock(id=42))
    legacy = MagicMock(id=555, parent_id=1)
    legacy.edit = AsyncMock()
    guild.get_thread = MagicMock(return_value=legacy)
    p1, p2, p3, p4 = _db_patches(row={"jail_thread_id": 555})
    with p1, p2, p3, p4:
        await _jail.open_thread(_bot(), guild, "42", "Test", "Oda")

    legacy.edit.assert_awaited_once_with(archived=True, locked=True)
    jail.create_thread.assert_awaited_once()


async def test_open_thread_records_absent_member_and_still_opens():
    jail = _jail_channel()
    guild = _guild(jail, member=None)
    absent: set[int] = set()
    p1, p2, p3, p4 = _db_patches()
    with p1, p2, p3, p4:
        assert (
            await _jail.open_thread(_bot(), guild, "42", "Test", "Oda", absent)
            == "Kyoto"
        )
    assert 42 in absent
    jail.set_permissions.assert_not_called()


async def test_open_thread_survives_transient_member_fetch_error():
    jail = _jail_channel()
    guild = _guild(jail, member=None)
    guild.fetch_member = AsyncMock(
        side_effect=discord.DiscordServerError(MagicMock(), "503")
    )
    absent: set[int] = set()
    p1, p2, p3, p4 = _db_patches()
    with p1, p2, p3, p4:
        assert (
            await _jail.open_thread(_bot(), guild, "42", "Test", "Oda", absent)
            == "Kyoto"
        )
    assert absent == set()  # transient errors are not blacklisted
    jail.create_thread.assert_awaited_once()


async def test_open_thread_announces_to_captor_orders_and_survives_failure():
    jail = _jail_channel()
    guild = _guild(jail, MagicMock(id=42))
    bot = _bot({"oda_orders": 5})
    orders = MagicMock(send=AsyncMock(side_effect=RuntimeError("boom")))
    bot.get_channel = MagicMock(return_value=orders)
    p1, p2, p3, p4 = _db_patches()
    with p1, p2, p3, p4:
        assert await _jail.open_thread(bot, guild, "42", "Test", "Oda") == "Kyoto"
    message = orders.send.call_args.args[0]
    assert "Test" in message and "<#9001>" in message and "Kyoto" in message


async def test_sync_thread_members_adds_captors_present_and_removes_stale_players():
    thread = MagicMock()
    thread.fetch_members = AsyncMock(
        return_value=[MagicMock(id=1), MagicMock(id=3), MagicMock(id=99)]
    )
    thread.add_user = AsyncMock()
    thread.remove_user = AsyncMock()
    members = {n: MagicMock(id=n) for n in (1, 2, 3)}
    guild = MagicMock(get_member=MagicMock(side_effect=members.get))

    def row(i, faction, where, status="active"):
        return {
            "discord_id": str(i),
            "faction": faction,
            "current_location": where,
            "status": status,
        }

    roster = [
        row(1, "Oda", "Kyoto", "captured"),  # the prisoner
        row(2, "Hojo", "Musashi"),  # new captor, present
        row(3, "Oda", "Musashi"),  # old captor's clan, no longer allowed
        row(4, "Hojo", "Sagami"),  # captor elsewhere
    ]
    await _jail.sync_thread_members(
        MagicMock(), guild, thread, "1", "Hojo", "Musashi", roster
    )

    thread.add_user.assert_awaited_once_with(members[2])
    removed = [c.args[0].id for c in thread.remove_user.await_args_list]
    assert removed == [3]  # 99 is not a roster player (e.g. an umpire): kept


async def test_lift_restrictions_clears_jail_channel_overwrite():
    """Released prisoners lose their #jail access rather than gaining send rights."""
    from bot.cogs.resolvers import GameState, ResolversCog

    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = _bot()
    cog._absent_member_ids = set()
    member = MagicMock()
    jail = MagicMock(set_permissions=AsyncMock())
    jail.name = "jail"
    jail.overwrites = {member: _jail.PRISONER_JAIL_OVERWRITE}
    guild = MagicMock(text_channels=[jail], get_member=MagicMock(return_value=member))
    guild.get_thread = MagicMock(return_value=MagicMock(edit=AsyncMock()))
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog._fetch_game_state = AsyncMock(return_value=GameState())

    with patch("bot.cogs.resolvers.asyncio.sleep", new=AsyncMock()):
        await cog._lift_prisoner_restrictions(
            {"discord_id": "1", "faction": "Oda", "jail_thread_id": 5}
        )
    jail.set_permissions.assert_awaited_once_with(member, overwrite=None)


async def test_sync_thread_members_gives_captors_jail_channel_access_before_adding():
    """Captors can only see a private thread if they can view #jail itself."""
    order: list[str] = []
    prisoner, captor, already = MagicMock(id=1), MagicMock(id=2), MagicMock(id=3)
    parent = MagicMock()
    parent.overwrites = {prisoner: _jail.JAIL_ACCESS_OVERWRITE}
    parent.set_permissions = AsyncMock(
        side_effect=lambda m, **kw: order.append(f"grant {m.id}")
    )
    thread = MagicMock()
    thread.parent = parent  # not a constructor kwarg: MagicMock reserves it
    thread.fetch_members = AsyncMock(return_value=[MagicMock(id=1), MagicMock(id=3)])
    thread.add_user = AsyncMock(side_effect=lambda m: order.append(f"add {m.id}"))
    thread.remove_user = AsyncMock()
    members = {1: prisoner, 2: captor, 3: already}
    guild = MagicMock(get_member=MagicMock(side_effect=members.get))
    roster = [
        {"discord_id": "1", "faction": "Oda", "status": "captured"},
        {
            "discord_id": "2",
            "faction": "Hojo",
            "status": "active",
            "current_location": "Musashi",
        },
        {
            "discord_id": "3",
            "faction": "Hojo",
            "status": "active",
            "current_location": "Musashi",
        },
    ]

    await _jail.sync_thread_members(
        MagicMock(), guild, thread, "1", "Hojo", "Musashi", roster
    )

    # Captor 3 was already in the thread (e.g. a legacy thread) but lacked
    # channel access: it gets access, without being re-added.
    assert order == ["grant 2", "add 2", "grant 3"]
    for call in parent.set_permissions.await_args_list:
        ow = call.kwargs["overwrite"]
        assert ow.view_channel is True and ow.send_messages is False
        assert ow.send_messages_in_threads is True
        assert ow.create_public_threads is False and ow.create_private_threads is False


def test_jail_threads_are_not_invitable():
    """Members can't pull anyone else (e.g. another prisoner) into a jail thread."""
    import inspect

    assert "invitable=False" in inspect.getsource(_jail.open_thread)


@pytest.mark.parametrize(
    "authority, rate, resolves_to_cap",
    [(0, 5, 16), (None, 5, 16), (50, 10, 8), (100, 15, 6), (200, 25, 4), (-3, 5, 16)],
)
def test_escape_rate_scales_with_authority(authority, rate, resolves_to_cap):
    assert _jail.escape_rate(authority) == rate
    assert _jail.escape_chance(resolves_to_cap, authority) == 80
    assert _jail.escape_chance(resolves_to_cap - 1, authority) < 80


def test_escape_chance_for_authority_200_after_three_resolves():
    assert _jail.escape_chance(3, 200) == 75


# ---------------------------------------------------------------------------
# Assist, reveal and guards
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "authority, bonus", [(None, 0), (0, 0), (10, 4), (25, 10), (50, 20), (200, 20)]
)
def test_assist_bonus_reaches_20_at_50_authority(authority, bonus):
    assert _jail.assist_bonus(authority) == bonus


@pytest.mark.parametrize(
    "authority, reveal", [(0, 100), (None, 100), (25, 75), (50, 50), (100, 0), (300, 0)]
)
def test_reveal_chance(authority, reveal):
    assert _jail.reveal_chance(authority) == reveal


@pytest.mark.parametrize("mon, cut", [(0, 0), (2, 5), (3, 5), (6, 15), (40, 100)])
def test_guard_reduction(mon, cut):
    assert _jail.guard_reduction(mon) == cut


def _prisoner(**kw):
    return {"discord_id": "p", "faction": "Oda", "status": "captured", **kw}


def test_assist_can_push_escape_to_100_and_total_is_capped():
    prisoner = _prisoner(captured_resolves=16, authority=0)  # base 80
    helpers = [{"authority": 50}, {"authority": 50}]
    odds = _jail.escape_odds(prisoner, helpers)
    assert (odds["base"], odds["assist"], odds["final"]) == (80, 20, 100)


def test_assists_stack_below_the_cap():
    odds = _jail.escape_odds(
        _prisoner(captured_resolves=2), [{"authority": 10}, {"authority": 15}]
    )
    assert (odds["base"], odds["assist"], odds["final"]) == (10, 10, 20)


def test_guards_can_bring_escape_to_zero():
    prisoner = _prisoner(captured_resolves=16, escape_guard_mon=40)
    odds = _jail.escape_odds(prisoner, [{"authority": 50}])
    assert (odds["guard"], odds["final"]) == (100, 0)


def test_eligible_assisters_are_free_non_daimyo_players_of_the_captors_clan():
    roster = [
        {"discord_id": "1", "faction": "Oda", "status": "active", "title": ""},
        {"discord_id": "2", "faction": "Oda", "status": "active", "title": "Daimyo"},
        {"discord_id": "3", "faction": "Oda", "status": "captured", "title": ""},
        {"discord_id": "4", "faction": "Hojo", "status": "active", "title": ""},
        {"discord_id": "npc:5", "faction": "Oda", "status": "active", "title": ""},
        {"discord_id": "6", "faction": "Oda", "status": "active", "title": ""},
    ]
    # The prisoner is a Hojo held by Oda: only Oda members can betray Oda.
    prisoner = _prisoner(faction="Hojo", capturing_clan="Oda")
    picked = _jail.eligible_assisters(prisoner, ["1", "2", "3", "4", "npc:5"], roster)
    assert [r["discord_id"] for r in picked] == ["1"]  # 6 never assisted


async def test_assist_queries_sql():
    from bot.services.queries import captivity
    from tests.conftest import make_mock_db

    db, conn = make_mock_db(fetch=[{"assister_id": "7"}])
    assert await captivity.get_assists(db, "p") == ["7"]
    await captivity.add_assist(db, "p", "7")
    assert "ON CONFLICT DO NOTHING" in conn.execute.await_args.args[0]
    await captivity.clear_assists(db, "p")
    assert conn.execute.await_args.args[1:] == ("p",)


def test_rescuers_are_own_clan_infiltrating_where_prisoner_is_held():
    prisoner = _prisoner(
        discord_id="p", faction="Hojo", capturing_clan="Oda", current_location="Owari"
    )
    roster = [
        {
            "discord_id": "1",
            "faction": "Hojo",
            "status": "active",
            "mission": "infiltrate_province",
            "location": "Owari",
        },
        {
            "discord_id": "npc:2",
            "faction": "Hojo",
            "status": "active",
            "mission": "infiltrate_province",
            "location": "Owari",
        },
        {
            "discord_id": "3",
            "faction": "Hojo",
            "status": "active",
            "mission": "infiltrate_province",
            "location": "Mino",
        },
        {
            "discord_id": "4",
            "faction": "Oda",
            "status": "active",
            "mission": "infiltrate_province",
            "location": "Owari",
        },
        {
            "discord_id": "5",
            "faction": "Hojo",
            "status": "active",
            "mission": "travel",
            "location": "Owari",
        },
    ]
    assert [r["discord_id"] for r in _jail.eligible_rescuers(prisoner, roster)] == [
        "1",
        "npc:2",
    ]


@pytest.mark.parametrize(
    "authority, bonus", [(None, 25), (0, 25), (10, 45), (24, 73), (25, 75), (200, 75)]
)
def test_rescue_bonus_scales_with_authority(authority, bonus):
    assert _jail.rescue_bonus(authority) == bonus


def test_best_rescuer_counts_once_and_guards_still_apply():
    prisoner = _prisoner(captured_resolves=1)  # base 5
    odds = _jail.escape_odds(prisoner, [], [{"authority": 0}, {"authority": 10}])
    assert (odds["rescue"], odds["final"]) == (45, 50)  # best (10 Authority), not 25+45
    full = _jail.escape_odds(
        _prisoner(captured_resolves=16), [{"authority": 50}], [{"authority": 0}]
    )
    assert full["final"] == 100
    guarded = _jail.escape_odds(
        _prisoner(captured_resolves=1, escape_guard_mon=40), [], [{"authority": 25}]
    )
    assert guarded["final"] == 0


async def test_sync_thread_members_unarchives_idle_thread_before_adding():
    """Discord refuses member changes on an archived thread."""
    order: list[str] = []
    thread = MagicMock(id=7, archived=True, locked=False)
    thread.parent = None
    thread.edit = AsyncMock(side_effect=lambda **kw: order.append(f"edit {kw}"))
    thread.fetch_members = AsyncMock(return_value=[])
    thread.add_user = AsyncMock(side_effect=lambda m: order.append(f"add {m.id}"))
    thread.remove_user = AsyncMock()
    member = MagicMock(id=1)
    guild = MagicMock(get_member=MagicMock(return_value=member))

    await _jail.sync_thread_members(
        MagicMock(), guild, thread, "1", "Hojo", "Musashi", []
    )

    assert order == ["edit {'archived': False}", "add 1"]


async def test_sync_thread_members_leaves_closed_thread_locked():
    thread = MagicMock(id=7, archived=True, locked=True)
    thread.parent = None
    thread.edit = AsyncMock()
    thread.fetch_members = AsyncMock(return_value=[])
    thread.add_user = AsyncMock()
    thread.remove_user = AsyncMock()
    guild = MagicMock(get_member=MagicMock(return_value=MagicMock(id=1)))

    await _jail.sync_thread_members(
        MagicMock(), guild, thread, "1", "Hojo", "Musashi", []
    )

    thread.edit.assert_not_awaited()
