from __future__ import annotations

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
    return cog


def make_state(clans=None, provinces=None):
    from bot.cogs.resolvers import GameState

    return GameState(
        clans=list(clans or []),
        provinces=list(provinces or []),
        current_turn=1,
    )


def make_province(name: str, owner: str, *, has_court: bool = False, **kwargs) -> dict:
    slots = {f"building_slot_{i}": "" for i in range(1, 6)}
    if has_court:
        slots["building_slot_1"] = "Court"
    return {"province_name": name, "province_owner": owner, **slots, **kwargs}


# ---------------------------------------------------------------------------
# _apply_passive_court_mon
# ---------------------------------------------------------------------------


async def test_court_grants_owned_provinces_divided_by_2():
    """Clan with Court and 4 owned provinces receives 2 Mon passively."""
    clan = {"clan_name": "Oda", "treasury_mon": 10}
    provinces = [
        make_province("Kyoto", "Oda", has_court=True),
        make_province("Osaka", "Oda"),
        make_province("Nara", "Oda"),
        make_province("Ise", "Oda"),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    assert (
        clan["treasury_mon"] == 12
    ), f"Expected 10 + (4 // 2) = 12, got {clan['treasury_mon']}"


async def test_court_grants_floor_division_for_odd_province_count():
    """Clan with Court and 5 owned provinces receives 2 Mon (floor of 5/2)."""
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    provinces = [
        make_province("Kyoto", "Oda", has_court=True),
        make_province("Osaka", "Oda"),
        make_province("Nara", "Oda"),
        make_province("Ise", "Oda"),
        make_province("Kii", "Oda"),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    assert (
        clan["treasury_mon"] == 2
    ), f"Expected 0 + (5 // 2) = 2, got {clan['treasury_mon']}"


async def test_no_court_no_passive_mon():
    """Clan without a Court receives no passive Mon."""
    clan = {"clan_name": "Oda", "treasury_mon": 5}
    provinces = [
        make_province("Kyoto", "Oda"),
        make_province("Osaka", "Oda"),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    assert (
        clan["treasury_mon"] == 5
    ), f"Expected no change (5), got {clan['treasury_mon']}"


async def test_court_in_non_owned_province_does_not_grant_mon():
    """Court in a province not owned by the clan does not grant passive Mon."""
    clan = {"clan_name": "Oda", "treasury_mon": 5}
    provinces = [
        make_province("Kyoto", "Mori", has_court=True),  # Court belongs to Mori
        make_province("Osaka", "Oda"),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    assert (
        clan["treasury_mon"] == 5
    ), f"Oda has no Court in owned province — expected 5, got {clan['treasury_mon']}"


async def test_court_only_counts_provinces_owned_by_court_clan():
    """Only provinces owned by the clan with the Court count toward the bonus."""
    oda_clan = {"clan_name": "Oda", "treasury_mon": 0}
    mori_clan = {"clan_name": "Mori", "treasury_mon": 0}
    provinces = [
        make_province("Kyoto", "Oda", has_court=True),  # Oda owns Court here
        make_province("Osaka", "Oda"),  # Oda-owned: counts
        make_province("Nara", "Mori"),  # Mori-owned: does NOT count for Oda
        make_province("Ise", "Mori", has_court=True),  # Mori Court
        make_province("Kii", "Mori"),  # Mori-owned: counts for Mori
    ]
    state = make_state(clans=[oda_clan, mori_clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    # Oda owns 2 provinces → 2 // 2 = 1
    assert (
        oda_clan["treasury_mon"] == 1
    ), f"Oda: 2 owned provinces → +1 Mon, got {oda_clan['treasury_mon']}"
    # Mori owns 2 provinces → 2 // 2 = 1
    assert (
        mori_clan["treasury_mon"] == 1
    ), f"Mori: 2 owned provinces → +1 Mon, got {mori_clan['treasury_mon']}"


async def test_court_updates_state_clans_in_memory():
    """_apply_passive_court_mon updates the clan dict in state.clans in-memory."""
    clan = {"clan_name": "Oda", "treasury_mon": 8}
    provinces = [
        make_province("Kyoto", "Oda", has_court=True),
        make_province("Osaka", "Oda"),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    assert (
        state.clans[0]["treasury_mon"] == 9
    ), "In-memory clan row should reflect the new treasury total"


async def test_court_posts_to_orders_channel():
    """_apply_passive_court_mon posts a notification to the clan's orders channel."""
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    provinces = [
        make_province("Kyoto", "Oda", has_court=True),
        make_province("Osaka", "Oda"),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()
    orders_channel = MagicMock()
    cog._get_named_channel.return_value = orders_channel

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_court_mon(state)

    cog._post_to_channel.assert_called_once()
    call_args = cog._post_to_channel.call_args
    assert "Oda" in call_args[0][1]
    assert "1" in call_args[0][1]  # 2 provinces // 2 = 1 Mon
