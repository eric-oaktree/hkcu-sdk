from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_UNIT_COLS = (
    "spear_levies",
    "sword_levies",
    "archer_levies",
    "cavalry",
    "firearm_levies",
    "samurai",
    "siege_weapons",
)


def make_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.db = MagicMock()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._add_levies_to_province_army = AsyncMock()
    return cog


def make_state(
    clans=None, knowledge=None, roster=None, armies=None, provinces=None, winter=False
):
    from bot.cogs.resolvers import GameState

    return GameState(
        clans=list(clans or []),
        knowledge=list(knowledge or []),
        roster=list(roster or []),
        armies=list(armies or []),
        provinces=list(provinces or []),
        winter=winter,
        current_turn=1,
    )


def make_army(name: str, location: str, clan: str, total_units: int) -> dict:
    return {
        "army_name": name,
        "location": location,
        "clan": clan,
        "spear_levies": total_units,
        **{col: 0 for col in _UNIT_COLS if col != "spear_levies"},
    }


# ---------------------------------------------------------------------------
# _apply_passive_development_levies — levy_mode behaviour
# ---------------------------------------------------------------------------


async def test_passive_dev_skips_clans_below_development_6():
    """Clans with Development < 6 receive no passive levy bonus."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 5}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_not_called()


async def test_passive_dev_winter_skips_levy_and_posts_message():
    """During winter the bonus posts a message and skips levy creation."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        winter=True,
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_not_called()
    cog._post_to_channel.assert_called_once()
    msg = cog._post_to_channel.call_args.args[1]
    assert "winter" in msg.lower()


async def test_passive_dev_new_army_mode_creates_new_army():
    """levy_mode='new_army' (default) always creates a new army.

    _add_levies_to_province_army must be called without a target_army_name.
    """
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=[make_army("Army A", "Kyoto", "Oda", 5)],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs.get("target_army_name") is None
    assert kwargs["levy_column"] == "spear_levies"
    assert kwargs["units_recruited"] == 3


async def test_passive_dev_missing_levy_mode_defaults_to_new_army():
    """Clan rows without a levy_mode key behave like new_army mode."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto"}],  # no levy_mode key
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=[make_army("Army A", "Kyoto", "Oda", 5)],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs.get("target_army_name") is None


async def test_passive_dev_largest_army_mode_targets_largest_army_at_capital():
    """levy_mode='largest_army' passes the largest army at the capital as target.

    Two armies sit at the capital; the one with more total units must be chosen.
    """
    cog = make_cog()
    armies = [
        make_army("Small Force", "Kyoto", "Oda", 2),
        make_army("Big Force", "Kyoto", "Oda", 10),
    ]
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "largest_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=armies,
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert (
        kwargs["target_army_name"] == "Big Force"
    ), f"Expected 'Big Force' (largest army), got {kwargs.get('target_army_name')!r}"


async def test_passive_dev_largest_army_mode_ignores_armies_not_at_capital():
    """largest_army mode must not select armies outside the capital province."""
    cog = make_cog()
    armies = [
        make_army("Away Army", "Osaka", "Oda", 20),  # large but not at capital
        make_army("Home Army", "Kyoto", "Oda", 3),
    ]
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "largest_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=armies,
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Home Army"


async def test_passive_dev_largest_army_mode_ignores_enemy_armies_at_capital():
    """largest_army mode must not select enemy armies occupying the capital."""
    cog = make_cog()
    armies = [
        make_army("Enemy Force", "Kyoto", "Takeda", 50),
        make_army("Own Force", "Kyoto", "Oda", 4),
    ]
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "largest_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=armies,
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Own Force"


async def test_passive_dev_largest_army_mode_no_armies_at_capital_creates_new():
    """largest_army mode falls back to a new army when none exist at the capital."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "largest_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=[],  # no armies
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert (
        kwargs.get("target_army_name") is None
    ), "Should fall back to new army when none exist at capital"


async def test_passive_dev_skips_levy_when_capital_not_owned_by_faction():
    """No bonus levies when the capital province is owned by a different faction."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_owner": "Takeda",
                "controlled_by": "Takeda",
            }
        ],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_not_called()


async def test_passive_dev_skips_levy_when_capital_owned_but_not_controlled():
    """No bonus levies when the capital is owned by the faction but controlled by an enemy."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_owner": "Oda",
                "controlled_by": "Takeda",
            }
        ],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_not_called()


async def test_passive_dev_grants_levy_when_capital_owned_and_controlled():
    """Bonus levies spawn when the capital is both owned and controlled by the faction."""
    cog = make_cog()
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_owner": "Oda",
                "controlled_by": "Oda",
            }
        ],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    cog._add_levies_to_province_army.assert_awaited_once()


@pytest.mark.parametrize(
    "building_slot,expected_column",
    [
        ("Forge", "sword_levies"),
        ("Bowyer", "archer_levies"),
        ("Stables", "cavalry"),
        (None, "spear_levies"),
    ],
)
async def test_passive_dev_levy_type_follows_capital_buildings(
    building_slot, expected_column
):
    """Passive dev levies use the same unit type as a recruit order at the capital."""
    cog = make_cog()
    capital_province = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "building_slot_1": building_slot or "",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "new_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        provinces=[capital_province],
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["levy_column"] == expected_column, (
        f"Expected {expected_column!r} for building={building_slot!r}, "
        f"got {kwargs['levy_column']!r}"
    )


async def test_passive_dev_largest_army_totals_all_unit_types():
    """Largest army selection sums all unit column types, not just spear_levies."""
    cog = make_cog()
    armies = [
        {
            "army_name": "Cavalry Force",
            "location": "Kyoto",
            "clan": "Oda",
            "spear_levies": 0,
            "sword_levies": 0,
            "archer_levies": 0,
            "cavalry": 8,
            "firearm_levies": 0,
            "samurai": 0,
            "siege_weapons": 0,
        },
        {
            "army_name": "Spear Rabble",
            "location": "Kyoto",
            "clan": "Oda",
            "spear_levies": 3,
            "sword_levies": 0,
            "archer_levies": 0,
            "cavalry": 0,
            "firearm_levies": 0,
            "samurai": 0,
            "siege_weapons": 0,
        },
    ]
    state = make_state(
        knowledge=[{"clan": "Oda", "development": 6}],
        clans=[{"clan_name": "Oda", "capital": "Kyoto", "levy_mode": "largest_army"}],
        roster=[{"discord_id": "1", "faction": "Oda"}],
        armies=armies,
    )

    await cog._apply_passive_development_levies(state, {"Oda"})

    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Cavalry Force"


async def test_passive_dev_new_army_has_no_leader():
    """A clan member elsewhere must not be put in command of the free levies."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    cog._add_levies_to_province_army = (
        ResolversCog._add_levies_to_province_army.__get__(cog)
    )
    state = make_state(
        clans=[{"clan_name": "Oda", "capital": "Owari", "levy_mode": "new_army"}],
        knowledge=[{"clan": "Oda", "development": 6}],
        roster=[{"discord_id": "1", "faction": "Oda", "current_location": "Kyoto"}],
    )

    with patch(
        "bot.services.queries.armies.create_army", new_callable=AsyncMock
    ) as create:
        await cog._apply_passive_development_levies(state)

    create.assert_awaited_once()
    assert create.call_args.args[1]["leader_id"] == ""
    assert state.armies[0]["leader_id"] == ""
