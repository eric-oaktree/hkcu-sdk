from __future__ import annotations

import math
from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.db = MagicMock()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._assaulting_armies = set()
    cog._siege_weapon_orders = {}
    cog._army_previous_locations = {}
    cog._tax_consumed_provinces = set()
    return cog


def make_battle_cog():
    cog = MagicMock()
    cog.bot.db = MagicMock()
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._assaulting_armies = set()
    cog._siege_weapon_orders = {}
    cog._army_previous_locations = {}
    cog._tax_consumed_provinces = set()
    return cog


def make_state(**overrides):
    from bot.cogs.resolvers import GameState

    defaults = dict(
        armies=[],
        clans=[],
        provinces=[],
        knowledge=[],
        diplo_grid=[],
        fortress_status=[],
        shogun_clan="",
    )
    defaults.update(overrides)
    return GameState(**defaults)


def make_army(
    name: str,
    clan: str,
    location: str,
    *,
    spear: int = 0,
    firearm: int = 0,
    retreated: bool = False,
) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": spear,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": firearm,
        "samurai": 0,
        "retreated": retreated,
    }


def make_province(
    name: str, owner: str, controller: str, terrain: str = "Plains"
) -> dict:
    return {
        "province_name": name,
        "province_owner": owner,
        "controlled_by": controller,
        "province_terrain": terrain,
        "fortress_no_retreat": False,
    }


# ---------------------------------------------------------------------------
# Winter attrition — guns returned to clan stockpile when firearm levies die
# ---------------------------------------------------------------------------


async def test_attrition_returns_firearm_levies_lost_to_clan_stockpile():
    """Firearm levies killed by winter attrition are returned as guns to the owning clan's stockpile."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 5}
    army = make_army("Oda Army 1", "Oda", "Kyoto", firearm=4)
    # 4 firearm levies; 60% base loss rate → ceil(4 * 0.6) = 3 lost
    state = make_state(
        armies=[army],
        clans=[oda_clan],
        current_turn=9,
        knowledge=[{"clan": "Oda", "warfare": 0}],
    )
    cog = make_cog()

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    guns_lost = math.ceil(4 * 0.60)  # 3
    assert (
        oda_clan["gun_stockpile"] == 5 + guns_lost
    ), f"Expected stockpile 5 + {guns_lost} = {5 + guns_lost}, got {oda_clan['gun_stockpile']}"


async def test_attrition_returns_only_firearm_levies_lost_not_other_unit_types():
    """Only firearm levies that are actually killed by attrition restore guns; other levy losses do not."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 0}
    # 10 spear + 2 firearm; 60% of 12 = 7.2 → ceil = 8 losses
    # Attrition order: spear first → 8 units from spear (10 spear → 2, 0 firearm lost)
    army = make_army("Oda Army 1", "Oda", "Kyoto", spear=10, firearm=2)
    state = make_state(
        armies=[army],
        clans=[oda_clan],
        current_turn=9,
        knowledge=[{"clan": "Oda", "warfare": 0}],
    )
    cog = make_cog()

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 8 spear killed, 0 firearm killed → no guns returned
    assert (
        oda_clan["gun_stockpile"] == 0
    ), f"No firearm levies were killed, so stockpile should remain 0; got {oda_clan['gun_stockpile']}"


async def test_attrition_returns_guns_when_firearm_levies_partially_killed():
    """Guns are returned proportional to the firearm levies killed, not the total."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 10}
    # 4 spear + 4 firearm; 60% of 8 = 4.8 → ceil = 5 losses
    # Attrition order: spear → 4 spear lost, then 1 firearm lost (total 5)
    army = make_army("Oda Army 1", "Oda", "Kyoto", spear=4, firearm=4)
    state = make_state(
        armies=[army],
        clans=[oda_clan],
        current_turn=9,
        knowledge=[{"clan": "Oda", "warfare": 0}],
    )
    cog = make_cog()

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
    ):
        await cog._apply_winter_attrition(state)

    # 4 spear + 1 firearm = 5 total losses; only 1 firearm lost → 1 gun returned
    assert (
        oda_clan["gun_stockpile"] == 11
    ), f"1 firearm levy killed → 1 gun returned; expected 11, got {oda_clan['gun_stockpile']}"


async def test_attrition_gun_return_updates_db():
    """Guns returned to stockpile during attrition are persisted via clans update."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 0}
    army = make_army("Oda Army 1", "Oda", "Kyoto", firearm=5)
    state = make_state(
        armies=[army],
        clans=[oda_clan],
        current_turn=9,
        knowledge=[{"clan": "Oda", "warfare": 0}],
    )
    cog = make_cog()

    clan_bulk_updates: list[tuple] = []

    async def fake_update_clans_bulk(_db, updates):
        clan_bulk_updates.extend(updates)

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.clans.update_clans_bulk",
            side_effect=fake_update_clans_bulk,
        ),
    ):
        await cog._apply_winter_attrition(state)

    guns_returned = math.ceil(5 * 0.60)  # 3
    oda_update = next(
        (upd for clan_name, upd in clan_bulk_updates if clan_name == "Oda"),
        None,
    )
    assert oda_update is not None, "Expected a DB update for Oda clan"
    assert (
        oda_update.get("gun_stockpile") == guns_returned
    ), f"Expected DB update with gun_stockpile={guns_returned}, got {oda_update}"


async def test_attrition_gun_return_no_firearms_no_stockpile_update():
    """If no firearm levies die from attrition, no gun stockpile update is issued."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 3}
    army = make_army("Oda Army 1", "Oda", "Kyoto", spear=5)
    state = make_state(
        armies=[army],
        clans=[oda_clan],
        current_turn=9,
        knowledge=[{"clan": "Oda", "warfare": 0}],
    )
    cog = make_cog()

    clan_bulk_calls: list = []

    async def fake_update_clans_bulk(_db, updates):
        clan_bulk_calls.extend(updates)

    with (
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.clans.update_clans_bulk",
            side_effect=fake_update_clans_bulk,
        ),
    ):
        await cog._apply_winter_attrition(state)

    gun_updates = [(n, u) for n, u in clan_bulk_calls if "gun_stockpile" in u]
    assert (
        not gun_updates
    ), f"No firearm levies killed → no gun_stockpile update expected; got {gun_updates}"


# ---------------------------------------------------------------------------
# Open battle — firearm casualties on retreating side captured by winner
# ---------------------------------------------------------------------------

# Scenario used by the open-battle tests below:
#   Mori (attacker, 20 spear) vs Oda (defender, 5 spear + 5 firearm)
#   Terrain: Plains (atk_mod=15, def_mod=15)
#   Dice rigged: Mori=20, Oda=1
#   Mori CS=20, Oda CS=5+(5*2)=15
#   Mori damage→Oda: round((15+20)/100*20)=7  → Oda 70% → retreats
#   Oda damage→Mori: round((15+1)/100*15)=2   → Mori 10% → holds (wins)
#   Oda casualty split (7 from 5spear+5firearm):
#     spear: floor(7*5/10)=3 removed, firearm: floor(7*5/10)=3 removed → total 6, remainder 1
#     remainder taken from spear (first in _UNIT_COLS with remaining) → 4 spear + 3 firearm killed
#     Surviving: 1 spear + 2 firearm (3 firearm CASUALTIES)

_OPEN_BATTLE_PATCHES = [
    "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
    "bot.cogs._resolvers_battles.army_queries.delete_army",
    "bot.cogs._resolvers_battles.prov_queries.update_province",
    "bot.cogs._resolvers_battles.prov_queries.update_fortress",
    "bot.cogs._resolvers_battles.clan_queries.update_clan",
    "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
    "bot.cogs._resolvers_battles._leader_death_check",
]


def _battle_cog_and_state(*, winter: bool = False):
    """Return (cog, state, mori_army, oda_army, province_row) for the standard battle scenario."""
    mori_army = make_army("Mori Army 1", "Mori", "Kyoto", spear=20)
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto", spear=5, firearm=5)
    province_row = make_province("Kyoto", owner="Oda", controller="Oda")

    state = make_state(
        armies=[mori_army, oda_army],
        provinces=[province_row],
        clans=[{"clan_name": "Mori"}, {"clan_name": "Oda"}],
        knowledge=[{"clan": "Mori", "learning": 5}],
    )
    state.winter = winter

    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka"}  # Mori moved in

    return cog, state, mori_army, oda_army, province_row


async def test_firearm_battle_casualties_from_retreating_army_go_to_winner():
    """Firearm levies killed in battle on the losing side are captured by the winner when that side retreats."""
    from contextlib import ExitStack
    from bot.cogs._resolvers_battles import _resolve_open_battle

    cog, state, mori_army, oda_army, province_row = _battle_cog_and_state()

    army_bulk_updates: list[tuple] = []

    async def fake_update_armies_bulk(_db, updates):
        army_bulk_updates.extend(updates)
        for name, upd in updates:
            for a in state.armies:
                if a["army_name"] == name:
                    a.update(upd)

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                side_effect=fake_update_armies_bulk,
            )
        )
        for target in _OPEN_BATTLE_PATCHES[
            1:
        ]:  # skip update_armies_bulk, already patched
            stack.enter_context(patch(target, new=AsyncMock()))
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            )
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles._bfs_retreat", return_value="Osaka")
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 1])
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.random.gauss",
                side_effect=lambda mu, sigma: mu,
            )
        )

        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Mori"}, {"Oda"}],
            [mori_army, oda_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    mori_clan = next(c for c in state.clans if c["clan_name"] == "Mori")
    # 3 guns available, Mori learning=5 → mean=0.15*5*3=2.25 → round(2.25)=2
    assert (
        mori_clan.get("gun_stockpile", 0) == 2
    ), f"Mori should gain 2 guns in stockpile from Oda's retreat (learning=5); got {mori_clan.get('gun_stockpile', 0)}"
    # Oda retreated with its 2 surviving firearms intact
    assert (
        oda_army["firearm_levies"] == 2
    ), f"Oda should retreat with its surviving 2 firearms; got {oda_army['firearm_levies']}"


async def test_destroyed_army_firearms_all_go_to_winner():
    """When an army is destroyed (no retreat in winter), both battle casualties and remaining firearms go to the winner."""
    from contextlib import ExitStack
    from bot.cogs._resolvers_battles import _resolve_open_battle

    cog, state, mori_army, oda_army, province_row = _battle_cog_and_state(winter=True)

    army_bulk_updates: list[tuple] = []

    async def fake_update_armies_bulk(_db, updates):
        army_bulk_updates.extend(updates)
        for name, upd in updates:
            for a in state.armies:
                if a["army_name"] == name:
                    a.update(upd)

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                side_effect=fake_update_armies_bulk,
            )
        )
        for target in _OPEN_BATTLE_PATCHES[1:]:
            stack.enter_context(patch(target, new=AsyncMock()))
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            )
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 1])
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.random.gauss",
                side_effect=lambda mu, sigma: mu,
            )
        )

        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Mori"}, {"Oda"}],
            [mori_army, oda_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    mori_clan = next(c for c in state.clans if c["clan_name"] == "Mori")
    # 5 guns available (3 casualties + 2 remaining on destroyed army), Mori learning=5
    # mean = 0.15*5*5 = 3.75 → round(3.75) = 4
    assert mori_clan.get("gun_stockpile", 0) == 4, (
        f"Mori should gain 4 guns in stockpile from destroyed Oda (learning=5); "
        f"got {mori_clan.get('gun_stockpile', 0)}"
    )
    # Oda army is gone
    assert (
        oda_army["firearm_levies"] == 0
    ), f"Destroyed Oda army should have 0 firearms; got {oda_army['firearm_levies']}"


async def test_winner_firearm_casualties_not_transferred_to_anyone():
    """Firearm casualties on the winning side are simply lost — they are not awarded to the loser."""
    from contextlib import ExitStack
    from bot.cogs._resolvers_battles import _resolve_open_battle

    # Mori wins but has some firearms that take casualties
    mori_army = make_army("Mori Army 1", "Mori", "Kyoto", spear=15, firearm=5)
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto", spear=3)  # no firearms on Oda

    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    state = make_state(
        armies=[mori_army, oda_army],
        provinces=[province_row],
        clans=[{"clan_name": "Mori"}, {"clan_name": "Oda"}],
        knowledge=[],
    )
    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka"}

    # Dice: Mori=20, Oda=20 → roughly equal damage
    # Mori CS = 15 + 5*2 = 25, Oda CS = 3
    # Mori→Oda: round((15+20)/100 * 25) = round(8.75) = 9 casualties  (3 total → all 3 dead)
    # Oda→Mori: round((15+20)/100 * 3) = round(1.05) = 1 casualty to Mori's firearms
    # Mori dealt 9/3 = 300%, Oda dealt 1/20 = 5% → Mori wins, Oda retreats/destroyed

    army_bulk_updates: list[tuple] = []

    async def fake_update_armies_bulk(_db, updates):
        army_bulk_updates.extend(updates)
        for name, upd in updates:
            for a in state.armies:
                if a["army_name"] == name:
                    a.update(upd)

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                side_effect=fake_update_armies_bulk,
            )
        )
        for target in _OPEN_BATTLE_PATCHES[1:]:
            stack.enter_context(patch(target, new=AsyncMock()))
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            )
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles._bfs_retreat", return_value="Osaka")
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 20])
        )

        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Mori"}, {"Oda"}],
            [mori_army, oda_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    # Oda had no firearms — nothing to capture
    # Mori's own firearm casualties should NOT go to Oda (Oda already retreated with 0)
    assert (
        oda_army["firearm_levies"] == 0
    ), f"Oda should not receive Mori's firearm casualties; got {oda_army['firearm_levies']}"


# ---------------------------------------------------------------------------
# Battle disband — guns captured by winning army when retreated army is routed
# ---------------------------------------------------------------------------


async def test_disbanded_retreated_army_transfers_firearms_to_winning_army():
    """When a retreated army carrying firearms is disbanded on re-engagement, its guns go to the winning clan's stockpile."""
    from bot.cogs._resolvers_battles import _resolve_open_battle

    retreated_army = make_army(
        "Oda Army 1", "Oda", "Kyoto", spear=5, firearm=4, retreated=True
    )
    winning_army = make_army("Mori Army 1", "Mori", "Kyoto", spear=10)

    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    state = make_state(
        armies=[retreated_army, winning_army],
        provinces=[province_row],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Mori", "gun_stockpile": 0}],
        knowledge=[{"clan": "Mori", "learning": 5}],
    )
    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka"}

    army_bulk_updates: list[tuple] = []

    async def fake_update_armies_bulk(_db, updates):
        army_bulk_updates.extend(updates)
        for army_name, upd in updates:
            for a in state.armies:
                if a["army_name"] == army_name:
                    a.update(upd)

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            side_effect=fake_update_armies_bulk,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles._handle_uncontested_occupation",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.random.gauss",
            side_effect=lambda mu, sigma: mu,
        ),
    ):
        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Oda"}, {"Mori"}],
            [retreated_army, winning_army],
            None,
            province_row,
            state,
            None,
            previously_retreated={"Oda Army 1"},
            disbanded_this_turn=set(),
        )

    mori_clan = next(c for c in state.clans if c["clan_name"] == "Mori")
    # 4 guns available, Mori learning=5 → mean=0.15*5*4=3.0 → round(3.0)=3 → added to stockpile
    assert (
        mori_clan.get("gun_stockpile", 0) == 3
    ), f"Mori clan should gain 3 guns in stockpile from disbanded Oda Army 1 (learning=5); got {mori_clan.get('gun_stockpile', 0)}"
    assert (
        winning_army["firearm_levies"] == 0
    ), "Firearms must not be added as levies to the winning army"


async def test_disbanded_retreated_army_with_no_firearms_does_not_update_winner():
    """When a disbanded retreated army has no firearms, the winning army's firearm count is unchanged."""
    from bot.cogs._resolvers_battles import _resolve_open_battle

    retreated_army = make_army("Oda Army 1", "Oda", "Kyoto", spear=5, retreated=True)
    winning_army = make_army("Mori Army 1", "Mori", "Kyoto", spear=10, firearm=2)

    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    state = make_state(
        armies=[retreated_army, winning_army],
        provinces=[province_row],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Mori"}],
    )
    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka"}

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles._handle_uncontested_occupation",
            new=AsyncMock(),
        ),
    ):
        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Oda"}, {"Mori"}],
            [retreated_army, winning_army],
            None,
            province_row,
            state,
            None,
            previously_retreated={"Oda Army 1"},
            disbanded_this_turn=set(),
        )

    assert (
        winning_army["firearm_levies"] == 2
    ), f"No firearms to capture → Mori's count should stay 2; got {winning_army['firearm_levies']}"


async def test_disbanded_firearms_distributed_to_largest_winning_army():
    """When multiple winning armies exist, captured firearms from a disbanded army go to the winning clan's stockpile."""
    from bot.cogs._resolvers_battles import _resolve_open_battle

    retreated_army = make_army(
        "Oda Army 1", "Oda", "Kyoto", spear=3, firearm=6, retreated=True
    )
    small_winner = make_army("Mori Army 1", "Mori", "Kyoto", spear=5)
    large_winner = make_army("Mori Army 2", "Mori", "Kyoto", spear=15)

    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    state = make_state(
        armies=[retreated_army, small_winner, large_winner],
        provinces=[province_row],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Mori", "gun_stockpile": 0}],
        knowledge=[{"clan": "Mori", "learning": 5}],
    )
    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka", "Mori Army 2": "Osaka"}

    army_bulk_updates: list[tuple] = []

    async def fake_update_armies_bulk(_db, updates):
        army_bulk_updates.extend(updates)
        for army_name, upd in updates:
            for a in state.armies:
                if a["army_name"] == army_name:
                    a.update(upd)

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            side_effect=fake_update_armies_bulk,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles._handle_uncontested_occupation",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.random.gauss",
            side_effect=lambda mu, sigma: mu,
        ),
    ):
        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Oda"}, {"Mori"}],
            [retreated_army, small_winner, large_winner],
            None,
            province_row,
            state,
            None,
            previously_retreated={"Oda Army 1"},
            disbanded_this_turn=set(),
        )

    mori_clan = next(c for c in state.clans if c["clan_name"] == "Mori")
    # 6 guns available, Mori learning=5 → mean=0.15*5*6=4.5 → round(4.5)=4 (banker's rounds to even)
    assert (
        mori_clan.get("gun_stockpile", 0) == 4
    ), f"Mori clan should gain 4 guns in stockpile from disbanded Oda Army 1 (learning=5); got {mori_clan.get('gun_stockpile', 0)}"
    assert (
        large_winner["firearm_levies"] == 0
    ), "Firearms must not be added as levies to any army"
    assert (
        small_winner["firearm_levies"] == 0
    ), "Firearms must not be added as levies to any army"


# ---------------------------------------------------------------------------
# Own-side firearm casualty reclaim
#
# Scenario: Oda (defender, winner) vs Mori (attacker, loser)
#   Oda:  2 spear + 8 firearm = 10 units, CS = 2 + 8*2 = 18
#   Mori: 8 spear = 8 units,              CS = 8
#   Terrain: Plains (atk=15, def=15), rolls both 10
#
#   Mori→Oda damage: round((15+10)/100 * 8)  = round(2.0) = 2 casualties to Oda
#   Oda→Mori damage: round((15+10)/100 * 18) = round(4.5) = 4 casualties to Mori
#                    (Python banker's rounding: 4.5 → 4)
#
#   Damage percentages:
#     Oda:  4/8  = 50%  → winner (higher)
#     Mori: 2/10 = 20%  → loser, retreats (50% casualties ≥ 50% threshold)
#
#   Oda casualty breakdown (2 damage from 2 spear + 8 firearm):
#     spear:   floor(2*2/10) = 0
#     firearm: floor(2*8/10) = 1  ← 1 firearm levy killed
#     total_removed = 1, remainder = 1 → taken from spear (first in _UNIT_COLS)
#     Final: 1 spear + 1 firearm removed; 1 spear + 7 firearm remaining
#     → 1 firearm casualty → 1 gun should be returned to Oda's stockpile
# ---------------------------------------------------------------------------

_RECLAIM_SCENARIO_PATCHES = [
    "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
    "bot.cogs._resolvers_battles.army_queries.delete_army",
    "bot.cogs._resolvers_battles.prov_queries.update_province",
    "bot.cogs._resolvers_battles.prov_queries.update_fortress",
    "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
    "bot.cogs._resolvers_battles._leader_death_check",
]


def _reclaim_cog_and_state():
    """Return (cog, state, mori_army, oda_army, province_row) for the reclaim test scenario."""
    mori_army = make_army("Mori Army 1", "Mori", "Kyoto", spear=8)
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto", spear=2, firearm=8)
    province_row = make_province("Kyoto", owner="Oda", controller="Oda")

    state = make_state(
        armies=[mori_army, oda_army],
        provinces=[province_row],
        clans=[
            {"clan_name": "Mori", "gun_stockpile": 0},
            {"clan_name": "Oda", "gun_stockpile": 5},
        ],
        knowledge=[{"clan": "Oda", "learning": 5}],
    )
    state.winter = False

    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka"}

    return cog, state, mori_army, oda_army, province_row


async def test_winner_own_firearm_casualties_returned_to_stockpile():
    """Firearm levies killed on the winning side are returned as guns to that clan's stockpile."""
    from contextlib import ExitStack
    from bot.cogs._resolvers_battles import _resolve_open_battle

    cog, state, mori_army, oda_army, province_row = _reclaim_cog_and_state()

    clan_update_calls: list[tuple] = []

    async def fake_update_clan(_db, clan_name, **kwargs):
        clan_update_calls.append((clan_name, kwargs))
        clan_row = next(
            (c for c in state.clans if c.get("clan_name") == clan_name), None
        )
        if clan_row:
            clan_row.update(kwargs)

    async def fake_update_armies_bulk(_db, updates):
        for name, upd in updates:
            for a in state.armies:
                if a["army_name"] == name:
                    a.update(upd)

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                side_effect=fake_update_armies_bulk,
            )
        )
        for target in _RECLAIM_SCENARIO_PATCHES[1:]:
            stack.enter_context(patch(target, new=AsyncMock()))
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.clan_queries.update_clan",
                side_effect=fake_update_clan,
            )
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            )
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles._bfs_retreat", return_value="Osaka")
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", side_effect=[10, 10])
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.random.gauss",
                side_effect=lambda mu, sigma: mu,
            )
        )

        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Mori"}, {"Oda"}],
            [mori_army, oda_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    oda_clan = next(c for c in state.clans if c["clan_name"] == "Oda")
    # 1 gun available, Oda learning=5 → mean=0.15*5*1=0.75 → round(0.75)=1 → stockpile 5+1=6
    assert (
        oda_clan.get("gun_stockpile") == 6
    ), f"Oda should have 5 + 1 reclaimed = 6 guns (learning=5); got {oda_clan.get('gun_stockpile')}"
    # Mori lost no firearms — their stockpile stays at 0
    mori_clan = next(c for c in state.clans if c["clan_name"] == "Mori")
    assert (
        mori_clan.get("gun_stockpile") == 0
    ), f"Mori had no firearm casualties; stockpile should stay 0, got {mori_clan.get('gun_stockpile')}"


async def test_winner_firearm_reclaim_posts_message_to_orders_channel():
    """A message mentioning reclaimed guns is posted to the winning clan's orders channel."""
    from contextlib import ExitStack
    from bot.cogs._resolvers_battles import _resolve_open_battle

    cog, state, mori_army, oda_army, province_row = _reclaim_cog_and_state()

    orders_messages: list[tuple] = []

    oda_orders_ch = MagicMock()
    oda_orders_ch.name = "oda_orders"

    def fake_get_named_channel(name: str):
        if name == "oda_orders":
            return oda_orders_ch
        return None

    async def fake_post_to_channel(ch, msg):
        orders_messages.append((ch, msg))

    cog._get_named_channel = MagicMock(side_effect=fake_get_named_channel)
    cog._post_to_channel = AsyncMock(side_effect=fake_post_to_channel)

    async def fake_update_armies_bulk(_db, updates):
        for name, upd in updates:
            for a in state.armies:
                if a["army_name"] == name:
                    a.update(upd)

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                side_effect=fake_update_armies_bulk,
            )
        )
        for target in _RECLAIM_SCENARIO_PATCHES[1:]:
            stack.enter_context(patch(target, new=AsyncMock()))
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()
            )
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            )
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles._bfs_retreat", return_value="Osaka")
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", side_effect=[10, 10])
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.random.gauss",
                side_effect=lambda mu, sigma: mu,
            )
        )

        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Mori"}, {"Oda"}],
            [mori_army, oda_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    oda_msgs = [msg for ch, msg in orders_messages if ch is oda_orders_ch]
    reclaim_msgs = [
        m
        for m in oda_msgs
        if "reclaim" in m.lower()
        or "recovered" in m.lower()
        or "stockpile" in m.lower()
    ]
    assert (
        reclaim_msgs
    ), f"Expected a gun reclaim message in Oda's orders channel; messages sent: {oda_msgs}"
    assert any(
        "1" in m for m in reclaim_msgs
    ), f"Reclaim message should mention 1 gun; messages: {reclaim_msgs}"


async def test_winner_no_firearm_casualties_no_stockpile_reclaim():
    """If the winner takes no firearm casualties, their gun stockpile is not updated."""
    from contextlib import ExitStack
    from bot.cogs._resolvers_battles import _resolve_open_battle

    # Oda has only spear — no firearm casualties possible
    mori_army = make_army("Mori Army 1", "Mori", "Kyoto", spear=8)
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto", spear=10)
    province_row = make_province("Kyoto", owner="Oda", controller="Oda")

    state = make_state(
        armies=[mori_army, oda_army],
        provinces=[province_row],
        clans=[
            {"clan_name": "Mori", "gun_stockpile": 0},
            {"clan_name": "Oda", "gun_stockpile": 3},
        ],
        knowledge=[],
    )
    state.winter = False

    cog = make_battle_cog()
    cog._army_previous_locations = {"Mori Army 1": "Osaka"}

    clan_update_calls: list = []

    async def fake_update_clan(_db, clan_name, **kwargs):
        clan_update_calls.append((clan_name, kwargs))

    async def fake_update_armies_bulk(_db, updates):
        for name, upd in updates:
            for a in state.armies:
                if a["army_name"] == name:
                    a.update(upd)

    with ExitStack() as stack:
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                side_effect=fake_update_armies_bulk,
            )
        )
        for target in _RECLAIM_SCENARIO_PATCHES[1:]:
            stack.enter_context(patch(target, new=AsyncMock()))
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles.clan_queries.update_clan",
                side_effect=fake_update_clan,
            )
        )
        stack.enter_context(
            patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            )
        )
        stack.enter_context(
            patch("bot.cogs._resolvers_battles._bfs_retreat", return_value="Osaka")
        )
        # Rolls: Oda=10, Mori=10 → Oda CS=10 vs Mori CS=8
        # Oda→Mori: round(25/100 * 10) = round(2.5) = 2; Mori→Oda: round(25/100 * 8) = round(2.0) = 2
        # Oda damage_pct = 2/8 = 25%, Mori damage_pct = 2/10 = 20% → Oda wins
        # Mori takes 2/8 = 25% casualties → does NOT retreat (< 50%)
        # → inconclusive; but Oda still has no firearm casualties
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", side_effect=[10, 10])
        )

        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            [{"Mori"}, {"Oda"}],
            [mori_army, oda_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    gun_reclaim_updates = [
        (name, kwargs)
        for name, kwargs in clan_update_calls
        if "gun_stockpile" in kwargs
    ]
    assert (
        not gun_reclaim_updates
    ), f"No firearm casualties on winner → no gun_stockpile update expected; got {gun_reclaim_updates}"
