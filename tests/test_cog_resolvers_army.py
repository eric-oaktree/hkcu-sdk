from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock, patch
from bot.cogs.resolvers import GameState

# ---------------------------------------------------------------------------
# Shared test helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.db = MagicMock()
    return bot


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._army_previous_locations = {}
    cog._assaulting_armies = set()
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
        clan_relations=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="",
    )
    defaults.update(kwargs)
    return GameState(**defaults)


def _char(
    discord_id="1",
    faction="Oda",
    authority="5",
    army_name="Shim-1",
    bid=10,
    location="Kyoto",
) -> dict:
    """Character with a bribe_army mission."""
    return {
        "discord_id": discord_id,
        "character_name": "Test",
        "faction": faction,
        "authority": str(authority),
        "location": location,
        "current_location": location,
        "mission": "bribe_army",
        "order_meta": f"{army_name};{bid}",
        "status": "",
    }


def _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=10, leader="") -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": str(spear),
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": leader,
        "retreated": False,
    }


# ---------------------------------------------------------------------------
# Task 1 tests: resolve_bribe_army
# ---------------------------------------------------------------------------


async def test_bribe_army_success():
    """Bid exceeds CS (no leader, 10 spear = CS 10, bid 11): army clan changes, leader cleared, Mon deducted."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(spear=10)
    char = _char_province(bid=11)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        updates, _ = await resolve_bribe_army(cog, [char], state)

    # In-memory army updated
    assert army["clan"] == "Oda"
    assert army["leader_id"] == ""
    # Army DB updated
    mock_army_update.assert_awaited_once()
    # Mon deducted: 50 - 11 = 39
    mock_clan_bulk.assert_awaited_once()
    clan_call_args = mock_clan_bulk.call_args[0][
        1
    ]  # list of (clan_name, fields) tuples
    assert any(v.get("treasury_mon") == 39 for _, v in clan_call_args)
    # Authority -1
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is not None
    assert auth_update["authority"] == 4


async def test_bribe_army_failure_bid_too_low():
    """Bid below CS: Mon deducted, army clan unchanged."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(spear=10)  # CS = 10
    char = _char(bid=9)  # bid < CS → failure
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    # Army NOT captured
    assert army["clan"] == "Shimazu"
    mock_army_update.assert_not_awaited()
    # Mon still deducted (9 spent)
    mock_clan_bulk.assert_awaited_once()
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(v.get("treasury_mon") == 41 for _, v in clan_call_args)


async def test_bribe_army_requires_learning_6():
    """Briber clan has Learning 5: bribe blocked, Mon NOT deducted."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(spear=5)
    char = _char(bid=5)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "5", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Shimazu"
    mock_army_update.assert_not_awaited()
    # No Mon deducted (blocked before bid)
    mock_clan_bulk.assert_not_awaited()
    cog._post_to_channel.assert_awaited()


async def test_bribe_army_resisted_warfare_5_leader():
    """Army has leader AND target clan Warfare >= 5: bribe resisted, Mon deducted."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(spear=5, leader="999")
    char = _char(bid=50)
    state = make_state(
        armies=[army],
        roster=[
            {
                "discord_id": "999",
                "character_name": "General",
                "faction": "Shimazu",
                "title": "",
                "status": "",
            }
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": "100"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "5", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    # Army NOT captured
    assert army["clan"] == "Shimazu"
    mock_army_update.assert_not_awaited()
    # Mon IS deducted (50 spent)
    mock_clan_bulk.assert_awaited_once()
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(v.get("treasury_mon") == 50 for _, v in clan_call_args)


async def test_bribe_army_no_leader_skips_warfare_check():
    """Army has no leader: Warfare 5 check is skipped; bribe proceeds normally."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(spear=5, leader="")  # no leader
    char = _char_province(bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "5", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    # CS of 5 spear = 5, bid 6 > 5 → success despite Shimazu Warfare 5
    assert army["clan"] == "Oda"
    mock_army_update.assert_awaited_once()


async def test_bribe_army_cs_excludes_leader():
    """_calculate_army_cs with/without leader: leader adds +3 CS for a Warfare-0 clan.
    (The bribe threshold now INCLUDES leader CS; this test verifies the underlying function.)
    """
    from bot.cogs._resolvers_battles import _calculate_army_cs

    # 5 spear levies, leader with Warfare 0 clan → leader adds +3 CS
    army_with_leader = _army(spear=5, leader="999")
    army_no_leader = {**army_with_leader, "leader_id": ""}
    knowledge = [{"clan": "Shimazu", "warfare": "0", "piety": "0"}]
    roster = [
        {
            "discord_id": "999",
            "character_name": "General",
            "faction": "Shimazu",
            "title": "",
            "status": "",
        }
    ]

    cs_with_leader = _calculate_army_cs(army_with_leader, "Plains", roster, knowledge)
    cs_no_leader = _calculate_army_cs(army_no_leader, "Plains", roster, knowledge)

    assert cs_with_leader == cs_no_leader + 3
    assert cs_no_leader == 5  # 5 spear = CS 5


async def test_bribe_army_authority_always_decremented():
    """Authority -1 on success, failure, Learning check fail, and Warfare resistance."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    async def run_bribe(
        learning: int,
        bid: int,
        spear: int,
        army_leader: str = "",
        target_warfare: int = 0,
    ):
        cog = make_cog()
        army = _army(spear=spear, leader=army_leader)
        char = _char(bid=bid)
        state = make_state(
            armies=[army],
            clans=[{"clan_name": "Oda", "treasury_mon": "100"}],
            knowledge=[
                {
                    "clan": "Oda",
                    "learning": str(learning),
                    "warfare": "0",
                    "piety": "0",
                },
                {
                    "clan": "Shimazu",
                    "learning": "0",
                    "warfare": str(target_warfare),
                    "piety": "0",
                },
            ],
            provinces=[
                {
                    "province_name": "Kyoto",
                    "province_terrain": "Plains",
                    "province_owner": "Shimazu",
                    "controlled_by": "Shimazu",
                }
            ],
        )
        with (
            patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
            patch(
                "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
            ),
        ):
            updates, _ = await resolve_bribe_army(cog, [char], state)
        auth_update = next((v for _, v in updates if "authority" in v), None)
        return auth_update

    success_update = await run_bribe(learning=6, bid=11, spear=10)  # success
    failure_update = await run_bribe(learning=6, bid=1, spear=10)  # failure
    learning_update = await run_bribe(learning=5, bid=99, spear=10)  # learning fail
    warfare_update = await run_bribe(
        learning=6, bid=99, spear=10, army_leader="999", target_warfare=5
    )  # warfare resisted

    assert success_update["authority"] == 4
    assert failure_update["authority"] == 4
    assert learning_update["authority"] == 4
    assert warfare_update["authority"] == 4


# ---------------------------------------------------------------------------
# Task 2 tests: resolve_move_army ownership check
# ---------------------------------------------------------------------------


async def test_move_army_captured_army_redirects_character():
    """Army clan changed in-memory before move resolves: character sent to army's actual location."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    # Army is at Kyoto but now belongs to Shimazu (was captured by bribe)
    army = _army(name="Oda-1", clan="Shimazu", location="Kyoto")
    # Character was trying to move Oda-1 from Kyoto to Osaka
    char = {
        "discord_id": "1",
        "character_name": "Test",
        "faction": "Oda",
        "authority": "5",
        "location": "Osaka",  # intended destination
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }
    state = make_state(
        armies=[army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    # Character should end up at Kyoto (army's actual location), NOT Osaka
    movement = next(
        (v for _, v in updates if "current_location" in v),
        None,
    )
    assert movement is not None
    assert movement["current_location"] == "Kyoto"
    assert movement["location"] == ""
    # No Authority gain
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is None
    # Clan channel notified
    cog._post_to_channel.assert_awaited()
    cog._append_mission_log.assert_awaited()


async def test_move_army_normal_move_unaffected():
    """Army still belongs to mover's clan: move proceeds normally."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    army = _army(name="Oda-1", clan="Oda", location="Kyoto")
    char = {
        "discord_id": "1",
        "character_name": "Test",
        "faction": "Oda",
        "authority": "5",
        "location": "Osaka",
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }
    state = make_state(
        armies=[army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Shimazu", "state": "at_war"}],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ) as mock_armies_bulk:
        updates, _ = await resolve_move_army(cog, [char], state)

    # Move succeeded: Authority +3
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is not None
    assert auth_update["authority"] == 8
    # Army location batch update was called
    mock_armies_bulk.assert_awaited()


async def test_move_army_two_hop_crossing_origin_uses_last_hop_when_ambiguous():
    """Two-hop move where the target has both a clean and a crossing approach:
    benefit of the doubt assumes the clean route, so no penalty is recorded."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._army_crossing_origins = {}
    army = _army(name="Oda-1", clan="Oda", location="Kyoto")
    char = {
        "discord_id": "1",
        "character_name": "Test",
        "faction": "Oda",
        "authority": "5",
        "location": "Nagoya",
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }
    state = make_state(
        armies=[army],
        provinces=[
            {"province_name": n, "province_terrain": "Plains", "controlled_by": "Oda"}
            for n in ("Kyoto", "Osaka", "Gifu", "Nagoya")
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
            # Osaka -> Nagoya: river crossing on the LAST hop of this route
            {
                "province_a": "Osaka",
                "province_b": "Nagoya",
                "has_river": True,
                "has_crossing": False,
            },
            # Alternate route: Kyoto -> Gifu -> Nagoya, clean last hop
            {
                "province_a": "Kyoto",
                "province_b": "Gifu",
                "has_river": False,
                "has_crossing": False,
            },
            {
                "province_a": "Gifu",
                "province_b": "Nagoya",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        await resolve_move_army(cog, [char], state)

    assert cog._army_crossing_origins["Oda-1"] == "Gifu"


async def test_move_army_two_hop_crossing_origin_forced_when_no_clean_route():
    """Two-hop move where every approach into the target is a crossing: the
    least severe crossing type is recorded (benefit of the doubt on severity)."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._army_crossing_origins = {}
    army = _army(name="Oda-1", clan="Oda", location="Kyoto")
    char = {
        "discord_id": "1",
        "character_name": "Test",
        "faction": "Oda",
        "authority": "5",
        "location": "Nagoya",
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }
    state = make_state(
        armies=[army],
        provinces=[
            {"province_name": n, "province_terrain": "Plains", "controlled_by": "Oda"}
            for n in ("Kyoto", "Osaka", "Nagoya")
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
            # Only approach into Nagoya is an ocean crossing
            {
                "province_a": "Osaka",
                "province_b": "Nagoya",
                "has_river": False,
                "has_crossing": True,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        await resolve_move_army(cog, [char], state)

    assert cog._army_crossing_origins["Oda-1"] == "Osaka"


async def test_move_army_not_found_uses_movement_update():
    """Army name doesn't exist in state at all: falls back to movement update."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    char = {
        "discord_id": "1",
        "character_name": "Test",
        "faction": "Oda",
        "authority": "5",
        "location": "Osaka",
        "current_location": "Osaka",
        "mission": "move_army",
        "order_meta": "Nonexistent-Army",
        "status": "",
    }
    state = make_state(
        armies=[],
        provinces=[
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    # Should get a movement update (current_location = "Osaka")
    movement = next(
        (v for _, v in updates if "current_location" in v),
        None,
    )
    assert movement is not None
    assert movement["current_location"] == "Osaka"
    # No Authority change
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is None
    # No clan channel notification
    cog._post_to_channel.assert_not_awaited()


async def test_bribe_army_own_army_silently_skips():
    """Province contains only briber's own army: no flip, Mon deducted (attempt still costs Mon), Authority -1."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Oda-1", clan="Oda")  # owned by briber — not eligible
    char = _char_province(faction="Oda", province="Kyoto", bid=10)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        updates, _ = await resolve_bribe_army(cog, [char], state)

    # Army unchanged
    assert army["clan"] == "Oda"
    mock_army_update.assert_not_awaited()
    # Mon IS deducted — the attempt costs Mon even with no eligible targets
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(v.get("treasury_mon") == 40 for _, v in clan_call_args)
    # Authority -1
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is not None
    assert auth_update["authority"] == 4


# ---------------------------------------------------------------------------
# Province-wide bribe tests (new behaviour)
# ---------------------------------------------------------------------------


def _char_province(
    discord_id="1", faction="Oda", authority="5", province="Kyoto", bid=10
) -> dict:
    """Character with a province-wide bribe_army mission."""
    return {
        "discord_id": discord_id,
        "character_name": "Test",
        "faction": faction,
        "authority": str(authority),
        "location": province,
        "current_location": province,
        "mission": "bribe_army",
        "order_meta": f"{province};{bid}",
        "status": "",
    }


async def test_bribe_province_success_single_army():
    """Bid > total leaderless CS of one hostile army: army flips, Mon deducted."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=10)
    char = _char_province(bid=11)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        updates, _ = await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Oda"
    assert army["leader_id"] == ""
    mock_army_update.assert_awaited_once()
    # Mon: 50 - 11 = 39
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(v.get("treasury_mon") == 39 for _, v in clan_call_args)
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update["authority"] == 4


async def test_bribe_province_success_multiple_armies_all_flip():
    """Bid > combined CS of two hostile armies in province: both flip."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army1 = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    army2 = _army(name="Shim-2", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(bid=11)  # combined CS = 10, bid 11 > 10
    state = make_state(
        armies=[army1, army2],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army1["clan"] == "Oda"
    assert army2["clan"] == "Oda"
    assert mock_army_update.await_count == 2


async def test_bribe_province_failure_bid_too_low():
    """Bid ≤ combined CS: no army flips, Mon still deducted."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army1 = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    army2 = _army(name="Shim-2", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(bid=9)  # combined CS = 10, bid 9 < 10
    state = make_state(
        armies=[army1, army2],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army1["clan"] == "Shimazu"
    assert army2["clan"] == "Shimazu"
    mock_army_update.assert_not_awaited()
    # Mon still deducted (9 spent)
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(v.get("treasury_mon") == 41 for _, v in clan_call_args)


async def test_bribe_province_warfare5_led_army_excluded_from_cs_and_flip():
    """A led army whose clan has Warfare ≥ 5 is excluded; unleaded army from same clan still eligible."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    # led army: Warfare 5 clan → excluded
    led_army = _army(
        name="Shim-led", clan="Shimazu", location="Kyoto", spear=100, leader="999"
    )
    # unleaded army from same clan: eligible (CS 5)
    unleaded_army = _army(
        name="Shim-foot", clan="Shimazu", location="Kyoto", spear=5, leader=""
    )
    char = _char_province(bid=6)  # only unleaded CS counts (5), bid 6 > 5 → success
    state = make_state(
        armies=[led_army, unleaded_army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "5", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    # Led army NOT flipped (excluded by Warfare 5 + leader rule)
    assert led_army["clan"] == "Shimazu"
    # Unleaded army flipped
    assert unleaded_army["clan"] == "Oda"
    assert mock_army_update.await_count == 1


async def test_bribe_province_warfare5_unleaded_army_not_excluded():
    """An unleaded army from a Warfare ≥ 5 clan is NOT excluded — it flips normally."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5, leader="")
    char = _char_province(bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "5", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Oda"
    mock_army_update.assert_awaited_once()


async def test_bribe_province_multi_clan_armies_mixed():
    """Two clans' armies in province: one has Warfare 5 + led (excluded), other is eligible."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    # Shimazu: Warfare 5, led → excluded
    shim_army = _army(
        name="Shim-1", clan="Shimazu", location="Kyoto", spear=100, leader="999"
    )
    # Date: Warfare 0, no leader → eligible (CS 5)
    date_army = _army(name="Date-1", clan="Date", location="Kyoto", spear=5, leader="")
    char = _char_province(bid=6)
    state = make_state(
        armies=[shim_army, date_army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "5", "piety": "0"},
            {"clan": "Date", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert shim_army["clan"] == "Shimazu"  # excluded, not flipped
    assert date_army["clan"] == "Oda"  # flipped
    assert mock_army_update.await_count == 1


async def test_bribe_province_no_eligible_armies_mon_lost():
    """Province has no eligible armies (all excluded): Mon lost, no flips."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    led_excluded = _army(
        name="Shim-1", clan="Shimazu", location="Kyoto", spear=10, leader="999"
    )
    char = _char_province(bid=50)
    state = make_state(
        armies=[led_excluded],
        clans=[{"clan_name": "Oda", "treasury_mon": "100"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "5", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        updates, _ = await resolve_bribe_army(cog, [char], state)

    assert led_excluded["clan"] == "Shimazu"
    mock_army_update.assert_not_awaited()
    # Mon deducted even with no eligible targets
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(v.get("treasury_mon") == 50 for _, v in clan_call_args)


async def test_bribe_province_own_armies_ignored():
    """Briber's own armies in province are never counted or flipped."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    own_army = _army(name="Oda-1", clan="Oda", location="Kyoto", spear=100)
    enemy_army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", bid=6)  # only enemy CS counts (5)
    state = make_state(
        armies=[own_army, enemy_army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert own_army["clan"] == "Oda"  # untouched
    assert enemy_army["clan"] == "Oda"  # flipped
    assert mock_army_update.await_count == 1


async def test_bribe_province_requires_learning_6():
    """Briber clan Learning < 6: no flip, no Mon deducted."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(bid=99)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "100"}],
        knowledge=[
            {"clan": "Oda", "learning": "5", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Shimazu"
    mock_army_update.assert_not_awaited()
    mock_clan_bulk.assert_not_awaited()


async def test_bribe_province_armies_in_other_provinces_ignored():
    """Armies in a different province are not included in CS or flipped."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    target_army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    other_army = _army(name="Shim-2", clan="Shimazu", location="Osaka", spear=100)
    char = _char_province(province="Kyoto", bid=6)
    state = make_state(
        armies=[target_army, other_army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert target_army["clan"] == "Oda"  # flipped
    assert other_army["clan"] == "Shimazu"  # untouched — different province
    assert mock_army_update.await_count == 1


# ---------------------------------------------------------------------------
# Court immunity: bribe blocked when province has a Court building
# ---------------------------------------------------------------------------


async def test_bribe_army_blocked_when_province_has_court():
    """If the target province has a Court building, bribe_army is entirely blocked:
    no army flips and Mon is still spent."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    province = {
        "province_name": "Kyoto",
        "province_terrain": "Plains",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
        "building_slot_1": "Court",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=99)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "200"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            province,
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Shimazu", "Army must not flip when the province has a Court"
    mock_army_update.assert_not_awaited()
    # Mon is always spent regardless of outcome
    mock_clan_bulk.assert_awaited()
    clan_update_args = mock_clan_bulk.call_args[0][1]  # list[tuple[str, dict]]
    assert any(
        v.get("treasury_mon") == 101 for _, v in clan_update_args
    ), "Oda treasury should be 200 - 99 = 101 Mon after a failed Court bribe"


# ---------------------------------------------------------------------------
# Bribery rule tweaks: proximity, fortress, leader CS, authority diff
# ---------------------------------------------------------------------------


async def test_bribe_proximity_blocked_when_out_of_range():
    """Bribe is blocked when the target province has no connection to a controlled
    province or friendly army. Mon still spent, no flip, authority still decremented."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=99)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "100"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            # Nara is Oda-controlled but NOT connected to Kyoto
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[],  # no connections → Kyoto is out of range
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        updates, _ = await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Shimazu", "Army must not flip when bribe is out of range"
    mock_army_update.assert_not_awaited()
    # Mon IS still spent even when out of range
    mock_clan_bulk.assert_awaited()
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(
        v.get("treasury_mon") == 1 for _, v in clan_call_args
    ), "Oda treasury should be 100 - 99 = 1 Mon after blocked out-of-range bribe"
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is not None
    assert auth_update["authority"] == 4


async def test_bribe_proximity_allowed_when_controls_target_province():
    """Bribe proceeds when the briber's faction controls the target province (distance 0)."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Oda",
            }
        ],  # Oda controls target
        province_connections=[],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Oda"
    ), "Army should flip — briber controls the target province"
    mock_army_update.assert_awaited_once()


async def test_bribe_proximity_allowed_when_adjacent_to_controlled_province():
    """Bribe proceeds when the target province is adjacent to a briber-controlled province."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Oda"
    ), "Army should flip — target province adjacent to Oda-controlled Nara"
    mock_army_update.assert_awaited_once()


async def test_bribe_proximity_allowed_two_hops_from_controlled_province():
    """Bribe range is 2 provinces: the target may be 2 hops from a controlled province."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        # Nara (controlled) -> Osaka -> Kyoto (target): 2 hops
        province_connections=[
            {"province_a": "Nara", "province_b": "Osaka"},
            {"province_a": "Osaka", "province_b": "Kyoto"},
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Oda"
    ), "Army should flip — target province is 2 hops from Oda-controlled Nara"
    mock_army_update.assert_awaited_once()


async def test_bribe_proximity_blocked_three_hops_from_controlled_province():
    """Bribe range is 2 provinces: a target 3 hops away is out of range."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=99)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "100"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Sakai",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        # Nara (controlled) -> Sakai -> Osaka -> Kyoto (target): 3 hops
        province_connections=[
            {"province_a": "Nara", "province_b": "Sakai"},
            {"province_a": "Sakai", "province_b": "Osaka"},
            {"province_a": "Osaka", "province_b": "Kyoto"},
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Shimazu"
    ), "Army must not flip — target province is 3 hops from the nearest controlled province"
    mock_army_update.assert_not_awaited()


async def test_bribe_proximity_allowed_when_friendly_army_in_target():
    """Bribe proceeds when the briber has a friendly army in the target province (distance 0)."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    enemy_army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    friendly_army = _army(name="Oda-1", clan="Oda", location="Kyoto", spear=3)
    char = _char_province(faction="Oda", province="Kyoto", bid=6)
    state = make_state(
        armies=[enemy_army, friendly_army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            }
        ],
        province_connections=[],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        enemy_army["clan"] == "Oda"
    ), "Enemy army should flip — proximity satisfied by Oda army in same province"
    mock_army_update.assert_awaited_once()


async def test_bribe_proximity_allowed_when_army_in_adjacent_province():
    """Bribe proceeds when the briber has a friendly army in a province adjacent to the target."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    enemy_army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    friendly_army = _army(name="Oda-1", clan="Oda", location="Nara", spear=3)
    char = _char_province(faction="Oda", province="Kyoto", bid=6)
    state = make_state(
        armies=[enemy_army, friendly_army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
        ],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        enemy_army["clan"] == "Oda"
    ), "Enemy army should flip — proximity satisfied by Oda army in adjacent Nara"
    mock_army_update.assert_awaited_once()


def _fortress_state(armies, controller, treasury="200"):
    return make_state(
        armies=armies,
        clans=[{"clan_name": "Oda", "treasury_mon": treasury}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
            {"clan": "Mori", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": controller,
                "controlled_by": controller,
            }
        ],
        fortress_status=[
            {
                "province_name": "Kyoto",
                "fortress_level": 1,
                "siege_status": "Besieged",
                "siege_timer": 0,
            }
        ],
    )


async def test_bribe_blocked_by_fortress_mon_spent():
    """A Fortress protects the armies of the clan holding it: bribing the holder's
    armies fails and Mon is still spent."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    anchor = _army(name="Oda-1", clan="Oda", location="Kyoto", spear=1)  # range
    char = _char_province(faction="Oda", province="Kyoto", bid=99)
    state = _fortress_state([army, anchor], controller="Shimazu")

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_bulk,
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Shimazu", "Fortress holder's army must not flip"
    mock_army_update.assert_not_awaited()
    clan_call_args = mock_clan_bulk.call_args[0][1]
    assert any(
        v.get("treasury_mon") == 101 for _, v in clan_call_args
    ), "Oda treasury should be 200 - 99 = 101 Mon after fortress-blocked bribe"


async def test_bribe_fortress_does_not_protect_besiegers():
    """The briber holds the fortress; the enemy army besieging it gets no protection."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=99)
    state = _fortress_state([army], controller="Oda")

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Oda", "Besieging army is not protected by the fortress"
    mock_army_update.assert_awaited_once()


async def test_bribe_fortress_protects_holder_only_third_party_flips():
    """Fortress held by a third clan: its armies are protected and excluded from the
    CS total, while other clans' armies in the province can still be bribed."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    holder = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=50)
    besieger = _army(name="Mori-1", clan="Mori", location="Kyoto", spear=5)
    anchor = _army(name="Oda-1", clan="Oda", location="Kyoto", spear=1)
    char = _char_province(faction="Oda", province="Kyoto", bid=10)
    state = _fortress_state([holder, besieger, anchor], controller="Shimazu")

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert holder["clan"] == "Shimazu"
    assert besieger["clan"] == "Oda", "Bid 10 beats the besieger's 5 CS alone"
    mock_army_update.assert_awaited_once()


async def test_bribe_fortress_level_zero_does_not_block():
    """A fortress_status row with fortress_level=0 (no fortress) does not block bribery."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    char = _char_province(faction="Oda", province="Kyoto", bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Oda",
            }
        ],
        fortress_status=[
            {
                "province_name": "Kyoto",
                "fortress_level": 0,  # no fortress
                "siege_status": "",
                "siege_timer": 0,
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Oda"
    ), "Army should flip — fortress_level=0 means no fortress"
    mock_army_update.assert_awaited_once()


async def test_bribe_leader_cs_does_not_affect_threshold():
    """Leader CS is NOT added to the bribe threshold — only unit CS counts.
    A bid that exceeds unit CS succeeds even when a leader is present."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    # 5 spear → unit CS = 5; leader present but leader CS is not added to threshold
    # threshold = 5; bid = 6 > 5 → army flips
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5, leader="999")
    char = _char_province(faction="Oda", authority="3", province="Kyoto", bid=6)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        roster=[
            {
                "discord_id": "999",
                "character_name": "General",
                "faction": "Shimazu",
                "title": "",
                "status": "",
                "authority": "3",
            }
        ],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Oda",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Oda"
    ), "Army SHOULD flip: bid=6 exceeds unit CS threshold=5 (leader CS is not added)"
    mock_army_update.assert_awaited_once()


async def test_bribe_authority_diff_does_not_affect_threshold():
    """Authority difference between briber and enemy leader does NOT adjust the threshold.
    Only unit CS determines the threshold regardless of leader authority."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    # briber authority=3, leader authority=8; diff=5 — but no auth-diff bonus applied
    # threshold = 5 (unit CS only); bid=9 > 5 → army flips
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5, leader="999")
    char = _char_province(faction="Oda", authority="3", province="Kyoto", bid=9)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        roster=[
            {
                "discord_id": "999",
                "character_name": "General",
                "faction": "Shimazu",
                "title": "",
                "status": "",
                "authority": "8",
            }
        ],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Oda",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert (
        army["clan"] == "Oda"
    ), "Army SHOULD flip: bid=9 exceeds unit CS threshold=5 (authority diff is not added)"
    mock_army_update.assert_awaited_once()


async def test_bribe_authority_diff_no_bonus_when_briber_authority_higher():
    """Authority difference is not factored in — threshold is unit CS only. Army flips when bid > unit CS."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    # threshold = 5 (unit CS only); bid=9 > 5 → army flips regardless of authority values
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5, leader="999")
    char = _char_province(faction="Oda", authority="8", province="Kyoto", bid=9)
    state = make_state(
        armies=[army],
        clans=[{"clan_name": "Oda", "treasury_mon": "50"}],
        roster=[
            {
                "discord_id": "999",
                "character_name": "General",
                "faction": "Shimazu",
                "title": "",
                "status": "",
                "authority": "3",
            }
        ],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Oda",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    assert army["clan"] == "Oda", "Army SHOULD flip: bid=9 > threshold=5 (unit CS only)"
    mock_army_update.assert_awaited_once()


# ---------------------------------------------------------------------------
# Task 3 tests: resolve_move_army hold-position
# ---------------------------------------------------------------------------


async def test_resolve_move_army_hold_position_no_location_update():
    """Hold position: army stays put, +3 authority, hold-position log, no _army_previous_locations entry."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", clan="Oda", location="Kyoto")],
        fortress_status=[],
    )
    character = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "location": "Kyoto",  # target == origin
        "current_location": "Kyoto",
        "order_meta": "Oda-1",
        "authority": "10",
        "status": "active",
        "retreated": False,
    }

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new=AsyncMock()
    ) as mock_bulk:
        updates, _ = await resolve_move_army(cog, [character], state)

    # Should have authority update (+3)
    authority_update = next(
        (u for u in updates if u[1].get("authority") is not None), None
    )
    assert authority_update is not None
    assert authority_update[1]["authority"] == 13

    # Hold-position writes leader_id to army
    assert mock_bulk.called
    army_upds = mock_bulk.call_args.args[1]
    assert any(u[0] == "Oda-1" and u[1].get("leader_id") == "1" for u in army_upds)

    # _army_previous_locations not set for hold-position
    assert "Oda-1" not in cog._army_previous_locations

    # Post-to-channel message should say "held position"
    channel_msgs = [str(call) for call in cog._post_to_channel.call_args_list]
    assert any("held position" in m for m in channel_msgs)


async def test_resolve_move_army_hold_position_retreated_not_cleared():
    """Hold position: retreated flag is preserved (not cleared)."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    army = _army("Oda-1", clan="Oda", location="Kyoto")
    army["retreated"] = True
    state = make_state(armies=[army], fortress_status=[])
    character = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "order_meta": "Oda-1",
        "authority": "5",
        "status": "active",
        "retreated": False,
    }

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new=AsyncMock()
    ) as mock_bulk:
        updates, _ = await resolve_move_army(cog, [character], state)

    # Hold-position writes leader_id but does NOT clear retreated
    assert mock_bulk.called
    army_upds = mock_bulk.call_args.args[1]
    oda1_upds = [u[1] for u in army_upds if u[0] == "Oda-1"]
    assert oda1_upds, "Expected an army update for Oda-1"
    assert all(
        "retreated" not in u for u in oda1_upds
    ), "retreated should not be touched on hold"


async def test_resolve_move_army_hold_in_besieged_province_does_not_set_assault_flag():
    """Hold position in a besieged province no longer auto-sets _assaulting_armies.
    Assault is now controlled exclusively via /army assault-management."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", clan="Oda", location="Kyoto")],
        fortress_status=[
            {
                "province_name": "Kyoto",
                "siege_status": "Besieged",
                "siege_timer": 3,
                "fortress_level": 1,
                "spear_levies": "5",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
            }
        ],
    )
    character = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "order_meta": "Oda-1",
        "authority": "5",
        "status": "active",
        "retreated": False,
    }

    with patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()):
        await resolve_move_army(cog, [character], state)

    assert "Oda-1" not in cog._assaulting_armies


async def test_resolve_move_army_hold_in_besieged_province_no_siege_lock():
    """Siege-lock does not block hold-position in a besieged province."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    army = _army("Oda-1", clan="Oda", location="Kyoto")
    state = make_state(
        armies=[army],
        fortress_status=[
            {
                "province_name": "Kyoto",
                "siege_status": "Besieged",
                "siege_timer": 2,
                "fortress_level": 1,
                "spear_levies": "8",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
            }
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Shimazu",
                "province_terrain": "Fortress",
            }
        ],
    )
    character = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "order_meta": "Oda-1",
        "authority": "5",
        "status": "active",
        "retreated": False,
    }

    with patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()):
        updates, _ = await resolve_move_army(cog, [character], state)

    # Character should have an authority update (not been blocked/skipped by siege-lock)
    authority_update = next(
        (u for u in updates if u[1].get("authority") is not None), None
    )
    assert authority_update is not None
    assert authority_update[1]["authority"] == 8


async def _resolve_move_out_of_besieged(target: str):
    """Oda army besieging Kyoto orders a move to an adjacent province.
    Nara: Tokugawa (ally). Sakai: Asakura (defensive pact). Iga: Hatano (neutral).
    Returns (cog, {army_name: new_location} from update_armies_bulk)."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    army = _army("Oda-1", clan="Oda", location="Kyoto")
    state = make_state(
        armies=[army],
        fortress_status=[
            {
                "province_name": "Kyoto",
                "siege_status": "Besieged",
                "siege_timer": 2,
                "fortress_level": 1,
            }
        ],
        provinces=[
            {"province_name": "Kyoto", "controlled_by": "Shimazu"},
            {"province_name": "Nara", "controlled_by": "Tokugawa"},
            {"province_name": "Iga", "controlled_by": "Hatano"},
            {"province_name": "Sakai", "controlled_by": "Asakura"},
        ],
        province_connections=[
            {"province_a": "Kyoto", "province_b": "Nara", "mountain": False},
            {"province_a": "Kyoto", "province_b": "Iga", "mountain": False},
            {"province_a": "Kyoto", "province_b": "Sakai", "mountain": False},
        ],
        # diplo_grid merges allied and defensive_pact; clan_relations keeps the state
        diplo_grid=[
            {"Clan": "Oda", "Tokugawa": "A", "Asakura": "A"},
            {"Clan": "Tokugawa", "Oda": "A"},
            {"Clan": "Asakura", "Oda": "A"},
        ],
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Tokugawa", "state": "allied"},
            {"clan_a": "Asakura", "clan_b": "Oda", "state": "defensive_pact"},
        ],
    )
    character = {
        "discord_id": "1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "location": target,
        "current_location": "Kyoto",
        "order_meta": "Oda-1",
        "authority": "5",
        "status": "active",
    }

    bulk = AsyncMock()
    with patch("bot.services.queries.armies.update_armies_bulk", new=bulk):
        await resolve_move_army(cog, [character], state)
    moved_to = {
        name: upd.get("location")
        for call in bulk.call_args_list
        for name, upd in call.args[1]
        if upd.get("location")
    }
    return cog, moved_to


def _siege_locked(cog) -> bool:
    return any(
        "locked in a siege" in str(c.args) for c in cog._post_to_channel.call_args_list
    )


async def test_resolve_move_army_siege_lock_blocks_neutral_province():
    cog, moved_to = await _resolve_move_out_of_besieged("Iga")
    assert _siege_locked(cog)
    assert "Oda-1" not in moved_to


async def test_resolve_move_army_siege_lock_blocks_defensive_pact_province():
    cog, moved_to = await _resolve_move_out_of_besieged("Sakai")
    assert _siege_locked(cog)
    assert "Oda-1" not in moved_to


async def test_resolve_move_army_siege_lock_allows_allied_province():
    cog, moved_to = await _resolve_move_out_of_besieged("Nara")
    assert not _siege_locked(cog)
    assert moved_to.get("Oda-1") == "Nara"


# ---------------------------------------------------------------------------
# Umpire channel message: resolve_move_army coin flip
# ---------------------------------------------------------------------------


async def test_move_army_coin_flip_posts_to_umpire():
    """When equal armies cross paths and a coin flip decides the winner, umpire channel receives a message
    with both army names, factions, and which army was blocked."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    umpire_ch = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        umpire_ch if name == "umpire" else None
    )

    # Army A (Oda "Iron Banner") at Kyoto moving to Osaka
    # Army B (Date "Storm Guard") at Osaka moving to Kyoto
    # Same total units, same cavalry → coin flip
    army_a = _army(name="Iron Banner", clan="Oda", location="Kyoto", spear=10)
    army_b = _army(name="Storm Guard", clan="Date", location="Osaka", spear=10)

    char_a = {
        "discord_id": "1",
        "character_name": "Oda Leader",
        "faction": "Oda",
        "authority": "5",
        "location": "Osaka",  # destination
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Iron Banner",
        "status": "",
    }
    char_b = {
        "discord_id": "2",
        "character_name": "Date Leader",
        "faction": "Date",
        "authority": "5",
        "location": "Kyoto",  # destination
        "current_location": "Osaka",
        "mission": "move_army",
        "order_meta": "Storm Guard",
        "status": "",
    }

    state = make_state(
        armies=[army_a, army_b],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Date",
                "controlled_by": "Date",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Date", "state": "at_war"}],
    )

    # random.random() < 0.5 → blocked.add(j) → army_b (Storm Guard) blocked
    with (
        patch("random.random", return_value=0.3),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
    ):
        await resolve_move_army(cog, [char_a, char_b], state)

    umpire_posts = [
        c.args[1]
        for c in cog._post_to_channel.call_args_list
        if c.args and c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Iron Banner" in msg
    assert "Storm Guard" in msg
    assert "Oda" in msg
    assert "Date" in msg
    assert "Storm Guard" in msg  # blocked army named in message


# ---------------------------------------------------------------------------
# Hostile-fortress province move block
# ---------------------------------------------------------------------------


async def test_move_army_blocked_when_hostile_province_has_fortress_and_enemy_armies():
    """Army cannot move from a hostile province with a fortress if enemy armies are present there."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    # Oda army is stuck in Kyoto (Shimazu territory with a fortress)
    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Hostile Shimazu army also in Kyoto
    shimazu_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    char = {
        "discord_id": "101",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "authority": "5",
        "location": "Nara",  # intended target
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }
    state = make_state(
        armies=[oda_army, shimazu_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Nara",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[
            {"province_name": "Kyoto", "fortress_level": "1", "siege_status": None},
        ],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    # Army must stay at Kyoto — move is blocked
    assert oda_army["location"] == "Kyoto"
    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Kyoto"
    assert movement.get("location") == ""
    # No authority gain for a blocked move
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is None


async def test_move_army_blocked_when_hostile_province_has_fortress_no_other_armies():
    """Army cannot move from a hostile province with a fortress even if no other enemy armies are present."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    char = {
        "discord_id": "101",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "authority": "5",
        "location": "Nara",
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }
    state = make_state(
        armies=[oda_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Nara",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[
            {"province_name": "Kyoto", "fortress_level": "1", "siege_status": None},
        ],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    assert oda_army["location"] == "Kyoto"
    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Kyoto"
    assert movement.get("location") == ""
    auth_update = next((v for _, v in updates if "authority" in v), None)
    assert auth_update is None


# ---------------------------------------------------------------------------
# Hostile-army-in-origin move block / allow (no fortress)
# ---------------------------------------------------------------------------


def _move_char(
    discord_id="101", faction="Oda", army_name="Oda-1", target="Nara"
) -> dict:
    return {
        "discord_id": discord_id,
        "character_name": "Nobunaga",
        "faction": faction,
        "authority": "5",
        "location": target,
        "current_location": "Kyoto",
        "mission": "move_army",
        "order_meta": army_name,
        "status": "",
    }


def _make_army(name, clan, location, spear=10) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": str(spear),
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }


async def test_move_blocked_hostile_army_in_origin_target_not_own():
    """Hostile army in origin province blocks move to a non-own target province."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = _make_army("Oda-1", "Oda", "Kyoto")
    hostile_army = _make_army("Shim-1", "Shimazu", "Kyoto")
    char = _move_char(target="Nara")
    state = make_state(
        armies=[oda_army, hostile_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Nara",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Kyoto"
    assert movement.get("location") == ""
    assert next((v for _, v in updates if "authority" in v), None) is None


async def test_move_allowed_hostile_army_in_origin_target_is_own():
    """Hostile army in origin province does NOT block move when target is own-controlled territory."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = _make_army("Oda-1", "Oda", "Kyoto")
    hostile_army = _make_army("Shim-1", "Shimazu", "Kyoto")
    char = _move_char(target="Osaka")
    state = make_state(
        armies=[oda_army, hostile_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    # Move succeeded: character ends up at target, authority +3
    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Osaka"
    assert next((v for _, v in updates if "authority" in v), None) is not None


async def test_move_blocked_hostile_army_and_fortress_in_origin_target_not_own():
    """Hostile army AND fortress in origin province blocks move to a non-own target province."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = _make_army("Oda-1", "Oda", "Kyoto")
    hostile_army = _make_army("Shim-1", "Shimazu", "Kyoto")
    char = _move_char(target="Nara")
    state = make_state(
        armies=[oda_army, hostile_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Nara",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[
            {"province_name": "Kyoto", "fortress_level": "1", "siege_status": None},
        ],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Kyoto"
    assert movement.get("location") == ""
    assert next((v for _, v in updates if "authority" in v), None) is None


async def test_move_allowed_hostile_army_and_fortress_in_origin_target_is_own():
    """Hostile army AND fortress in origin province does NOT block move when target is own-controlled territory."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = _make_army("Oda-1", "Oda", "Kyoto")
    hostile_army = _make_army("Shim-1", "Shimazu", "Kyoto")
    char = _move_char(target="Osaka")
    state = make_state(
        armies=[oda_army, hostile_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[
            {"province_name": "Kyoto", "fortress_level": "1", "siege_status": None},
        ],
        diplo_grid=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    # Move succeeded: character ends up at target, authority +3
    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Osaka"
    assert next((v for _, v in updates if "authority" in v), None) is not None


def _diplo_mutual_ally(clan_a: str, clan_b: str) -> list[dict]:
    """Return a diplo_grid where clan_a and clan_b are mutual allies."""
    return [
        {"Clan": clan_a, clan_b: "Ally"},
        {"Clan": clan_b, clan_a: "Ally"},
    ]


# ---------------------------------------------------------------------------
# Mutual allied army in origin — pinning should not apply
# ---------------------------------------------------------------------------


async def test_move_allowed_only_allied_army_in_origin_target_not_own():
    """Only a mutual-allied army in origin province: move to non-own target is allowed."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = _make_army("Oda-1", "Oda", "Kyoto")
    allied_army = _make_army("Date-1", "Date", "Kyoto")
    char = _move_char(target="Nara")
    state = make_state(
        armies=[oda_army, allied_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Nara",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[],
        diplo_grid=_diplo_mutual_ally("Oda", "Date"),
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Nara"
    assert next((v for _, v in updates if "authority" in v), None) is not None


async def test_move_blocked_only_allied_army_in_origin_with_fortress_target_not_own():
    """Hostile fortress in origin province blocks move to non-own target even if only allied armies are present."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    oda_army = _make_army("Oda-1", "Oda", "Kyoto")
    allied_army = _make_army("Date-1", "Date", "Kyoto")
    char = _move_char(target="Nara")
    state = make_state(
        armies=[oda_army, allied_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Nara",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        fortress_status=[
            {"province_name": "Kyoto", "fortress_level": "1", "siege_status": None},
        ],
        diplo_grid=_diplo_mutual_ally("Oda", "Date"),
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [char], state)

    movement = next((v for _, v in updates if "current_location" in v), None)
    assert movement is not None
    assert movement["current_location"] == "Kyoto"
    assert movement.get("location") == ""
    assert next((v for _, v in updates if "authority" in v), None) is None


# ---------------------------------------------------------------------------
# Shogun immunity tests
# ---------------------------------------------------------------------------


async def test_resolve_move_army_into_shogun_territory_allowed():
    """The Shogunate has no special movement immunity — armies may move into
    Shogun-controlled territory the same as into any other clan's territory."""

    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()

    state = make_state(
        shogun_clan="Shimazu",
        provinces=[
            {"province_name": "Kyoto", "controlled_by": "Oda"},
            {"province_name": "Osaka", "controlled_by": "Shimazu"},
        ],
        armies=[_army("Oda-1", clan="Oda", location="Kyoto")],
        clans=[
            {"clan_name": "Oda"},
            {"clan_name": "Shimazu"},
        ],
        roster=[
            {
                "discord_id": "1",
                "faction": "Oda",
                "authority": "1",
                "title": "daimyo",
                "status": "",
                "current_location": "Kyoto",
                "location": "Osaka",
                "mission": "move_army",
                "order_meta": "Oda-1",
            },
            {
                "discord_id": "SHO-1",
                "character_name": "Shimazu Shogun",
                "faction": "Shimazu",
                "authority": "10",
                "title": "daimyo",
                "status": "",
                "current_location": "Osaka",
                "location": "Osaka",
            },
        ],
        diplo_grid=[],
    )

    character = state.roster[0]

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new=AsyncMock()
    ) as mock_bulk:
        await resolve_move_army(cog, [character], state)

    army_upds = mock_bulk.call_args.args[1]
    move = next(u for u in army_upds if u[0] == "Oda-1")

    assert move[1].get("location") == "Osaka"


async def test_bribe_success_calls_update_rep_notify():
    """A successful bribe calls _update_rep_notify with delta=-10."""
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog = make_cog()
    char = {
        "discord_id": "1",
        "character_name": "Spy",
        "faction": "Oda",
        "mission": "bribe_army",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "",
        "title": "",
        "order_meta": "Kyoto;50",
    }
    enemy_army = {
        "army_name": "Shimazu Army",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": 2,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
        "leader_id": "",
        "retreated": False,
    }
    state = make_state(
        armies=[enemy_army],
        clans=[
            {"clan_name": "Oda", "reputation_score": 50, "treasury_mon": 200},
            {"clan_name": "Shimazu", "reputation_score": 40},
        ],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Oda",  # Oda controls → proximity satisfied
            }
        ],
        clan_relations=[],
    )

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)

    # Bribe must succeed (bid=50 > CS=2) and call _update_rep_notify with delta=-10
    mock_notify.assert_awaited_once()
    assert mock_notify.call_args[0][2] == -10


# ---------------------------------------------------------------------------
# Hostile armies block passage through intermediate provinces
# ---------------------------------------------------------------------------


def _line_state(armies, extra_connections=(), diplo_grid=None):
    """Home - Front - Behind line map (plus optional extra edges)."""
    edges = [("Home", "Front"), ("Front", "Behind"), *extra_connections]
    names = sorted({p for edge in edges for p in edge})
    return make_state(
        armies=armies,
        provinces=[
            {"province_name": n, "province_terrain": "Plains", "controlled_by": ""}
            for n in names
        ],
        province_connections=[
            {
                "province_a": a,
                "province_b": b,
                "has_river": False,
                "has_crossing": False,
            }
            for a, b in edges
        ],
        diplo_grid=diplo_grid or [],
    )


def _mover(target="Behind") -> dict:
    return {
        "discord_id": "1",
        "character_name": "Test",
        "faction": "Oda",
        "authority": "5",
        "location": target,
        "current_location": "Home",
        "mission": "move_army",
        "order_meta": "Oda-1",
        "status": "",
    }


async def _run_move(state, char):
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, _ = await resolve_move_army(cog, [char], state)
    army_moves = [u for call in mock_bulk.await_args_list for u in call.args[1]]
    return cog, updates, army_moves


def _posted(cog) -> str:
    return " ".join(str(c.args[1]) for c in cog._post_to_channel.await_args_list)


async def test_move_army_halted_by_hostile_army_on_only_route():
    """Enemy army sits in the only intermediate province: move stops there."""
    state = _line_state(
        [
            _army(name="Oda-1", clan="Oda", location="Home"),
            _army(name="Tak-1", clan="Takeda", location="Front"),
        ]
    )
    cog, updates, army_moves = await _run_move(state, _mover("Behind"))

    assert ("Oda-1", {"location": "Front", "leader_id": "1"}) in army_moves
    char_loc = next(v for _, v in updates if "current_location" in v)
    assert char_loc["current_location"] == "Front"
    assert cog._army_previous_locations["Oda-1"] == "Home"
    assert "halted" in _posted(cog)


async def test_move_army_reroutes_around_hostile_army():
    """An alternate route avoiding the enemy army exists: move completes."""
    state = _line_state(
        [
            _army(name="Oda-1", clan="Oda", location="Home"),
            _army(name="Tak-1", clan="Takeda", location="Front"),
        ],
        extra_connections=[("Home", "Side"), ("Side", "Behind")],
    )
    _, updates, army_moves = await _run_move(state, _mover("Behind"))

    assert ("Oda-1", {"location": "Behind", "leader_id": "1"}) in army_moves
    char_loc = next(v for _, v in updates if "current_location" in v)
    assert char_loc["current_location"] == "Behind"


async def test_move_army_not_halted_by_mutual_ally_army():
    state = _line_state(
        [
            _army(name="Oda-1", clan="Oda", location="Home"),
            _army(name="Tak-1", clan="Takeda", location="Front"),
        ],
        diplo_grid=[
            {"Clan": "Oda", "Takeda": "Ally"},
            {"Clan": "Takeda", "Oda": "Ally"},
        ],
    )
    _, _, army_moves = await _run_move(state, _mover("Behind"))

    assert ("Oda-1", {"location": "Behind", "leader_id": "1"}) in army_moves


async def test_move_army_into_hostile_army_province_unchanged():
    """Targeting the enemy's province directly is a normal move."""
    state = _line_state(
        [
            _army(name="Oda-1", clan="Oda", location="Home"),
            _army(name="Tak-1", clan="Takeda", location="Front"),
        ]
    )
    cog, _, army_moves = await _run_move(state, _mover("Front"))

    assert ("Oda-1", {"location": "Front", "leader_id": "1"}) in army_moves
    assert "halted" not in _posted(cog)


async def test_move_army_halt_into_enemy_land_respects_pinning():
    """Pinned army ordered to its own province but halted short in enemy land:
    the pin applies to the halt province, so the army stays put."""
    state = _line_state(
        [
            _army(name="Oda-1", clan="Oda", location="Home"),
            _army(name="Tak-0", clan="Takeda", location="Home"),
            _army(name="Tak-1", clan="Takeda", location="Front"),
        ]
    )
    for p in state.provinces:
        p["controlled_by"] = {"Behind": "Oda", "Front": "Takeda"}.get(
            p["province_name"], ""
        )
    cog, updates, army_moves = await _run_move(state, _mover("Behind"))

    assert not any("location" in v for _, v in army_moves)
    char_loc = next(v for _, v in updates if "current_location" in v)
    assert char_loc["current_location"] == "Home"
    assert "pinned" in _posted(cog)
    assert "halted" not in _posted(cog)


async def test_move_army_four_hop_halted_at_first_hostile_army():
    """Expansion 4 route through friendly land: stops at the first hostile army."""
    names = ["Home", "A", "B", "C", "Goal"]
    state = make_state(
        armies=[
            _army(name="Oda-1", clan="Oda", location="Home"),
            _army(name="Tak-1", clan="Takeda", location="B"),
            _army(name="Tak-2", clan="Takeda", location="C"),
        ],
        provinces=[
            {"province_name": n, "province_terrain": "Plains", "controlled_by": "Oda"}
            for n in names
        ],
        province_connections=[
            {
                "province_a": a,
                "province_b": b,
                "has_river": False,
                "has_crossing": False,
            }
            for a, b in zip(names, names[1:])
        ],
        knowledge=[{"clan": "Oda", "expansion": 4, "warfare": 0}],
    )
    _, _, army_moves = await _run_move(state, _mover("Goal"))

    assert ("Oda-1", {"location": "B", "leader_id": "1"}) in army_moves


# ---------------------------------------------------------------------------
# Simultaneous movement: hostile armies cannot pass through each other
# ---------------------------------------------------------------------------


def _chain_state(names, armies, diplo_grid=None, extra_edges=()):
    edges = [*zip(names, names[1:]), *extra_edges]
    provs = sorted({p for e in edges for p in e})
    return make_state(
        armies=armies,
        provinces=[
            {"province_name": n, "province_terrain": "Plains", "controlled_by": ""}
            for n in provs
        ],
        province_connections=[
            {
                "province_a": a,
                "province_b": b,
                "has_river": False,
                "has_crossing": False,
            }
            for a, b in edges
        ],
        diplo_grid=diplo_grid or [],
    )


def _leader(discord_id, faction, army, origin, target) -> dict:
    return {
        "discord_id": discord_id,
        "character_name": f"{faction} Leader",
        "faction": faction,
        "authority": "5",
        "location": target,
        "current_location": origin,
        "mission": "move_army",
        "order_meta": army,
        "status": "",
    }


async def _run_moves(state, chars):
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, _ = await resolve_move_army(cog, chars, state)
    final = {}
    for call in mock_bulk.await_args_list:
        for name, upd in call.args[1]:
            if "location" in upd:
                final[name] = upd["location"]
    return cog, updates, final


async def test_two_hop_movers_meeting_mid_route_both_halt():
    """A→B→C and C→B→A pass through B on the same step: both halt at B."""
    state = _chain_state(
        ["A", "B", "C"],
        [
            _army(name="Oda-1", clan="Oda", location="A"),
            _army(name="Tak-1", clan="Takeda", location="C"),
        ],
    )
    cog, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "C"),
            _leader("2", "Takeda", "Tak-1", "C", "A"),
        ],
    )
    assert final == {"Oda-1": "B", "Tak-1": "B"}
    assert "halted" in _posted(cog)


async def test_two_hop_mover_cannot_slip_past_one_hop_mover_on_border():
    """Oda A→B→C while Takeda C→B (larger Takeda): they meet on the B–C
    border. Takeda reaches B first; Oda would cross it on step 2, so they
    meet at B and Oda halts there."""
    state = _chain_state(
        ["A", "B", "C"],
        [
            _army(name="Oda-1", clan="Oda", location="A"),
            _army(name="Tak-1", clan="Takeda", location="C", spear=20),
        ],
    )
    _, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "C"),
            _leader("2", "Takeda", "Tak-1", "C", "B"),
        ],
    )
    assert final == {"Oda-1": "B", "Tak-1": "B"}


async def test_head_on_border_crossing_mid_route_larger_wins():
    """Oda A→B→C, Takeda D→C→B: on step 2 they cross the B–C border head-on.
    Larger Oda enters C, smaller Takeda is stopped in C; both fight at C."""
    state = _chain_state(
        ["A", "B", "C", "D"],
        [
            _army(name="Oda-1", clan="Oda", location="A", spear=20),
            _army(name="Tak-1", clan="Takeda", location="D"),
        ],
    )
    _, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "C"),
            _leader("2", "Takeda", "Tak-1", "D", "B"),
        ],
    )
    assert final == {"Oda-1": "C", "Tak-1": "C"}


async def test_crossing_paths_at_junction_both_halt():
    """Paths cross at a junction J on the same step (A→J→C, B→J→D)."""
    state = _chain_state(
        ["A", "J", "C"],
        [
            _army(name="Oda-1", clan="Oda", location="A"),
            _army(name="Tak-1", clan="Takeda", location="B"),
        ],
        extra_edges=[("B", "J"), ("J", "D")],
    )
    _, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "C"),
            _leader("2", "Takeda", "Tak-1", "B", "D"),
        ],
    )
    assert final == {"Oda-1": "J", "Tak-1": "J"}


async def test_mover_cannot_pass_province_an_enemy_just_entered():
    """Takeda moves C→B (1 hop); Oda A→B→... arrives at B on step 1 too."""
    state = _chain_state(
        ["A", "B", "D"],
        [
            _army(name="Oda-1", clan="Oda", location="A"),
            _army(name="Tak-1", clan="Takeda", location="C"),
        ],
        extra_edges=[("C", "B")],
    )
    _, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "D"),
            _leader("2", "Takeda", "Tak-1", "C", "B"),
        ],
    )
    assert final == {"Oda-1": "B", "Tak-1": "B"}


async def test_mutual_allies_pass_through_each_other():
    state = _chain_state(
        ["A", "B", "C"],
        [
            _army(name="Oda-1", clan="Oda", location="A"),
            _army(name="Tak-1", clan="Takeda", location="C"),
        ],
        diplo_grid=[
            {"Clan": "Oda", "Takeda": "Ally"},
            {"Clan": "Takeda", "Oda": "Ally"},
        ],
    )
    _, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "C"),
            _leader("2", "Takeda", "Tak-1", "C", "A"),
        ],
    )
    assert final == {"Oda-1": "C", "Tak-1": "A"}


async def test_one_hop_swap_still_blocks_smaller_army_at_origin():
    state = _chain_state(
        ["A", "B"],
        [
            _army(name="Oda-1", clan="Oda", location="A", spear=20),
            _army(name="Tak-1", clan="Takeda", location="B"),
        ],
    )
    _, updates, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "B"),
            _leader("2", "Takeda", "Tak-1", "B", "A"),
        ],
    )
    assert final == {"Oda-1": "B"}
    tak_loc = next(v for cid, v in updates if cid == "2" and "current_location" in v)
    assert tak_loc["current_location"] == "B"
    assert not any(cid == "2" and "authority" in v for cid, v in updates)


async def test_movers_on_separate_routes_unaffected():
    state = _chain_state(
        ["A", "B", "C"],
        [
            _army(name="Oda-1", clan="Oda", location="A"),
            _army(name="Tak-1", clan="Takeda", location="X"),
        ],
        extra_edges=[("X", "Y"), ("Y", "Z")],
    )
    _, _, final = await _run_moves(
        state,
        [
            _leader("1", "Oda", "Oda-1", "A", "C"),
            _leader("2", "Takeda", "Tak-1", "X", "Z"),
        ],
    )
    assert final == {"Oda-1": "C", "Tak-1": "Z"}


# ---------------------------------------------------------------------------
# Bribe failure messages name the check that failed
# ---------------------------------------------------------------------------


def _briber_messages(cog) -> list[str]:
    """Messages posted to the briber's (Oda) orders channel."""
    return [
        c.args[1]
        for c in cog._post_to_channel.await_args_list
        if c.args[0] == "oda_orders"
    ]


async def _run_bribe(cog, char, state):
    from bot.cogs._resolvers_army import resolve_bribe_army

    cog._get_named_channel = MagicMock(side_effect=lambda key: key)
    with (
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [char], state)
    return _briber_messages(cog)


async def test_bribe_message_learning_requirement():
    cog = make_cog()
    char = _char_province(bid=10)
    state = _fortress_state([], controller="Oda")
    state.knowledge[0]["learning"] = "4"
    (msg,) = await _run_bribe(cog, char, state)
    assert "requires Learning 6" in msg and "Learning 4" in msg
    assert "No Mon spent" in msg


async def test_bribe_message_lists_warfare5_immune_armies():
    cog = make_cog()
    led = _army(name="Shim-led", clan="Shimazu", location="Kyoto", leader="999")
    char = _char_province(bid=99)
    state = _fortress_state([led], controller="Oda")
    state.knowledge[1]["warfare"] = "6"
    (msg,) = await _run_bribe(cog, char, state)
    assert "every hostile army there is immune" in msg
    assert "**Shim-led** (Shimazu) — immune: led army of a Warfare 5+ clan" in msg


async def test_bribe_message_fortress_holder_protected():
    cog = make_cog()
    army = _army(name="Shim-1", clan="Shimazu", location="Kyoto", spear=5)
    anchor = _army(name="Oda-1", clan="Oda", location="Kyoto", spear=1)
    char = _char_province(bid=99)
    state = _fortress_state([army, anchor], controller="Shimazu")
    (msg,) = await _run_bribe(cog, char, state)
    assert "BLOCKED by a Fortress" in msg
    assert "**Shim-1** (Shimazu) — protected by Shimazu's Fortress" in msg


async def test_bribe_message_empty_province():
    cog = make_cog()
    char = _char_province(bid=5)
    state = _fortress_state([], controller="Oda")
    (msg,) = await _run_bribe(cog, char, state)
    assert "no hostile armies were in the province" in msg


async def test_bribe_message_low_bid_shows_cs_and_exclusions():
    cog = make_cog()
    led = _army(name="Shim-led", clan="Shimazu", location="Kyoto", leader="999")
    mori = _army(name="Mori-1", clan="Mori", location="Kyoto", spear=10)
    char = _char_province(bid=3)
    state = _fortress_state([led, mori], controller="Oda")
    state.knowledge[1]["warfare"] = "5"
    (msg,) = await _run_bribe(cog, char, state)
    assert "FAILED" in msg and "did not exceed" in msg and "CS" in msg
    assert "Shim-led" in msg and "Mori-1" not in msg.split("Not eligible")[1]
