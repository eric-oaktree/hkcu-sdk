# tests/test_cog_resolvers_permission_sync.py
from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock, patch
import discord
import pytest
from bot.cogs.resolvers import GameState

# ---------------------------------------------------------------------------
# Shared helpers (mirrors test_cog_resolvers.py patterns)
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.config.channels = {
        "colocation_north": 111,
        "colocation_central": 222,
        "colocation_south": 333,
    }
    bot.db = AsyncMock()
    return bot


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._absent_member_ids = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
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


# ---------------------------------------------------------------------------
# _create_jail_thread: overwrite must be set before thread is created
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# _sync_player_roles tests
# ---------------------------------------------------------------------------


def _char(discord_id: str, status: str, faction: str = "Oda") -> dict:
    return {
        "discord_id": discord_id,
        "character_name": f"Char-{discord_id}",
        "faction": faction,
        "current_location": "Kyoto",
        "status": status,
        "capturing_clan": "",
        "jail_thread_id": None,
    }


def _clan_row(
    name: str, team_chat_id: str = "701", order_channel_id: str = "702"
) -> dict:
    return {
        "clan_name": name,
        "team_chat_id": team_chat_id,
        "order_channel_id": order_channel_id,
        "capital": "Kyoto",
    }


def _eliminable_clan_row(name: str, role_id: str = "555") -> dict:
    return {
        "clan_name": name,
        "eliminated": False,
        "discord_role_id": role_id,
        "team_chat_id": "",
        "order_channel_id": "",
        "orders_channel_id": None,
        "team_chat_channel_id": None,
        "capital": "Kyoto",
    }


async def test_sync_player_roles_adds_faction_role_for_active():
    """Active player missing their faction role → role is added."""
    cog = make_cog()
    guild = MagicMock()

    faction_role = MagicMock()
    faction_role.name = "Oda"
    member = MagicMock()
    member.roles = []  # doesn't have faction role yet
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [faction_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "active", "Oda")],
        clans=[_clan_row("Oda")],
    )

    ch_team = MagicMock()
    ch_team.overwrites = {}
    ch_orders = MagicMock()
    ch_orders.overwrites = {}
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: {701: ch_team, 702: ch_orders}.get(int(cid))
    )

    await cog._sync_player_roles(state)

    member.add_roles.assert_awaited_once_with(faction_role)
    member.remove_roles.assert_not_awaited()


async def test_sync_player_roles_clears_stale_overwrites_for_active():
    """Active player with stale per-member overwrites on faction channels → overwrites cleared."""
    cog = make_cog()
    guild = MagicMock()

    faction_role = MagicMock()
    faction_role.name = "Oda"
    member = MagicMock()
    member.roles = [faction_role]
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [faction_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "active", "Oda")],
        clans=[_clan_row("Oda")],
    )

    ch_team = MagicMock()
    ch_team.overwrites = {member: MagicMock()}  # stale overwrite exists
    ch_team.set_permissions = AsyncMock()
    ch_orders = MagicMock()
    ch_orders.overwrites = {}
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: {701: ch_team, 702: ch_orders}.get(int(cid))
    )

    await cog._sync_player_roles(state)

    ch_team.set_permissions.assert_awaited_once_with(member, overwrite=None)


async def test_sync_player_roles_keeps_faction_role_for_dead():
    """Dead player with faction role → role is kept, not removed."""
    cog = make_cog()
    guild = MagicMock()

    faction_role = MagicMock()
    faction_role.name = "Oda"
    member = MagicMock()
    member.roles = [faction_role]
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [faction_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "dead", "Oda")],
        clans=[_clan_row("Oda")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    await cog._sync_player_roles(state)

    member.remove_roles.assert_not_awaited()
    member.add_roles.assert_not_awaited()


async def test_sync_player_roles_sets_nickname_for_active():
    """Active player → Discord server nickname set to character_name."""
    cog = make_cog()
    guild = MagicMock()

    faction_role = MagicMock()
    faction_role.name = "Oda"
    member = MagicMock()
    member.roles = [faction_role]
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [faction_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    char = _char("1", "active", "Oda")
    char["character_name"] = "Tokugawa Ieyasu"
    state = make_state(
        roster=[char],
        clans=[_clan_row("Oda")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    await cog._sync_player_roles(state)

    member.edit.assert_awaited_once_with(nick="Tokugawa Ieyasu")


# ---------------------------------------------------------------------------
# _sync_player_roles: Discord faction roles are source of truth for DB faction
# ---------------------------------------------------------------------------


async def test_sync_player_roles_updates_db_when_discord_faction_differs():
    """Discord has 'Oda' role but DB says 'Takeda' → DB faction updated to 'Oda'."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"
    takeda_role = MagicMock()
    takeda_role.name = "Takeda"

    member = MagicMock()
    member.roles = [oda_role]  # Discord says Oda
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role, takeda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "active", "Takeda")],  # DB says Takeda
        clans=[_clan_row("Oda"), _clan_row("Takeda", "703", "704")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    with patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    ) as mock_update:
        await cog._sync_player_roles(state)

    mock_update.assert_awaited_once_with(cog.bot.db, "1", faction="Oda")


async def test_sync_player_roles_no_db_update_when_faction_matches():
    """Discord 'Oda' role matches DB faction 'Oda' → no DB update."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"

    member = MagicMock()
    member.roles = [oda_role]
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "active", "Oda")],
        clans=[_clan_row("Oda")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    with patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    ) as mock_update:
        await cog._sync_player_roles(state)

    mock_update.assert_not_awaited()


async def test_sync_player_roles_no_db_update_when_no_faction_role_present():
    """Member has no faction role in Discord → DB faction unchanged (can't infer from absence)."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"

    member = MagicMock()
    member.roles = []  # no faction role at all
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "active", "Oda")],
        clans=[_clan_row("Oda")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    with patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    ) as mock_update:
        await cog._sync_player_roles(state)

    mock_update.assert_not_awaited()


async def test_sync_player_roles_updated_faction_used_for_role_add():
    """After DB faction updated to match Discord, subsequent role logic uses the corrected faction."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"
    takeda_role = MagicMock()
    takeda_role.name = "Takeda"

    member = MagicMock()
    member.roles = [oda_role]  # already has Oda role
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role, takeda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    # DB says Takeda but Discord says Oda → faction corrected to Oda
    # Since member already has Oda role, add_roles should NOT be called again
    state = make_state(
        roster=[_char("1", "active", "Takeda")],
        clans=[_clan_row("Oda"), _clan_row("Takeda", "703", "704")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    member.add_roles.assert_not_awaited()


async def test_sync_player_roles_no_role_change_for_captured():
    """Captured player → no role changes (keeps faction role)."""
    cog = make_cog()
    guild = MagicMock()

    faction_role = MagicMock()
    faction_role.name = "Oda"
    member = MagicMock()
    member.roles = [faction_role]
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [faction_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[_char("1", "captured", "Oda")],
        clans=[_clan_row("Oda")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    await cog._sync_player_roles(state)

    member.add_roles.assert_not_awaited()
    member.remove_roles.assert_not_awaited()


# ---------------------------------------------------------------------------
# Issue 4: multiple clan roles → umpire alert
# ---------------------------------------------------------------------------


async def test_sync_player_roles_posts_umpire_alert_for_dual_faction_roles():
    """Member with two clan roles → message posted to umpire channel."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"
    takeda_role = MagicMock()
    takeda_role.name = "Takeda"

    member = MagicMock()
    member.mention = "<@1>"
    member.roles = [oda_role, takeda_role]  # two clan roles
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role, takeda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    umpire_ch = MagicMock()
    umpire_ch.send = AsyncMock()
    cog.bot.config.channels["umpire"] = 500
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: umpire_ch if int(cid) == 500 else None
    )
    # This test exercises the real channel-lookup/post helpers rather than
    # the make_cog() stubs (those stubs exist for the diplomatic-channel
    # umpire-warning tests).
    from bot.cogs.resolvers import ResolversCog

    cog._get_named_channel = ResolversCog._get_named_channel.__get__(cog)
    cog._post_to_channel = ResolversCog._post_to_channel.__get__(cog)

    state = make_state(
        roster=[_char("1", "active", "Oda")],
        clans=[_clan_row("Oda"), _clan_row("Takeda", "703", "704")],
    )

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    umpire_ch.send.assert_awaited_once()
    msg = umpire_ch.send.call_args[0][0]
    assert "Oda" in msg
    assert "Takeda" in msg


async def test_sync_player_roles_no_umpire_alert_for_single_faction_role():
    """Member with exactly one clan role → no umpire alert posted."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"

    member = MagicMock()
    member.roles = [oda_role]
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    umpire_ch = MagicMock()
    umpire_ch.send = AsyncMock()
    cog.bot.config.channels["umpire"] = 500
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: umpire_ch if int(cid) == 500 else None
    )

    state = make_state(
        roster=[_char("1", "active", "Oda")],
        clans=[_clan_row("Oda")],
    )

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    umpire_ch.send.assert_not_awaited()


# ---------------------------------------------------------------------------
# Issue 1: empty faction → must NOT clear overwrites on unrelated channels
# ---------------------------------------------------------------------------


async def test_sync_player_roles_empty_faction_does_not_clear_unrelated_channels():
    """Active player with no faction string → set_permissions not called on any channel."""
    cog = make_cog()
    guild = MagicMock()

    member = MagicMock()
    member.roles = []  # no clan role
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()
    member.nick = "SomeChar"

    unrelated_ch = MagicMock()
    unrelated_ch.name = "general"
    unrelated_ch.overwrites = {member: MagicMock()}
    unrelated_ch.set_permissions = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = [unrelated_ch]
    guild.roles = []
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=None)

    state = make_state(
        roster=[_char("1", "active", "")],  # empty faction
        clans=[],
    )

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    unrelated_ch.set_permissions.assert_not_awaited()


# ---------------------------------------------------------------------------
# Issue 2: stale old-faction channel overwrites cleared after faction correction
# ---------------------------------------------------------------------------


async def test_sync_player_roles_clears_old_faction_channel_overwrites_on_correction():
    """After faction correction (Takeda→Oda via Discord role), stale Takeda channel overwrite cleared."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"
    takeda_role = MagicMock()
    takeda_role.name = "Takeda"

    member = MagicMock()
    member.roles = [oda_role]  # Discord says Oda
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role, takeda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)

    # Takeda orders channel has a stale overwrite for this member
    takeda_orders_ch = MagicMock()
    takeda_orders_ch.overwrites = {member: MagicMock()}
    takeda_orders_ch.set_permissions = AsyncMock()

    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: takeda_orders_ch if int(cid) == 704 else None
    )

    state = make_state(
        roster=[_char("1", "active", "Takeda")],  # DB says Takeda, Discord says Oda
        clans=[
            _clan_row("Oda"),
            _clan_row("Takeda", team_chat_id="703", order_channel_id="704"),
        ],
    )

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    takeda_orders_ch.set_permissions.assert_awaited_once_with(member, overwrite=None)


# ---------------------------------------------------------------------------
# Issue 3: nick not re-set when already correct
# ---------------------------------------------------------------------------


async def test_sync_player_roles_skips_nick_edit_when_already_correct():
    """Active player whose Discord nick already matches character_name → member.edit not called."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"

    member = MagicMock()
    member.roles = [oda_role]
    member.nick = "Tokugawa Ieyasu"  # already correct
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=None)

    char = _char("1", "active", "Oda")
    char["character_name"] = "Tokugawa Ieyasu"
    state = make_state(
        roster=[char],
        clans=[_clan_row("Oda")],
    )

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    member.edit.assert_not_awaited()


async def test_sync_player_roles_sets_nick_when_wrong():
    """Active player whose Discord nick differs from character_name → member.edit called."""
    cog = make_cog()
    guild = MagicMock()

    oda_role = MagicMock()
    oda_role.name = "Oda"

    member = MagicMock()
    member.roles = [oda_role]
    member.nick = "OldNick"  # stale
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    member.edit = AsyncMock()

    guild.get_member = MagicMock(return_value=member)
    guild.text_channels = []
    guild.roles = [oda_role]
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=None)

    char = _char("1", "active", "Oda")
    char["character_name"] = "Tokugawa Ieyasu"
    state = make_state(
        roster=[char],
        clans=[_clan_row("Oda")],
    )

    with patch("bot.services.queries.characters.update_character", new=AsyncMock()):
        await cog._sync_player_roles(state)

    member.edit.assert_awaited_once_with(nick="Tokugawa Ieyasu")


# ---------------------------------------------------------------------------
# _sync_prisoner_channels: faction-named channels
# ---------------------------------------------------------------------------


async def test_sync_prisoner_channels_restricts_faction_named_channels():
    """Captured player → send_messages denied on any channel whose name contains faction name."""
    cog = make_cog()
    guild = MagicMock()

    member = MagicMock()
    guild.get_member = MagicMock(return_value=member)

    # A diplomatic channel named "oda-relations"
    diplo_ch = MagicMock()
    diplo_ch.name = "oda-relations"
    diplo_ch.set_permissions = AsyncMock()
    diplo_ch.overwrites = {}

    guild.text_channels = [diplo_ch]
    cog.bot.get_guild = MagicMock(return_value=guild)

    state = make_state(
        roster=[
            {
                "discord_id": "1",
                "character_name": "TestChar",
                "faction": "Oda",
                "current_location": "Kyoto",
                "status": "captured",
                "capturing_clan": "Takeda",
                "jail_thread_id": None,
            }
        ],
        clans=[_clan_row("Oda", team_chat_id="", order_channel_id="")],
    )
    cog.bot.get_channel = MagicMock(return_value=None)

    await cog._sync_prisoner_channels(state)

    diplo_ch.set_permissions.assert_awaited_once()
    overwrite_arg = diplo_ch.set_permissions.call_args[1]["overwrite"]
    assert overwrite_arg.send_messages is False
    assert overwrite_arg.send_messages_in_threads is False
    assert overwrite_arg.create_public_threads is False
    assert overwrite_arg.create_private_threads is False
    assert overwrite_arg.add_reactions is False


# ---------------------------------------------------------------------------
# _sync_diplomatic_channels: role-based grants (not per-member rebuild)
# ---------------------------------------------------------------------------


def _diplo_category(channel_names: list[str]):
    """Return a mock CategoryChannel containing the given text channels."""
    category = MagicMock(spec=discord.CategoryChannel)
    channels = []
    for name in channel_names:
        ch = MagicMock()
        ch.name = name
        ch.set_permissions = AsyncMock()
        channels.append(ch)
    category.text_channels = channels
    return category, channels


async def test_sync_diplomatic_channels_grants_role_access():
    """Each involved clan's Discord role gets a view+send overwrite; @everyone denied."""
    cog = make_cog()
    cog.bot.config.diplo_category_ids = [111, 222]

    guild = MagicMock()
    oda_role = MagicMock()
    oda_role.name = "Oda"
    shimazu_role = MagicMock()
    shimazu_role.name = "Shimazu"
    guild.roles = [oda_role, shimazu_role]
    guild.default_role = MagicMock()

    category, channels = _diplo_category(["oda---shimazu"])
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(side_effect=lambda cid: {111: category}.get(cid))

    state = make_state(clans=[_clan_row("Oda"), _clan_row("Shimazu")])

    await cog._sync_diplomatic_channels(state)

    ch = channels[0]
    granted_targets = [c.args[0] for c in ch.set_permissions.await_args_list]
    assert guild.default_role in granted_targets
    assert oda_role in granted_targets
    assert shimazu_role in granted_targets

    oda_overwrite = next(
        c.kwargs["overwrite"]
        for c in ch.set_permissions.await_args_list
        if c.args[0] is oda_role
    )
    assert oda_overwrite.view_channel is True
    assert oda_overwrite.send_messages is True


async def test_sync_diplomatic_channels_warns_umpire_when_role_missing():
    """If a clan's role no longer exists (e.g. renamed), post an umpire alert
    instead of silently leaving that clan without access."""
    cog = make_cog()
    cog.bot.config.diplo_category_ids = [111]

    guild = MagicMock()
    guild.roles = []  # no roles exist at all
    guild.default_role = MagicMock()

    category, channels = _diplo_category(["oda---shimazu"])
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    state = make_state(clans=[_clan_row("Oda"), _clan_row("Shimazu")])

    await cog._sync_diplomatic_channels(state)

    warning_calls = [
        c for c in cog._post_to_channel.await_args_list if "Discord role" in c.args[1]
    ]
    assert len(warning_calls) == 2  # one per missing clan role


async def test_sync_diplomatic_channels_skips_channel_with_no_identifiable_clan():
    """A channel whose name matches no known clan is left untouched."""
    cog = make_cog()
    cog.bot.config.diplo_category_ids = [111]

    guild = MagicMock()
    guild.roles = []
    guild.default_role = MagicMock()

    category, channels = _diplo_category(["totally-unrelated-channel"])
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    state = make_state(clans=[_clan_row("Oda"), _clan_row("Shimazu")])

    await cog._sync_diplomatic_channels(state)

    channels[0].set_permissions.assert_not_awaited()


async def test_sync_diplomatic_channels_reads_categories_from_config():
    """Category IDs come from config, not a hardcoded constant."""
    cog = make_cog()
    cog.bot.config.diplo_category_ids = [555]

    guild = MagicMock()
    guild.roles = []
    guild.default_role = MagicMock()
    category, channels = _diplo_category(["oda---shimazu"])

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(side_effect=lambda cid: {555: category}.get(cid))

    state = make_state(clans=[_clan_row("Oda"), _clan_row("Shimazu")])

    await cog._sync_diplomatic_channels(state)

    cog.bot.get_channel.assert_any_call(555)


# ---------------------------------------------------------------------------
# _post_resolution_checks: diplomatic sync must run before prisoner sync
# ---------------------------------------------------------------------------


async def test_diplomatic_sync_runs_before_prisoner_sync():
    """_sync_diplomatic_channels must run before _sync_prisoner_channels so the
    captured-member read-only overwrite the latter sets isn't overwritten."""
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)  # short-circuits unmocked syncs
    call_order = []

    async def _record_diplo(_state):
        call_order.append("diplomatic")

    async def _record_prisoner(_state):
        call_order.append("prisoner")

    state = make_state(current_turn=1)
    cog._fetch_game_state = AsyncMock(return_value=state)
    cog._check_player_colocation = AsyncMock()
    cog._sync_player_roles = AsyncMock()
    cog._sync_jail_threads = AsyncMock()
    cog._sync_letter_threads = AsyncMock()
    cog._check_pillage = AsyncMock()
    cog._apply_winter_attrition = AsyncMock()
    cog._sync_diplomatic_channels = AsyncMock(side_effect=_record_diplo)
    cog._sync_prisoner_channels = AsyncMock(side_effect=_record_prisoner)

    with (
        patch("bot.cogs._resolvers_battles.resolve_battles", new=AsyncMock()),
        patch(
            "bot.services.queries.characters.increment_captured_resolves",
            new=AsyncMock(),
        ),
        patch("bot.cogs.resolvers._renew_escape_guards", new=AsyncMock()),
        patch("bot.services.queries.invites.clear_all_invites", new=AsyncMock()),
    ):
        await cog._post_resolution_checks()

    assert call_order == ["diplomatic", "prisoner"]


# ---------------------------------------------------------------------------
# _check_faction_elimination: archive diplomatic channels
# ---------------------------------------------------------------------------


async def test_faction_elimination_archives_diplo_channels():
    """Eliminating a clan renames its diplo channels with an 'archived-' prefix,
    denies @everyone, restricts the surviving clan to read-only, and posts a notice."""
    from bot.cogs.resolvers import _check_faction_elimination

    cog = make_cog()
    cog.bot.config.diplo_category_ids = [111]
    cog.bot.db = AsyncMock()

    guild = MagicMock()
    guild.default_role = MagicMock()
    eliminated_role = MagicMock()
    guild.get_role = MagicMock(return_value=eliminated_role)
    eliminated_role.delete = AsyncMock()

    surviving_role = MagicMock()
    surviving_role.name = "Arima"
    guild.roles = [surviving_role]

    diplo_ch = MagicMock()
    diplo_ch.name = "arima-chosokabe"
    diplo_ch.set_permissions = AsyncMock()
    diplo_ch.edit = AsyncMock()
    diplo_ch.send = AsyncMock()

    category = MagicMock(spec=discord.CategoryChannel)
    category.text_channels = [diplo_ch]

    def _get_channel(cid):
        return {111: category}.get(int(cid))

    guild.get_channel = MagicMock(side_effect=_get_channel)
    cog.bot.guilds = [guild]

    state = make_state(
        armies=[],
        provinces=[{"province_name": "Bungo", "controlled_by": "Arima"}],
        clans=[_eliminable_clan_row("Chosokabe"), _clan_row("Arima")],
        clan_relations=[],
        roster=[],
    )

    with patch("bot.services.queries.clans.update_clan", new=AsyncMock()):
        await _check_faction_elimination(cog, state)

    diplo_ch.edit.assert_awaited_once_with(name="archived-arima-chosokabe")
    diplo_ch.send.assert_awaited_once()
    assert "Chosokabe" in diplo_ch.send.await_args.args[0]

    everyone_call = next(
        c
        for c in diplo_ch.set_permissions.await_args_list
        if c.args[0] is guild.default_role
    )
    assert everyone_call.kwargs["overwrite"].view_channel is False

    surviving_call = next(
        c
        for c in diplo_ch.set_permissions.await_args_list
        if c.args[0] is surviving_role
    )
    assert surviving_call.kwargs["overwrite"].view_channel is True
    assert surviving_call.kwargs["overwrite"].send_messages is False


async def test_faction_elimination_skips_channels_for_other_clans():
    """A diplo channel not involving the eliminated clan is left untouched."""
    from bot.cogs.resolvers import _check_faction_elimination

    cog = make_cog()
    cog.bot.config.diplo_category_ids = [111]
    cog.bot.db = AsyncMock()

    guild = MagicMock()
    guild.default_role = MagicMock()
    guild.get_role = MagicMock(return_value=None)
    guild.roles = []

    unrelated_ch = MagicMock()
    unrelated_ch.name = "oda-shimazu"
    unrelated_ch.set_permissions = AsyncMock()
    unrelated_ch.edit = AsyncMock()
    unrelated_ch.send = AsyncMock()

    category = MagicMock(spec=discord.CategoryChannel)
    category.text_channels = [unrelated_ch]
    guild.get_channel = MagicMock(side_effect=lambda cid: {111: category}.get(int(cid)))
    cog.bot.guilds = [guild]

    state = make_state(
        armies=[],
        provinces=[],
        clans=[_eliminable_clan_row("Chosokabe")],
        clan_relations=[],
        roster=[],
    )

    with patch("bot.services.queries.clans.update_clan", new=AsyncMock()):
        await _check_faction_elimination(cog, state)

    unrelated_ch.edit.assert_not_awaited()
    unrelated_ch.send.assert_not_awaited()


# ---------------------------------------------------------------------------
# _sync_jail_threads tests
# ---------------------------------------------------------------------------


async def test_lift_prisoner_restrictions_restores_access_and_closes_jail_thread():
    """Faction overwrites go away, the colo mute is undone, other overwrites are left alone."""
    cog = make_cog()
    guild = MagicMock()
    member = MagicMock()
    guild.get_member = MagicMock(return_value=member)
    thread = MagicMock(edit=AsyncMock())
    guild.get_thread = MagicMock(return_value=thread)

    def channel(name, overwrite):
        ch = MagicMock(set_permissions=AsyncMock())
        ch.name = name
        ch.overwrites = {member: overwrite}
        return ch

    muted = discord.PermissionOverwrite(view_channel=True, send_messages=False)
    faction_ch = channel("satake-relations", muted)
    colo_ch = channel("colo-musashi", muted)
    unrelated_ch = channel("colo-sado", discord.PermissionOverwrite(send_messages=True))
    guild.text_channels = [faction_ch, colo_ch, unrelated_ch]
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=None)
    cog._fetch_game_state = AsyncMock(
        return_value=make_state(
            clans=[_clan_row("Satake", team_chat_id="", order_channel_id="")]
        )
    )

    with patch("bot.cogs.resolvers.asyncio.sleep", new=AsyncMock()):
        await cog._lift_prisoner_restrictions(
            {"discord_id": "1", "faction": "Satake", "jail_thread_id": 555}
        )

    thread.edit.assert_awaited_once_with(archived=True, locked=True)
    faction_ch.set_permissions.assert_awaited_once_with(member, overwrite=None)
    assert colo_ch.set_permissions.call_args.kwargs["overwrite"].send_messages is True
    unrelated_ch.set_permissions.assert_not_called()


@pytest.mark.parametrize(
    "faction, channel_name, expected",
    [
        ("Mori", "aomori", False),
        ("Mori", "mori-hojo", True),
        ("Mori", "hojo-mori", True),
        ("Mori", "archived-mori-hojo", True),
        ("East India Company", "east-india-company-hojo", True),
        ("", "aomori", False),
    ],
)
def test_faction_channels_match_whole_words(faction, channel_name, expected):
    cog = make_cog()
    guild = MagicMock()
    channel = MagicMock()
    channel.name = channel_name
    guild.text_channels = [channel]

    result = cog._faction_channels(guild, make_state(), faction)

    assert (channel in result) is expected


# ---------------------------------------------------------------------------
# Instant capture restrictions and clan-change access
# ---------------------------------------------------------------------------


def _channel(name, overwrites=None):
    ch = MagicMock()
    ch.name = name
    ch.overwrites = overwrites if overwrites is not None else {}
    ch.set_permissions = AsyncMock()
    return ch


async def test_restrict_new_prisoner_mutes_clan_and_province_channels():
    from bot.cogs.resolvers import PRISONER_OVERWRITE

    cog = make_cog()
    member = MagicMock(id=42)
    team_chat = _channel("oda-team-chat")
    speaking = discord.PermissionOverwrite(view_channel=True, send_messages=True)
    province = _channel("kyoto", {member: speaking})
    other_province = _channel("owari")
    category = MagicMock(text_channels=[province, other_province])
    guild = MagicMock(text_channels=[team_chat, province, other_province])
    guild.get_member = MagicMock(return_value=member)
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(
        side_effect=lambda cid: category if cid == 111 else None
    )
    cog._fetch_game_state = AsyncMock(
        return_value=make_state(clans=[{"clan_name": "Oda"}])
    )

    with patch("bot.cogs.resolvers.asyncio.sleep", new=AsyncMock()):
        await cog._restrict_new_prisoner({"discord_id": "42", "faction": "Oda"})

    team_chat.set_permissions.assert_awaited_once_with(
        member, overwrite=PRISONER_OVERWRITE
    )
    province.set_permissions.assert_awaited_once_with(
        member, overwrite=PRISONER_OVERWRITE
    )
    other_province.set_permissions.assert_not_awaited()


async def test_clan_change_access_clears_old_overwrites_and_swaps_threads():
    cog = make_cog()
    member = MagicMock(id=42)
    stale = discord.PermissionOverwrite(view_channel=True, send_messages=False)
    old_chat = _channel("satake-team-chat", {member: stale})
    new_chat = _channel("hojo-team-chat", {member: stale})
    member.guild = MagicMock(text_channels=[old_chat, new_chat])
    threads = {
        1: MagicMock(add_user=AsyncMock(), remove_user=AsyncMock()),  # Satake letters
        2: MagicMock(add_user=AsyncMock(), remove_user=AsyncMock()),  # Hojo letters
        3: MagicMock(add_user=AsyncMock(), remove_user=AsyncMock()),  # Satake's jail
        4: MagicMock(add_user=AsyncMock(), remove_user=AsyncMock()),  # other jail
    }
    state = make_state(
        clans=[
            {"clan_name": "Satake", "letter_thread_id": 1},
            {"clan_name": "Hojo", "letter_thread_id": 2},
        ],
        roster=[
            {"status": "captured", "capturing_clan": "Satake", "jail_thread_id": 3},
            {"status": "captured", "capturing_clan": "Hojo", "jail_thread_id": 4},
        ],
    )
    cog._fetch_game_state = AsyncMock(return_value=state)

    async def fetch_thread(_bot, _guild, tid):
        return threads.get(tid)

    with (
        patch("bot.cogs.resolvers.asyncio.sleep", new=AsyncMock()),
        patch("bot.cogs._jail.fetch_thread", new=fetch_thread),
    ):
        await cog._sync_clan_change_access(member, "Satake", "Hojo")

    old_chat.set_permissions.assert_awaited_once_with(member, overwrite=None)
    new_chat.set_permissions.assert_not_awaited()
    threads[1].remove_user.assert_awaited_once_with(member)
    threads[2].add_user.assert_awaited_once_with(member)
    threads[3].remove_user.assert_awaited_once_with(member)
    threads[4].remove_user.assert_not_awaited()
