"""Simulated games run on the real engine, and the battle calculator agrees with it."""

from __future__ import annotations

from unittest.mock import patch

import asyncpg
import pytest

from bot.game import load_pack, use_pack
from bot.game.battle import Side, fight
from bot.game.pack import GAMES_DIR
from bot.game.seed import seed
from bot.game.simulate import _bot, play
from bot.services.db import DatabaseService
from migrations.runner import run_migrations

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("name", ["norse", "mars"])
async def test_bots_play_a_game(empty_url, name):
    pack = load_pack(GAMES_DIR / name)
    result = await play(empty_url, pack, seed=1, years=2, players=4)
    held = sum(result.provinces.values())
    assert held <= len(pack.provinces)
    # They take land: the factions start with some and the rest is neutral.
    assert held > sum(bool(p.owner) for p in pack.provinces.values())
    async with asyncpg.create_pool(empty_url) as pool:
        year = await pool.fetchval("SELECT current_year FROM game_state")
        assert year == pack.start_year + 2
        # Their orders work: something was built and learned.
        assert await pool.fetchval(
            "SELECT count(*) FROM provinces WHERE building_slot_2 <> ''"
        )
        assert await pool.fetchval("SELECT sum(knowledge) FROM clan_knowledge")


@pytest.mark.parametrize("rolls", [(1, 6), (3, 3), (6, 1)])
async def test_battle_odds_match_the_engine(empty_url, rolls):
    from bot.cogs import _resolvers_battles
    from bot.cogs.resolvers import ResolversCog

    attackers = {"spear_levies": 3, "sword_levies": 14, "archer_levies": 4}
    attackers |= {"samurai": 2}
    defenders = {"spear_levies": 25, "cavalry": 6}
    await run_migrations(empty_url)
    with use_pack(load_pack(GAMES_DIR / "norse")) as pack:
        await seed(empty_url, pack)
        async with asyncpg.create_pool(empty_url) as pool:
            db = DatabaseService(pool)
            from bot.services.queries import armies

            rows = {a["location"]: a for a in await armies.get_all_armies(db)}
            blank = dict.fromkeys(pack.units, 0)
            attacker = rows["Trondelag"]["army_name"]
            defender = rows["Uppland"]["army_name"]
            await armies.update_army(db, attacker, **blank | attackers)
            await armies.update_army(db, defender, **blank | defenders)
            await db.execute(
                "INSERT INTO characters (discord_id, character_name, faction, title, "
                "mission, location, current_location, order_meta) VALUES "
                "('1', 'Hakon', 'Hladir', 'Jarl', 'move_army', 'Uppland', "
                "'Trondelag', $1)",
                attacker,
            )

            # The engine rolls once per side, in the order it lists them.
            order: list[str] = []
            real = _resolvers_battles._calc_combined_side_cs

            def strength(side, *args, **kwargs):
                order.append(side[0]["clan"])
                return real(side, *args, **kwargs)

            def roll():
                rolled = roll.count = getattr(roll, "count", -1) + 1
                return rolls[0] if order[rolled] == "Hladir" else rolls[1]

            with (
                patch.object(_resolvers_battles, "_calc_combined_side_cs", strength),
                patch.object(_resolvers_battles, "_roll", roll),
            ):
                await ResolversCog(_bot(db)).run_resolution()
            after = {a["army_name"]: a for a in await armies.get_all_armies(db)}

        class Dice:
            left = iter(rolls)

            def randint(self, low, high):
                return next(self.left)

        _, _, losses, routs = fight(
            pack, Side(attackers), Side(defenders, None), "Forest", "river", Dice()
        )
    left = pack.unit_total(after[attacker], pack.fighters)
    assert left == sum(attackers.values()) - losses[0]
    if routs[1]:
        assert defender not in after  # routed neutral armies disband
    else:
        left = pack.unit_total(after[defender], pack.fighters)
        assert left == sum(defenders.values()) - losses[1]
