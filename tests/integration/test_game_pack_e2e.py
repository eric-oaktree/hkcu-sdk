"""Seed the example pack into an empty database and play a full year of it."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest

from bot.game import use_pack
from bot.game.seed import SeedError, seed
from bot.services.db import DatabaseService
from migrations.runner import run_migrations

pytestmark = pytest.mark.integration


class Channels(dict):
    """Any channel key resolves, so every message the engine posts is captured."""

    def get(self, key, default=None):
        return 1


async def test_example_pack_plays_a_year(empty_url):
    await run_migrations(empty_url)
    with use_pack("norse") as pack:
        await _play(empty_url, pack)


async def _play(url: str, pack) -> None:
    from bot.cogs.resolvers import ResolversCog
    from bot.cogs.state import StateCog

    counts = await seed(url, pack)
    assert counts["provinces"] == 12 and counts["armies"] == 12
    with pytest.raises(SeedError):
        await seed(url, pack)

    pool = await asyncpg.create_pool(url)
    try:
        db = DatabaseService(pool)
        town = await db.fetchrow(
            "SELECT * FROM provinces WHERE province_name='Kaupang'"
        )
        assert (town["tax_stockpile_cap"], town["map_x"]) == (5, 0.28)
        assert await db.fetchval("SELECT color FROM clans WHERE clan_name='Svear'")

        assert await db.fetchval("SELECT count(*) FROM armies WHERE clan='NPC'") == 4
        army = await db.fetchval(
            "SELECT army_name FROM armies WHERE clan='Vestfold' LIMIT 1"
        )
        await db.execute(
            "UPDATE armies SET location='Kaupang', "
            "units = units || '{\"sword_levies\": 40}' WHERE army_name=$1",
            army,
        )
        for i, (who, title, mission, where, meta) in enumerate(
            [
                ("Harald", "Jarl", "move_army", "Uppland", army),
                ("Guthorm", "Marshal", "tax_province", "Kaupang", ""),
                ("Ragnhild", "Lawspeaker", "oversee_construction", "Rogaland", "Grove"),
            ]
        ):
            await db.execute(
                "INSERT INTO characters (discord_id, character_name, faction, title, "
                "mission, location, current_location, order_meta, authority) "
                "VALUES ($1, $2, 'Vestfold', $3, $4, $5, 'Kaupang', $6, 5)",
                str(i + 1),
                who,
                title,
                mission,
                where,
                meta,
            )

        posts: list[str] = []
        channel = MagicMock()
        channel.send = AsyncMock(side_effect=lambda c=None, **k: posts.append(str(c)))
        bot = SimpleNamespace(
            db=db,
            cogs={},
            guilds=[],
            config=SimpleNamespace(channels=Channels(), guild_id=1),
            get_channel=lambda _id: channel,
            get_guild=lambda _id: None,
            get_cog=lambda _name: None,
            fetch_channel=AsyncMock(return_value=channel),
        )
        bot.cogs["StateCog"] = StateCog(bot)
        cog = ResolversCog(bot)
        for _ in range(pack.turns_per_year):
            await cog.run_resolution()

        state = await db.fetchrow("SELECT current_turn, current_year FROM game_state")
        assert tuple(state) == (1, 861)
        taken = await db.fetchrow(
            "SELECT province_owner, controlled_by FROM provinces "
            "WHERE province_name='Uppland'"
        )
        assert tuple(taken) == ("Vestfold", "Vestfold")
        built = await db.fetchval(
            "SELECT building_slot_2 FROM provinces WHERE province_name='Rogaland'"
        )
        assert built == "Grove"
        log = "\n".join(posts)
        assert "constructed **Grove**" in log
        assert "Winter attrition" in log and "loss rate 40%" in log
    finally:
        await pool.close()


async def test_a_pack_with_many_units_plays_a_year(empty_url, tmp_path):
    """Every kind of unit gets through battles, sieges, orders and winter."""
    from bot.cogs.resolvers import ResolversCog
    from bot.cogs.state import StateCog
    from bot.services.queries import armies
    from tests.test_pack_units import UNITS, make_pack

    await run_migrations(empty_url)
    with use_pack(make_pack(tmp_path)) as pack:
        await seed(empty_url, pack)
        async with asyncpg.create_pool(empty_url) as pool:
            db = DatabaseService(pool)
            name = await db.fetchval(
                "SELECT army_name FROM armies WHERE clan='Vestfold' LIMIT 1"
            )
            await armies.update_army(
                db, name, location="Kaupang", **dict.fromkeys(UNITS, 9)
            )
            await db.execute(
                "UPDATE clans SET treasury_mon=40, gun_stockpile=4 "
                "WHERE clan_name='Vestfold'"
            )
            await db.execute(
                "INSERT INTO characters (discord_id, character_name, faction, title, "
                "mission, location, current_location, order_meta, authority) VALUES "
                "('1', 'Harald', 'Vestfold', 'Jarl', 'hire_samurai', 'Kaupang', "
                "'Kaupang', $1, 5), "
                "('2', 'Guthorm', 'Vestfold', 'Marshal', 'firearm_drill', 'Kaupang', "
                "'Kaupang', $2, 5)",
                f"1;{name};champions",
                f"{name};cannoneers;militia=3",
            )
            posts: list[str] = []
            channel = MagicMock()
            channel.send = AsyncMock(
                side_effect=lambda c=None, **k: posts.append(str(c))
            )
            bot = SimpleNamespace(
                db=db,
                cogs={},
                guilds=[],
                config=SimpleNamespace(channels=Channels(), guild_id=1),
                get_channel=lambda _id: channel,
                get_guild=lambda _id: None,
                get_cog=lambda _name: None,
                fetch_channel=AsyncMock(return_value=channel),
            )
            bot.cogs["StateCog"] = StateCog(bot)
            cog = ResolversCog(bot)
            await cog.run_resolution()
            army = {a["army_name"]: a for a in await armies.get_all_armies(db)}[name]
            assert (army["champions"], army["cannoneers"], army["militia"]) == (
                10,
                12,
                6,
            )
            for _ in range(pack.turns_per_year - 1):
                await cog.run_resolution()
            log = "\n".join(posts)
            assert "hired 1 Champions" in log.replace("**", "")
            assert "Winter upkeep" in log
            assert "rror" not in log
