from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock


def make_cog():
    cog = MagicMock()
    cog.bot.db = MagicMock()
    cog.bot.db.execute = AsyncMock()
    return cog


def make_state(**overrides):
    from bot.cogs.resolvers import GameState

    defaults = dict(
        armies=[],
        provinces=[],
        fortress_status=[],
        diplo_grid=[],
        knowledge=[],
        clans=[],
        roster=[],
    )
    defaults.update(overrides)
    return GameState(**defaults)


@pytest.mark.asyncio
async def test_clear_no_retreat_clears_when_no_hostile_armies():
    """Flag is cleared when no enemy armies remain in the province."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    province = {
        "province_name": "Kai",
        "controlled_by": "Takeda",
        "fortress_no_retreat": True,
    }
    # Only a Takeda army in Kai — same clan, not hostile
    army = {"army_name": "Red Riders", "clan": "Takeda", "location": "Kai"}
    state = make_state(provinces=[province], armies=[army], diplo_grid=[])

    executed: list[str] = []

    async def fake_execute(sql, *args):
        executed.append(sql)

    cog.bot.db.execute = AsyncMock(side_effect=fake_execute)

    await ResolversCog._clear_fortress_no_retreat_flags(cog, state)

    assert any("FALSE" in sql for sql in executed), "Expected flag to be cleared"


@pytest.mark.asyncio
async def test_clear_no_retreat_preserves_when_hostile_present():
    """Flag is NOT cleared while an unallied enemy army is in the province."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    province = {
        "province_name": "Kai",
        "controlled_by": "Takeda",
        "fortress_no_retreat": True,
    }
    # Oda army in Kai — not allied with Takeda
    army = {"army_name": "Oda Vanguard", "clan": "Oda", "location": "Kai"}
    state = make_state(provinces=[province], armies=[army], diplo_grid=[])

    executed_sqls: list[str] = []

    async def fake_execute(sql, *args):
        executed_sqls.append(sql)

    cog.bot.db.execute = AsyncMock(side_effect=fake_execute)

    await ResolversCog._clear_fortress_no_retreat_flags(cog, state)

    assert not any(
        "FALSE" in sql for sql in executed_sqls
    ), "Expected flag to be preserved"


@pytest.mark.asyncio
async def test_clear_no_retreat_clears_when_only_mutual_ally_present():
    """Flag IS cleared when only a mutually allied army is in the province."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    province = {
        "province_name": "Kai",
        "controlled_by": "Takeda",
        "fortress_no_retreat": True,
    }
    # Uesugi army — mutually allied with Takeda
    army = {"army_name": "Uesugi Guard", "clan": "Uesugi", "location": "Kai"}
    # diplo_grid: Takeda→Uesugi and Uesugi→Takeda both ally
    diplo_grid = [
        {"Clan": "Takeda", "Uesugi": "Ally"},
        {"Clan": "Uesugi", "Takeda": "Ally"},
    ]
    state = make_state(provinces=[province], armies=[army], diplo_grid=diplo_grid)

    executed_sqls: list[str] = []

    async def fake_execute(sql, *args):
        executed_sqls.append(sql)

    cog.bot.db.execute = AsyncMock(side_effect=fake_execute)

    await ResolversCog._clear_fortress_no_retreat_flags(cog, state)

    assert any(
        "FALSE" in sql for sql in executed_sqls
    ), "Expected flag to be cleared for mutual ally"
