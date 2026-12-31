from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.resolvers import GameState

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.db = MagicMock()
    bot.get_guild.return_value = None  # avoid awaiting MagicMock.chunk()
    return bot


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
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
        current_turn=9,  # winter turn by default
        current_year=1560,
        shogun_clan="",
    )
    defaults.update(kwargs)
    return GameState(**defaults)


def make_army(name: str, clan: str, **units) -> dict:
    base = {
        "army_name": name,
        "clan": clan,
        "location": "Kyoto",
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }
    base.update(units)
    return base


# ---------------------------------------------------------------------------
# Shogun War mark reset at winter
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Battle retreat blocked by winter → army destroyed
# ---------------------------------------------------------------------------


def _full_army(name: str, clan: str, location: str, spear: int = 10) -> dict:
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


async def test_routed_army_destroyed_not_retreated_in_winter_battle():
    """In winter, an army that takes >=50% battle casualties cannot retreat and is destroyed."""
    from bot.cogs._resolvers_battles import resolve_battles
    from unittest.mock import patch

    cog = make_cog()
    cog._army_previous_locations = {}
    cog._assaulting_armies = set()
    cog._append_clan_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    # Two armies share Kyoto; Oda is heavily outnumbered — will take >=50% casualties
    oda_army = _full_army("Oda-1", "Oda", "Kyoto", spear=2)
    shimazu_army = _full_army("Shim-1", "Shimazu", "Kyoto", spear=20)

    # Oda has no safe retreat province (no owned or allied territory adjacent)
    # but we set winter=True so _bfs_retreat should return None regardless
    kyoto = {
        "province_name": "Kyoto",
        "province_terrain": "Plains",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
        "tax_stockpile_current": "0",
    }
    osaka = {
        "province_name": "Osaka",
        "province_terrain": "Plains",
        "province_owner": "Oda",  # Oda owns Osaka — valid retreat in summer
        "controlled_by": "Oda",
        "tax_stockpile_current": "0",
    }
    connections = [
        {
            "province_a": "Kyoto",
            "province_b": "Osaka",
            "has_river": False,
            "has_crossing": False,
        }
    ]

    state = make_state(
        current_turn=9,
        winter=True,
        armies=[oda_army, shimazu_army],
        provinces=[kyoto, osaka],
        province_connections=connections,
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0"},
            {"clan": "Shimazu", "warfare": "0"},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.armies.delete_army", new=AsyncMock()
        ) as mock_delete,
        patch("random.randint", return_value=10),
    ):
        await resolve_battles(cog, state)

    # Oda army should have been destroyed, not retreated to Osaka
    mock_delete.assert_awaited_with(cog.bot.db, "Oda-1")
    assert all(
        a.get("location") != "Osaka" for a in state.armies
    ), "Routed army must not retreat to Osaka during winter"


# ---------------------------------------------------------------------------
# Winter recruitment block — shared helpers
# ---------------------------------------------------------------------------


def make_province(
    name: str, faction: str, unit_type: str = "spear_levies", **kwargs
) -> dict:
    base = {
        "province_name": name,
        "province_owner": faction,
        "controlled_by": faction,
        "province_terrain": "Plains",
        "province_type": "normal",
        "unit_produced_type": unit_type,
        "manpower_stockpile_current": 3,
        "manpower_regen_per_turn": 1,
        "manpower_stockpile_cap": 5,
        "levy_bonus": 0,
        "tax_stockpile_current": 2,
        "tax_regen_per_turn": 1,
        "tax_stockpile_cap": 5,
        "mon_bonus": 0,
    }
    base.update(kwargs)
    return base


def make_character(discord_id: str, faction: str, location: str, **kwargs) -> dict:
    base = {
        "discord_id": discord_id,
        "character_name": "Nobunaga",
        "faction": faction,
        "location": location,
        "mission": "",
        "status": "active",
        "authority": 5,
        "order_meta": "",
        "title": "",
        "current_location": location,
    }
    base.update(kwargs)
    return base


# ---------------------------------------------------------------------------
# hire_samurai blocked on winter
# ---------------------------------------------------------------------------


async def test_hire_samurai_not_blocked_on_winter():
    """resolve_hire_samurai during winter is NOT blocked — levies are added normally."""
    from bot.cogs._resolvers_army import resolve_hire_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock(return_value="Oda Army 1")
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    character = make_character("111", "Oda", "Kyoto", order_meta="3;")
    province = make_province("Kyoto", "Oda")
    clan = {"clan_name": "Oda", "treasury_mon": 100}

    state = make_state(
        winter=True,
        provinces=[province],
        clans=[clan],
        knowledge=[],
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()):
        updates, _ = await resolve_hire_samurai(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    assert any(uid == "111" for uid, _ in updates)


# ---------------------------------------------------------------------------
# rally_samurai blocked on winter
# ---------------------------------------------------------------------------


async def test_rally_samurai_not_blocked_on_winter():
    """resolve_rally_samurai during winter is NOT blocked — levies are added normally."""
    from bot.cogs._resolvers_army import resolve_rally_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock(return_value="Oda Army 1")
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    character = make_character("111", "Oda", "Kyoto", order_meta="3;")
    province = make_province("Kyoto", "Oda")
    clan = {"clan_name": "Oda", "treasury_mon": 100}

    state = make_state(
        winter=True,
        shogun_clan="Oda",
        provinces=[province],
        clans=[clan],
        knowledge=[],
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()):
        updates, _ = await resolve_rally_samurai(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    assert any(uid == "111" for uid, _ in updates)


# ---------------------------------------------------------------------------
# recruit_levies blocked on winter
# ---------------------------------------------------------------------------


async def test_recruit_levies_blocked_on_winter_posts_message_and_skips_levies():
    """resolve_recruit_levies during winter posts a winter message and does not add units."""
    from bot.cogs._resolvers_econ import resolve_recruit_levies

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock(return_value="Oda Army 1")
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._mp_consumed_provinces = set()

    character = make_character("111", "Oda", "Kyoto")
    province = make_province("Kyoto", "Oda")
    knowledge = [{"clan": "Oda", "piety": 0}]

    state = make_state(
        winter=True,
        provinces=[province],
        clans=[{"clan_name": "Oda", "treasury_mon": 0}],
        knowledge=knowledge,
    )

    with patch("bot.services.queries.provinces.update_provinces_bulk", new=AsyncMock()):
        updates, _ = await resolve_recruit_levies(cog, [character], state)

    cog._add_levies_to_province_army.assert_not_awaited()
    posted = " ".join(str(c) for c in cog._post_to_channel.call_args_list)
    assert "winter" in posted.lower()
    assert any(uid == "111" for uid, _ in updates)


# ---------------------------------------------------------------------------
# administrate_province: levies skipped but Mon still collected
# ---------------------------------------------------------------------------


async def test_administrate_province_on_winter_collects_mon_but_skips_levies():
    """resolve_administrate_province during winter collects Mon but skips levy creation."""
    from bot.cogs._resolvers_econ import resolve_administrate_province

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock(return_value="Oda Army 1")
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()

    character = make_character("111", "Oda", "Kyoto")
    province = make_province("Kyoto", "Oda", tax_stockpile_current=4)
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    knowledge = [{"clan": "Oda", "piety": 0}]

    state = make_state(
        current_turn=9,
        winter=True,
        provinces=[province],
        clans=[clan],
        knowledge=knowledge,
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
        patch("bot.services.queries.knowledge.update_clan_knowledge", new=AsyncMock()),
    ):
        updates, _ = await resolve_administrate_province(cog, [character], state)

    # Levies NOT created
    cog._add_levies_to_province_army.assert_not_awaited()
    # Mon still credited
    assert clan["treasury_mon"] == 4
    # Message posted, contains winter notice
    posted = " ".join(str(c) for c in cog._post_to_channel.call_args_list)
    assert "winter" in posted.lower() or "no levies" in posted.lower()
    assert any(uid == "111" for uid, _ in updates)


# ---------------------------------------------------------------------------
# dev bonus spear levies blocked on winter
# ---------------------------------------------------------------------------


async def test_dev_bonus_spear_levies_skipped_on_winter():
    """_apply_passive_development_levies does not grant dev>=6 spear levies on the winter turn."""
    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    knowledge = [{"clan": "Oda", "development": 6, "learning": 0}]
    clan = {
        "clan_name": "Oda",
        "capital": "Kyoto",
        "treasury_mon": 0,
        "fortress_points": 0,
    }
    character = make_character("111", "Oda", "Kyoto")

    state = make_state(
        current_turn=9,
        winter=True,
        provinces=[make_province("Kyoto", "Oda")],
        clans=[clan],
        knowledge=knowledge,
        roster=[character],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_not_awaited()
    # A message about the blocked bonus is posted
    posted = " ".join(str(c) for c in cog._post_to_channel.call_args_list)
    assert "winter" in posted.lower()


# ---------------------------------------------------------------------------
# Samurai exempt from winter attrition (like siege weapons)
# ---------------------------------------------------------------------------


async def test_samurai_exempt_from_winter_attrition():
    """Samurai are not counted toward or reduced by winter attrition losses."""
    cog = make_cog()

    # Army has 10 spear levies (subject to attrition) and 5 samurai (should be exempt).
    army = make_army("Oda Army 1", "Oda", spear_levies=10, samurai=5)
    state = make_state(
        current_turn=9,
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 0}],
        # treasury_mon=5 covers the 5-samurai upkeep (5 × 1 Mon) so samurai
        # remain untouched, letting the test verify regular attrition exemption.
        clans=[{"clan_name": "Oda", "treasury_mon": 5}],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # Spear levies should have taken losses (60% of 10 = 6 lost → 4 remain)
    assert (
        army["spear_levies"] == 4
    ), f"Expected 4 spear levies after 60% attrition, got {army['spear_levies']}"
    # Samurai must be untouched — they are exempt like siege weapons
    assert (
        army["samurai"] == 5
    ), f"Samurai should be exempt from winter attrition but got {army['samurai']}"


async def test_samurai_upkeep_full_payment_deducts_mon():
    """Clan with enough Mon pays samurai upkeep and no samurai are lost."""
    cog = make_cog()
    army = make_army("Oda Army 1", "Oda", samurai=10)
    clan = {"clan_name": "Oda", "treasury_mon": 15}
    state = make_state(
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 0}],
        clans=[clan],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.clans.update_clans_bulk", new=AsyncMock()
        ) as mock_clan_update,
    ):
        await cog._apply_winter_attrition(state)

    # 10 samurai × 1 Mon = 10 Mon deducted; 5 remain
    assert clan["treasury_mon"] == 5
    assert army["samurai"] == 10
    mock_clan_update.assert_called()


async def test_samurai_upkeep_no_mon_applies_attrition():
    """Clan with empty treasury loses all samurai to attrition (100% rate)."""
    cog = make_cog()
    army = make_army("Oda Army 1", "Oda", samurai=10)
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 0}],
        clans=[clan],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 10 unpaid samurai * 100% = 10 lost → 0 remain
    assert army["samurai"] == 0
    assert clan["treasury_mon"] == 0


async def test_samurai_upkeep_partial_payment():
    """Clan can afford some samurai; only unpaid samurai suffer attrition."""
    cog = make_cog()
    army = make_army("Oda Army 1", "Oda", samurai=15)
    clan = {"clan_name": "Oda", "treasury_mon": 5}
    state = make_state(
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 0}],
        clans=[clan],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 15 samurai @ 1 Mon each. 5 Mon covers 5. 10 unpaid → all 10 lost.
    assert clan["treasury_mon"] == 0
    assert army["samurai"] == 5


async def test_samurai_upkeep_loses_exactly_the_unpaid_across_small_armies():
    """Each army's share rounds to zero, but the unpaid number is still lost."""
    cog = make_cog()
    armies = [make_army(f"Oda Army {i}", "Oda", samurai=1) for i in range(10)]
    state = make_state(
        armies=armies,
        knowledge=[{"clan": "Oda", "warfare": 0}],
        clans=[{"clan_name": "Oda", "treasury_mon": 6}],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    assert sum(a["samurai"] for a in armies) == 6


async def test_samurai_upkeep_warfare_does_not_reduce_attrition():
    """Warfare does not reduce unpaid samurai attrition — still 100%."""
    cog = make_cog()
    army = make_army("Oda Army 1", "Oda", samurai=10)
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 6}],
        clans=[clan],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 10 unpaid samurai * 100% = 10 lost even at Warfare 6
    assert army["samurai"] == 0


async def test_samurai_upkeep_costs_1_mon_per_samurai_full_payment():
    """Samurai upkeep is 1 Mon per samurai — full payment deducts exactly that amount."""
    cog = make_cog()
    army = make_army("Oda Army 1", "Oda", samurai=7)
    clan = {"clan_name": "Oda", "treasury_mon": 20}
    state = make_state(
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 0}],
        clans=[clan],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 7 samurai × 1 Mon = 7 Mon deducted; 13 remain; no samurai lost
    assert clan["treasury_mon"] == 13
    assert army["samurai"] == 7


async def test_samurai_upkeep_costs_1_mon_per_samurai_partial_payment():
    """With partial funds, only covered samurai survive unpaid attrition."""
    cog = make_cog()
    army = make_army("Oda Army 1", "Oda", samurai=10)
    clan = {"clan_name": "Oda", "treasury_mon": 3}
    state = make_state(
        armies=[army],
        knowledge=[{"clan": "Oda", "warfare": 0}],
        clans=[clan],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 10 samurai @ 1 Mon each. 3 Mon covers 3 samurai. 7 unpaid → all 7 lost.
    assert clan["treasury_mon"] == 0
    assert army["samurai"] == 3


async def test_army_with_prev_location_destroyed_in_winter_not_retreated():
    """An army that would normally retreat to its previous location is destroyed in winter instead."""
    from bot.cogs._resolvers_battles import resolve_battles
    from unittest.mock import patch

    cog = make_cog()
    cog._army_previous_locations = {"Oda-1": "Osaka"}  # came from Osaka last turn
    cog._assaulting_armies = set()
    cog._append_clan_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    oda_army = _full_army("Oda-1", "Oda", "Kyoto", spear=2)
    shimazu_army = _full_army("Shim-1", "Shimazu", "Kyoto", spear=20)

    kyoto = {
        "province_name": "Kyoto",
        "province_terrain": "Plains",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
        "tax_stockpile_current": "0",
    }
    osaka = {
        "province_name": "Osaka",
        "province_terrain": "Plains",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "tax_stockpile_current": "0",
    }
    connections = [
        {
            "province_a": "Kyoto",
            "province_b": "Osaka",
            "has_river": False,
            "has_crossing": False,
        }
    ]

    state = make_state(
        current_turn=9,
        winter=True,
        armies=[oda_army, shimazu_army],
        provinces=[kyoto, osaka],
        province_connections=connections,
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0"},
            {"clan": "Shimazu", "warfare": "0"},
        ],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.armies.delete_army", new=AsyncMock()
        ) as mock_delete,
        patch("random.randint", return_value=10),
    ):
        await resolve_battles(cog, state)

    # Even though prev_loc="Osaka" exists, winter blocks retreat — army must be destroyed
    mock_delete.assert_awaited_with(cog.bot.db, "Oda-1")
    assert all(
        a.get("location") != "Osaka" for a in state.armies
    ), "prev_loc retreat must be blocked in winter"


# ---------------------------------------------------------------------------
# Attrition runs after battles, not before missions
# ---------------------------------------------------------------------------


async def test_winter_attrition_runs_after_battles_in_post_resolution_checks():
    """_post_resolution_checks calls _apply_winter_attrition after resolve_battles, not before."""
    from unittest.mock import patch

    cog = make_cog()
    call_order = []

    async def _record_battles(_cog, _state):
        call_order.append("battles")

    async def _record_attrition(_state):
        call_order.append("attrition")

    state = make_state(current_turn=9)
    cog._fetch_game_state = AsyncMock(return_value=state)
    cog._check_player_colocation = AsyncMock()
    cog._sync_prisoner_channels = AsyncMock()
    cog._sync_player_roles = AsyncMock()
    cog._sync_jail_threads = AsyncMock()
    cog._check_pillage = AsyncMock()
    cog._apply_winter_attrition = AsyncMock(side_effect=_record_attrition)

    with patch(
        "bot.cogs._resolvers_battles.resolve_battles", side_effect=_record_battles
    ):
        await cog._post_resolution_checks()

    assert (
        "battles" in call_order
    ), "resolve_battles must be called in _post_resolution_checks"
    assert (
        "attrition" in call_order
    ), "_apply_winter_attrition must be called in _post_resolution_checks"
    battles_idx = call_order.index("battles")
    attrition_idx = call_order.index("attrition")
    assert (
        battles_idx < attrition_idx
    ), f"resolve_battles (pos {battles_idx}) must run before _apply_winter_attrition (pos {attrition_idx})"


# ---------------------------------------------------------------------------
# move_army in-place during winter establishes leadership
# ---------------------------------------------------------------------------


async def test_move_army_in_place_during_winter_establishes_leadership():
    """In winter, a player can issue move_army to the army's current province.

    This establishes leadership (character ends up co-located with the army)
    without actually moving the army — the army location is unchanged.
    The leader_id must be written to the army so battle CS is correct.
    """
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._append_mission_log = AsyncMock()

    army = make_army("Oda Army 1", "Oda", spear_levies=5)
    army["location"] = "Kyoto"
    army["leader_id"] = ""

    # Character targets the same province the army is already in
    character = make_character(
        "111",
        "Oda",
        location="Kyoto",  # target == army location → in-place move
        mission="move_army",
        order_meta="Oda Army 1",
    )

    state = make_state(
        winter=True,
        armies=[army],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new=AsyncMock()
    ) as mock_bulk:
        updates, _ = await resolve_move_army(cog, [character], state)

    # Character must be updated to the army's province (leadership established)
    assert len(updates) == 1
    char_id, update = updates[0]
    assert char_id == "111"
    assert (
        update["current_location"] == "Kyoto"
    ), "Character should be placed at the army's province to establish leadership"
    assert update["mission"] == ""
    assert update["order_meta"] == ""

    # Army must not have moved
    assert (
        army["location"] == "Kyoto"
    ), "Army location must be unchanged after in-place winter move"

    # leader_id must be written to the army so battle CS applies correctly
    assert (
        army["leader_id"] == "111"
    ), "Army leader_id must be set even when move is winter-blocked"
    mock_bulk.assert_awaited_once()
    bulk_args = mock_bulk.call_args.args[1]
    assert ("Oda Army 1", {"leader_id": "111"}) in bulk_args


# ---------------------------------------------------------------------------
# H1 — Winter attrition on garrison units
# ---------------------------------------------------------------------------


def make_fortress(province: str, **units) -> dict:
    base = {
        "province_name": province,
        "fortress_level": 1,
        "siege_status": "",
        "siege_timer": 0,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    base.update(units)
    return base


async def test_winter_attrition_applies_to_garrison():
    """Garrison units inside fortress_status take winter attrition on turn 9."""
    fortress = make_fortress("Kyoto", spear_levies=10)
    province = {"province_name": "Kyoto", "controlled_by": "Oda"}
    state = make_state(
        provinces=[province],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "warfare": 0}],
    )
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))

    with patch(
        "bot.services.queries.provinces.update_fortress",
        side_effect=fake_update_fortress,
    ):
        with patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()):
            with patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()):
                await cog._apply_winter_attrition(state)

    # 10 spear_levies * 60% = 6 lost → 4 remaining
    garrison_update = next((u for p, u in fortress_updates if p == "Kyoto"), None)
    assert garrison_update is not None, "Expected a fortress update for Kyoto"
    assert garrison_update.get("spear_levies") == 4


async def test_winter_attrition_garrison_warfare3_reduces_loss():
    """Warfare 3 reduces garrison attrition from 60% to 40%."""
    fortress = make_fortress("Osaka", spear_levies=10)
    province = {"province_name": "Osaka", "controlled_by": "Shimazu"}
    state = make_state(
        provinces=[province],
        fortress_status=[fortress],
        knowledge=[{"clan": "Shimazu", "warfare": 3}],
    )
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))

    with patch(
        "bot.services.queries.provinces.update_fortress",
        side_effect=fake_update_fortress,
    ):
        with patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()):
            with patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()):
                await cog._apply_winter_attrition(state)

    # 10 * 45% = 4.5 → ceil = 5 lost → 5 remaining (Warfare 3 reduces rate from 60% to 45%)
    garrison_update = next((u for p, u in fortress_updates if p == "Osaka"), None)
    assert garrison_update is not None
    assert garrison_update.get("spear_levies") == 5
