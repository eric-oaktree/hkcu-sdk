from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock, patch
from bot.cogs.resolvers import GameState

# ---------------------------------------------------------------------------
# Shared test helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.config.diplo_category_ids = [100000000000000002, 100000000000000003]
    bot.db = MagicMock()
    return bot


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    return cog


def make_state(**kwargs) -> GameState:
    defaults = dict(
        roster=[],
        provinces=[],
        province_connections=[],
        armies=[],
        clans=[],
        knowledge=[],
        buildings=[],
        diplo_grid=[],
        fortress_status=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="",
    )
    defaults.update(kwargs)
    return GameState(**defaults)


def _char(discord_id="1", faction="Oda", authority="5", target_clan="Shimazu") -> dict:
    return {
        "discord_id": discord_id,
        "character_name": "Test",
        "faction": faction,
        "authority": str(authority),
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "establish_relations",
        "order_meta": target_clan,
        "status": "",
        "title": "",
    }


def _make_guild(existing_channels: list[str] | None = None):
    """Create a mock guild with optional pre-existing channel names."""
    guild = MagicMock()
    guild.default_role = MagicMock()

    mock_channels = []
    for ch_name in existing_channels or []:
        ch = MagicMock()
        ch.name = ch_name
        mock_channels.append(ch)

    # category with .channels attribute
    category = MagicMock()
    category.channels = mock_channels
    guild.get_channel = MagicMock(return_value=category)

    # roles: Oda and Shimazu
    oda_role = MagicMock()
    oda_role.mention = "@Oda"
    shimazu_role = MagicMock()
    shimazu_role.mention = "@Shimazu"

    guild.roles = [oda_role, shimazu_role]

    new_channel = AsyncMock()
    new_channel.send = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=new_channel)

    return guild, new_channel


# ---------------------------------------------------------------------------
# resolve_establish_relations tests
# ---------------------------------------------------------------------------


async def test_establish_relations_creates_channel():
    """Success: creates a private channel, notifies both orders channels, Authority +1."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    cog = make_cog()
    char = _char()
    state = make_state()

    guild = MagicMock()
    guild.default_role = MagicMock()
    category = MagicMock()
    category.channels = []  # no existing channels
    guild.get_channel = MagicMock(return_value=category)

    oda_role = MagicMock()
    oda_role.mention = "@Oda"
    shimazu_role = MagicMock()
    shimazu_role.mention = "@Shimazu"
    guild.roles = [oda_role, shimazu_role]

    new_channel = AsyncMock()
    new_channel.send = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=new_channel)

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    with patch(
        "discord.utils.get",
        side_effect=lambda seq, **kw: {"Oda": oda_role, "Shimazu": shimazu_role}.get(
            kw.get("name")
        ),
    ):
        updates, _ = await resolve_establish_relations(cog, [char], state)

    # Channel created
    guild.create_text_channel.assert_awaited_once()
    call_kwargs = guild.create_text_channel.call_args
    assert call_kwargs.kwargs["name"] == "Oda - Shimazu"
    assert call_kwargs.kwargs["slowmode_delay"] == 7200

    # Both orders channels notified
    assert cog._post_to_channel.await_count == 2

    # Authority +1 (lowercase key)
    auth_update = next(v for _, v in updates if "authority" in v)
    assert auth_update["authority"] == 6


async def test_establish_relations_skips_if_channel_exists():
    """If a channel for this pair already exists, skip creation and notify orders channel."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    cog = make_cog()
    char = _char()  # Oda → Shimazu
    state = make_state()

    guild = MagicMock()
    guild.default_role = MagicMock()
    existing_ch = MagicMock()
    existing_ch.name = "oda---shimazu"
    category = MagicMock()
    category.channels = [existing_ch]
    guild.create_text_channel = AsyncMock()

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    with patch("discord.utils.get", return_value=None):
        updates, _ = await resolve_establish_relations(cog, [char], state)

    # No new channel created
    guild.create_text_channel.assert_not_awaited()
    # Orders channel notified about existing channel
    cog._post_to_channel.assert_awaited()
    # Authority still +1
    auth_update = next(v for _, v in updates if "authority" in v)
    assert auth_update["authority"] == 6


async def test_establish_relations_detects_reverse_channel_order():
    """Existing channel in reverse order (Shimazu - Oda) is detected, skips creation."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    cog = make_cog()
    char = _char()  # Oda → Shimazu
    state = make_state()

    guild = MagicMock()
    guild.default_role = MagicMock()
    reverse_ch = MagicMock()
    reverse_ch.name = "shimazu---oda"  # reverse order already exists
    category = MagicMock()
    category.channels = [reverse_ch]
    guild.create_text_channel = AsyncMock()

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    with patch("discord.utils.get", return_value=None):
        updates, _ = await resolve_establish_relations(cog, [char], state)

    guild.create_text_channel.assert_not_awaited()


async def test_establish_relations_channel_permissions():
    """Created channel denies @everyone and grants both clan roles."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    cog = make_cog()
    char = _char()
    state = make_state()

    guild = MagicMock()
    guild.default_role = MagicMock()
    category = MagicMock()
    category.channels = []
    guild.get_channel = MagicMock(return_value=category)

    oda_role = MagicMock()
    oda_role.mention = "@Oda"
    shimazu_role = MagicMock()
    shimazu_role.mention = "@Shimazu"
    guild.roles = [oda_role, shimazu_role]

    new_channel = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=new_channel)

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    with patch(
        "discord.utils.get",
        side_effect=lambda seq, **kw: {"Oda": oda_role, "Shimazu": shimazu_role}.get(
            kw.get("name")
        ),
    ):
        await resolve_establish_relations(cog, [char], state)

    call_kwargs = guild.create_text_channel.call_args.kwargs
    overwrites = call_kwargs["overwrites"]

    # @everyone denied
    everyone_overwrite = overwrites[guild.default_role]
    assert everyone_overwrite.view_channel is False

    # Both clan roles granted view access
    assert oda_role in overwrites
    assert shimazu_role in overwrites
    assert overwrites[oda_role].view_channel is True
    assert overwrites[shimazu_role].view_channel is True


async def test_establish_relations_authority_incremented():
    """Authority +1 on both success and already-exists paths."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    async def run(existing: bool):
        cog = make_cog()
        char = _char(authority="5")
        state = make_state()
        guild = MagicMock()
        guild.default_role = MagicMock()
        ch = MagicMock()
        ch.name = "oda---shimazu" if existing else "unrelated-channel"
        category = MagicMock()
        category.channels = [ch]
        guild.get_channel = MagicMock(return_value=category)
        new_channel = AsyncMock()
        guild.create_text_channel = AsyncMock(return_value=new_channel)
        cog.bot.get_guild = MagicMock(return_value=guild)
        cog.bot.get_channel = MagicMock(return_value=category)
        with patch("discord.utils.get", return_value=None):
            updates, _ = await resolve_establish_relations(cog, [char], state)
        return next(v for _, v in updates if "authority" in v)

    success = await run(existing=False)
    already_exists = await run(existing=True)

    assert success["authority"] == 6
    assert already_exists["authority"] == 6


async def test_establish_relations_warns_umpire_when_role_missing():
    """If a clan's Discord role can't be resolved, an umpire alert is posted
    so a human notices before the clan discovers it can't see its own channel."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    cog = make_cog()
    char = _char()
    state = make_state()

    guild = MagicMock()
    guild.default_role = MagicMock()
    category = MagicMock()
    category.channels = []
    guild.get_channel = MagicMock(return_value=category)
    guild.roles = []  # neither clan role exists

    new_channel = AsyncMock()
    guild.create_text_channel = AsyncMock(return_value=new_channel)

    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = MagicMock(return_value=category)

    with patch("discord.utils.get", return_value=None):
        await resolve_establish_relations(cog, [char], state)

    warning_calls = [
        c for c in cog._post_to_channel.await_args_list if "Discord role" in c.args[1]
    ]
    assert warning_calls, "expected an umpire warning about the missing clan role(s)"
    assert "Oda" in warning_calls[0].args[1]
    assert "Shimazu" in warning_calls[0].args[1]


async def test_establish_relations_no_warning_when_roles_found():
    """No umpire alert when both clan roles resolve normally."""
    from bot.cogs._resolvers_social import resolve_establish_relations

    cog = make_cog()
    char = _char()
    state = make_state()
    guild, new_channel = _make_guild()
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog.bot.get_channel = guild.get_channel

    oda_role, shimazu_role = guild.roles

    with patch(
        "discord.utils.get",
        side_effect=lambda seq, **kw: {"Oda": oda_role, "Shimazu": shimazu_role}.get(
            kw.get("name")
        ),
    ):
        await resolve_establish_relations(cog, [char], state)

    warning_calls = [
        c for c in cog._post_to_channel.await_args_list if "Discord role" in c.args[1]
    ]
    assert not warning_calls


# ---------------------------------------------------------------------------
# resolve_claim_daimyo capture zone tests
# ---------------------------------------------------------------------------
# Note: updates are now (discord_id, fields_dict) tuples; use discord_id as key


async def test_claim_daimyo_loser_captured_on_threshold_minus_1():
    """Roll of threshold-1 results in capture, not flee."""
    from bot.cogs._resolvers_social import resolve_claim_daimyo, _flee_threshold
    import unittest.mock

    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    usurper = {
        "discord_id": "100",
        "character_name": "Usurper",
        "faction": "Oda",
        "authority": "5",
        "location": "Kyoto",
        "title": "Karo",
        "mission": "claim_daimyo",
        "order_meta": "",
        "status": "",
        "current_location": "Kyoto",
    }
    daimyo = {
        "discord_id": "200",
        "character_name": "OldDaimyo",
        "faction": "Oda",
        "authority": "5",
        "title": "Daimyo",
        "status": "",
        "current_location": "Kyoto",
        "location": "Kyoto",
    }
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    state = make_state(
        roster=[usurper, daimyo],
        clans=clans,
        armies=[],
        provinces=[],
        buildings=[],
    )

    # authority is equal → coin flip, force usurper to win
    # Then flee threshold = _flee_threshold(0, False, False)
    threshold = _flee_threshold(0, False, False)
    capture_roll = threshold - 1  # capture zone

    with unittest.mock.patch(
        "random.random", return_value=0.0
    ):  # usurper wins coin flip
        with unittest.mock.patch("random.randint", return_value=capture_roll):
            updates, _ = await resolve_claim_daimyo(cog, [usurper], state)

    loser_update = next(u for did, u in updates if did == "200")
    assert loser_update.get("status") == "captured"
    assert "authority" not in loser_update  # prisoners keep their Authority
    assert "faction" not in loser_update  # faction unchanged


async def test_claim_daimyo_loser_captured_on_threshold_plus_2():
    """Roll of threshold+2 results in capture, not die."""
    from bot.cogs._resolvers_social import resolve_claim_daimyo, _flee_threshold
    import unittest.mock

    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    usurper = {
        "discord_id": "100",
        "character_name": "Usurper",
        "faction": "Oda",
        "authority": "5",
        "location": "Kyoto",
        "title": "Karo",
        "mission": "claim_daimyo",
        "order_meta": "",
        "status": "",
        "current_location": "Kyoto",
    }
    daimyo = {
        "discord_id": "200",
        "character_name": "OldDaimyo",
        "faction": "Oda",
        "authority": "5",
        "title": "Daimyo",
        "status": "",
        "current_location": "Kyoto",
        "location": "Kyoto",
    }
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    state = make_state(
        roster=[usurper, daimyo],
        clans=clans,
        armies=[],
        provinces=[],
        buildings=[],
    )

    threshold = _flee_threshold(0, False, False)
    capture_roll = threshold + 2

    with unittest.mock.patch("random.random", return_value=0.0):
        with unittest.mock.patch("random.randint", return_value=capture_roll):
            updates, _ = await resolve_claim_daimyo(cog, [usurper], state)

    loser_update = next(u for did, u in updates if did == "200")
    assert loser_update.get("status") == "captured"


async def test_claim_daimyo_loser_dies_outside_capture_zone():
    """Roll of threshold+3 results in death, not capture."""
    from bot.cogs._resolvers_social import resolve_claim_daimyo, _flee_threshold
    import unittest.mock

    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    usurper = {
        "discord_id": "100",
        "character_name": "Usurper",
        "faction": "Oda",
        "authority": "5",
        "location": "Kyoto",
        "title": "Karo",
        "mission": "claim_daimyo",
        "order_meta": "",
        "status": "",
        "current_location": "Kyoto",
    }
    daimyo = {
        "discord_id": "200",
        "character_name": "OldDaimyo",
        "faction": "Oda",
        "authority": "5",
        "title": "Daimyo",
        "status": "",
        "current_location": "Kyoto",
        "location": "Kyoto",
    }
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    state = make_state(
        roster=[usurper, daimyo],
        clans=clans,
        armies=[],
        provinces=[],
        buildings=[],
    )

    threshold = _flee_threshold(0, False, False)
    die_roll = threshold + 3

    with unittest.mock.patch("random.random", return_value=0.0):
        with unittest.mock.patch("random.randint", return_value=die_roll):
            updates, _ = await resolve_claim_daimyo(cog, [usurper], state)

    loser_update = next(u for did, u in updates if did == "200")
    assert loser_update.get("status") == "dead"


async def test_claim_daimyo_capture_does_not_remove_clan_or_title_role():
    """When the loser is captured, clan role and non-Daimyo title role are NOT removed."""
    from bot.cogs._resolvers_social import resolve_claim_daimyo, _flee_threshold
    import unittest.mock

    cog = make_cog()

    # Build a guild with mock roles
    daimyo_role = MagicMock()
    daimyo_role.name = "Daimyo"
    clan_role = MagicMock()
    clan_role.name = "Oda"
    karo_role = MagicMock()
    karo_role.name = "Karo"

    loser_member = MagicMock()
    loser_member.roles = [daimyo_role, clan_role, karo_role]
    loser_member.remove_roles = AsyncMock()

    guild = MagicMock()
    guild.get_member = MagicMock(
        side_effect=lambda uid: loser_member if str(uid) == "200" else None
    )

    def get_role(name):
        return {
            daimyo_role.name: daimyo_role,
            clan_role.name: clan_role,
            karo_role.name: karo_role,
        }.get(name)

    with unittest.mock.patch(
        "discord.utils.get", side_effect=lambda roles, name: get_role(name)
    ):
        cog.bot.get_guild = MagicMock(return_value=guild)
        cog._post_to_channel = AsyncMock()

        usurper = {
            "discord_id": "100",
            "character_name": "Usurper",
            "faction": "Oda",
            "authority": "10",
            "location": "Kyoto",
            "title": "Karo",
            "mission": "claim_daimyo",
            "order_meta": "",
            "status": "",
            "current_location": "Kyoto",
        }
        daimyo = {
            "discord_id": "200",
            "character_name": "OldDaimyo",
            "faction": "Oda",
            "authority": "5",
            "title": "Daimyo",
            "status": "",
            "current_location": "Kyoto",
            "location": "Kyoto",
        }
        clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
        state = make_state(
            roster=[usurper, daimyo],
            clans=clans,
            armies=[],
            provinces=[],
            buildings=[],
        )

        # usurper has higher authority (10 vs 5) → wins; gap=winner-loser=5
        # T=_flee_threshold(5,False,False)=5; capture zone roll = T-1
        threshold = _flee_threshold(5, False, False)
        capture_roll = threshold - 1

        with unittest.mock.patch("random.randint", return_value=capture_roll):
            await resolve_claim_daimyo(cog, [usurper], state)

    # Collect every role passed across all remove_roles calls
    all_removed = []
    for call in loser_member.remove_roles.call_args_list:
        all_removed.extend(call.args)
    assert clan_role not in all_removed
    assert karo_role not in all_removed


# ---------------------------------------------------------------------------
# Authority chain: praise_self → slander → bestow_praises → claim_daimyo
# ---------------------------------------------------------------------------
# Scenario:
#   Player A ("AAA"): Oda Daimyo, starts with authority=6
#     - praises self  → +10 → 16
#     - gets slandered → -5  → 11
#   Player B ("BBB"): Oda Karo, starts with authority=2
#     - gets praised  → +2  → 4
#   Claim-daimyo: B (4 auth) challenges A (11 auth) → A wins.


async def test_authority_chain_praise_self_sets_correct_value():
    """Player A (auth=6) praises self → authority=16 in updates and in-memory."""
    from bot.cogs._resolvers_social import resolve_praise_self

    player_a = {
        "discord_id": "AAA",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "praise_self",
        "order_meta": "",
        "status": "",
        "authority": 6,
        "title": "Daimyo",
    }
    cog = make_cog()
    state = make_state(roster=[player_a])

    updates, _ = await resolve_praise_self(cog, [player_a], state)

    auth_update = next(v for did, v in updates if did == "AAA" and "authority" in v)
    assert auth_update["authority"] == 16
    assert player_a["authority"] == 16  # in-memory update applied


async def test_authority_chain_slander_reduces_target_by_5_and_actor_by_2():
    """Slandering player A (authority=16) drops A to 11; slanderer drops by 2."""
    from bot.cogs._resolvers_social import resolve_slander_opponent

    player_a = {
        "discord_id": "AAA",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "authority": 16,
        "title": "Daimyo",
        "status": "",
        "current_location": "Kyoto",
    }
    slanderer = {
        "discord_id": "SSS",
        "character_name": "Rival",
        "faction": "Imagawa",
        "location": "Owari",
        "current_location": "Owari",
        "mission": "slander_opponent",
        "order_meta": "AAA",
        "authority": 5,
        "title": "",
        "status": "",
    }
    cog = make_cog()
    state = make_state(roster=[player_a, slanderer])

    updates, _ = await resolve_slander_opponent(cog, [slanderer], state)

    target_update = next(v for did, v in updates if did == "AAA" and "authority" in v)
    actor_update = next(v for did, v in updates if did == "SSS" and "authority" in v)
    assert target_update["authority"] == 11  # 16 - 5
    assert player_a["authority"] == 11  # in-memory
    assert actor_update["authority"] == 3  # 5 - 2


async def test_authority_chain_bestow_praises_increases_target_by_2():
    """Player B (authority=2) gets praised → authority=4 in updates and in-memory."""
    from bot.cogs._resolvers_social import resolve_bestow_praises

    player_b = {
        "discord_id": "BBB",
        "character_name": "Ieyasu",
        "faction": "Oda",
        "location": "Kyoto",
        "authority": 2,
        "title": "Karo",
        "status": "",
        "current_location": "Kyoto",
    }
    praiser = {
        "discord_id": "PPP",
        "character_name": "Ally",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "bestow_praises",
        "order_meta": "BBB",
        "authority": 8,
        "title": "",
        "status": "",
    }
    cog = make_cog()
    state = make_state(roster=[player_b, praiser])

    updates, _ = await resolve_bestow_praises(cog, [praiser], state)

    target_update = next(v for did, v in updates if did == "BBB" and "authority" in v)
    assert target_update["authority"] == 4  # 2 + 2
    assert player_b["authority"] == 4  # in-memory


async def test_claim_daimyo_daimyo_wins_over_lower_authority_usurper():
    """Player A (Daimyo, auth=11) defeats Player B (usurper, auth=4).

    After the authority chain: A ends at 11, B ends at 4.  A wins since 11 > 4.
    With flee roll=1 (≤ threshold-2=15), the loser (B) flees into exile.
    """
    from bot.cogs._resolvers_social import resolve_claim_daimyo
    import unittest.mock

    # State after the authority chain
    player_a = {
        "discord_id": "AAA",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 11,
        "title": "Daimyo",
        "status": "",
        "mission": "",
        "order_meta": "",
    }
    player_b = {
        "discord_id": "BBB",
        "character_name": "Ieyasu",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "claim_daimyo",
        "order_meta": "",
        "authority": 4,
        "title": "Karo",
        "status": "",
    }
    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    state = make_state(
        roster=[player_a, player_b],
        clans=[{"clan_name": "Oda", "capital": "Kyoto"}],
        provinces=[
            {
                "province_name": "Owari",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "building_slot_1": "",
                "building_slot_2": "",
                "building_slot_3": "",
                "building_slot_4": "",
                "building_slot_5": "",
            }
        ],
        province_connections=[{"province_a": "Kyoto", "province_b": "Owari"}],
        buildings=[],
        armies=[],
    )

    # A(11) beats B(4); gap = winner(11) - loser(4) = 7; threshold = 10 - 7 = 3
    # flee if roll ≤ T-2 = 1; roll=1 → loser flees
    with unittest.mock.patch("random.randint", return_value=1):
        updates, _ = await resolve_claim_daimyo(cog, [player_b], state)

    # Player A (winner / Daimyo) retains Daimyo title
    winner_title_update = next(v for did, v in updates if did == "AAA" and "title" in v)
    assert winner_title_update["title"] == "Daimyo"

    # Player B (loser / usurper) flees: title cleared, faction set to rebel
    loser_flee_update = next(
        v
        for did, v in updates
        if did == "BBB" and v.get("title") == "" and "faction" in v
    )
    assert loser_flee_update["faction"] == "Rebel Oda"

    # No world_decs announcement since the Daimyo (not usurper) won
    world_decs_posts = [
        call
        for call in cog._post_to_channel.call_args_list
        if "claimed the position of Daimyo" in str(call)
    ]
    assert world_decs_posts == []


async def test_claim_daimyo_loser_flees_with_army_goes_rebel():
    """Loser who flees while leading an army keeps the army; both get faction 'Rebel <clan>'."""
    from bot.cogs._resolvers_social import resolve_claim_daimyo
    import unittest.mock

    cog = make_cog()
    cog.bot.get_guild = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    # Daimyo wins decisively (auth 15 vs 3); gap=12, threshold=10-12=-2 → clamped to 2
    # flee if roll ≤ T-2 = 0 → impossible at threshold=2, so use threshold=10 (equal auth)
    # to guarantee a flee: equal auth → T=10, flee if roll ≤ 8; roll=1
    daimyo = {
        "discord_id": "200",
        "character_name": "OldDaimyo",
        "faction": "Oda",
        "authority": "5",
        "title": "Daimyo",
        "status": "",
        "current_location": "Kyoto",
        "location": "Kyoto",
    }
    usurper = {
        "discord_id": "100",
        "character_name": "Usurper",
        "faction": "Oda",
        "authority": "5",
        "location": "Kyoto",
        "title": "Karo",
        "mission": "claim_daimyo",
        "order_meta": "",
        "status": "",
        "current_location": "Kyoto",
    }
    led_army = {
        "army_name": "Army of Shadows",
        "clan": "Oda",
        "leader_id": "200",
        "location": "Kyoto",  # daimyo (loser) leads the army
    }
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    state = make_state(
        roster=[usurper, daimyo],
        clans=clans,
        armies=[led_army],
        provinces=[],
        buildings=[],
    )

    # Equal auth → coin flip; force usurper to win (random.random=0.0)
    # roll=1 → flee (T=10, flee if ≤ 8)
    with unittest.mock.patch(
        "bot.services.queries.armies.update_army", new_callable=AsyncMock
    ) as mock_army_update:
        with unittest.mock.patch("random.random", return_value=0.0):
            with unittest.mock.patch("random.randint", return_value=1):
                updates, _ = await resolve_claim_daimyo(cog, [usurper], state)

    # Loser (daimyo, id=200) flees with rebel faction
    loser_update = next(u for did, u in updates if did == "200")
    assert loser_update.get("faction") == "Rebel Oda"
    assert loser_update.get("title") == ""

    # Army updated to rebel clan
    rebel_call = any(
        call.kwargs.get("clan") == "Rebel Oda" and "Army of Shadows" in call.args
        for call in mock_army_update.call_args_list
    )
    assert rebel_call, "Expected army clan to be set to 'Rebel Oda'"


# ---------------------------------------------------------------------------
# _has_fortress: uses fortress_status, not building slots
# ---------------------------------------------------------------------------


def test_has_fortress_returns_true_when_fortress_status_has_entry():
    """_has_fortress returns True when fortress_status contains an entry for the province."""
    from bot.cogs._resolvers_social import _has_fortress

    province_row = {"province_name": "Kyoto"}
    fortress_status = [{"province_name": "Kyoto", "fortress_level": 1}]

    assert _has_fortress(province_row, fortress_status) is True


def test_has_fortress_returns_false_when_fortress_status_has_no_entry():
    """_has_fortress returns False when fortress_status has no entry for the province."""
    from bot.cogs._resolvers_social import _has_fortress

    province_row = {"province_name": "Kyoto"}
    fortress_status = [{"province_name": "Nara", "fortress_level": 1}]

    assert _has_fortress(province_row, fortress_status) is False


def test_has_fortress_ignores_building_slots():
    """_has_fortress returns False even if a building slot contains 'Fortress' (old behavior)."""
    from bot.cogs._resolvers_social import _has_fortress

    province_row = {
        "province_name": "Kyoto",
        "building_slot_1": "Fortress",  # old-style — must NOT cause True
    }
    fortress_status = []  # no fortress_status entry

    assert _has_fortress(province_row, fortress_status) is False


# ---------------------------------------------------------------------------
# resolve_move follow tests
# ---------------------------------------------------------------------------


async def test_resolve_move_follow_uses_target_location_from_state():
    from bot.cogs._resolvers_social import resolve_move

    cog = make_cog()

    target_char_in_state = {
        "discord_id": "999",
        "character_name": "Hideyoshi",
        "faction": "Oda",
        "current_location": "Osaka",
        "location": "",
    }
    follower = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "authority": "5",
        "location": "",
        "current_location": "Kyoto",
        "mission": "move",
        "order_meta": "follow:999",
        "status": "",
        "title": "",
    }

    state = make_state(roster=[follower, target_char_in_state], knowledge=[])

    with patch("bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()):
        updates, _ = await resolve_move(cog, [follower], state)

    movement = next(u for _, u in updates if "current_location" in u)
    assert movement["current_location"] == "Osaka"


async def test_resolve_move_follow_target_not_found_skips_movement():
    """When follow target is absent from roster, no movement update is written."""
    from bot.cogs._resolvers_social import resolve_move

    cog = make_cog()

    follower = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "authority": "5",
        "location": "",
        "current_location": "Kyoto",
        "mission": "move",
        "order_meta": "follow:999",
        "status": "",
        "title": "",
    }

    state = make_state(roster=[follower], knowledge=[])

    with patch("bot.services.queries.knowledge.update_clan_knowledge", AsyncMock()):
        updates, _ = await resolve_move(cog, [follower], state)

    movement_updates = [u for _, u in updates if "current_location" in u]
    assert movement_updates == []


async def test_spread_shame_notifies_orders_channel_via_helper():
    """resolve_infamize_clan calls _update_rep_notify, not raw update_clan_reputation."""
    from bot.cogs._resolvers_social import resolve_infamize_clan
    from unittest.mock import patch, AsyncMock

    cog = make_cog()
    char = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "spread_shame",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "",
        "title": "",
        "order_meta": "",
    }
    state = make_state(clans=[{"clan_name": "Oda", "reputation_score": 40}])

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
    ):
        await resolve_infamize_clan(cog, [char], state)

    mock_notify.assert_awaited_once()
    args = mock_notify.call_args
    assert args[0][1] == "Oda"
    assert args[0][2] == -3


async def test_promote_clan_notifies_orders_channel_via_helper():
    """resolve_promote_clan calls _update_rep_notify, not raw update_clan_reputation."""
    from bot.cogs._resolvers_social import resolve_promote_clan
    from unittest.mock import patch, AsyncMock

    cog = make_cog()
    char = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "promote_clan",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "",
        "title": "",
        "order_meta": "",
    }
    state = make_state(clans=[{"clan_name": "Oda", "reputation_score": 40}])

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
    ):
        await resolve_promote_clan(cog, [char], state)

    mock_notify.assert_awaited_once()
    args = mock_notify.call_args
    assert args[0][1] == "Oda"
    assert args[0][2] == 3
