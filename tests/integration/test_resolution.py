"""Integration tests for bot/cogs/state.py (StateCog) and bot/cogs/resolvers.py (ResolversCog)."""

from __future__ import annotations

import pytest

from bot.cogs.state import StateCog
from bot.cogs.resolvers import ResolversCog
from bot.services.queries import game_state as gs_queries
from bot.services.queries import provinces as prov_queries

pytestmark = pytest.mark.integration

ADMIN_USER_ID = 100000000000000002


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_state_cog(bot) -> StateCog:
    return StateCog(bot)


def _make_resolvers_cog(bot) -> ResolversCog:
    return ResolversCog(bot)


# ---------------------------------------------------------------------------
# StateCog — /state lock
# ---------------------------------------------------------------------------


async def test_lock_command(db, seed_data, make_bot, make_interaction, admin_user_id):
    """Admin calling /state lock locked=True sets the DB locked flag."""
    bot = make_bot(admin_ids=[admin_user_id])
    cog = _make_state_cog(bot)
    interaction = make_interaction(admin_user_id, bot)

    # Record original value so we can restore it.
    original_gs = await gs_queries.get_game_state(db)
    original_locked = original_gs.get("locked", False) if original_gs else False

    try:
        await cog.lock.callback(cog, interaction, locked=True)

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "locked" in msg.lower()

        # Verify the DB was updated.
        gs = await gs_queries.get_game_state(db)
        assert gs is not None
        assert gs["locked"] is True

        # Also verify bot attribute was updated.
        assert bot.game_locked is True
    finally:
        await gs_queries.set_locked(db, original_locked)
        bot.game_locked = original_locked


async def test_unlock_command(db, seed_data, make_bot, make_interaction, admin_user_id):
    """Admin calling /state lock locked=False clears the DB locked flag."""
    bot = make_bot(admin_ids=[admin_user_id])
    cog = _make_state_cog(bot)
    interaction = make_interaction(admin_user_id, bot)

    original_gs = await gs_queries.get_game_state(db)
    original_locked = original_gs.get("locked", False) if original_gs else False

    # Pre-set to True so unlocking produces a visible change.
    await gs_queries.set_locked(db, True)
    try:
        await cog.lock.callback(cog, interaction, locked=False)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "unlocked" in msg.lower()

        gs = await gs_queries.get_game_state(db)
        assert gs is not None
        assert gs["locked"] is False
        assert bot.game_locked is False
    finally:
        await gs_queries.set_locked(db, original_locked)


# ---------------------------------------------------------------------------
# StateCog — /state recalculate
# ---------------------------------------------------------------------------


async def test_recalculate_command(
    db, seed_data, make_bot, make_interaction, admin_user_id
):
    """Admin calling /state recalculate runs province stat derivation and confirms success."""
    bot = make_bot(admin_ids=[admin_user_id])
    cog = _make_state_cog(bot)
    bot.cogs = {"ResolversCog": _make_resolvers_cog(bot)}
    interaction = make_interaction(admin_user_id, bot)

    await cog.recalculate.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "recalculated" in msg.lower()


async def test_recalculate_updates_province_stats(db, seed_data, make_bot):
    """set_province_stats() writes derived columns to all province rows."""
    bot = make_bot()
    cog = _make_state_cog(bot)

    # Fetch a province before recalculation to ensure we can compare after.
    province = seed_data["first_province"]
    province_name = province["province_name"]

    # Run the setter directly (without the Discord interaction layer).
    await cog.set_province_stats()

    # Verify the province row still exists and has expected derived columns present.
    updated = await prov_queries.get_province(db, province_name)
    assert updated is not None
    # These columns must be set (not None) after a recalculate.
    for col in ("unit_produced_type", "tax_regen_per_turn", "tax_stockpile_cap"):
        assert (
            updated.get(col) is not None
        ), f"Expected {col!r} to be set after recalculate"


# ---------------------------------------------------------------------------
# ResolversCog — _fetch_game_state
# ---------------------------------------------------------------------------


async def test_fetch_game_state(db, seed_data, make_bot):
    """_fetch_game_state returns a populated GameState from the seeded DB."""
    bot = make_bot()
    cog = _make_resolvers_cog(bot)

    state = await cog._fetch_game_state()

    assert len(state.clans) >= 1, "Expected at least one clan in game state"
    assert len(state.provinces) >= 1, "Expected at least one province in game state"
    assert state.current_turn >= 1, "Expected current_turn to be a positive integer"
    assert state.current_year >= 1, "Expected current_year to be a positive integer"


async def test_fetch_game_state_has_roster(db, seed_data, make_bot):
    """_fetch_game_state includes all characters from the roster."""
    bot = make_bot()
    cog = _make_resolvers_cog(bot)

    state = await cog._fetch_game_state()

    # seed_data includes 10 active characters; state.roster includes all characters.
    assert len(state.roster) >= len(seed_data["characters"])


async def test_fetch_game_state_has_armies(db, seed_data, make_bot):
    """_fetch_game_state populates the armies list (may be empty if no armies seeded)."""
    bot = make_bot()
    cog = _make_resolvers_cog(bot)

    state = await cog._fetch_game_state()

    # armies list must be a list (could be empty if no armies are seeded).
    assert isinstance(state.armies, list)


async def test_fetch_game_state_diplo_grid(db, seed_data, make_bot):
    """_fetch_game_state builds a diplo_grid list with one entry per clan."""
    bot = make_bot()
    cog = _make_resolvers_cog(bot)

    state = await cog._fetch_game_state()

    clan_names_in_grid = {row.get("Clan") for row in state.diplo_grid}
    clan_names_in_clans = {c["clan_name"] for c in state.clans}
    assert clan_names_in_grid == clan_names_in_clans


# ---------------------------------------------------------------------------
# ResolversCog — run_all_setters (state pipeline only, no Discord)
# ---------------------------------------------------------------------------


async def test_state_run_all_setters(db, seed_data, make_bot):
    """StateCog.run_all_setters() completes without error against the real DB."""
    bot = make_bot()
    cog = _make_state_cog(bot)

    # Should not raise.
    await cog.run_all_setters()

    # Verify at least one province has a computed unit_produced_type after running setters.
    provinces = await prov_queries.get_all_provinces(db)
    typed = [p for p in provinces if p.get("unit_produced_type")]
    assert (
        len(typed) > 0
    ), "Expected at least one province to have unit_produced_type set"
