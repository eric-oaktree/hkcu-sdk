"""Tests for _clear_stale_leaders (resolution step 3.6)."""

import pytest
from bot.cogs.resolvers import _clear_stale_leaders


def _army(name, location, leader_id):
    return {"army_name": name, "location": location, "leader_id": leader_id}


def test_move_army_clears_leadership_of_other_armies():
    """Regression: Mori Kazuma marched Bizen Brotherhood to Omi but stayed leader of
    holding force 2 in Noto, and was killed in the Noto battle."""
    roster = [
        {
            "discord_id": "1",
            "mission": "move_army",
            "location": "Omi",
            "current_location": "Noto",
            "order_meta": "Bizen Brotherhood",
        }
    ]
    armies = [
        _army("holding force 2", "Noto", "1"),
        _army("Bizen Brotherhood", "Noto", "1"),
    ]
    updates = _clear_stale_leaders(roster, armies)
    assert updates == [("holding force 2", {"leader_id": ""})]
    assert armies[0]["leader_id"] == ""
    assert armies[1]["leader_id"] == "1"


def test_move_army_keeps_leadership_of_moving_army():
    roster = [
        {
            "discord_id": "1",
            "mission": "move_army",
            "location": "Omi",
            "current_location": "Noto",
            "order_meta": "Bizen Brotherhood",
        }
    ]
    armies = [_army("Bizen Brotherhood", "Noto", "1")]
    assert _clear_stale_leaders(roster, armies) == []
    assert armies[0]["leader_id"] == "1"


def test_move_army_with_empty_order_meta_leaves_leadership():
    roster = [
        {"discord_id": "1", "mission": "move_army", "location": "Omi", "order_meta": ""}
    ]
    armies = [_army("holding force 2", "Noto", "1")]
    assert _clear_stale_leaders(roster, armies) == []
    assert armies[0]["leader_id"] == "1"


def test_non_move_mission_elsewhere_clears_leader():
    roster = [
        {"discord_id": "1", "mission": "administrate_province", "location": "Kaga"}
    ]
    armies = [_army("a", "Noto", "1")]
    assert _clear_stale_leaders(roster, armies) == [("a", {"leader_id": ""})]


def test_non_move_mission_same_province_keeps_leader():
    roster = [
        {"discord_id": "1", "mission": "administrate_province", "location": "Noto"}
    ]
    armies = [_army("a", "Noto", "1")]
    assert _clear_stale_leaders(roster, armies) == []
    assert armies[0]["leader_id"] == "1"


def test_idle_character_uses_current_location():
    roster = [
        {"discord_id": "1", "mission": "", "location": "", "current_location": "Kaga"}
    ]
    armies = [_army("a", "Noto", "1"), _army("b", "Kaga", "1")]
    assert _clear_stale_leaders(roster, armies) == [("a", {"leader_id": ""})]


def test_other_characters_armies_untouched():
    roster = [
        {
            "discord_id": "1",
            "mission": "move_army",
            "location": "Omi",
            "order_meta": "mine",
        }
    ]
    armies = [_army("mine", "Noto", "1"), _army("theirs", "Noto", "2")]
    assert _clear_stale_leaders(roster, armies) == []
    assert armies[1]["leader_id"] == "2"


@pytest.mark.parametrize("status", ["captured", "Captured", "dead"])
def test_unavailable_leader_is_cleared_even_when_colocated(status):
    roster = [{"discord_id": "1", "status": status, "current_location": "Mino"}]
    armies = [{"army_name": "a", "leader_id": "1", "location": "Mino"}]
    assert _clear_stale_leaders(roster, armies) == [("a", {"leader_id": ""})]
    assert armies[0]["leader_id"] == ""


def test_drop_unavailable_orders_only_touches_dead_and_captured():
    from bot.cogs.resolvers import _drop_unavailable_orders

    prisoner = {
        "discord_id": "1",
        "status": "captured",
        "mission": "move_army",
        "location": "Mino",
        "order_meta": "a",
    }
    active = {"discord_id": "2", "status": "active", "mission": "tax_province"}
    idle_prisoner = {"discord_id": "3", "status": "captured", "mission": ""}

    updates = _drop_unavailable_orders([prisoner, active, idle_prisoner])

    cleared = {"location": "", "mission": "", "order_meta": ""}
    assert updates == [("1", cleared)]
    assert prisoner["mission"] == "" and active["mission"] == "tax_province"
