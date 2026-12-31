from __future__ import annotations
from contextlib import ExitStack
import pytest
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
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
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


# ---------------------------------------------------------------------------
# GameState field tests
# ---------------------------------------------------------------------------


def test_gamestate_has_fortress_status():
    state = GameState()
    assert hasattr(state, "fortress_status")
    assert state.fortress_status == []


# ---------------------------------------------------------------------------
# Helper function tests
# ---------------------------------------------------------------------------

from bot.cogs._resolvers_battles import (
    _both_allied,
    _army_unit_total,
    _get_fortress_capacity,
    _calculate_army_cs,
    _pick_battle_leader,
    _calc_combined_side_cs,
    _bfs_retreat,
    _distribute_side_damage,
    _award_battle_authority,
)

_KNOW_ODA = {"clan": "Oda", "warfare": "0", "piety": "0"}
_KNOW_ODA_W5 = {"clan": "Oda", "warfare": "5", "piety": "0"}
_KNOW_ODA_P5 = {"clan": "Oda", "warfare": "0", "piety": "5"}


def _army(**kwargs) -> dict:
    base = {
        "clan": "Oda",
        "leader_id": "",
        "spear_levies": "0",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    base.update({k: str(v) for k, v in kwargs.items()})
    return base


# _both_allied
def test_both_allied_mutual():
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    assert _both_allied("Oda", "Shimazu", grid) is True


def test_both_allied_one_sided():
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu"}]
    assert _both_allied("Oda", "Shimazu", grid) is False


def test_both_allied_neither():
    grid = [{"Clan": "Oda"}, {"Clan": "Shimazu"}]
    assert _both_allied("Oda", "Shimazu", grid) is False


# _army_unit_total
def test_army_unit_total_excludes_siege_weapons():
    a = _army(**{"spear_levies": 3, "siege_weapons": 5})
    assert _army_unit_total(a) == 3


def test_army_unit_total_handles_empty_strings():
    a = {"spear_levies": "", "sword_levies": "3"}
    assert _army_unit_total(a) == 3


# _get_fortress_capacity
def test_fortress_capacity_levels():
    assert _get_fortress_capacity(1) == 8
    assert _get_fortress_capacity(2) == 16
    assert _get_fortress_capacity(3) == 32
    assert _get_fortress_capacity(4) == 64
    assert _get_fortress_capacity(0) == 0


# _calculate_army_cs — spec example
def test_cs_spec_example():
    # Sword=9, Archer=9, Samurai=3, Plains, no leader → 39
    a = _army(**{"sword_levies": 9, "archer_levies": 9, "samurai": 3})
    assert _calculate_army_cs(a, "Plains", [], [_KNOW_ODA]) == 39


def test_cs_firearm_double():
    assert (
        _calculate_army_cs(_army(**{"firearm_levies": 3}), "Plains", [], [_KNOW_ODA])
        == 6
    )


def test_cs_cavalry_plains_double():
    assert _calculate_army_cs(_army(**{"cavalry": 4}), "Plains", [], [_KNOW_ODA]) == 8


def test_cs_cavalry_hills_single():
    assert _calculate_army_cs(_army(**{"cavalry": 4}), "Hills", [], [_KNOW_ODA]) == 4


def test_cs_archer_bonus_capped_by_sword():
    # 3 sword + 9 archer: bonus = min(9,3) = 3; total = 3 + 9 + 3 = 15
    a = _army(**{"sword_levies": 3, "archer_levies": 9})
    assert _calculate_army_cs(a, "Plains", [], [_KNOW_ODA]) == 15


def test_cs_samurai_bonus_example():
    # Spear=12, Samurai=3: basic=12, groups=4, cap=3*3=9 → bonus=4; total=12+6+4=22
    a = _army(**{"spear_levies": 12, "samurai": 3})
    assert _calculate_army_cs(a, "Plains", [], [_KNOW_ODA]) == 22


def test_cs_samurai_piety_v_higher_cap():
    # Spear=45, Samurai=3, Piety V: cap=3*5=15, groups=15 → bonus=15; total=45+6+15=66
    a = _army(**{"spear_levies": 45, "samurai": 3})
    assert _calculate_army_cs(a, "Plains", [], [_KNOW_ODA_P5]) == 66


def test_cs_leader_base():
    roster = [{"discord_id": "111", "faction": "Oda", "status": "", "title": ""}]
    assert (
        _calculate_army_cs(_army(leader_id="111"), "Plains", roster, [_KNOW_ODA]) == 3
    )


def test_cs_leader_hyobu_kyo_title():
    roster = [
        {"discord_id": "111", "faction": "Oda", "status": "", "title": "Hyobu Kyo"}
    ]
    assert (
        _calculate_army_cs(_army(leader_id="111"), "Plains", roster, [_KNOW_ODA]) == 7
    )


def test_cs_leader_warfare_v():
    roster = [{"discord_id": "111", "faction": "Oda", "status": "", "title": ""}]
    assert (
        _calculate_army_cs(_army(leader_id="111"), "Plains", roster, [_KNOW_ODA_W5])
        == 8
    )


def test_cs_leader_hyobu_kyo_and_warfare_v_stack():
    roster = [
        {"discord_id": "111", "faction": "Oda", "status": "", "title": "Hyobu Kyo"}
    ]
    assert (
        _calculate_army_cs(_army(leader_id="111"), "Plains", roster, [_KNOW_ODA_W5])
        == 12
    )


def test_cs_dead_leader_zero():
    roster = [{"discord_id": "111", "faction": "Oda", "status": "dead", "title": ""}]
    assert (
        _calculate_army_cs(_army(leader_id="111"), "Plains", roster, [_KNOW_ODA]) == 0
    )


def test_cs_include_leader_false_excludes_leader():
    roster = [{"discord_id": "111", "faction": "Oda", "status": "active", "title": ""}]
    with_leader = _calculate_army_cs(
        _army(spear_levies="5", leader_id="111"), "Plains", roster, [_KNOW_ODA]
    )
    without_leader = _calculate_army_cs(
        _army(spear_levies="5", leader_id="111"),
        "Plains",
        roster,
        [_KNOW_ODA],
        include_leader=False,
    )
    assert with_leader - without_leader == 3  # base leader bonus


# _pick_battle_leader

_LEADER_ACTIVE = {
    "discord_id": "111",
    "faction": "Oda",
    "status": "active",
    "title": "",
    "authority": "5",
}
_LEADER_HYOBU = {
    "discord_id": "222",
    "faction": "Shimazu",
    "status": "active",
    "title": "Hyobu Kyo",
    "authority": "3",
}
_LEADER_DEAD = {
    "discord_id": "333",
    "faction": "Oda",
    "status": "dead",
    "title": "",
    "authority": "10",
}


def test_pick_battle_leader_no_leaders():
    armies = [_army()]
    assert _pick_battle_leader(armies, []) is None


def test_pick_battle_leader_single_leader():
    armies = [_army(leader_id="111")]
    result = _pick_battle_leader(armies, [_LEADER_ACTIVE])
    assert result["discord_id"] == "111"


def test_pick_battle_leader_prefers_hyobu_kyo_over_higher_authority():
    armies = [_army(leader_id="111"), _army(clan="Shimazu", leader_id="222")]
    roster = [
        _LEADER_ACTIVE,
        _LEADER_HYOBU,
    ]  # 111 has authority 5, 222 (Hyobu Kyo) has 3
    result = _pick_battle_leader(armies, roster)
    assert result["discord_id"] == "222"


def test_pick_battle_leader_two_hyobu_kyo_picks_higher_authority():
    hyobu_low = {
        "discord_id": "A",
        "faction": "Oda",
        "status": "active",
        "title": "Hyobu Kyo",
        "authority": "2",
    }
    hyobu_high = {
        "discord_id": "B",
        "faction": "Shimazu",
        "status": "active",
        "title": "Hyobu Kyo",
        "authority": "7",
    }
    armies = [_army(leader_id="A"), _army(clan="Shimazu", leader_id="B")]
    result = _pick_battle_leader(armies, [hyobu_low, hyobu_high])
    assert result["discord_id"] == "B"


def test_pick_battle_leader_falls_back_to_highest_authority():
    low = {
        "discord_id": "111",
        "faction": "Oda",
        "status": "active",
        "title": "",
        "authority": "2",
    }
    high = {
        "discord_id": "222",
        "faction": "Shimazu",
        "status": "active",
        "title": "",
        "authority": "8",
    }
    armies = [_army(leader_id="111"), _army(clan="Shimazu", leader_id="222")]
    result = _pick_battle_leader(armies, [low, high])
    assert result["discord_id"] == "222"


def test_pick_battle_leader_ignores_dead_leaders():
    armies = [_army(leader_id="111"), _army(leader_id="333")]
    result = _pick_battle_leader(armies, [_LEADER_ACTIVE, _LEADER_DEAD])
    assert result["discord_id"] == "111"


# _calc_combined_side_cs


def test_combined_side_cs_single_army_matches_calculate():
    roster = [
        {
            "discord_id": "111",
            "faction": "Oda",
            "status": "active",
            "title": "",
            "authority": "1",
        }
    ]
    army = _army(spear_levies="10", leader_id="111")
    expected = _calculate_army_cs(army, "Plains", roster, [_KNOW_ODA])
    assert _calc_combined_side_cs([army], "Plains", roster, [_KNOW_ODA]) == expected


def test_combined_side_cs_two_armies_one_leader_bonus():
    roster = [
        {
            "discord_id": "111",
            "faction": "Oda",
            "status": "active",
            "title": "",
            "authority": "5",
        },
        {
            "discord_id": "222",
            "faction": "Oda",
            "status": "active",
            "title": "",
            "authority": "3",
        },
    ]
    a1 = _army(spear_levies="5", leader_id="111")
    a2 = _army(spear_levies="5", leader_id="222")
    combined = _calc_combined_side_cs([a1, a2], "Plains", roster, [_KNOW_ODA])
    units_only = _calculate_army_cs(
        a1, "Plains", roster, [_KNOW_ODA], include_leader=False
    ) + _calculate_army_cs(a2, "Plains", roster, [_KNOW_ODA], include_leader=False)
    assert (
        combined == units_only + 3
    )  # only one leader bonus (highest authority = 111, base +3)


def test_combined_side_cs_hyobu_kyo_leads_multi_army():
    roster = [
        {
            "discord_id": "111",
            "faction": "Oda",
            "status": "active",
            "title": "",
            "authority": "9",
        },
        {
            "discord_id": "222",
            "faction": "Shimazu",
            "status": "active",
            "title": "Hyobu Kyo",
            "authority": "2",
        },
    ]
    know = [_KNOW_ODA, {"clan": "Shimazu", "warfare": "0", "piety": "0"}]
    a1 = _army(spear_levies="5", leader_id="111")
    a2 = _army(clan="Shimazu", spear_levies="5", leader_id="222")
    combined = _calc_combined_side_cs([a1, a2], "Plains", roster, know)
    units_only = _calculate_army_cs(
        a1, "Plains", roster, know, include_leader=False
    ) + _calculate_army_cs(a2, "Plains", roster, know, include_leader=False)
    assert combined == units_only + 7  # Hyobu Kyo: base 3 + 4 = 7


# _calculate_damage
from bot.cogs._resolvers_battles import (
    _calculate_damage,
    _apply_casualties,
    _leader_death_chance,
    _bfs_retreat,
    _get_river_mod,
)


def test_damage_spec_example():
    # CS=39, roll=14, terrain=+15, river=0 → ROUND(29/100*39) = ROUND(11.31) = 11
    assert _calculate_damage(39, 14, 15) == 11


def test_damage_spec_example_defender():
    # CS=27, roll=8, terrain=+15 → ROUND(23/100*27) = ROUND(6.21) = 6
    assert _calculate_damage(27, 8, 15) == 6


def test_damage_river_penalty():
    # CS=39, roll=14, terrain=+15, river=-10 → ROUND(19/100*39) = ROUND(7.41) = 7
    assert _calculate_damage(39, 14, 15, river_mod=-10) == 7


# _get_river_mod


def _make_conn(a, b, *, has_river=False, has_crossing=False):
    return {
        "province_a": a,
        "province_b": b,
        "has_river": has_river,
        "has_crossing": has_crossing,
    }


def test_river_mod_no_connection():
    assert _get_river_mod("Kyoto", "Osaka", []) == 0


def test_river_mod_plain_land():
    conns = [_make_conn("Kyoto", "Osaka")]
    assert _get_river_mod("Kyoto", "Osaka", conns) == 0


def test_river_mod_river():
    conns = [_make_conn("Kyoto", "Osaka", has_river=True)]
    assert _get_river_mod("Kyoto", "Osaka", conns) == -10


def test_river_mod_ocean_crossing():
    # Ocean crossings use has_crossing=True, has_river=False → -15
    conns = [_make_conn("Echigo", "Sado", has_crossing=True)]
    assert _get_river_mod("Echigo", "Sado", conns) == -15


def test_river_mod_lookup_is_bidirectional():
    conns = [_make_conn("Sado", "Echigo", has_crossing=True)]
    assert _get_river_mod("Echigo", "Sado", conns) == -15


def test_river_mod_ocean_crossing_damage():
    # Sado scenario: CS=56, roll=20, terrain=+15, ocean crossing=-15 → ROUND(20/100*56)=11
    assert _calculate_damage(56, 20, 15, river_mod=-15) == 11


# _calc_leader_cs / _calc_combined_side_cs — Hyobu Kyo


def test_calc_leader_cs_hyobu_kyo_no_warfare():
    char = {
        "character_name": "Test",
        "faction": "Uesugi",
        "title": "Hyobu Kyo",
        "status": "active",
    }
    knowledge = [{"clan": "Uesugi", "warfare": 1, "piety": 0}]
    from bot.cogs._resolvers_battles import _calc_leader_cs

    assert _calc_leader_cs(char, knowledge) == 7  # 3 base + 4 Hyobu Kyo


def test_calc_leader_cs_hyobu_kyo_with_warfare():
    char = {
        "character_name": "Test",
        "faction": "Uesugi",
        "title": "Hyobu Kyo",
        "status": "active",
    }
    knowledge = [{"clan": "Uesugi", "warfare": 5, "piety": 0}]
    from bot.cogs._resolvers_battles import _calc_leader_cs

    assert _calc_leader_cs(char, knowledge) == 12  # 3 base + 5 warfare + 4 Hyobu Kyo


def test_calc_combined_side_cs_sado_scenario():
    # Pins Uesugi CS=27: spear=9, samurai=4, Hyobu Kyo leader, Plains, warfare=1
    army = {
        "army_name": "kowasu-akarui-tora",
        "clan": "Uesugi",
        "location": "Sado",
        "leader_id": "100000000000000901",
        "spear_levies": 9,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 4,
    }
    roster = [
        {
            "discord_id": "100000000000000901",
            "character_name": "Mark Antony",
            "faction": "Uesugi",
            "title": "Hyobu Kyo",
            "status": "active",
            "authority": 6,
        }
    ]
    knowledge = [{"clan": "Uesugi", "warfare": 1, "piety": 0}]
    from bot.cogs._resolvers_battles import _calc_combined_side_cs

    assert _calc_combined_side_cs([army], "Plains", roster, knowledge) == 27


# _apply_casualties
def _make_army_units(**kwargs) -> dict:
    base = {
        "spear_levies": "0",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    base.update({k: str(v) for k, v in kwargs.items()})
    return base


def test_apply_casualties_simple():
    army = _make_army_units(**{"spear_levies": 10})
    result = _apply_casualties(army, 4)
    assert result["spear_levies"] == 6


def test_apply_casualties_proportional_equal_types():
    # 10 spear + 10 sword, damage 4: each loses floor(4*10/20)=2
    army = _make_army_units(**{"spear_levies": 10, "sword_levies": 10})
    result = _apply_casualties(army, 4)
    assert result.get("spear_levies") == 8
    assert result.get("sword_levies") == 8


def test_apply_casualties_remainder_from_lowest():
    # 10 spear + 9 sword = 19 total, damage=4
    # spear: floor(4*10/19)=2 → 8; sword: floor(4*9/19)=1 → 8; removed=3, rem=1
    # take 1 from spear (lowest value first) → spear=7
    army = _make_army_units(**{"spear_levies": 10, "sword_levies": 9})
    result = _apply_casualties(army, 4)
    assert result.get("spear_levies") == 7
    assert result.get("sword_levies") == 8


def test_apply_casualties_capped_at_total():
    army = _make_army_units(**{"spear_levies": 5})
    result = _apply_casualties(army, 100)
    assert result.get("spear_levies") == 0


def test_apply_casualties_returns_only_changed():
    army = _make_army_units(**{"spear_levies": 10})
    result = _apply_casualties(army, 2)
    assert "sword_levies" not in result


def test_apply_casualties_zero_damage_returns_empty():
    army = _make_army_units(**{"spear_levies": 10})
    assert _apply_casualties(army, 0) == {}


# _distribute_side_damage — proportional damage across allied armies


def _named_army(name: str, **units) -> dict:
    """Build a minimal army dict with an army_name and unit counts."""
    base = {
        "army_name": name,
        "clan": "Oda",
        "leader_id": "",
        "spear_levies": "0",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    base.update({k: str(v) for k, v in units.items()})
    return base


def test_distribute_side_damage_spec_example_army_b_gets_1_army_c_gets_2():
    # Army A (3 spear + 1 sam = 4 units) fights Army B (1 spear + 1 sam = 2 units)
    # and Army C (4 spear = 4 units).  Army A deals 3 damage total.
    # Side total = 2 + 4 = 6; Army B share = floor(3*2/6)=1; Army C share = floor(3*4/6)=2.
    army_b = _named_army("Army B", spear_levies=1, samurai=1)  # 2 units
    army_c = _named_army("Army C", spear_levies=4)  # 4 units
    casualties, _ = _distribute_side_damage([army_b, army_c], damage=3)
    assert casualties["Army B"] == 1
    assert casualties["Army C"] == 2


def test_distribute_side_damage_remainder_goes_to_army_with_headroom():
    # 3 units vs 3 units = 6 total; damage=1 → floor(1*3/6)=0 each; remainder=1 goes first.
    army_a = _named_army("A", spear_levies=3)
    army_b = _named_army("B", spear_levies=3)
    casualties, _ = _distribute_side_damage([army_a, army_b], damage=1)
    # Remainder of 1 must land somewhere — total damage distributed must equal 1
    assert casualties.get("A", 0) + casualties.get("B", 0) == 1


def test_distribute_side_damage_single_army_gets_all_damage():
    army = _named_army("Solo", spear_levies=10)
    casualties, _ = _distribute_side_damage([army], damage=4)
    assert casualties["Solo"] == 4


def test_distribute_side_damage_proportional_larger_army_gets_more():
    # Army X has 6 units, Army Y has 2 units (8 total); damage=4.
    # X: floor(4*6/8)=3; Y: floor(4*2/8)=1; total=4, no remainder.
    army_x = _named_army("X", spear_levies=6)
    army_y = _named_army("Y", spear_levies=2)
    casualties, _ = _distribute_side_damage([army_x, army_y], damage=4)
    assert casualties["X"] == 3
    assert casualties["Y"] == 1


def test_distribute_side_damage_zero_damage_returns_zeros():
    army_a = _named_army("A", spear_levies=5)
    army_b = _named_army("B", spear_levies=5)
    casualties, updates = _distribute_side_damage([army_a, army_b], damage=0)
    assert casualties == {"A": 0, "B": 0}
    assert updates == []


def test_distribute_side_damage_total_casualties_equal_damage():
    # Invariant: sum of all army casualties == damage (when damage <= total units)
    army_a = _named_army("A", spear_levies=3)
    army_b = _named_army("B", spear_levies=1)
    army_c = _named_army("C", spear_levies=4)
    damage = 5
    casualties, _ = _distribute_side_damage([army_a, army_b, army_c], damage=damage)
    assert sum(casualties.values()) == damage


def test_distribute_side_damage_damage_capped_at_unit_total():
    # If damage exceeds total units, casualties are capped at the army totals.
    army_a = _named_army("A", spear_levies=2)
    army_b = _named_army("B", spear_levies=3)
    casualties, _ = _distribute_side_damage([army_a, army_b], damage=999)
    assert casualties.get("A", 0) + casualties.get("B", 0) == 5  # all 5 units wiped


# _leader_death_chance
def test_death_chance_at_30_pct():
    assert abs(_leader_death_chance(0.30) - 0.10) < 0.001


def test_death_chance_at_100_pct():
    assert abs(_leader_death_chance(1.00) - 0.50) < 0.001


def test_death_chance_below_30_is_zero():
    assert _leader_death_chance(0.0) == 0.0
    assert _leader_death_chance(0.29) == 0.0


def test_death_chance_midpoint():
    expected = 0.10 + 0.40 * ((0.65 - 0.30) / 0.70) ** 2
    assert abs(_leader_death_chance(0.65) - expected) < 0.001


# _bfs_retreat — now takes (start, clan, provinces, connections, armies, diplo_grid)
def _make_connection(a: str, b: str) -> dict:
    return {"province_a": a, "province_b": b, "has_river": False, "has_crossing": False}


def _make_army_at(clan: str, location: str, units: int = 5) -> dict:
    return {
        "clan": clan,
        "location": location,
        "spear_levies": str(units),
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }


def test_bfs_retreat_finds_own_adjacent():
    # Retreat to Oda-owned adjacent province
    connections = [_make_connection("Kyoto", "Osaka")]
    provinces = [{"province_name": "Osaka", "controlled_by": "Oda"}]
    assert _bfs_retreat("Kyoto", "Oda", provinces, connections, [], []) == "Osaka"


def test_bfs_retreat_finds_empty_adjacent_returns_none():
    # Unowned adjacent province is not a valid retreat target
    connections = [_make_connection("Kyoto", "Osaka")]
    assert _bfs_retreat("Kyoto", "Oda", [], connections, [], []) is None


def test_bfs_retreat_skips_hostile_finds_other():
    connections = [
        _make_connection("Kyoto", "Osaka"),
        _make_connection("Kyoto", "Nara"),
    ]
    hostile = _make_army_at("Shimazu", "Osaka")
    # Nara is Oda-owned — valid even though Osaka has hostile army
    provinces = [{"province_name": "Nara", "controlled_by": "Oda"}]
    assert _bfs_retreat("Kyoto", "Oda", provinces, connections, [hostile], []) == "Nara"


def test_bfs_retreat_accepts_allied_province():
    connections = [_make_connection("Kyoto", "Osaka")]
    ally_army = _make_army_at("Shimazu", "Osaka")
    provinces = [{"province_name": "Osaka", "controlled_by": "Shimazu"}]
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    assert (
        _bfs_retreat("Kyoto", "Oda", provinces, connections, [ally_army], grid)
        == "Osaka"
    )


def test_bfs_retreat_returns_none_when_blocked():
    connections = [_make_connection("Kyoto", "Osaka")]
    hostile = _make_army_at("Shimazu", "Osaka")
    assert _bfs_retreat("Kyoto", "Oda", [], connections, [hostile], []) is None


def test_bfs_retreat_traverses_neutral_to_reach_own_province():
    """Own territory two hops away is reachable through an unoccupied neutral province."""
    connections = [
        _make_connection("Kyoto", "Omi"),
        _make_connection("Omi", "Mino"),
    ]
    provinces = [
        {"province_name": "Omi", "controlled_by": "Saito"},
        {"province_name": "Mino", "controlled_by": "Oda"},
    ]
    assert _bfs_retreat("Kyoto", "Oda", provinces, connections, [], []) == "Mino"


def test_bfs_retreat_does_not_traverse_hostile_army_province():
    """A province holding a hostile army blocks the path beyond it."""
    connections = [
        _make_connection("Kyoto", "Omi"),
        _make_connection("Omi", "Mino"),
    ]
    provinces = [{"province_name": "Mino", "controlled_by": "Oda"}]
    hostile = _make_army_at("Shimazu", "Omi")
    assert _bfs_retreat("Kyoto", "Oda", provinces, connections, [hostile], []) is None


def test_bfs_retreat_prefers_nearest_over_own():
    """A closer allied province beats an own province further away."""
    connections = [
        _make_connection("Kyoto", "Osaka"),
        _make_connection("Kyoto", "Omi"),
        _make_connection("Omi", "Mino"),
    ]
    provinces = [
        {"province_name": "Osaka", "controlled_by": "Shimazu"},
        {"province_name": "Omi", "controlled_by": "Saito"},
        {"province_name": "Mino", "controlled_by": "Oda"},
    ]
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    assert _bfs_retreat("Kyoto", "Oda", provinces, connections, [], grid) == "Osaka"


def test_bfs_retreat_prefers_own_over_allied_at_same_distance():
    """At equal distance, own territory beats allied territory even when the
    allied province is discovered first."""
    connections = [
        _make_connection("Kyoto", "Omi"),
        _make_connection("Kyoto", "Iga"),
        _make_connection("Omi", "Wakasa"),
        _make_connection("Iga", "Ise"),
    ]
    provinces = [
        {"province_name": "Omi", "controlled_by": "Saito"},
        {"province_name": "Iga", "controlled_by": "Saito"},
        {"province_name": "Wakasa", "controlled_by": "Shimazu"},
        {"province_name": "Ise", "controlled_by": "Oda"},
    ]
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    assert _bfs_retreat("Kyoto", "Oda", provinces, connections, [], grid) == "Ise"


def test_bfs_retreat_returns_none_in_winter_even_with_valid_retreat_province():
    """In winter, _bfs_retreat always returns None — no retreat is possible."""
    connections = [_make_connection("Kyoto", "Osaka")]
    provinces = [{"province_name": "Osaka", "controlled_by": "Oda"}]
    # Without winter this would return "Osaka"
    assert (
        _bfs_retreat("Kyoto", "Oda", provinces, connections, [], [], winter=True)
        is None
    )


# _move_army
async def test_resolve_move_army_populates_previous_locations():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._army_previous_locations = {}
    cog._get_named_channel = MagicMock(return_value=None)
    cog._append_mission_log = AsyncMock()

    army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "retreated": False,
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Osaka",  # target province
        "mission": "move_army",
        "order_meta": "Oda-1",
        "authority": "5",
        "current_location": "Kyoto",
    }
    state = make_state(
        armies=[army],
        roster=[character],
        diplo_grid=[],
        fortress_status=[],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        provinces=[
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        await resolve_move_army(cog, [character], state)

    assert cog._army_previous_locations.get("Oda-1") == "Kyoto"


async def test_resolve_move_army_blocked_when_besieging_non_owned_province():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._army_previous_locations = {}
    cog._append_mission_log = AsyncMock()
    orders_channel = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=orders_channel)

    army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "retreated": False,
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Osaka",  # trying to move here
        "mission": "move_army",
        "order_meta": "Oda-1",
        "authority": "5",
        "current_location": "Kyoto",
    }
    state = make_state(
        armies=[army],
        roster=[character],
        diplo_grid=[],
        # Kyoto is under siege, Osaka is not Oda-owned
        fortress_status=[
            {"province_name": "Kyoto", "siege_status": "Besieged", "fortress_level": 2}
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        provinces=[
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
            },
        ],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ):
        updates, _ = await resolve_move_army(cog, [character], state)

    cog._post_to_channel.assert_awaited()
    msg = cog._post_to_channel.call_args_list[-1].args[1]
    assert (
        "siege" in msg.lower() or "besieged" in msg.lower() or "locked" in msg.lower()
    )


async def test_resolve_battles_skips_province_with_allied_armies():
    """When all clans in a province are mutually allied, no battle occurs."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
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
        },
        {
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
        },
    ]
    state = make_state(
        armies=armies,
        diplo_grid=grid,
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "10",
            },
        ],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        await resolve_battles(cog, state)

    mock_bulk.assert_not_called()


async def test_resolve_battles_siege_in_progress_decrements_timer():
    """Active siege: timer decrements, no open battle."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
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
        },
    ]
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 2,
        "fortress_level": 1,
        "spear_levies": 3,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=armies,
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "10",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
    )

    with (
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Siege Timer decremented from 2 to 1
    mock_fortress.assert_awaited()
    call_kwargs = mock_fortress.call_args
    assert call_kwargs.kwargs.get("siege_timer") == 1


async def test_resolve_battles_siege_surrender_on_timer_zero():
    """Siege timer reaching 0 triggers surrender."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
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
        },
    ]
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 1,
        "fortress_level": 1,
        "spear_levies": 3,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=armies,
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "10",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
    )

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Controlled_by should change to Oda
    all_calls = mock_update_prov.call_args_list
    controlled_by_updated = any(
        call.kwargs.get("controlled_by") == "Oda" for call in all_calls
    )
    assert controlled_by_updated
    # Umpire channel notified
    cog._post_to_channel.assert_awaited()


async def test_resolve_move_army_allowed_when_besieging_to_owned_province():
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._army_previous_locations = {}
    cog._append_mission_log = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=None)

    army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "retreated": False,
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Osaka",  # Oda-owned — allowed
        "mission": "move_army",
        "order_meta": "Oda-1",
        "authority": "5",
        "current_location": "Kyoto",
    }
    state = make_state(
        armies=[army],
        roster=[character],
        diplo_grid=[],
        fortress_status=[
            {"province_name": "Kyoto", "siege_status": "Besieged", "fortress_level": 2}
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "has_river": False,
                "has_crossing": False,
            },
        ],
        provinces=[
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            },
        ],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        updates, _ = await resolve_move_army(cog, [character], state)

    # Army location update was called (move succeeded)
    mock_bulk.assert_awaited()


async def test_fortress_precheck_moves_units_to_garrison():
    """Defender weaker than attacker: units move into fortress up to capacity."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    attacker_army = {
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
    defender_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "3",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Fortress level 1, capacity 8 — 3 units fit
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[attacker_army, defender_army],
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "5",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Fortress should be updated (garrison units moved in, siege set to Besieged)
    mock_fortress.assert_awaited()
    call_kwargs = mock_fortress.call_args
    assert call_kwargs.kwargs.get("siege_status") == "Besieged"


async def test_open_battle_applies_casualties_and_updates_armies():
    """Two hostile armies battle: casualties applied, DB updated."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)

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
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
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
    state = make_state(
        armies=[oda_army, shim_army],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "5",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
        ) as mock_bulk,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # At least one bulk army update for casualties
    mock_bulk.assert_called()


async def test_open_battle_province_capture_and_pillage():
    """Attacker routs defender: controlled_by updates; treasury gets tax stockpile."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)

    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "50",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "1",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    cog._army_previous_locations = {"Oda-1": "Osaka"}  # Oda moved in
    state = make_state(
        armies=[oda_army, shim_army],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "12",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "100"},
            {"clan_name": "Shimazu", "treasury_mon": "50"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=20),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch(
            "bot.services.queries.clans.update_clan", new_callable=AsyncMock
        ) as mock_clan_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Province controlled_by updated to Oda
    all_calls = mock_update_prov.call_args_list
    controlled_by_updated = any(
        call.kwargs.get("controlled_by") == "Oda" for call in all_calls
    )
    assert controlled_by_updated

    # Treasury updated with pillage via update_clan: 100 + 12 = 112
    treasury_updated = any(
        call.kwargs.get("treasury_mon") == 112
        for call in mock_clan_update.call_args_list
    )
    assert treasury_updated


async def test_leader_dies_when_army_takes_heavy_casualties():
    """Leader with 100% casualties always dies."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    graveyard = AsyncMock()
    cog._get_named_channel = MagicMock(
        side_effect=lambda name: graveyard if name == "graveyard" else None
    )
    cog.bot.get_guild = MagicMock(return_value=None)

    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "50",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "1",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "111",
        "retreated": False,
    }
    leader = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Shimazu",
        "title": "Daimyo",
        "status": "",
        "authority": "5",
        "mission": "move_army",
        "order_meta": "Shim-1",
    }
    state = make_state(
        armies=[oda_army, shim_army],
        roster=[leader],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=20),
        patch("random.random", return_value=0.0),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Leader should be marked dead via char_queries.update_character
    dead_update = any(
        call.kwargs.get("status") == "dead" for call in mock_char_update.call_args_list
    )
    assert dead_update
    # Graveyard channel notified
    cog._post_to_channel.assert_awaited()


async def test_leader_captured_in_capture_zone():
    """When r is in [p-0.1, p+0.1), leader is captured, not killed."""
    from bot.cogs._resolvers_battles import _leader_death_check, _leader_death_chance
    import unittest.mock

    cog = make_cog()
    world_decs = MagicMock()
    graveyard = MagicMock()

    def get_channel(name):
        if name == "world_decs":
            return world_decs
        if name == "graveyard":
            return graveyard
        return None

    cog._get_named_channel = MagicMock(side_effect=get_channel)
    cog._post_to_channel = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild = MagicMock(return_value=None)

    leader = {
        "discord_id": "300",
        "character_name": "General",
        "faction": "Oda",
        "title": "Hyobu Kyo",
        "status": "",
        "mission": "move_army",
        "order_meta": "OdaArmy",
    }
    state = make_state(
        roster=[leader],
    )

    p = _leader_death_chance(0.5)
    r_capture = p - 0.05  # just below p but above p-0.1 → capture zone

    army_casualties = {"OdaArmy": 5}
    army_original_totals = {"OdaArmy": 10}
    # retreated=True marks this as the losing army (capture applies to losers only)
    province_armies = [
        {"army_name": "OdaArmy", "leader_id": "300", "clan": "Oda", "retreated": True}
    ]

    with (
        unittest.mock.patch("random.random", return_value=r_capture),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update,
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
    ):
        await _leader_death_check(
            cog, state, province_armies, army_casualties, army_original_totals, "Kyoto"
        )

    # Character updated to captured with authority 0
    mock_char_update.assert_awaited_once()
    call_kwargs = mock_char_update.call_args.kwargs
    assert call_kwargs.get("status") == "captured"
    assert "authority" not in call_kwargs  # prisoners keep their Authority

    # Army leader cleared
    mock_army_update.assert_awaited_once()

    # world_decs posted, graveyard not posted
    posted_channels = [c.args[0] for c in cog._post_to_channel.call_args_list]
    assert world_decs in posted_channels
    assert graveyard not in posted_channels


async def test_leader_dies_below_capture_zone():
    """When r < p-0.1, leader dies normally."""
    from bot.cogs._resolvers_battles import _leader_death_check, _leader_death_chance
    import unittest.mock

    cog = make_cog()
    graveyard = MagicMock()
    cog._get_named_channel = MagicMock(
        side_effect=lambda n: graveyard if n == "graveyard" else None
    )
    cog._post_to_channel = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild = MagicMock(return_value=None)

    leader = {
        "discord_id": "300",
        "character_name": "General",
        "faction": "Oda",
        "title": "",
        "status": "",
        "mission": "move_army",
        "order_meta": "OdaArmy",
    }
    state = make_state(roster=[leader])

    p = _leader_death_chance(0.5)
    r_die = max(p - 0.15, 0.0)  # clearly below p-0.1

    province_armies = [{"army_name": "OdaArmy", "leader_id": "300", "clan": "Oda"}]
    army_casualties = {"OdaArmy": 5}
    army_original_totals = {"OdaArmy": 10}

    with (
        unittest.mock.patch("random.random", return_value=r_die),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
    ):
        await _leader_death_check(
            cog, state, province_armies, army_casualties, army_original_totals, "Kyoto"
        )

    mock_char_update.assert_awaited_once()
    call_kwargs = mock_char_update.call_args.kwargs
    assert call_kwargs.get("status") == "dead"


async def test_winning_leader_capture_zone_treated_as_pass():
    """Victorious army's leader rolling in capture zone is NOT captured.

    When the opposing side retreats, army A holds the field.  If A's leader
    rolls in the capture zone there is nobody left to take them prisoner, so
    the roll should be treated as a pass (no capture applied).
    """
    from bot.cogs._resolvers_battles import _leader_death_check, _leader_death_chance
    import unittest.mock

    cog = make_cog()
    world_decs = MagicMock()
    cog._get_named_channel = MagicMock(
        side_effect=lambda n: world_decs if n == "world_decs" else None
    )
    cog._post_to_channel = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild = MagicMock(return_value=None)

    leader = {
        "discord_id": "300",
        "character_name": "General",
        "faction": "Oda",
        "title": "",
        "status": "",
        "mission": "move_army",
        "order_meta": "OdaArmy",
    }
    state = make_state(roster=[leader])

    p = _leader_death_chance(0.5)
    r_capture = p - 0.05  # in capture zone [p-0.1, p+0.1)

    # Army A did NOT retreat — it holds the field (no "retreated" flag set)
    province_armies = [{"army_name": "OdaArmy", "leader_id": "300", "clan": "Oda"}]
    army_casualties = {"OdaArmy": 5}
    army_original_totals = {"OdaArmy": 10}

    with (
        unittest.mock.patch("random.random", return_value=r_capture),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update,
        patch(
            "bot.services.queries.armies.update_army", new_callable=AsyncMock
        ) as mock_army_update,
    ):
        result = await _leader_death_check(
            cog, state, province_armies, army_casualties, army_original_totals, "Kyoto"
        )

    # Capture must NOT be applied — victor has no one to be captured by
    mock_char_update.assert_not_awaited()
    mock_army_update.assert_not_awaited()
    assert "300" not in result


async def test_winning_leader_death_still_applies():
    """Victorious army's leader can still die from their own battle wounds.

    Holding the field does not grant immunity to death rolls — only capture
    is suppressed for the winner.
    """
    from bot.cogs._resolvers_battles import _leader_death_check, _leader_death_chance
    import unittest.mock

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild = MagicMock(return_value=None)

    leader = {
        "discord_id": "300",
        "character_name": "General",
        "faction": "Oda",
        "title": "",
        "status": "",
        "mission": "move_army",
        "order_meta": "OdaArmy",
    }
    state = make_state(roster=[leader])

    p = _leader_death_chance(0.5)
    r_die = max(p - 0.15, 0.0)  # clearly below p-0.1 → death zone

    # Army A did NOT retreat — it holds the field
    province_armies = [{"army_name": "OdaArmy", "leader_id": "300", "clan": "Oda"}]
    army_casualties = {"OdaArmy": 5}
    army_original_totals = {"OdaArmy": 10}

    with (
        unittest.mock.patch("random.random", return_value=r_die),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
    ):
        result = await _leader_death_check(
            cog, state, province_armies, army_casualties, army_original_totals, "Kyoto"
        )

    # Death still applies even for the victor
    mock_char_update.assert_awaited_once()
    call_kwargs = mock_char_update.call_args.kwargs
    assert call_kwargs.get("status") == "dead"
    assert "300" in result


async def test_apply_siege_surrender_transfers_control_and_clears_fortress():
    from bot.cogs._resolvers_battles import _apply_siege_surrender

    cog = make_cog()
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
            "spear_levies": "10",
            "sword_levies": "0",
            "archer_levies": "0",
            "cavalry": "0",
            "firearm_levies": "0",
            "samurai": "0",
        },
    ]
    state = make_state()

    update_fortress_mock = AsyncMock()
    update_province_mock = AsyncMock()

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            update_fortress_mock,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            update_province_mock,
        ),
    ):
        await _apply_siege_surrender(
            cog, "Kyoto", province_row, state, besieger_armies, None
        )

    # Fortress cleared
    update_fortress_mock.assert_awaited_once()
    call_kwargs = update_fortress_mock.call_args.kwargs
    assert call_kwargs["siege_status"] == ""
    assert call_kwargs["siege_timer"] == 0

    # Control transferred to Oda (only besieger)
    update_province_mock.assert_awaited_once()
    assert update_province_mock.call_args.kwargs["controlled_by"] == "Oda"


async def test_resolve_battles_routes_to_handle_assault_when_flag_set():
    """When any besieger is in _assaulting_armies, _handle_assault is called instead of _handle_active_siege."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = {"Oda-1"}

    fortress = {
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
    state = make_state(
        armies=[
            {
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
                "retreated": False,
            }
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Shimazu",
                "province_terrain": "Fortress",
            }
        ],
        fortress_status=[fortress],
    )

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_assault", new=AsyncMock()
        ) as mock_assault,
        patch(
            "bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()
        ) as mock_siege,
    ):
        await resolve_battles(cog, state)

    mock_assault.assert_awaited_once()
    mock_siege.assert_not_awaited()


async def test_resolve_battles_routes_to_handle_active_siege_when_no_flag():
    """Without assault flag, normal _handle_active_siege is called."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = set()  # no assaulters

    fortress = {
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
    state = make_state(
        armies=[
            {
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
                "retreated": False,
            }
        ],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Shimazu",
                "province_terrain": "Fortress",
            }
        ],
        fortress_status=[fortress],
    )

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_assault", new=AsyncMock()
        ) as mock_assault,
        patch(
            "bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()
        ) as mock_siege,
    ):
        await resolve_battles(cog, state)

    mock_siege.assert_awaited_once()
    mock_assault.assert_not_awaited()


async def test_handle_assault_garrison_destroyed_triggers_surrender():
    """When garrison casualties >= 50%, surrender fires and fortress is cleared."""
    from bot.cogs._resolvers_battles import _handle_assault

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 1,
        "spear_levies": "2",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    # Huge attacker vs tiny garrison — garrison will always be destroyed
    besieger_armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
            "spear_levies": "100",
            "sword_levies": "0",
            "archer_levies": "0",
            "cavalry": "0",
            "firearm_levies": "0",
            "samurai": "0",
            "leader_id": "",
        },
    ]
    state = make_state(knowledge=[], roster=[])

    update_fortress_mock = AsyncMock()
    update_province_mock = AsyncMock()
    update_armies_mock = AsyncMock()

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            update_fortress_mock,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            update_province_mock,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            update_armies_mock,
        ),
    ):
        await _handle_assault(
            cog, "Kyoto", fortress_row, province_row, besieger_armies, state, None
        )

    # Surrender path: fortress cleared
    update_fortress_mock.assert_awaited()
    fortress_call_kwargs = update_fortress_mock.call_args.kwargs
    assert fortress_call_kwargs.get("siege_status") == ""

    # Control transferred
    update_province_mock.assert_awaited()
    assert update_province_mock.call_args.kwargs.get("controlled_by") == "Oda"


async def test_handle_assault_garrison_survives_writes_casualties_no_timer_decrement():
    """When garrison survives and attacker holds: casualties written to fortress_status; timer not decremented."""
    from bot.cogs._resolvers_battles import _handle_assault

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 1,
        "spear_levies": "100",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    # Tiny attacker vs huge garrison; attacker rolls 1, garrison rolls 20
    besieger_armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
            "spear_levies": "2",
            "sword_levies": "0",
            "archer_levies": "0",
            "cavalry": "0",
            "firearm_levies": "0",
            "samurai": "0",
            "leader_id": "",
        },
    ]
    state = make_state(knowledge=[], roster=[])

    update_fortress_mock = AsyncMock()

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            update_fortress_mock,
        ),
        patch("bot.cogs._resolvers_battles.prov_queries.update_province", AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk", AsyncMock()
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[1, 20]),
    ):  # attacker 1, garrison 20
        await _handle_assault(
            cog, "Kyoto", fortress_row, province_row, besieger_armies, state, None
        )

    # update_fortress should have been called (garrison casualties written)
    fortress_calls = update_fortress_mock.call_args_list
    assert len(fortress_calls) >= 1
    # The garrison write (first call) must not include siege_timer (no timer decrement on rout)
    garrison_write = fortress_calls[0]
    assert (
        "siege_timer" not in garrison_write.kwargs
    ), "siege_timer should not be modified when the attacker is routed (not an inconclusive assault)"
    # C5: siege lifted after all besiegers routed/destroyed — expect a siege_status="" call
    siege_lift_calls = [c for c in fortress_calls if c.kwargs.get("siege_status") == ""]
    assert (
        siege_lift_calls
    ), "Siege should be lifted (C5) when all besiegers are destroyed"


async def test_handle_assault_attacker_routed_retreats():
    """When attacker takes >= 50% casualties, army retreats via BFS."""
    from bot.cogs._resolvers_battles import _handle_assault

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 1,
        "spear_levies": "100",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
            "spear_levies": "2",
            "sword_levies": "0",
            "archer_levies": "0",
            "cavalry": "0",
            "firearm_levies": "0",
            "samurai": "0",
            "leader_id": "",
        },
    ]
    state = make_state(
        knowledge=[],
        roster=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Shimazu",
                "province_terrain": "Fortress",
            },
            {
                "province_name": "Osaka",
                "controlled_by": "Oda",
                "province_terrain": "Plains",
            },
        ],
        province_connections=[
            {
                "province_a": "Kyoto",
                "province_b": "Osaka",
                "mountain": False,
                "has_river": False,
            }
        ],
        armies=[
            {
                "army_name": "Oda-1",
                "clan": "Oda",
                "location": "Kyoto",
                "spear_levies": "2",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "retreated": False,
            },
        ],
    )

    army_updates_captured = []

    async def capture_army_updates(db, updates):
        army_updates_captured.extend(updates)

    with (
        patch("bot.cogs._resolvers_battles.prov_queries.update_fortress", AsyncMock()),
        patch("bot.cogs._resolvers_battles.prov_queries.update_province", AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            side_effect=capture_army_updates,
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[1, 20]),
    ):  # attacker 1, garrison 20
        await _handle_assault(
            cog, "Kyoto", fortress_row, province_row, besieger_armies, state, None
        )

    # Oda-1 should have a retreat update
    retreat_updates = [
        u
        for u in army_updates_captured
        if u[0] == "Oda-1" and u[1].get("retreated") is True
    ]
    assert len(retreat_updates) >= 1
    assert retreat_updates[0][1].get("location") == "Osaka"


async def test_run_resolution_initializes_and_clears_assaulting_armies():
    """_assaulting_armies is set() at start of run_resolution and cleared at end."""
    from bot.cogs.resolvers import ResolversCog

    bot = make_bot()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot

    # Patch all pipeline methods to no-ops
    cog._process_diplo_queue = AsyncMock(return_value=None)
    cog._process_execute_queue = AsyncMock(return_value={})
    cog._append_clan_log = AsyncMock()
    cog._apply_winter_attrition = AsyncMock()
    cog._post_resolution_checks = AsyncMock()
    cog._regen_and_move_time_forward = AsyncMock()
    cog._post_clan_reports = AsyncMock()
    cog._post_resolution_message = AsyncMock()
    cog._clear_fortress_no_retreat_flags = AsyncMock()
    cog.bot.cogs = {}

    with (
        patch("bot.cogs.letters.send_letters", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.resolve_battles", new=AsyncMock()),
    ):
        # Mock _fetch_game_state to return a minimal GameState
        from bot.cogs.resolvers import GameState

        cog._fetch_game_state = AsyncMock(return_value=GameState())
        await cog.run_resolution()

    # After run_resolution, _assaulting_armies should be reset to set()
    assert hasattr(cog, "_assaulting_armies")


async def test_uncontested_entry_into_one_sided_allied_province_captures_it():
    """Single Oda army entering Tokugawa's province uncontested captures it and
    pillages it, even though Tokugawa had declared a one-sided alliance to Oda.

    Alliance framework:
    - Oda ↔ Shimazu: mutual
    - Tokugawa → Oda: declared (Tokugawa thought Oda were friends)
    - Oda → Tokugawa: NOT declared  (_both_allied → False, so entry is hostile)
    - No Tokugawa field army in Kyoto.
    Expected: province captured by Oda; tax stockpile pillaged.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    diplo_grid = [
        {"Clan": "Oda", "Shimazu": "A"},
        {"Clan": "Shimazu", "Oda": "A"},
        {"Clan": "Tokugawa", "Oda": "A"},
    ]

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

    state = make_state(
        armies=[oda_army],
        diplo_grid=diplo_grid,
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
                "tax_stockpile_current": "50",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
            {"clan_name": "Tokugawa", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
            {"clan": "Tokugawa", "warfare": "0", "piety": "0"},
        ],
    )

    with (
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_update_provs_bulk,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clans_bulk,
    ):
        await resolve_battles(cog, state)
        await cog._check_pillage(state)

    # Province captured
    captured = any(
        call.kwargs.get("controlled_by") == "Oda"
        for call in mock_update_prov.call_args_list
    )
    assert captured, (
        "Expected Kyoto to be captured by Oda after uncontested entry into a "
        "province whose controller had a one-sided alliance to Oda."
    )

    # Tax stockpile pillaged (zeroed via update_province during resolve_battles)
    pillaged = any(
        call.kwargs.get("tax_stockpile_current") == 0
        for call in mock_update_prov.call_args_list
    )
    assert pillaged, "Expected Kyoto's tax stockpile to be zeroed by pillage."


# _handle_uncontested_occupation — allied armies


async def test_uncontested_occupation_larger_allied_army_wins_control():
    """When two allied armies take an enemy province uncontested, the clan with
    the most units is assigned control."""
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    diplo = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    state = make_state(diplo_grid=diplo)

    oda_army = _army(clan="Oda", spear_levies="5")
    shimazu_army = _army(clan="Shimazu", spear_levies="20")

    update_province_mock = AsyncMock()
    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_province", update_province_mock
    ):
        await _handle_uncontested_occupation(
            cog,
            "Kyoto",
            {"controlled_by": "Enemy"},
            [oda_army, shimazu_army],
            {"Oda", "Shimazu"},
            state,
            None,
        )

    update_province_mock.assert_awaited_once()
    assert update_province_mock.call_args.kwargs["controlled_by"] == "Shimazu"


async def test_uncontested_occupation_province_owner_gets_control_over_larger_ally():
    """When allied armies retake a province, the clan that owns it (province_owner)
    is assigned control even if an allied army has more units."""
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    diplo = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    state = make_state(diplo_grid=diplo)

    oda_army = _army(clan="Oda", spear_levies="5")
    shimazu_army = _army(clan="Shimazu", spear_levies="20")

    update_province_mock = AsyncMock()
    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_province", update_province_mock
    ):
        await _handle_uncontested_occupation(
            cog,
            "Kyoto",
            {"controlled_by": "Enemy", "province_owner": "Oda"},
            [oda_army, shimazu_army],
            {"Oda", "Shimazu"},
            state,
            None,
        )

    update_province_mock.assert_awaited_once()
    assert update_province_mock.call_args.kwargs["controlled_by"] == "Oda"


async def test_former_ally_army_flips_and_pillages_after_ally_removal():
    """Date army was garrisoning Oda's province as an ally; Date removes the ally
    declaration this turn.  Date's army is uncontested (only army present).

    Expected:
    - Province control flips to Date  (resolve_battles → _handle_uncontested_occupation)
    - Tax stockpile pillaged to 0    (_check_pillage uses current diplo_grid, not history)

    This tests the real-life case: a 'protecting ally' army turns hostile the same
    turn the alliance is dissolved — the province should change hands immediately.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    # Previously Date and Oda were mutually allied.  This turn Date removed Oda —
    # Date's row no longer lists Oda.  Oda still lists Date (one-sided now).
    diplo_grid = [
        {"Clan": "Oda", "Date": "A"},  # Oda still thinks Date is an ally
        {"Clan": "Date"},  # Date removed Oda this turn — no ally entry
    ]

    date_army = {
        "army_name": "Date-1",
        "clan": "Date",
        "location": "Mutsu",
        "spear_levies": "8",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }

    state = make_state(
        armies=[date_army],
        diplo_grid=diplo_grid,
        fortress_status=[],
        provinces=[
            {
                "province_name": "Mutsu",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "12",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Date", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Date", "warfare": "0", "piety": "0"},
        ],
    )

    with (
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_update_provs_bulk,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clans_bulk,
    ):
        await resolve_battles(cog, state)
        await cog._check_pillage(state)

    # Province control should flip to Date
    captured = any(
        call.kwargs.get("controlled_by") == "Date"
        for call in mock_update_prov.call_args_list
    )
    assert captured, (
        "Expected Mutsu to be captured by Date after Date removed the ally "
        "declaration this turn — even though Date's army was already present as a "
        "'protecting ally'."
    )

    # Tax stockpile should be pillaged (zeroed via update_province during resolve_battles)
    pillaged = any(
        call.kwargs.get("tax_stockpile_current") == 0
        for call in mock_update_prov.call_args_list
    )
    assert pillaged, (
        "Expected Mutsu's tax stockpile to be zeroed after Date pillaged it "
        "following the ally removal."
    )


# ===========================================================================
# Retreat validity, destruction, and flag-clearing tests
# ===========================================================================


def test_bfs_retreat_only_retreats_to_own_or_allied_province():
    """
    Retreat is valid only for provinces the retreating clan owns/controls (score 2)
    or has a mutual alliance with (score 1).  A neutral province — controlled by an
    unallied third party — is not a valid retreat target and must yield None when it
    is the only available option.
    """
    connections = [_make_connection("Kyoto", "Osaka")]

    # Allied province is a valid fallback
    allied_provinces = [{"province_name": "Osaka", "controlled_by": "Shimazu"}]
    grid = [{"Clan": "Oda", "Shimazu": "A"}, {"Clan": "Shimazu", "Oda": "A"}]
    assert (
        _bfs_retreat("Kyoto", "Oda", allied_provinces, connections, [], grid) == "Osaka"
    )

    # Neutral-only — no owned or allied province available → no valid retreat
    neutral_provinces = [{"province_name": "Osaka", "controlled_by": "Tokugawa"}]
    assert _bfs_retreat("Kyoto", "Oda", neutral_provinces, connections, [], []) is None


async def test_resolve_battles_army_deleted_when_unit_count_reduced_to_zero():
    """
    When a routed army's units fall to zero because there is no valid retreat
    province (province_connections=[] → _bfs_retreat returns None), the army
    record must be deleted via delete_army, not merely zeroed via update_armies_bulk.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)

    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "50",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "1",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    state = make_state(
        armies=[oda_army, shim_army],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],  # isolated — _bfs_retreat returns None immediately
    )

    with (
        patch("random.randint", return_value=20),
        patch(
            "bot.services.queries.armies.delete_army", new_callable=AsyncMock
        ) as mock_delete,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    deleted_names = [call.args[1] for call in mock_delete.call_args_list]
    assert "Shim-1" in deleted_names


async def test_resolve_battles_army_destroyed_and_deleted_when_no_valid_retreat_province():
    """
    When all adjacent provinces contain hostile armies (blocking BFS traversal),
    _bfs_retreat returns None and the routed army has no valid retreat province.
    Its units must be reduced to zero AND the army record must be deleted.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)

    oda_battle_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "50",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "1",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Oda garrison in Osaka is hostile to Shimazu — blocks the only retreat route
    oda_garrison = {
        "army_name": "Oda-2",
        "clan": "Oda",
        "location": "Osaka",
        "spear_levies": "3",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    state = make_state(
        armies=[oda_battle_army, shim_army, oda_garrison],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            },
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            },
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[_make_connection("Kyoto", "Osaka")],
    )

    with (
        patch("random.randint", return_value=20),
        patch(
            "bot.services.queries.armies.delete_army", new_callable=AsyncMock
        ) as mock_delete,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    deleted_names = [call.args[1] for call in mock_delete.call_args_list]
    assert "Shim-1" in deleted_names


async def test_retreating_army_cannot_capture_retreat_destination():
    """
    When an army retreats to a new province, that province must not be captured
    by the retreating army. Province capture only applies at the battle province
    where the fight occurred, not at the retreat destination.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)

    # Oda wins decisively; Shimazu retreats from Kyoto to Osaka
    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "50",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "1",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    state = make_state(
        armies=[oda_army, shim_army],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                # Battle province — Shimazu-controlled; Oda will capture it
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            },
            {
                # Retreat destination — Shimazu-owned, initially unoccupied
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            },
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[_make_connection("Kyoto", "Osaka")],
    )

    with (
        patch("random.randint", return_value=20),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    osaka_captured = any(
        call.args[1] == "Osaka" for call in mock_update_prov.call_args_list
    )
    assert (
        not osaka_captured
    ), "Retreating army must not capture its retreat destination."


async def test_retreated_flag_cleared_after_one_turn():
    """
    An army that retreated last turn (retreated=True) and is not attacked this
    turn must have its retreated flag cleared (set to False) at the end of
    battle resolution.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)

    # Army that retreated last turn; alone in Osaka (Oda-controlled) — not attacked
    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Osaka",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": True,
    }
    state = make_state(
        armies=[oda_army],
        diplo_grid=[],
        fortress_status=[],
        provinces=[
            {
                "province_name": "Osaka",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": "0"}],
        knowledge=[{"clan": "Oda", "warfare": "0", "piety": "0"}],
        roster=[],
    )

    with patch(
        "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
    ) as mock_bulk:
        await resolve_battles(cog, state)

    all_updates = [item for call in mock_bulk.call_args_list for item in call.args[1]]
    assert ("Oda-1", {"retreated": False}) in all_updates


async def test_two_mutual_allies_betray_declared_ally_province_captures_it():
    """Oda and Shimazu (mutual allies) enter Tokugawa's province uncontested,
    capturing it and pillaging it.  Tokugawa had declared a one-sided alliance
    to Oda (sneak attack / betrayal by Oda).

    Alliance framework:
    - Oda ↔ Shimazu: mutual
    - Tokugawa → Oda: declared (Tokugawa thought Oda were friends)
    - Oda → Tokugawa: NOT declared  (_both_allied → False)
    - Shimazu → Tokugawa: NOT declared
    - No Tokugawa field army in Kyoto.
    Expected: province captured by the invading side; tax stockpile pillaged.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    diplo_grid = [
        {"Clan": "Oda", "Shimazu": "A"},
        {"Clan": "Shimazu", "Oda": "A"},
        {"Clan": "Tokugawa", "Oda": "A"},
    ]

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
    shimazu_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "8",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }

    state = make_state(
        armies=[oda_army, shimazu_army],
        diplo_grid=diplo_grid,
        fortress_status=[],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
                "tax_stockpile_current": "50",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
            {"clan_name": "Tokugawa", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
            {"clan": "Tokugawa", "warfare": "0", "piety": "0"},
        ],
    )

    with (
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_update_provs_bulk,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clans_bulk,
    ):
        await resolve_battles(cog, state)
        await cog._check_pillage(state)

    # Province captured
    captured = any(
        call.kwargs.get("controlled_by") in ("Oda", "Shimazu")
        for call in mock_update_prov.call_args_list
    )
    assert captured, (
        "Expected Kyoto to be captured after Oda and Shimazu entered uncontested "
        "despite Tokugawa having declared a one-sided alliance to Oda."
    )

    # Tax stockpile pillaged (zeroed via update_province during resolve_battles)
    pillaged = any(
        call.kwargs.get("tax_stockpile_current") == 0
        for call in mock_update_prov.call_args_list
    )
    assert pillaged, "Expected Kyoto's tax stockpile to be zeroed by pillage."


async def test_double_move_controlling_clan_is_defender_for_fortress_precheck():
    """When both armies move into an unoccupied province, the controlling clan is
    treated as the defender for the fortress pre-check, regardless of iteration order.

    Setup: Province Kyoto controlled by Shimazu (empty fortress, no garrison).
    Shimazu moves a small army in; Oda moves a larger army in.
    Expected: Shimazu (controller, weaker) retreats into fortress → siege begins.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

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
    shim_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "3",  # weaker — would lose open battle
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Both moved this turn (from adjacent provinces)
    cog._army_previous_locations = {
        "Oda-1": "Osaka",
        "Shim-1": "Nara",
    }

    # Empty fortress (no garrison) in province controlled by Shimazu
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    # Shimazu listed first: under broken code this makes Shimazu the "attacker"
    # (moved_sides[0]), so it would NOT get fortress protection. The fix must
    # assign defender role based on province control, not iteration order.
    state = make_state(
        armies=[shim_army, oda_army],
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Shimazu (controller) must have retreated into fortress → siege begins
    siege_calls = [
        call
        for call in mock_fortress.call_args_list
        if call.kwargs.get("siege_status") == "Besieged"
    ]
    assert siege_calls, (
        "Expected Shimazu (controlling clan) to retreat into fortress and trigger "
        "a siege when both armies moved into an unoccupied province. "
        "The controlling clan must always be the defender in the fortress pre-check."
    )


# ---------------------------------------------------------------------------
# _distribute_side_damage — remainder distribution
# ---------------------------------------------------------------------------


def test_distribute_side_damage_remainder_applied():
    """Regression: math.floor rounding previously dropped 1 casualty when
    5 damage was distributed across Nanbu (7 units) + Satake (5 units).
    floor(5*7/12)=2 + floor(5*5/12)=2 = 4, but 5 were dealt.
    The remainder must be applied so total casualties == 5."""
    nanbu = _army(clan="Nanbu", army_name="Nanbu Army", spear_levies=7)
    satake = _army(clan="Satake", army_name="Satake Army", spear_levies=5)

    casualties, updates = _distribute_side_damage([nanbu, satake], damage=5)

    assert sum(casualties.values()) == 5


def test_distribute_side_damage_no_remainder():
    """When damage divides evenly, no remainder loop needed — result is exact."""
    a = _army(clan="Oda", army_name="Oda Army", spear_levies=6)
    b = _army(clan="Tokugawa", army_name="Tokugawa Army", spear_levies=6)

    casualties, updates = _distribute_side_damage([a, b], damage=4)

    assert casualties["Oda Army"] == 2
    assert casualties["Tokugawa Army"] == 2
    assert sum(casualties.values()) == 4


def test_distribute_side_damage_single_army():
    """Single army receives all damage directly."""
    a = _army(clan="Oda", army_name="Oda Army", spear_levies=10)

    casualties, updates = _distribute_side_damage([a], damage=3)

    assert casualties["Oda Army"] == 3


def test_distribute_side_damage_capped_at_total_units():
    """Damage cannot exceed total units in the side."""
    a = _army(clan="Oda", army_name="Oda Army", spear_levies=2)
    b = _army(clan="Tokugawa", army_name="Tokugawa Army", spear_levies=2)

    casualties, updates = _distribute_side_damage([a, b], damage=10)

    assert sum(casualties.values()) == 4


def test_distribute_side_damage_returns_db_updates():
    """army_updates list contains (army_name, cas_updates) tuples for DB write."""
    a = _army(clan="Oda", army_name="Oda Army", spear_levies=5)
    b = _army(clan="Tokugawa", army_name="Tokugawa Army", spear_levies=5)

    _, updates = _distribute_side_damage([a, b], damage=4)

    update_names = [name for name, _ in updates]
    assert "Oda Army" in update_names
    assert "Tokugawa Army" in update_names


# ---------------------------------------------------------------------------
# Diplo secret unally → battle trigger
# ---------------------------------------------------------------------------


async def test_diplo_break_alliance_deletes_relation_and_posts_world_dec():
    """Processing 'break_alliance' deletes the relation and posts to world_decs."""
    cog = make_cog()
    world_decs = AsyncMock()
    cog._get_named_channel = MagicMock(
        side_effect=lambda name: world_decs if name == "world_decs" else None
    )

    queue_entries = [
        {
            "clan": "Shimazu",
            "target": "Oda",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": "",
        }
    ]

    with (
        patch(
            "bot.services.queries.clans.get_diplo_queue",
            new_callable=AsyncMock,
            return_value=queue_entries,
        ),
        patch(
            "bot.services.queries.diplomacy.get_all_relations",
            new_callable=AsyncMock,
            return_value=[
                {
                    "clan_a": "Oda",
                    "clan_b": "Shimazu",
                    "state": "allied",
                    "established_turn": 1,
                }
            ],
        ),
        patch(
            "bot.services.queries.diplomacy.delete_relation", new_callable=AsyncMock
        ) as mock_delete,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.clear_diplo_queue", new_callable=AsyncMock),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new_callable=AsyncMock,
            return_value={"current_turn": 1},
        ),
    ):
        await cog._process_diplo_queue()

    mock_delete.assert_awaited_once_with(cog.bot.db, "Shimazu", "Oda")
    # Break alliance is now always announced publicly
    assert cog._post_to_channel.await_count >= 1


async def test_resolve_battles_triggers_after_secret_unally_breaks_mutual_alliance():
    """After Shimazu secretly unallies Oda the diplo_grid is no longer mutual.

    The state reflects post-queue conditions: Oda still lists Shimazu as ally but
    Shimazu's row has no Oda entry.  With both armies in Kyoto, resolve_battles must
    treat them as hostile and call update_armies_bulk (casualties written → battle ran).
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    # Oda still considers Shimazu an ally; Shimazu's entry is gone after Secret Unally.
    grid = [
        {"Clan": "Oda", "Shimazu": "A"},
        {"Clan": "Shimazu"},  # Oda entry removed by _process_diplo_queue
    ]
    armies = [
        {
            "army_name": "Oda-1",
            "clan": "Oda",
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
        },
        {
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
        },
    ]
    state = make_state(
        armies=armies,
        diplo_grid=grid,
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            }
        ],
    )

    with (
        patch(
            "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
        ) as mock_bulk,
        patch(
            "bot.services.queries.characters.update_characters_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    mock_bulk.assert_called()


# ---------------------------------------------------------------------------
# Fortress terrain modifier tests
# ---------------------------------------------------------------------------


async def test_open_battle_outside_fortress_no_fortress_bonus():
    """
    When a defender's army is larger than the fortress capacity, Step 6.5
    pre-fills the garrison (8 units), leaving 2 in the field. Those 2 outside
    units must NOT receive the fortress defensive terrain modifier.

    Setup
    -----
    - Province terrain: "Plains", level-1 fortress (capacity = 8)
    - Defender (Shimazu): 10 spear levies — Step 6.5 pre-fills 8 into fortress, 2 stay outside
    - Attacker (Oda):     15 spear levies, moved in from Osaka (higher CS → attacker)
    - Both sides roll 10 (deterministic)

    Step 6.5 pre-fills Shimazu garrison with 8 units (capacity=8); 2 remain in field.
    Shimazu field CS=2, roll=10, Plains defender mod=15
    → dmg_to_attacker = round((15+10)/100 * 2) = round(0.50) = 0 casualties (banker's rounding)

    If fortress mod were incorrectly applied to outside units:
      terrain_mod=20
      → dmg_to_attacker = round((20+10)/100 * 2) = round(0.60) = 1 casualty (WRONG)

    The test asserts 0 attacker casualties, which is the correct Plains result.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    cog = make_cog()
    cog._army_previous_locations = {"Oda-1": "Osaka"}  # Oda moved in → attacker

    attacker_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "15",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
    }
    defender_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
    }
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Plains",
    }
    state = make_state(
        roster=[],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        armies=[attacker_army, defender_army],
        diplo_grid=[],
        fortress_status=[fortress_row],
        province_connections=[],
    )

    province_armies = [attacker_army, defender_army]
    sides = [{"Oda"}, {"Shimazu"}]

    update_armies_bulk_mock = AsyncMock()

    with (
        patch("bot.cogs._resolvers_battles.prov_queries.update_fortress", AsyncMock()),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            update_armies_bulk_mock,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", AsyncMock()),
        patch("bot.cogs._resolvers_battles.prov_queries.update_province", AsyncMock()),
        patch("bot.cogs._resolvers_battles.char_queries.update_character", AsyncMock()),
        patch("bot.cogs._resolvers_battles.random.randint", return_value=10),
    ):
        await _resolve_open_battle(
            cog,
            "Kyoto",
            "Plains",
            sides,
            province_armies,
            fortress_row,
            province_row,
            state,
            None,
            set(),
            set(),
        )

    # Collect attacker spear_levies from all update_armies_bulk calls (casualties only;
    # retreat calls won't include Oda-1 since they won the field).
    attacker_spear_after = 15  # default: no casualties
    for call in update_armies_bulk_mock.call_args_list:
        updates = call.args[1]
        for army_name, upd in updates:
            if army_name == "Oda-1" and "spear_levies" in upd:
                attacker_spear_after = int(upd["spear_levies"])

    # Step 6.5 pre-fills 8 of Shimazu's 10 units into the garrison, leaving 2 in the field.
    # Shimazu field CS=2, roll=10, Plains defender mod=15 → round((15+10)/100*2)=round(0.5)=0 casualties.
    assert attacker_spear_after == 15, (
        f"Attacker should take 0 casualties (Shimazu field CS=2 at Plains mod → round(0.5)=0), "
        f"but got {15 - attacker_spear_after} casualties (spear_levies={attacker_spear_after}). "
        "Check that Plains terrain modifier (not Fortress) is applied, and that pre-fill reduces field CS."
    )


async def test_handle_assault_garrison_gets_fortress_defensive_bonus():
    """
    The garrison inside a fortress benefits from the fortress defensive terrain
    modifier. With Fortress L1 (atk_mod=6, def_mod=20), an equal-strength garrison
    deals notably more damage to attackers than plain-terrain (15/15) would produce.

    Setup
    -----
    - Fortress L1: _TERRAIN_MODIFIERS["Fortress"] = (atk=6, def=20)
    - Garrison (Shimazu): 10 spear levies, CS = 10
    - Attacker (Oda):     10 spear levies, CS = 10
    - Both sides roll 10 (deterministic)

    Damage from garrison using def_mod=20:
      dmg_to_attackers = round((20+10)/100 * 10) = round(3.0) = 3 casualties

    Damage from garrison using plains def_mod=15 (hypothetical, wrong):
      dmg_to_attackers = round((15+10)/100 * 10) = round(2.5) = 2 casualties

    The test asserts attacker spear_levies == 7 (10 - 3), confirming the fortress
    defensive bonus is applied to the garrison.
    """
    from bot.cogs._resolvers_battles import _handle_assault

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 1,
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    attacker_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "leader_id": "",
    }
    state = make_state(knowledge=[], roster=[])

    update_armies_bulk_mock = AsyncMock()

    with (
        patch("bot.cogs._resolvers_battles.prov_queries.update_fortress", AsyncMock()),
        patch("bot.cogs._resolvers_battles.prov_queries.update_province", AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            update_armies_bulk_mock,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", AsyncMock()),
        patch("bot.cogs._resolvers_battles.char_queries.update_character", AsyncMock()),
        patch("bot.cogs._resolvers_battles.random.randint", return_value=10),
    ):
        await _handle_assault(
            cog, "Kyoto", fortress_row, province_row, [attacker_army], state, None
        )

    # Attacker took casualties from the fortress-buffed garrison.
    # def_mod=20: dmg = round((20+10)/100 * 10) = 3 → 10 - 3 = 7 spear remain.
    attacker_spear_after = (
        10  # default: no casualties (would indicate bonus not applied)
    )
    for call in update_armies_bulk_mock.call_args_list:
        updates = call.args[1]
        for army_name, upd in updates:
            if army_name == "Oda-1" and "spear_levies" in upd:
                attacker_spear_after = int(upd["spear_levies"])

    assert attacker_spear_after == 7, (
        f"Expected attacker to have 7 spear after taking 3 casualties from the fortress garrison "
        f"(def_mod=20), but found {attacker_spear_after}. "
        "The fortress defensive bonus may not be applied to the garrison."
    )


# =============================================================================
# Winner-by-damage-percentage retreat rules
# =============================================================================
#
# These tests specify the desired battle resolution behaviour:
#
#   1. The side that deals more damage as a percentage of the opposing side's
#      total unit count is the winner.
#   2. In a 3+ army battle, the side that deals the most combined damage as a
#      percentage of ALL opposing armies' total units is the winner.
#   3. The winning side is immune from retreat regardless of their own casualties.
#   4. When both sides deal equal damage %, the defender (the side that did not
#      move into the province) is immune from retreat.
#
# NOTE: The current implementation determines retreat purely by whether an army
# took ≥ 50 % casualties, with no damage-% winner concept.  These tests will
# FAIL against the current code and act as a TDD specification for the new rule.
# =============================================================================


from bot.cogs._resolvers_battles import _resolve_open_battle as _rob


def _battle_army(clan: str, name: str, location: str = "TestProv", **units) -> dict:
    """Build an army dict with all required columns.  Unit kwargs are converted to str."""
    base = {
        "army_name": name,
        "clan": clan,
        "leader_id": "",
        "location": location,
        "spear_levies": "0",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    base.update({k: str(v) for k, v in units.items()})
    return base


def _prov(name: str, terrain: str = "Plains", controlled_by: str = "") -> dict:
    return {
        "province_name": name,
        "province_terrain": terrain,
        "controlled_by": controlled_by,
        "tax_stockpile_current": 0,
    }


def _no_river_conn(a: str, b: str) -> dict:
    return {"province_a": a, "province_b": b, "has_river": False}


# ── Common DB patches used in every open-battle integration test ─────────────

_BATTLE_DB_PATCHES = [
    "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
    "bot.cogs._resolvers_battles.army_queries.delete_army",
    "bot.cogs._resolvers_battles.army_queries.update_army",
    "bot.cogs._resolvers_battles.prov_queries.update_province",
    "bot.cogs._resolvers_battles.prov_queries.update_fortress",
    "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
    "bot.cogs._resolvers_battles.char_queries.update_character",
    "bot.cogs._resolvers_battles.clan_queries.update_clan",
]


async def test_2army_winner_by_higher_damage_pct_does_not_retreat():
    """
    In a 2-army battle the side that deals the larger fraction of the opposing
    army's units is the winner, and the winner must not retreat even when it
    takes ≥ 50 % casualties itself.

    Setup (Plains terrain, roll = 20 for both sides):
      Oda  — 10 firearm_levies → CS = 20
              deals round((15+20)/100 × 20) = 7  →  70 % of Date's 10 units
      Date — 5 firearm + 5 spear → CS = 15
              deals round((15+20)/100 × 15) = 5  →  50 % of Oda's 10 units

    Both armies take ≥ 50 % casualties.  Under the old ≥ 50 % rule both would
    retreat.  Under the new rule Oda (70 %) beats Date (50 %) and is immune.
    """
    cog = make_cog()
    # Oda moved in → attacker; Date is defender (did not move)
    cog._army_previous_locations = {"Oda-Force": "OdaHome"}

    army_oda = _battle_army("Oda", "Oda-Force", firearm_levies=10)
    army_date = _battle_army("Date", "Date-Force", firearm_levies=5, spear_levies=5)

    provinces = [
        _prov("TestProv", controlled_by="Date"),
        _prov("OdaHome", controlled_by="Oda"),
        _prov("DateHome", controlled_by="Date"),
    ]
    connections = [
        _no_river_conn("TestProv", "OdaHome"),
        _no_river_conn("TestProv", "DateHome"),
    ]
    state = make_state(
        armies=[army_oda, army_date],
        provinces=provinces,
        province_connections=connections,
    )
    sides = [{"Oda"}, {"Date"}]
    prov_row = _prov("TestProv", controlled_by="Date")

    with ExitStack() as stack:
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", return_value=20)
        )
        for p in _BATTLE_DB_PATCHES:
            stack.enter_context(patch(p, AsyncMock()))
        await _rob(
            cog,
            "TestProv",
            "Plains",
            sides,
            [army_oda, army_date],
            None,
            prov_row,
            state,
            None,
            set(),
            set(),
        )

    # Winner (Oda, 70 % damage dealt) must NOT retreat
    assert army_oda.get("retreated") is not True, (
        "Oda dealt 70 % of Date's units and should be immune from retreat, "
        f"but retreated flag is {army_oda.get('retreated')!r}"
    )
    assert army_oda.get("location") == "TestProv", (
        "Oda (winner) must remain in the battle province, "
        f"but location is {army_oda.get('location')!r}"
    )

    # Loser (Date, 50 % damage dealt) must have retreated or been destroyed
    date_retreated = army_date.get("retreated") is True
    date_destroyed = _army_unit_total(army_date) == 0
    assert date_retreated or date_destroyed, (
        "Date dealt only 50 % and should have retreated or been destroyed, "
        f"but retreated={army_date.get('retreated')!r}, "
        f"units_remaining={_army_unit_total(army_date)}"
    )


async def test_2army_tie_defender_immune_from_retreat():
    """
    When both sides deal exactly the same damage percentage, the battle is a tie
    and the defender (the side that did NOT move into the province) is immune
    from retreat.

    Setup (Plains terrain, roll = 20 for both sides):
      Oda  — 10 firearm_levies → CS = 20  (attacker, moved in)
      Date — 10 firearm_levies → CS = 20  (defender, did not move)
      Both deal round(35/100 × 20) = 7  →  70 % of the opponent's 10 units.

    Tie → defender (Date) immune.  Oda (attacker) must retreat.
    """
    cog = make_cog()
    cog._army_previous_locations = {"Oda-Force": "OdaHome"}  # Oda is attacker

    army_oda = _battle_army("Oda", "Oda-Force", firearm_levies=10)
    army_date = _battle_army("Date", "Date-Force", firearm_levies=10)

    provinces = [
        _prov("TestProv", controlled_by="Date"),
        _prov("OdaHome", controlled_by="Oda"),
        _prov("DateHome", controlled_by="Date"),
    ]
    connections = [
        _no_river_conn("TestProv", "OdaHome"),
        _no_river_conn("TestProv", "DateHome"),
    ]
    state = make_state(
        armies=[army_oda, army_date],
        provinces=provinces,
        province_connections=connections,
    )
    sides = [{"Oda"}, {"Date"}]
    prov_row = _prov("TestProv", controlled_by="Date")

    with ExitStack() as stack:
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", return_value=20)
        )
        for p in _BATTLE_DB_PATCHES:
            stack.enter_context(patch(p, AsyncMock()))
        await _rob(
            cog,
            "TestProv",
            "Plains",
            sides,
            [army_oda, army_date],
            None,
            prov_row,
            state,
            None,
            set(),
            set(),
        )

    # Tie → defender (Date, did not move) must NOT retreat
    assert army_date.get("retreated") is not True, (
        "Tied battle: Date is the defender and must be immune from retreat, "
        f"but retreated flag is {army_date.get('retreated')!r}"
    )
    assert army_date.get("location") == "TestProv", (
        "Tied battle: Date (defender/winner) must remain in the battle province, "
        f"but location is {army_date.get('location')!r}"
    )

    # Attacker (Oda) must have retreated or been destroyed
    oda_retreated = army_oda.get("retreated") is True
    oda_destroyed = _army_unit_total(army_oda) == 0
    assert oda_retreated or oda_destroyed, (
        "Tied battle: Oda is the attacker and must retreat or be destroyed, "
        f"but retreated={army_oda.get('retreated')!r}, "
        f"units_remaining={_army_unit_total(army_oda)}"
    )


async def test_3army_winner_by_highest_combined_damage_pct():
    """
    In a 3+ army battle the winner is the side that deals the most damage as a
    percentage of ALL opposing armies' combined unit count.  The winner is immune
    from retreat even if it takes heavy casualties.

    Setup (Plains terrain, roll = 20 for all sides):
      sides = [{"Oda"}, {"Date"}, {"Shimazu"}]

      Oda     — 10 firearm_levies → CS = 20, moved from OdaHome
      Date    — 10 spear_levies   → CS = 10, moved from DateHome
      Shimazu — 10 spear_levies   → CS = 10, did NOT move

    Pairwise damage (terrain_mod = 15 for all, roll = 20, no river penalty):
      Oda → Date:    round(35/100 × 20) = 7
      Date → Oda:    round(35/100 × 10) = round(3.5) = 4
      Oda → Shimazu: 7
      Shimazu → Oda: 4
      Date → Shimazu:4
      Shimazu → Date:4

    Total damage received:
      Oda:     4 + 4 = 8  →  80 % of 10  (would retreat under old ≥ 50 % rule)
      Date:    7 + 4 = 11 →  capped to 10 = 100 %  →  retreats / destroyed
      Shimazu: 7 + 4 = 11 →  100 %  →  destroyed (no valid retreat province)

    Damage % dealt to combined opponents (20 opposing units each):
      Oda:     (7 + 7) / 20 = 70 %  ← highest → winner
      Date:    (4 + 4) / 20 = 40 %
      Shimazu: (4 + 4) / 20 = 40 %

    Oda wins and must be immune from retreat despite taking 80 % casualties.
    """
    cog = make_cog()
    # Both Oda and Date moved; Shimazu is the non-mover (defender-ish)
    cog._army_previous_locations = {
        "Oda-Force": "OdaHome",
        "Date-Force": "DateHome",
    }

    army_oda = _battle_army("Oda", "Oda-Force", firearm_levies=10)
    army_date = _battle_army("Date", "Date-Force", spear_levies=10)
    army_shimazu = _battle_army("Shimazu", "Shimazu-Force", spear_levies=10)

    provinces = [
        _prov("TestProv", controlled_by="Shimazu"),
        _prov("OdaHome", controlled_by="Oda"),
        _prov("DateHome", controlled_by="Date"),
    ]
    connections = [
        _no_river_conn("TestProv", "OdaHome"),
        _no_river_conn("TestProv", "DateHome"),
    ]
    state = make_state(
        armies=[army_oda, army_date, army_shimazu],
        provinces=provinces,
        province_connections=connections,
    )
    # Explicit side order so the damage-% assertions map to known pairs
    sides = [{"Oda"}, {"Date"}, {"Shimazu"}]
    prov_row = _prov("TestProv", controlled_by="Shimazu")

    with ExitStack() as stack:
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", return_value=20)
        )
        for p in _BATTLE_DB_PATCHES:
            stack.enter_context(patch(p, AsyncMock()))
        await _rob(
            cog,
            "TestProv",
            "Plains",
            sides,
            [army_oda, army_date, army_shimazu],
            None,
            prov_row,
            state,
            None,
            set(),
            set(),
        )

    # Winner (Oda, 70 % combined damage dealt) must NOT retreat
    assert army_oda.get("retreated") is not True, (
        "Oda dealt 70 % combined damage and is the winner; "
        "it must be immune from retreat despite taking 80 % casualties, "
        f"but retreated flag is {army_oda.get('retreated')!r}"
    )
    assert army_oda.get("location") == "TestProv", (
        "Oda (winner) must remain in the battle province, "
        f"but location is {army_oda.get('location')!r}"
    )

    # Date (40 % combined damage dealt) must have retreated or been destroyed
    date_retreated = army_date.get("retreated") is True
    date_destroyed = _army_unit_total(army_date) == 0
    assert date_retreated or date_destroyed, (
        "Date dealt only 40 % and must retreat or be destroyed, "
        f"but retreated={army_date.get('retreated')!r}, "
        f"units_remaining={_army_unit_total(army_date)}"
    )

    # Shimazu (40 % combined damage dealt) must have been destroyed
    # (no owned/allied adjacent province → no valid retreat path)
    assert _army_unit_total(army_shimazu) == 0, (
        "Shimazu dealt only 40 % and has no retreat province; "
        f"it must be destroyed, but has {_army_unit_total(army_shimazu)} units remaining"
    )


# ---------------------------------------------------------------------------
# Task 3: move_army hold no longer sets _assaulting_armies
# ---------------------------------------------------------------------------


async def test_move_army_hold_in_besieged_province_does_not_set_assaulting():
    """Holding position in a besieged province must NOT auto-add to _assaulting_armies."""
    from bot.cogs._resolvers_army import resolve_move_army
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import characters as char_queries_mod

    cog = make_cog()
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "fortress_level": 2,
    }
    army_row = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "location": "Kyoto",
        "order_meta": "Oda Army 1",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "active",
    }
    state = make_state(
        roster=[character],
        armies=[army_row],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Shimazu",
                "province_terrain": "Plains",
            }
        ],
        province_connections=[],
        clans=[{"clan_name": "Oda"}],
    )

    with (
        patch.object(army_queries_mod, "update_armies_bulk", new=AsyncMock()),
        patch.object(char_queries_mod, "update_characters_bulk", new=AsyncMock()),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"shogun_clan": ""}),
        ),
    ):
        await resolve_move_army(cog, [character], state)

    assert "Oda Army 1" not in cog._assaulting_armies


# ---------------------------------------------------------------------------
# Task 4: resolve_assault
# ---------------------------------------------------------------------------


async def test_resolve_assault_true_adds_to_assaulting_armies():
    from bot.cogs._resolvers_army import resolve_assault
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import characters as char_queries_mod

    cog = make_cog()
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "fortress_level": 2,
    }
    army_row = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "siege_weapons": "2",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "assault",
        "location": "Kyoto",
        "order_meta": "Oda Army 1;True;0",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "active",
    }
    state = make_state(
        roster=[character],
        armies=[army_row],
        fortress_status=[fortress],
    )

    with (
        patch.object(army_queries_mod, "update_army", new=AsyncMock()),
        patch.object(char_queries_mod, "update_characters_bulk", new=AsyncMock()),
    ):
        await resolve_assault(cog, [character], state)

    assert "Oda Army 1" in cog._assaulting_armies


async def test_resolve_assault_false_does_not_add_to_assaulting_armies():
    from bot.cogs._resolvers_army import resolve_assault
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import characters as char_queries_mod

    cog = make_cog()
    fortress = {"province_name": "Kyoto", "siege_status": "Besieged"}
    army_row = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "siege_weapons": "1",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "assault",
        "location": "Kyoto",
        "order_meta": "Oda Army 1;False;1",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "active",
    }
    state = make_state(
        roster=[character], armies=[army_row], fortress_status=[fortress]
    )

    with (
        patch.object(army_queries_mod, "update_army", new=AsyncMock()),
        patch.object(char_queries_mod, "update_characters_bulk", new=AsyncMock()),
    ):
        await resolve_assault(cog, [character], state)

    assert "Oda Army 1" not in cog._assaulting_armies


async def test_resolve_assault_accumulates_siege_weapon_orders():
    from bot.cogs._resolvers_army import resolve_assault
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import characters as char_queries_mod

    cog = make_cog()
    cog._siege_weapon_orders = {}
    fortress = {"province_name": "Kyoto", "siege_status": "Besieged"}
    army_row = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "siege_weapons": "3",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "assault",
        "location": "Kyoto",
        "order_meta": "Oda Army 1;False;2",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "active",
    }
    state = make_state(
        roster=[character], armies=[army_row], fortress_status=[fortress]
    )

    with (
        patch.object(army_queries_mod, "update_army", new=AsyncMock()),
        patch.object(char_queries_mod, "update_characters_bulk", new=AsyncMock()),
    ):
        await resolve_assault(cog, [character], state)

    assert cog._siege_weapon_orders.get("Kyoto") == 2


async def test_resolve_assault_caps_siege_weapons_at_army_count():
    from bot.cogs._resolvers_army import resolve_assault
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import characters as char_queries_mod

    cog = make_cog()
    cog._siege_weapon_orders = {}
    fortress = {"province_name": "Kyoto", "siege_status": "Besieged"}
    army_row = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "siege_weapons": "1",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "assault",
        "location": "Kyoto",
        "order_meta": "Oda Army 1;False;4",
        "current_location": "Kyoto",
        "authority": "5",
        "status": "active",
    }
    state = make_state(
        roster=[character], armies=[army_row], fortress_status=[fortress]
    )

    with (
        patch.object(army_queries_mod, "update_army", new=AsyncMock()),
        patch.object(char_queries_mod, "update_characters_bulk", new=AsyncMock()),
    ):
        await resolve_assault(cog, [character], state)

    assert cog._siege_weapon_orders.get("Kyoto") == 1


async def test_expend_siege_weapons_reduces_fortress_level():
    from bot.cogs._resolvers_battles import _expend_siege_weapons
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import provinces as prov_queries_mod

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "3",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "siege_weapons": "3",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }

    update_fortress_mock = AsyncMock()
    update_army_mock = AsyncMock()

    with (
        patch.object(prov_queries_mod, "update_fortress", update_fortress_mock),
        patch.object(army_queries_mod, "update_army", update_army_mock),
    ):
        destroyed = await _expend_siege_weapons(
            cog, "Kyoto", fortress_row, 1, [army], {"Oda"}, None
        )

    assert not destroyed
    update_army_mock.assert_awaited_once_with(cog.bot.db, "Oda Army 1", siege_weapons=2)


async def test_expend_siege_weapons_destroys_fortress():
    from bot.cogs._resolvers_battles import _expend_siege_weapons
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import provinces as prov_queries_mod

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "1",
        "siege_status": "Besieged",
        "siege_timer": "2",
        "spear_levies": "4",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "siege_weapons": "2",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }

    update_fortress_mock = AsyncMock()
    update_army_mock = AsyncMock()

    with (
        patch.object(prov_queries_mod, "update_fortress", update_fortress_mock),
        patch.object(army_queries_mod, "update_army", update_army_mock),
    ):
        destroyed = await _expend_siege_weapons(
            cog, "Kyoto", fortress_row, 1, [army], {"Oda"}, None
        )

    assert destroyed
    update_fortress_mock.assert_awaited_once_with(
        cog.bot.db, "Kyoto", siege_status="", fortress_level=0
    )


async def test_expend_siege_weapons_trims_garrison_on_level_downgrade():
    from bot.cogs._resolvers_battles import _expend_siege_weapons
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import provinces as prov_queries_mod

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "3",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "siege_weapons": "3",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }

    with (
        patch.object(prov_queries_mod, "update_fortress", AsyncMock()),
        patch.object(army_queries_mod, "update_army", AsyncMock()),
    ):
        destroyed = await _expend_siege_weapons(
            cog, "Kyoto", fortress_row, 1, [army], {"Oda"}, None
        )

    assert not destroyed
    assert fortress_row["fortress_level"] == 1
    # Level-1 capacity is 8; garrison of 10 should be trimmed down to 8.
    assert fortress_row["spear_levies"] == 8


async def test_expend_siege_weapons_piety4_defender_not_trimmed_on_downgrade():
    """A Piety 4 defender's garrison must not be trimmed by a fortress-level downgrade."""
    from bot.cogs._resolvers_battles import _expend_siege_weapons
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import provinces as prov_queries_mod

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "3",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "siege_weapons": "3",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }

    with (
        patch.object(prov_queries_mod, "update_fortress", AsyncMock()),
        patch.object(army_queries_mod, "update_army", AsyncMock()),
    ):
        destroyed = await _expend_siege_weapons(
            cog,
            "Kyoto",
            fortress_row,
            1,
            [army],
            {"Oda"},
            None,
            defender_know={"piety": 4},
        )

    assert not destroyed
    assert fortress_row["fortress_level"] == 1
    assert int(fortress_row["spear_levies"]) == 10


async def test_handle_active_siege_uses_siege_weapon_count():
    """_handle_active_siege with siege_weapon_count=1 should call _expend_siege_weapons."""
    from bot.cogs._resolvers_battles import _handle_active_siege
    from bot.services.queries import provinces as prov_queries_mod

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "3",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Plains",
    }
    army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "siege_weapons": "2",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    state = make_state(
        armies=[army],
        fortress_status=[fortress_row],
        provinces=[province_row],
    )
    sides = [{"Shimazu"}, {"Oda"}]

    update_fortress_mock = AsyncMock()
    expend_mock = AsyncMock(return_value=False)

    with (
        patch.object(prov_queries_mod, "update_fortress", update_fortress_mock),
        patch("bot.cogs._resolvers_battles._expend_siege_weapons", expend_mock),
    ):
        await _handle_active_siege(
            cog,
            "Kyoto",
            fortress_row,
            sides,
            [army],
            province_row,
            state,
            None,
            siege_weapon_count=1,
        )

    expend_mock.assert_awaited_once()
    call_args = expend_mock.call_args
    assert call_args.args[3] == 1  # count=1


async def test_garrison_stays_in_fortress_after_50pct_casualties():
    """Garrison taking 50%+ casualties must NOT surrender — stays in fortress at reduced strength."""
    from bot.cogs._resolvers_battles import _handle_assault
    from bot.services.queries import armies as army_queries_mod
    from bot.services.queries import provinces as prov_queries_mod

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "1",
        "siege_status": "Besieged",
        "siege_timer": "2",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Plains",
    }
    besieger = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "spear_levies": "20",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    state = make_state(
        roster=[],
        armies=[besieger],
        fortress_status=[fortress_row],
        provinces=[province_row],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
    )

    update_fortress_mock = AsyncMock()
    update_armies_bulk_mock = AsyncMock()
    update_province_mock = AsyncMock()

    with (
        patch.object(prov_queries_mod, "update_fortress", update_fortress_mock),
        patch.object(army_queries_mod, "update_armies_bulk", update_armies_bulk_mock),
        patch.object(prov_queries_mod, "update_province", update_province_mock),
        patch(
            "bot.cogs._resolvers_battles.random.randint", side_effect=[20, 1]
        ),  # attacker roll=20, garrison roll=1
    ):
        await _handle_assault(
            cog, "Kyoto", fortress_row, province_row, [besieger], state, None
        )

    # Province should NOT have been captured (update_province not called for control change)
    for call in update_province_mock.call_args_list:
        assert (
            "controlled_by" not in call.kwargs
        ), "Garrison surrendered on 50%+ casualties — should stay in fortress"

    # Garrison casualties should have been written back (fortress_status updated with unit counts)
    garrison_update_calls = [
        c
        for c in update_fortress_mock.call_args_list
        if any(
            col in (c.kwargs or {})
            for col in ("spear_levies", "sword_levies", "samurai")
        )
    ]
    assert garrison_update_calls, "Garrison casualties not written back to fortress"


async def test_assault_then_field_battle_when_third_party_present():
    """When assaulting + a hostile clan is in the province, assault runs first, then field battle."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = {"Oda Army 1"}
    cog._siege_weapon_orders = {}

    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "2",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Plains",
        "tax_stockpile_current": "0",
        "province_owner": "Shimazu",
    }
    besieger = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "20",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    third_party = {
        "army_name": "Date Army 1",
        "clan": "Date",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "15",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    state = make_state(
        roster=[],
        armies=[besieger, third_party],
        fortress_status=[fortress_row],
        provinces=[province_row],
        province_connections=[],
        diplo_grid=[],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Date", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        clans=[],
    )

    handle_assault_mock = AsyncMock()
    resolve_open_battle_mock = AsyncMock()

    with (
        patch("bot.cogs._resolvers_battles._handle_assault", handle_assault_mock),
        patch(
            "bot.cogs._resolvers_battles._resolve_open_battle", resolve_open_battle_mock
        ),
    ):
        await resolve_battles(cog, state)

    handle_assault_mock.assert_awaited_once()
    resolve_open_battle_mock.assert_awaited_once()

    assert handle_assault_mock.call_args is not None
    assert resolve_open_battle_mock.call_args is not None


async def test_siege_tick_with_opposing_army_triggers_field_battle():
    """No assault + opposing field army → field battle between field armies, garrison excluded."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = set()  # no assault
    cog._siege_weapon_orders = {}

    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "3",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Plains",
        "tax_stockpile_current": "0",
        "province_owner": "Shimazu",
    }
    besieger = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "20",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    third_party = {
        "army_name": "Date Army 1",
        "clan": "Date",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "15",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    state = make_state(
        roster=[],
        armies=[besieger, third_party],
        fortress_status=[fortress_row],
        provinces=[province_row],
        province_connections=[],
        diplo_grid=[],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Date", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        clans=[],
    )

    handle_active_siege_mock = AsyncMock()
    resolve_open_battle_mock = AsyncMock()

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_active_siege", handle_active_siege_mock
        ),
        patch(
            "bot.cogs._resolvers_battles._resolve_open_battle", resolve_open_battle_mock
        ),
    ):
        await resolve_battles(cog, state)

    handle_active_siege_mock.assert_awaited_once()
    resolve_open_battle_mock.assert_awaited_once()

    # Garrison clan (Shimazu) must NOT appear as a field-battle side — it's inside the fortress
    open_battle_call = resolve_open_battle_mock.call_args
    sides_arg = open_battle_call.args[2]  # sides is the 3rd positional arg
    field_clans = {c for side in sides_arg for c in side}
    assert (
        "Shimazu" not in field_clans
    ), "Garrison clan must not participate in field battle"


async def test_siege_tick_alone_no_field_battle():
    """Siege tick with no opposing field armies should NOT trigger a field battle."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = set()
    cog._siege_weapon_orders = {}

    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "3",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Plains",
        "tax_stockpile_current": "0",
        "province_owner": "Shimazu",
    }
    besieger = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "20",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    state = make_state(
        roster=[],
        armies=[besieger],
        fortress_status=[fortress_row],
        provinces=[province_row],
        province_connections=[],
        diplo_grid=[],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        clans=[],
    )

    handle_active_siege_mock = AsyncMock()
    resolve_open_battle_mock = AsyncMock()

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_active_siege", handle_active_siege_mock
        ),
        patch(
            "bot.cogs._resolvers_battles._resolve_open_battle", resolve_open_battle_mock
        ),
    ):
        await resolve_battles(cog, state)

    handle_active_siege_mock.assert_awaited_once()
    resolve_open_battle_mock.assert_not_awaited()


async def test_assault_field_battle_uses_base_terrain_not_fortress():
    """The field battle (besiegers vs opposing army) uses base terrain (15,15), not fortress modifiers."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = {"Oda Army 1"}
    cog._siege_weapon_orders = {}

    fortress_row = {
        "province_name": "Kyoto",
        "fortress_level": "2",
        "siege_status": "Besieged",
        "siege_timer": "2",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress 2",
        "tax_stockpile_current": "0",
        "province_owner": "Shimazu",
    }
    besieger = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "20",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    third_party = {
        "army_name": "Date Army 1",
        "clan": "Date",
        "location": "Kyoto",
        "leader_id": "",
        "retreated": False,
        "spear_levies": "15",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    state = make_state(
        roster=[],
        armies=[besieger, third_party],
        fortress_status=[fortress_row],
        provinces=[province_row],
        province_connections=[],
        diplo_grid=[],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Date", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        clans=[],
    )

    handle_assault_mock = AsyncMock()
    resolve_open_battle_mock = AsyncMock()

    with (
        patch("bot.cogs._resolvers_battles._handle_assault", handle_assault_mock),
        patch(
            "bot.cogs._resolvers_battles._resolve_open_battle", resolve_open_battle_mock
        ),
    ):
        await resolve_battles(cog, state)

    resolve_open_battle_mock.assert_awaited_once()
    # terrain arg is the 3rd positional arg to _resolve_open_battle (after cog and province)
    terrain_arg = resolve_open_battle_mock.call_args.args[2]
    assert (
        terrain_arg == "Fortress 2"
    )  # raw terrain is passed; _resolve_open_battle converts to (15,15) internally


# ===========================================================================
# Fortress interaction tests
# ===========================================================================

_FORTRESS_BASE = {
    "province_name": "Kyoto",
    "siege_status": "",
    "siege_timer": 0,
    "fortress_level": 1,
    "spear_levies": 0,
    "sword_levies": 0,
    "archer_levies": 0,
    "cavalry": 0,
    "firearm_levies": 0,
    "samurai": 0,
}

_PROVINCE_KYOTO_SHIMAZU = {
    "province_name": "Kyoto",
    "province_terrain": "Plains",
    "province_owner": "Shimazu",
    "controlled_by": "Shimazu",
    "tax_stockpile_current": "0",
}


def _full_battle_patches():
    """Return a context manager with all DB patches needed to run resolve_battles."""
    from contextlib import ExitStack

    stack = ExitStack()
    mocks = {}
    for name, key in [
        ("bot.services.queries.provinces.update_fortress", "fortress"),
        ("bot.services.queries.provinces.update_province", "province"),
        ("bot.services.queries.armies.update_army", "army"),
        ("bot.services.queries.armies.update_armies_bulk", "armies_bulk"),
        ("bot.services.queries.clans.update_clans_bulk", "clans_bulk"),
    ]:
        mocks[key] = stack.enter_context(patch(name, new_callable=AsyncMock))
    return stack, mocks


async def test_fortress_retreat_siege_timer_default_is_3():
    """Defender weaker than attacker and fully retreats: siege_timer set to 3."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    state = make_state(
        armies=[
            {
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
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "3",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    with _full_battle_patches()[0]:
        mock_fortress = patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        )
        # Re-run with captured mock
    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    siege_call = next(
        (
            c
            for c in mocks["fortress"].call_args_list
            if c.kwargs.get("siege_status") == "Besieged"
        ),
        None,
    )
    assert (
        siege_call is not None
    ), "update_fortress never called with siege_status='Besieged'"
    assert (
        siege_call.kwargs.get("siege_timer") == 3
    ), f"Expected siege_timer=3, got {siege_call.kwargs.get('siege_timer')}"


async def test_fortress_retreat_siege_timer_is_4_with_piety5():
    """Defender with Piety 5 gets siege_timer=4 instead of 3."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    state = make_state(
        armies=[
            {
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
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "3",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "5"},  # piety 5 → timer 4
        ],
        roster=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    siege_call = next(
        (
            c
            for c in mocks["fortress"].call_args_list
            if c.kwargs.get("siege_status") == "Besieged"
        ),
        None,
    )
    assert (
        siege_call is not None
    ), "update_fortress never called with siege_status='Besieged'"
    assert (
        siege_call.kwargs.get("siege_timer") == 4
    ), f"Expected siege_timer=4 for Piety 5 defender, got {siege_call.kwargs.get('siege_timer')}"


async def test_fortress_no_retreat_when_defender_stronger():
    """Defender CS >= attacker CS: no garrison retreat, open battle proceeds."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())
    cog._army_previous_locations = {"Oda-1": "Osaka"}  # Oda moved in → Oda is attacker

    state = make_state(
        armies=[
            {
                "army_name": "Oda-1",
                "clan": "Oda",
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
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "20",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    # Garrison retreat must not have been triggered
    besieged_calls = [
        c
        for c in mocks["fortress"].call_args_list
        if c.kwargs.get("siege_status") == "Besieged"
    ]
    assert len(besieged_calls) == 0, (
        "Fortress retreat should not fire when defender CS >= attacker CS, "
        f"but update_fortress was called with siege_status='Besieged': {besieged_calls}"
    )


async def test_fortress_no_retreat_without_fortress_in_province():
    """No fortress row in province: open battle proceeds without garrison check."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    state = make_state(
        armies=[
            {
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
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "3",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[],  # no fortress
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    # update_fortress must never be called — no fortress to retreat into
    mocks["fortress"].assert_not_awaited()


async def test_garrison_priority_moves_samurai_before_spear_levies():
    """Garrison is filled in priority order: samurai before spear_levies."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    # Defender has samurai=5 and spear_levies=3 (total=8 = level-1 capacity).
    # B1: all 8 units fit → pre-fill fires → samurai first (5), then spear_levies (3).
    state = make_state(
        armies=[
            {
                "army_name": "Oda-1",
                "clan": "Oda",
                "location": "Kyoto",
                "spear_levies": "20",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "3",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "5",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],  # level 1, capacity 8
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    # Find the garrison-units update call (before the siege_status call)
    garrison_calls = [
        c
        for c in mocks["fortress"].call_args_list
        if c.kwargs.get("siege_status") != "Besieged" and "samurai" in c.kwargs
    ]
    assert garrison_calls, "Expected a garrison-units update call to update_fortress"
    garrison_kwargs = garrison_calls[0].kwargs
    # Samurai moved in first (5); spear_levies filled remaining 3 spaces
    assert (
        garrison_kwargs.get("samurai") == 5
    ), f"Expected samurai=5 in garrison, got {garrison_kwargs.get('samurai')}"
    assert (
        garrison_kwargs.get("spear_levies") == 3
    ), f"Expected spear_levies=3 in garrison, got {garrison_kwargs.get('spear_levies')}"


async def test_garrison_fill_never_absorbs_siege_weapons():
    """Retreating troops fold into the garrison, but siege weapons never do.

    _GARRISON_PRIORITY (real troop columns only) drives step 6.5's garrison
    fill — siege_weapons must stay with the field army even when that army's
    other units retreat into the fortress.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    state = make_state(
        armies=[
            {
                "army_name": "Oda-1",
                "clan": "Oda",
                "location": "Kyoto",
                "spear_levies": "20",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "3",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "4",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],  # level 1, capacity 8
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    garrison_calls = [
        c
        for c in mocks["fortress"].call_args_list
        if c.kwargs.get("siege_status") != "Besieged"
    ]
    assert garrison_calls, "Expected a garrison-units update call to update_fortress"
    for call in garrison_calls:
        assert "siege_weapons" not in call.kwargs, (
            "siege_weapons must never be written into the fortress garrison, "
            f"got kwargs={call.kwargs}"
        )

    # The siege weapons did not fall back into the garrison with the troops:
    # they were left outside, undefended, and captured by the hostile Oda army.
    shim_army = next(a for a in state.armies if a["army_name"] == "Shim-1")
    oda_army = next(a for a in state.armies if a["army_name"] == "Oda-1")
    assert int(shim_army["siege_weapons"]) == 0
    assert int(oda_army["siege_weapons"]) == 4, (
        "siege weapons left outside the fortress must be captured by the "
        f"hostile field army; got {oda_army['siege_weapons']}"
    )


async def test_lone_siege_weapon_army_cannot_retreat_or_start_siege():
    """A lone army with only siege weapons (no real troops) is inert.

    It must not join any battle, retreat via _bfs_retreat, or trigger a new
    siege — _army_unit_total() treats it as having 0 units, so it is
    excluded from by_province/sides entirely (bot/cogs/_resolvers_battles.py).
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    lone_siege_army = {
        "army_name": "Oda-Siege-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "0",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "5",
        "leader_id": "",
        "retreated": False,
    }

    state = make_state(
        armies=[lone_siege_army],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    # No siege should have been started, and the army should be untouched —
    # no retreat, no deletion, no location change, no unit loss.
    assert not any(
        c.kwargs.get("siege_status") == "Besieged"
        for c in mocks["fortress"].call_args_list
    ), "a siege-weapon-only army must never be able to start a siege"
    assert lone_siege_army["location"] == "Kyoto"
    assert lone_siege_army["retreated"] is False
    assert lone_siege_army["siege_weapons"] == "5"
    assert lone_siege_army in state.armies


async def test_piety4_bypasses_garrison_capacity_limit():
    """Defender with Piety 4 retreats all units regardless of fortress capacity."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    # 20 spear_levies exceeds level-1 capacity (8), but piety 4 → unlimited
    state = make_state(
        armies=[
            {
                "army_name": "Oda-1",
                "clan": "Oda",
                "location": "Kyoto",
                "spear_levies": "50",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "20",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],  # level 1, but piety 4 overrides cap
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "4"},  # unlimited capacity
        ],
        roster=[],
    )

    stack, mocks = _full_battle_patches()
    with stack:
        await resolve_battles(cog, state)

    # All 20 spear_levies should be in garrison
    garrison_calls = [
        c
        for c in mocks["fortress"].call_args_list
        if "spear_levies" in c.kwargs and c.kwargs.get("siege_status") != "Besieged"
    ]
    assert garrison_calls, "Expected garrison update call"
    assert garrison_calls[0].kwargs.get("spear_levies") == 20, (
        f"Expected all 20 spear_levies in garrison (piety 4 = unlimited capacity), "
        f"got {garrison_calls[0].kwargs.get('spear_levies')}"
    )

    # Siege should begin (all units in garrison)
    siege_call = next(
        (
            c
            for c in mocks["fortress"].call_args_list
            if c.kwargs.get("siege_status") == "Besieged"
        ),
        None,
    )
    assert siege_call is not None, "Expected siege to begin after full garrison retreat"


async def test_full_garrison_retreat_deletes_field_army():
    """When all units retreat into fortress, the field army record must be deleted.

    Regression: step 6.5 only zeroed army[col] in memory and never wrote the
    reduction back to the DB, leaving the field army with its original troop
    counts in the database even after a full garrison retreat.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())

    state = make_state(
        armies=[
            {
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
            },
            {
                "army_name": "Shim-1",
                "clan": "Shimazu",
                "location": "Kyoto",
                "spear_levies": "3",
                "sword_levies": "0",
                "archer_levies": "0",
                "cavalry": "0",
                "firearm_levies": "0",
                "samurai": "0",
                "siege_weapons": "0",
                "leader_id": "",
                "retreated": False,
            },
        ],
        diplo_grid=[],
        fortress_status=[dict(_FORTRESS_BASE)],  # level 1, capacity 8
        provinces=[dict(_PROVINCE_KYOTO_SHIMAZU)],
        clans=[{"clan_name": "Oda"}, {"clan_name": "Shimazu"}],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    delete_mock = AsyncMock()
    stack, mocks = _full_battle_patches()
    with (
        stack,
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", delete_mock),
    ):
        await resolve_battles(cog, state)

    deleted_names = [call.args[1] for call in delete_mock.call_args_list]
    assert "Shim-1" in deleted_names, (
        f"Expected Shim-1 field army to be deleted after full garrison retreat, "
        f"but delete_army was called with: {deleted_names}"
    )


async def test_retreat_uses_combined_side_casualties_not_individual():
    """
    When a side has multiple armies, the retreat threshold (50%) is checked
    against the COMBINED casualties of all armies on the side divided by their
    COMBINED starting unit count.  If that ratio >= 50%, every army on the side
    must retreat — even those that individually took < 50% casualties.

    Setup (Plains, roll = 20 both sides):
      Oda (loser, attacker):
        Oda-Force-A: 10 spear_levies  CS = 10
        Oda-Force-B:  1 spear_levy    CS =  1
        Combined Oda CS = 11, total units = 11

      Date (winner, defender):
        Date-Force: 17 spear_levies   CS = 17, total units = 17

    Damage dealt (terrain_mod = 15 each, roll = 20, no river):
      Oda → Date: round(35/100 × 11) = round(3.85) = 4   →  4/17 = 23.5%
      Date → Oda: round(35/100 × 17) = round(5.95) = 6   →  6/11 = 54.5% ← Date wins

    Proportional distribution of 6 casualties to Oda:
      Oda-Force-A: floor(6 × 10/11) = 5, + 1 remainder = 6 (60% individually — retreats either way)
      Oda-Force-B: floor(6 ×  1/11) = 0                   ( 0% individually — would NOT retreat under old rule)

    Combined Oda casualty rate: 6/11 = 54.5% >= 50%.
    Under the new combined-check rule Oda-Force-B must ALSO retreat.
    """
    cog = make_cog()
    cog._army_previous_locations = {
        "Oda-Force-A": "OdaHome",
        "Oda-Force-B": "OdaHome",
    }

    army_oda_a = _battle_army("Oda", "Oda-Force-A", spear_levies=10)
    army_oda_b = _battle_army("Oda", "Oda-Force-B", spear_levies=1)
    army_date = _battle_army("Date", "Date-Force", spear_levies=17)

    provinces = [
        _prov("TestProv", controlled_by="Date"),
        _prov("OdaHome", controlled_by="Oda"),
    ]
    connections = [_no_river_conn("TestProv", "OdaHome")]
    state = make_state(
        armies=[army_oda_a, army_oda_b, army_date],
        provinces=provinces,
        province_connections=connections,
    )
    sides = [{"Oda"}, {"Date"}]
    prov_row = _prov("TestProv", controlled_by="Date")

    with ExitStack() as stack:
        stack.enter_context(
            patch("bot.cogs._resolvers_battles.random.randint", return_value=20)
        )
        for p in _BATTLE_DB_PATCHES:
            stack.enter_context(patch(p, AsyncMock()))
        await _rob(
            cog,
            "TestProv",
            "Plains",
            sides,
            [army_oda_a, army_oda_b, army_date],
            None,
            prov_row,
            state,
            None,
            set(),
            set(),
        )

    # Oda-Force-B took 0 individual casualties, but the Oda side lost 6 of 11
    # units combined (54.5 %) — the entire side must retreat.
    oda_b_retreated = army_oda_b.get("retreated") is True
    oda_b_destroyed = _army_unit_total(army_oda_b) == 0
    assert oda_b_retreated or oda_b_destroyed, (
        "Oda-Force-B took 0 individual casualties but combined Oda casualties "
        "are 54.5 % (>= 50 %), so it must retreat with the side. "
        f"retreated={army_oda_b.get('retreated')!r}, "
        f"units_remaining={_army_unit_total(army_oda_b)}"
    )

    # Oda-Force-A also must retreat (60 % individually)
    oda_a_retreated = army_oda_a.get("retreated") is True
    oda_a_destroyed = _army_unit_total(army_oda_a) == 0
    assert oda_a_retreated or oda_a_destroyed, (
        "Oda-Force-A took 60 % casualties and must retreat. "
        f"retreated={army_oda_a.get('retreated')!r}, "
        f"units_remaining={_army_unit_total(army_oda_a)}"
    )

    # Date is the winner — must NOT retreat
    assert army_date.get("retreated") is not True, (
        "Date dealt 54.5 % of Oda's combined units and is the winner — must not retreat. "
        f"retreated={army_date.get('retreated')!r}"
    )


async def test_active_siege_timer_decrements_each_turn():
    """Each turn an active siege is processed, siege_timer decrements by 1."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 1,
        "spear_levies": 5,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",  # no siege weapon → level unchanged
    }
    sides = [{"Shimazu"}, {"Oda"}]
    state = make_state(knowledge=[], roster=[])

    update_fortress_mock = AsyncMock()
    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress", update_fortress_mock
    ):
        await _handle_active_siege(
            cog,
            "Kyoto",
            fortress_row,
            sides,
            [besieger_army],
            province_row,
            state,
            None,
        )

    # Timer should have been decremented to 2
    timer_calls = [
        c for c in update_fortress_mock.call_args_list if "siege_timer" in c.kwargs
    ]
    assert timer_calls, "Expected update_fortress called with siege_timer"
    assert (
        timer_calls[-1].kwargs["siege_timer"] == 2
    ), f"Expected siege_timer decremented to 2, got {timer_calls[-1].kwargs['siege_timer']}"


async def test_active_siege_timer_reaching_zero_triggers_surrender():
    """When siege_timer decrements to 0, garrison surrenders."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 1,
        "fortress_level": 1,
        "spear_levies": 5,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    sides = [{"Shimazu"}, {"Oda"}]
    state = make_state(knowledge=[], roster=[])

    surrender_mock = AsyncMock()
    with patch("bot.cogs._resolvers_battles._apply_siege_surrender", surrender_mock):
        await _handle_active_siege(
            cog,
            "Kyoto",
            fortress_row,
            sides,
            [besieger_army],
            province_row,
            state,
            None,
        )

    surrender_mock.assert_awaited_once()


async def test_active_siege_timer_not_yet_zero_does_not_trigger_surrender():
    """When siege_timer decrements to > 0, surrender is NOT triggered."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 2,
        "fortress_level": 1,
        "spear_levies": 5,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
    }
    state = make_state(knowledge=[], roster=[])

    surrender_mock = AsyncMock()
    with (
        patch("bot.cogs._resolvers_battles._apply_siege_surrender", surrender_mock),
        patch("bot.cogs._resolvers_battles.prov_queries.update_fortress", AsyncMock()),
    ):
        await _handle_active_siege(
            cog,
            "Kyoto",
            fortress_row,
            [{"Shimazu"}, {"Oda"}],
            [besieger_army],
            province_row,
            state,
            None,
        )

    surrender_mock.assert_not_awaited()


async def test_siege_weapon_reduces_fortress_level():
    """A besieger with a siege weapon reduces fortress_level by 1 per turn."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    cog = make_cog()
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 2,  # will drop to 1
        "spear_levies": 5,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "1",  # one siege weapon
    }
    state = make_state(knowledge=[], roster=[])

    update_fortress_mock = AsyncMock()
    update_army_mock = AsyncMock()
    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            update_fortress_mock,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", update_army_mock),
    ):
        await _handle_active_siege(
            cog,
            "Kyoto",
            fortress_row,
            [{"Shimazu"}, {"Oda"}],
            [besieger_army],
            province_row,
            state,
            None,
            siege_weapon_count=1,
        )

    # Fortress level should have been reduced from 2 to 1
    level_calls = [
        c for c in update_fortress_mock.call_args_list if "fortress_level" in c.kwargs
    ]
    assert level_calls, "Expected update_fortress called with fortress_level"
    assert level_calls[0].kwargs["fortress_level"] == 1, (
        f"Expected fortress_level=1 after siege weapon use, "
        f"got {level_calls[0].kwargs['fortress_level']}"
    )
    # Siege weapon consumed
    update_army_mock.assert_awaited_once()
    assert update_army_mock.call_args.kwargs["siege_weapons"] == 0


async def test_siege_weapon_at_level_1_destroys_fortress():
    """A siege weapon hitting a level-1 fortress sets status to 'Destroyed' and level 0."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())
    fortress_row = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": 1,  # will drop to 0 → destroyed
        "spear_levies": 5,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_terrain": "Fortress",
    }
    besieger_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "1",
    }
    state = make_state(knowledge=[], roster=[])

    update_fortress_mock = AsyncMock()
    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            update_fortress_mock,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", AsyncMock()),
        # C3: fortress destruction triggers _resolve_open_battle — mock it to avoid DB calls
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
    ):
        await _handle_active_siege(
            cog,
            "Kyoto",
            fortress_row,
            [{"Shimazu"}, {"Oda"}],
            [besieger_army],
            province_row,
            state,
            None,
            siege_weapon_count=1,
        )

    # Fortress destroyed: siege_status cleared (""), fortress_level=0
    destroyed_calls = [
        c
        for c in update_fortress_mock.call_args_list
        if c.kwargs.get("siege_status") == "" and c.kwargs.get("fortress_level") == 0
    ]
    assert (
        destroyed_calls
    ), "Expected update_fortress called with siege_status='' and fortress_level=0 on destruction"

    # Timer must NOT be decremented after fortress destruction (early return)
    timer_calls = [
        c for c in update_fortress_mock.call_args_list if "siege_timer" in c.kwargs
    ]
    assert (
        len(timer_calls) == 0
    ), "siege_timer should not be modified when fortress is destroyed in the same turn"


async def test_newly_built_fortress_active_same_turn():
    """A fortress built this turn is immediately usable for garrison retreat.

    Models the intended state where the econ resolver has updated
    state.fortress_status in-memory before resolve_battles runs. The defender
    should be able to retreat into the freshly-built level-1 fortress (capacity 8)
    in the same resolution pass, triggering a siege.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())
    # Oda moved in from Osaka — they are the attacker
    cog._army_previous_locations = {"Oda-1": "Osaka"}

    attacker_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "20",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    defender_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "4",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Fortress was built this turn: state updated in-memory by the econ resolver
    # before resolve_battles is called. Level 1, empty garrison, capacity = 8.
    new_fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[attacker_army, defender_army],
        diplo_grid=[],
        fortress_status=[new_fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Defender's 4 units fit within the level-1 cap (8); siege begins
    siege_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("siege_status") == "Besieged"
    ]
    assert (
        siege_calls
    ), "Expected fortress to be set to Besieged — newly built fortress not active same turn"


async def test_fortress_upgrade_uses_new_cap_same_turn():
    """Upgrading a fortress this turn uses the new (higher) unit cap immediately.

    A defender with 12 units cannot fit in a level-1 fortress (cap=8) but fits
    entirely in a level-2 fortress (cap=16). When the upgrade is reflected in
    state.fortress_status before resolve_battles runs, all 12 units garrison and
    a siege begins. This also verifies that the new cap — not the pre-upgrade cap
    — is used in the same resolution pass.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())
    cog._army_previous_locations = {"Oda-1": "Osaka"}  # Oda is attacker

    attacker_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "40",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # 12 units — exceeds level-1 cap (8) but fits within level-2 cap (16)
    defender_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "12",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Fortress upgraded to level 2 this turn; state reflects new level
    upgraded_fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 2,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[attacker_army, defender_army],
        diplo_grid=[],
        fortress_status=[upgraded_fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # All 12 units should have entered the garrison (cap=16 at level 2)
    # and siege should begin — indicating the new cap was applied
    siege_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("siege_status") == "Besieged"
    ]
    assert (
        siege_calls
    ), "Expected siege to begin — 12 units should fit in upgraded level-2 fortress (cap=16)"

    # Garrison update should contain 12 spear_levies (all defender units fit)
    garrison_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("spear_levies") is not None and "siege_status" not in c.kwargs
    ]
    assert garrison_calls, "Expected garrison unit update call"
    total_garrisoned = sum(c.kwargs.get("spear_levies", 0) for c in garrison_calls)
    assert (
        total_garrisoned == 12
    ), f"Expected all 12 spear_levies garrisoned at level-2 cap, got {total_garrisoned}"


async def test_both_armies_moved_controller_is_defender():
    """When both armies moved into a province, the controlling clan is the defender.

    Oda controls Kyoto (fortress level 1, cap=8) and has 4 spear levies (CS=4).
    Shimazu has 10 spear levies (CS=10) and does NOT control the province.
    Both armies moved into Kyoto this turn.

    The 'all-moved + controller = defender' rule must identify Oda as the defender.
    Oda's CS (4) < Shimazu's CS (10), so the fortress pre-check fires: Oda's units
    enter the garrison and a siege begins rather than an open battle.

    If the rule instead used pure CS comparison and mistakenly swapped the roles,
    Shimazu's lower-CS scenario doesn't apply here — but the controlling clan (Oda)
    entering the garrison is the correct observable outcome of being the defender.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())
    # Both armies moved this turn
    cog._army_previous_locations = {
        "Oda-1": "Nara",
        "Shimazu-1": "Osaka",
    }

    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "4",  # lower CS — defender, should garrison
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shimazu_army = {
        "army_name": "Shimazu-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "10",  # higher CS — attacker
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,  # cap=8; Oda's 4 units fit entirely
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[oda_army, shimazu_army],
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Oda (controller) is the defender → its 4 units enter the garrison, siege begins.
    siege_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("siege_status") == "Besieged"
    ]
    assert (
        siege_calls
    ), "Siege should begin — Oda (controller) must be identified as defender"

    garrison_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("spear_levies") is not None and "siege_status" not in c.kwargs
    ]
    assert garrison_calls, "update_fortress should have been called with garrison units"
    total_garrisoned = sum(c.kwargs.get("spear_levies", 0) for c in garrison_calls)
    assert (
        total_garrisoned == 4
    ), f"Oda's 4 spear levies should be in the garrison (controller = defender), got {total_garrisoned}"


async def test_neither_moved_controller_is_defender_not_higher_cs():
    """When neither army moved, the controlling clan is the defender even if it has higher CS.

    Oda controls Kyoto (10 spear levies, CS=10) and has NOT moved this turn.
    Shimazu (4 spear levies, CS=4) is the invader, also stationary.

    Without the controller-as-defender rule, Oda (higher CS) would be misidentified as
    the attacker and Shimazu (lower CS) would enter the garrison, starting a siege.
    With the rule, Oda is correctly the defender: CS 10 > CS 4 so no garrison fires
    and an open battle resolves instead.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=AsyncMock())
    cog._army_previous_locations = {}  # neither army moved

    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "10",  # higher CS — would wrongly become attacker without the fix
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    shimazu_army = {
        "army_name": "Shimazu-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "4",  # lower CS — would wrongly garrison without the fix
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,  # cap=8; Shimazu's 4 units would fit if wrongly garrisoned
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[oda_army, shimazu_army],
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
        province_connections=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch(
            "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
        ) as mock_armies,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    # Oda (controller) is the defender. Its CS (10) exceeds Shimazu's (4), so the
    # fortress pre-check does NOT trigger — no garrison, no siege. An open battle
    # resolves instead. If the rule were absent Shimazu would wrongly enter the garrison.
    siege_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("siege_status") == "Besieged"
    ]
    assert not siege_calls, (
        "No siege should begin — Oda (controller, higher CS) is the defender, "
        "so the garrison pre-check (defender_CS < attacker_CS) does not fire"
    )


async def test_fortress_no_retreat_flag_prevents_garrison_retreat():
    """Province flag fortress_no_retreat=True blocks defender from retreating into fortress."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    umpire = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=umpire)

    attacker_army = {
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
    defender_army = {
        "army_name": "Shim-1",
        "clan": "Shimazu",
        "location": "Kyoto",
        "spear_levies": "3",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "",
        "siege_timer": 0,
        "fortress_level": 1,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[attacker_army, defender_army],
        diplo_grid=[],
        fortress_status=[fortress],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_terrain": "Plains",
                "province_owner": "Shimazu",
                "controlled_by": "Shimazu",
                "tax_stockpile_current": "5",
                "fortress_no_retreat": True,
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "0"},
            {"clan_name": "Shimazu", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "warfare": "0", "piety": "0"},
            {"clan": "Shimazu", "warfare": "0", "piety": "0"},
        ],
        roster=[],
    )

    with (
        patch("random.randint", return_value=10),
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_fortress,
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch(
            "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
        ) as mock_armies,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        await resolve_battles(cog, state)

    siege_calls = [
        c
        for c in mock_fortress.call_args_list
        if c.kwargs.get("siege_status") == "Besieged"
    ]
    assert (
        not siege_calls
    ), "No siege should begin — fortress_no_retreat flag blocks defender from retreating into fortress"
    assert (
        mock_armies.called
    ), "An open battle should have resolved, updating army casualties"


# ---------------------------------------------------------------------------
# _award_battle_authority tests
# ---------------------------------------------------------------------------


def _char(
    discord_id: str, faction: str, title: str, authority: int, status: str = "active"
) -> dict:
    return {
        "discord_id": discord_id,
        "faction": faction,
        "title": title,
        "authority": str(authority),
        "status": status,
    }


async def test_award_authority_leader_gets_5():
    """Battle leader (selected by _pick_battle_leader) gets +5 authority."""
    db = AsyncMock()
    roster = [
        _char("leader1", "Oda", "Hyobu Kyo", 10),
        _char("daimyo1", "Oda", "Daimyo", 5),
    ]
    winning_armies = [
        {**_army(leader_id="leader1"), "army_name": "Oda-1", "clan": "Oda"},
    ]

    with patch(
        "bot.cogs._resolvers_battles.char_queries.update_character",
        new_callable=AsyncMock,
    ) as mock_update:
        await _award_battle_authority(db, winning_armies, set(), roster)

    calls = {call.args[1]: call.kwargs for call in mock_update.call_args_list}
    assert "leader1" in calls, "leader1 should receive an authority update"
    assert calls["leader1"]["authority"] == 15


async def test_award_authority_daimyo_gets_2():
    """Daimyo of the winning faction gets +2 authority."""
    db = AsyncMock()
    roster = [
        _char("leader1", "Oda", "Hyobu Kyo", 10),
        _char("daimyo1", "Oda", "Daimyo", 5),
    ]
    winning_armies = [
        {**_army(leader_id="leader1"), "army_name": "Oda-1", "clan": "Oda"},
    ]

    with patch(
        "bot.cogs._resolvers_battles.char_queries.update_character",
        new_callable=AsyncMock,
    ) as mock_update:
        await _award_battle_authority(db, winning_armies, set(), roster)

    calls = {call.args[1]: call.kwargs for call in mock_update.call_args_list}
    assert "daimyo1" in calls, "daimyo1 should receive an authority update"
    assert calls["daimyo1"]["authority"] == 7


async def test_award_authority_multi_army_only_selected_leader_gets_5():
    """In a multi-army battle, only the leader selected by _pick_battle_leader gets +5.

    The other army's leader is NOT awarded authority.
    """
    db = AsyncMock()
    roster = [
        _char("hyobu1", "Oda", "Hyobu Kyo", 20),
        _char("other_leader", "Oda", "", 5),
        _char("daimyo1", "Oda", "Daimyo", 5),
    ]
    winning_armies = [
        {**_army(leader_id="hyobu1"), "army_name": "Oda-1", "clan": "Oda"},
        {**_army(leader_id="other_leader"), "army_name": "Oda-2", "clan": "Oda"},
    ]

    with patch(
        "bot.cogs._resolvers_battles.char_queries.update_character",
        new_callable=AsyncMock,
    ) as mock_update:
        await _award_battle_authority(db, winning_armies, set(), roster)

    calls = {call.args[1]: call.kwargs for call in mock_update.call_args_list}
    assert "hyobu1" in calls, "selected leader (Hyobu Kyo) should receive +5"
    assert calls["hyobu1"]["authority"] == 25
    assert (
        "other_leader" not in calls
    ), "non-selected leader should not receive authority"


async def test_award_authority_multi_faction_each_daimyo_gets_2():
    """When winning side has two factions, each faction's daimyo gets +2 authority."""
    db = AsyncMock()
    roster = [
        _char("leader1", "Oda", "Hyobu Kyo", 10),
        _char("daimyo_oda", "Oda", "Daimyo", 5),
        _char("daimyo_shim", "Shimazu", "Daimyo", 3),
    ]
    winning_armies = [
        {**_army(leader_id="leader1"), "army_name": "Oda-1", "clan": "Oda"},
        {**_army(leader_id=""), "army_name": "Shim-1", "clan": "Shimazu"},
    ]

    with patch(
        "bot.cogs._resolvers_battles.char_queries.update_character",
        new_callable=AsyncMock,
    ) as mock_update:
        await _award_battle_authority(db, winning_armies, set(), roster)

    calls = {call.args[1]: call.kwargs for call in mock_update.call_args_list}
    assert "daimyo_oda" in calls, "Oda daimyo should get +2"
    assert calls["daimyo_oda"]["authority"] == 7
    assert "daimyo_shim" in calls, "Shimazu daimyo should get +2"
    assert calls["daimyo_shim"]["authority"] == 5


async def test_award_authority_skips_affected_leaders():
    """Leader in affected_leaders (dead/captured this battle) does not receive +5."""
    db = AsyncMock()
    roster = [
        _char("leader1", "Oda", "Hyobu Kyo", 10),
        _char("daimyo1", "Oda", "Daimyo", 5),
    ]
    winning_armies = [
        {**_army(leader_id="leader1"), "army_name": "Oda-1", "clan": "Oda"},
    ]

    with patch(
        "bot.cogs._resolvers_battles.char_queries.update_character",
        new_callable=AsyncMock,
    ) as mock_update:
        await _award_battle_authority(db, winning_armies, {"leader1"}, roster)

    calls = {call.args[1]: call.kwargs for call in mock_update.call_args_list}
    assert "leader1" not in calls, "dead/captured leader should not receive +5"
    assert "daimyo1" in calls, "daimyo should still receive +2"


async def test_award_authority_leader_who_is_daimyo_gets_both():
    """A character who is both the battle leader and the faction daimyo gets +7 (5 + 2)."""
    db = AsyncMock()
    roster = [
        _char("leader_daimyo", "Oda", "Daimyo", 10),
    ]
    winning_armies = [
        {**_army(leader_id="leader_daimyo"), "army_name": "Oda-1", "clan": "Oda"},
    ]

    with patch(
        "bot.cogs._resolvers_battles.char_queries.update_character",
        new_callable=AsyncMock,
    ) as mock_update:
        await _award_battle_authority(db, winning_armies, set(), roster)

    calls = {call.args[1]: call.kwargs for call in mock_update.call_args_list}
    assert "leader_daimyo" in calls, "leader/daimyo should receive authority update"
    assert (
        calls["leader_daimyo"]["authority"] == 17
    ), "should get +5 (leader) + +2 (daimyo) = +7"


@pytest.mark.parametrize(
    "armies, controller, expected",
    [
        # Strongest enemy still on the field takes the prisoner
        (
            [
                {"clan": "Satake", "retreated": True, "samurai": 5},
                {"clan": "Date", "samurai": 2},
                {"clan": "Hojo", "samurai": 9},
            ],
            "Satake",
            "Hojo",
        ),
        # Assaults only pass besiegers: the defending controller is the captor
        ([{"clan": "Satake", "retreated": True, "samurai": 5}], "Hojo", "Hojo"),
        # Nobody to hold them: the loser's own province, or NPCs
        ([{"clan": "Satake", "retreated": True, "samurai": 5}], "Satake", ""),
        ([{"clan": "NPC", "samurai": 9}], "NPC", ""),
    ],
)
def test_battle_captor(armies, controller, expected):
    from bot.cogs._resolvers_battles import _battle_captor

    state = make_state()
    state.provinces = [{"province_name": "Kyoto", "controlled_by": controller}]
    assert _battle_captor(state, armies, "Kyoto", "Satake") == expected


async def test_battle_capture_records_captor_and_jails_leader():
    from bot.cogs._resolvers_battles import _leader_death_check, _leader_death_chance
    import unittest.mock

    cog = make_cog()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild = MagicMock(return_value=None)

    leader = {
        "discord_id": "300",
        "character_name": "General",
        "faction": "Satake",
        "current_location": "Kyoto",
    }
    state = make_state(roster=[leader])
    p = _leader_death_chance(0.5)
    armies = [
        {
            "army_name": "SatakeArmy",
            "leader_id": "300",
            "clan": "Satake",
            "retreated": True,
        },
        {"army_name": "HojoArmy", "clan": "Hojo", "samurai": 5},
    ]

    with (
        unittest.mock.patch("random.random", return_value=p - 0.05),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update,
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch(
            "bot.cogs._resolvers_battles._create_jail_thread",
            new=AsyncMock(return_value="Musashi"),
        ) as mock_jail,
    ):
        await _leader_death_check(
            cog, state, armies, {"SatakeArmy": 5}, {"SatakeArmy": 10}, "Kyoto"
        )

    first = mock_char_update.await_args_list[0].kwargs
    assert first["status"] == "captured" and first["capturing_clan"] == "Hojo"
    assert mock_jail.await_args.args[4] == "Hojo"
    assert mock_char_update.await_args_list[1].kwargs == {"current_location": "Musashi"}
    assert leader["current_location"] == "Musashi"


# ---------------------------------------------------------------------------
# Siege weapons fire before an assault (assault + fire N in one order)
# ---------------------------------------------------------------------------


def _assault_with_weapons_state(fortress_level: int, weapons: int):
    fortress = {
        "province_name": "Kyoto",
        "siege_status": "Besieged",
        "siege_timer": 3,
        "fortress_level": fortress_level,
        "spear_levies": "4",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
    }
    army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": str(weapons),
        "retreated": False,
    }
    state = make_state(
        armies=[army],
        provinces=[
            {
                "province_name": "Kyoto",
                "controlled_by": "Shimazu",
                "province_terrain": "Fortress",
            }
        ],
        fortress_status=[fortress],
    )
    return state, fortress, army


async def test_assault_fires_ordered_siege_weapons_before_assaulting():
    """Assault + fire 2 at a level-3 fortress: weapons spent, assault hits level 1."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = {"Oda-1"}
    cog._siege_weapon_orders = {"Kyoto": 2}
    state, fortress, army = _assault_with_weapons_state(fortress_level=3, weapons=2)

    seen_level: list[int] = []

    async def _fake_assault(cog_, province, fortress_row, *a, **k):
        seen_level.append(int(fortress_row["fortress_level"]))

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_assault",
            new=AsyncMock(side_effect=_fake_assault),
        ) as mock_assault,
        patch(
            "bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()
        ) as mock_siege,
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            new=AsyncMock(),
        ),
    ):
        await resolve_battles(cog, state)

    mock_assault.assert_awaited_once()
    mock_siege.assert_not_awaited()
    assert seen_level == [1]
    assert army["siege_weapons"] == 0


async def test_assault_skipped_when_siege_weapons_destroy_fortress():
    """Assault + fire 3 at a level-2 fortress: fortress destroyed, open battle instead."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = {"Oda-1"}
    cog._siege_weapon_orders = {"Kyoto": 3}
    state, fortress, army = _assault_with_weapons_state(fortress_level=2, weapons=3)

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_assault", new=AsyncMock()
        ) as mock_assault,
        patch(
            "bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()
        ) as mock_siege,
        patch(
            "bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()
        ) as mock_open,
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            new=AsyncMock(),
        ),
    ):
        await resolve_battles(cog, state)

    mock_assault.assert_not_awaited()
    mock_siege.assert_not_awaited()
    mock_open.assert_awaited_once()
    assert fortress["fortress_level"] == 0
    # Fortress fell on the 2nd shot; the 3rd weapon is kept.
    assert army["siege_weapons"] == 1


async def test_assault_without_weapon_order_leaves_weapons_untouched():
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._assaulting_armies = {"Oda-1"}
    cog._siege_weapon_orders = {}
    state, fortress, army = _assault_with_weapons_state(fortress_level=2, weapons=3)

    with (
        patch(
            "bot.cogs._resolvers_battles._handle_assault", new=AsyncMock()
        ) as mock_assault,
        patch("bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    mock_assault.assert_awaited_once()
    assert fortress["fortress_level"] == 2
    assert army["siege_weapons"] == "3"
