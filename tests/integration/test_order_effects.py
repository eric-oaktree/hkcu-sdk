"""An order's extra gains land on top of what its resolver writes, in a real database."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.cogs.resolvers import _RESOLVER_REGISTRY, ResolversCog
from bot.cogs.state import StateCog
from bot.game import game, use_pack

pytestmark = pytest.mark.integration

# mission, setting name, location, order_meta
CASES = [
    ("tax_province", "tax_province", "Redcastle", ""),
    ("recruit_levies", "recruit_levies", "Redcastle", ""),
    ("administrate_province", "administrate_province", "Redcastle", ""),
    ("research", "research", "Redcastle", ""),
    ("transfer", "transfer", "Bluehaven", "Blue;1"),
    ("hire_samurai", "hire_samurai", "Redcastle", "1"),
    ("produce_siege_weapons", "produce_siege_weapons", "Redfield", ""),
    ("move", "travel", "Redfield", ""),
    ("promote_clan", "promote_clan", "Redcastle", ""),
    ("counterspy", "counterspy", "Redcastle", ""),
    ("infiltrate_province", "infiltrate_province", "Bluehaven", ""),
]


@pytest.mark.parametrize("mission, order, location, meta", CASES)
async def test_effects_reach_the_database(
    db, db_pool, make_bot, monkeypatch, mission, order, location, meta
):
    monkeypatch.setattr("random.random", lambda: 0.999)
    cog = ResolversCog(make_bot())
    cog._post_to_channel = AsyncMock()
    cog._tax_consumed_provinces, cog._mp_consumed_provinces = set(), set()
    await db_pool.execute("UPDATE clans SET treasury_mon = 50, reputation_score = 0")
    await db_pool.execute("UPDATE clan_knowledge SET knowledge = 2")
    before = await cog._fetch_game_state()

    async def run():
        state = deepcopy(before)
        char = next(c for c in state.roster if c["character_name"] == "Botan")
        char |= {"mission": mission, "location": location, "order_meta": meta}
        await db_pool.execute("UPDATE clans SET reputation_score = 0")
        await _RESOLVER_REGISTRY[mission](cog, [char], state)
        clan = await db_pool.fetchrow("SELECT * FROM clans WHERE clan_name = 'Red'")
        know = await db_pool.fetchrow(
            "SELECT knowledge FROM clan_knowledge WHERE clan = 'Red'"
        )
        in_memory = next(c for c in state.clans if c["clan_name"] == "Red")
        assert in_memory["treasury_mon"] == clan["treasury_mon"]
        return (
            clan["treasury_mon"],
            know["knowledge"],
            clan["reputation_score"],
            char["authority"],
        )

    plain = await run()
    keys = ("mon", "knowledge", "reputation", "authority")
    extra = (-3, 4, 6, 2)
    changed = {k: game().order(order, k) + n for k, n in zip(keys, extra)}
    with use_pack(replace(game(), orders={order: changed})):
        after = await run()
    assert tuple(b - a for a, b in zip(plain, after)) == extra


@pytest.mark.parametrize("letters, ends_in", [(False, "Redfield"), (True, "Redcastle")])
async def test_an_order_by_letter_leaves_the_character_in_place(
    db, db_pool, letters, ends_in
):
    """A whole resolution: the tax is collected, and only its orderer's place differs."""
    bot = SimpleNamespace(
        db=db,
        cogs={},
        guilds=[],
        config=SimpleNamespace(channels={}, guild_id=1),
        get_channel=lambda _id: None,
        get_guild=lambda _id: None,
        get_cog=lambda _name: None,
    )
    bot.cogs["StateCog"] = StateCog(bot)
    cog = ResolversCog(bot)
    before = await db_pool.fetchval(
        "SELECT treasury_mon FROM clans WHERE clan_name = 'Red'"
    )
    await db_pool.execute(
        "UPDATE provinces SET tax_stockpile_current = 3 WHERE province_name = 'Redfield'"
    )
    await db_pool.execute(
        "UPDATE characters SET mission = 'tax_province', location = 'Redfield' "
        "WHERE character_name = 'Botan'"
    )
    presence = "letter" if letters else False
    orders = {"require_presence": presence, "letter_range": 2}
    with use_pack(replace(game(), orders=orders)):
        await cog.run_resolution()
    row = await db_pool.fetchrow(
        "SELECT * FROM characters WHERE character_name = 'Botan'"
    )
    assert (row["current_location"], row["mission"]) == (ends_in, "")
    after = await db_pool.fetchval(
        "SELECT treasury_mon FROM clans WHERE clan_name = 'Red'"
    )
    assert after >= before + 3
