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


def make_province(
    name: str, owner: str, *, has_firearm_maker: bool = False, **kwargs
) -> dict:
    slots = {f"building_slot_{i}": "" for i in range(1, 6)}
    if has_firearm_maker:
        slots["building_slot_1"] = "Firearm Maker"
    return {"province_name": name, "province_owner": owner, **slots, **kwargs}


# ---------------------------------------------------------------------------
# _apply_passive_firearm_maker_guns
# ---------------------------------------------------------------------------


async def test_firearm_maker_adds_one_gun_per_turn():
    """A clan with one Firearm Maker building gains +1 gun per turn."""
    clan = {"clan_name": "Oda", "gun_stockpile": 3}
    provinces = [make_province("Kyoto", "Oda", has_firearm_maker=True)]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        clan["gun_stockpile"] == 4
    ), f"Expected 3 + 1 = 4, got {clan['gun_stockpile']}"


async def test_firearm_maker_stacks_across_provinces():
    """A clan with two Firearm Maker buildings gains +2 guns per turn."""
    clan = {"clan_name": "Oda", "gun_stockpile": 0}
    provinces = [
        make_province("Kyoto", "Oda", has_firearm_maker=True),
        make_province("Osaka", "Oda", has_firearm_maker=True),
    ]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        clan["gun_stockpile"] == 2
    ), f"Expected 0 + 2 = 2, got {clan['gun_stockpile']}"


async def test_no_firearm_maker_no_gun_gain():
    """A clan with no Firearm Maker building gains no guns."""
    clan = {"clan_name": "Oda", "gun_stockpile": 5}
    provinces = [make_province("Kyoto", "Oda")]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        clan["gun_stockpile"] == 5
    ), f"Expected no change (5), got {clan['gun_stockpile']}"


async def test_firearm_maker_in_non_owned_province_does_not_grant_guns():
    """Firearm Maker in a province not owned by the clan does not grant guns."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 2}
    provinces = [
        make_province("Kyoto", "Mori", has_firearm_maker=True),  # owned by Mori
        make_province("Osaka", "Oda"),
    ]
    state = make_state(clans=[oda_clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        oda_clan["gun_stockpile"] == 2
    ), f"Oda does not own the Firearm Maker province — expected 2, got {oda_clan['gun_stockpile']}"


async def test_firearm_maker_in_any_building_slot_counts():
    """Firearm Maker grants guns regardless of which building slot it occupies."""
    clan = {"clan_name": "Oda", "gun_stockpile": 0}
    province = make_province("Kyoto", "Oda")
    province["building_slot_3"] = "Firearm Maker"
    state = make_state(clans=[clan], provinces=[province])
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        clan["gun_stockpile"] == 1
    ), f"Expected 0 + 1 = 1 (slot 3), got {clan['gun_stockpile']}"


async def test_firearm_maker_updates_state_in_memory():
    """_apply_passive_firearm_maker_guns updates the clan dict in state.clans in-memory."""
    clan = {"clan_name": "Oda", "gun_stockpile": 7}
    provinces = [make_province("Kyoto", "Oda", has_firearm_maker=True)]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        state.clans[0]["gun_stockpile"] == 8
    ), "In-memory clan row should reflect the new gun_stockpile total"


async def test_firearm_maker_each_clan_receives_independent_bonus():
    """Each clan's Firearm Maker buildings produce guns independently."""
    oda_clan = {"clan_name": "Oda", "gun_stockpile": 0}
    mori_clan = {"clan_name": "Mori", "gun_stockpile": 10}
    provinces = [
        make_province("Kyoto", "Oda", has_firearm_maker=True),
        make_province("Osaka", "Mori", has_firearm_maker=True),
        make_province("Nara", "Mori", has_firearm_maker=True),
    ]
    state = make_state(clans=[oda_clan, mori_clan], provinces=provinces)
    cog = make_cog()

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    assert (
        oda_clan["gun_stockpile"] == 1
    ), f"Oda: 1 Firearm Maker → +1, got {oda_clan['gun_stockpile']}"
    assert (
        mori_clan["gun_stockpile"] == 12
    ), f"Mori: 2 Firearm Makers → +2, got {mori_clan['gun_stockpile']}"


async def test_firearm_maker_posts_to_orders_channel():
    """_apply_passive_firearm_maker_guns posts a notification to the clan's orders channel."""
    clan = {"clan_name": "Oda", "gun_stockpile": 0}
    provinces = [make_province("Kyoto", "Oda", has_firearm_maker=True)]
    state = make_state(clans=[clan], provinces=provinces)
    cog = make_cog()
    orders_channel = MagicMock()
    cog._get_named_channel.return_value = orders_channel

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await cog._apply_passive_firearm_maker_guns(state)

    cog._post_to_channel.assert_called_once()
    call_args = cog._post_to_channel.call_args
    assert "Oda" in call_args[0][1]
    assert "1" in call_args[0][1]
