import pytest
from bot.cogs._resolvers_econ import _trade_target_bonuses
from bot.game import game


def test_china_bonuses():
    bonus = _trade_target_bonuses("China")
    assert bonus["mon"] == 2
    assert bonus["knowledge"] == 0
    assert bonus["rep"] == -1
    assert not bonus["guns_allowed"]


def test_dutch_allows_guns():
    bonus = _trade_target_bonuses("Dutch")
    assert bonus["guns_allowed"]
    assert bonus["knowledge"] == 1
    assert bonus["rep"] == -2


def test_portuguese_allows_guns():
    bonus = _trade_target_bonuses("Portuguese")
    assert bonus["guns_allowed"]
    assert bonus["mon"] == 2
    assert bonus["rep"] == -2


def test_korean_bonuses():
    bonus = _trade_target_bonuses("Korea")
    assert bonus["knowledge"] == 1
    assert not bonus["guns_allowed"]
    assert bonus["rep"] == -1


def test_domestic_target_no_guns():
    bonus = _trade_target_bonuses("Oda")  # any non-foreign name = domestic
    assert not bonus["guns_allowed"]
    assert "Oda" not in game().trade_partners


def test_foreign_targets_list():
    assert "China" in game().trade_partners
    assert "Dutch" in game().trade_partners
    assert "Portuguese" in game().trade_partners
    assert "Korea" in game().trade_partners


# ---------------------------------------------------------------------------
# Resolver integration tests
# ---------------------------------------------------------------------------

from unittest.mock import AsyncMock, MagicMock, patch

from tests.conftest import make_mock_db


def _make_character(
    trade_target="Dutch", guns=0, army="", faction="Oda", province="Edo"
):
    return {
        "discord_id": "1",
        "character_name": "Test",
        "faction": faction,
        "location": province,
        "current_location": province,
        "mission": "lead_trade_mission",
        "order_meta": f"{guns};{army};{trade_target}",
        "status": "active",
    }


def _make_state(province_owner="Oda", buildings=None):
    buildings = buildings or []
    slots = {
        f"building_slot_{i+1}": (buildings[i] if i < len(buildings) else "")
        for i in range(5)
    }
    province = {
        "province_name": "Edo",
        "province_owner": province_owner,
        "controlled_by": province_owner,
        "unit_produced_type": "spear_levies",
        **slots,
    }
    state = MagicMock()
    state.provinces = [province]
    state.clans = [{"clan_name": "Oda", "treasury_mon": 10, "reputation_score": 0}]
    state.knowledge = [{"clan": "Oda", "knowledge": 0}]
    state.winter = False
    state.armies = []
    state.buildings = []
    return state


def _make_cog(mock_db):
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._add_levies_to_province_army = AsyncMock()
    return cog


@pytest.mark.asyncio
async def test_dutch_route_applies_rep_penalty():
    mock_db, _ = make_mock_db()
    with (
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ) as mock_rep,
    ):
        char = _make_character(trade_target="Dutch", guns=2)
        state = _make_state()
        from bot.cogs._resolvers_econ import resolve_lead_trade_mission

        await resolve_lead_trade_mission(_make_cog(mock_db), [char], state)
        mock_rep.assert_called_once()
        assert mock_rep.call_args[1]["delta"] == -2  # Dutch rep penalty


@pytest.mark.asyncio
async def test_china_route_forces_guns_to_zero():
    mock_db, _ = make_mock_db()
    with (
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
    ):
        # guns=3 requested but China route must force guns to 0
        char = _make_character(trade_target="China", guns=3)
        state = _make_state()
        from bot.cogs._resolvers_econ import resolve_lead_trade_mission

        await resolve_lead_trade_mission(_make_cog(mock_db), [char], state)
        # Base 1 mon + China +2 bonus = 3 earned, no gun deduction (guns blocked).
        clan = next(c for c in state.clans if c.get("clan_name") == "Oda")
        assert clan["treasury_mon"] == 13


# ---------------------------------------------------------------------------
# Wharf levy targeting
# ---------------------------------------------------------------------------


async def _resolve_wharf_trade(*, levy_mode, armies, order_army=""):
    """Run a Wharf trade at Edo and return the levy helper's kwargs."""
    from bot.cogs._resolvers_econ import resolve_lead_trade_mission

    mock_db, _ = make_mock_db()
    cog = _make_cog(mock_db)
    state = _make_state(buildings=["Wharf"])
    state.armies = armies
    if levy_mode:
        state.clans[0]["levy_mode"] = levy_mode
    char = _make_character(trade_target="China", army=order_army)
    with (
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
    ):
        await resolve_lead_trade_mission(cog, [char], state)
    cog._add_levies_to_province_army.assert_awaited_once()
    return cog._add_levies_to_province_army.call_args.kwargs


_EDO_ARMIES = [
    {"army_name": "Small", "location": "Edo", "clan": "Oda", "spear_levies": 2},
    {"army_name": "Big", "location": "Edo", "clan": "Oda", "cavalry": 5},
    {"army_name": "Elsewhere", "location": "Kyoto", "clan": "Oda", "cavalry": 50},
    {"army_name": "Enemy", "location": "Edo", "clan": "Takeda", "cavalry": 50},
]


@pytest.mark.asyncio
async def test_wharf_largest_army_mode_targets_largest_own_army_in_province():
    kwargs = await _resolve_wharf_trade(levy_mode="largest_army", armies=_EDO_ARMIES)
    assert kwargs["target_army_name"] == "Big"


@pytest.mark.asyncio
async def test_wharf_largest_army_mode_without_army_creates_new():
    kwargs = await _resolve_wharf_trade(levy_mode="largest_army", armies=[])
    assert kwargs["target_army_name"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("levy_mode", ["new_army", None])
async def test_wharf_new_army_mode_creates_new(levy_mode):
    kwargs = await _resolve_wharf_trade(levy_mode=levy_mode, armies=_EDO_ARMIES)
    assert kwargs["target_army_name"] is None


@pytest.mark.asyncio
async def test_wharf_army_named_on_order_overrides_levy_mode():
    kwargs = await _resolve_wharf_trade(
        levy_mode="largest_army", armies=_EDO_ARMIES, order_army="Small"
    )
    assert kwargs["target_army_name"] == "Small"
