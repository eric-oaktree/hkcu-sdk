"""Seed the example pack into a scratch database and play a full year of it.

Needs a Postgres server the DATABASE_URL user may create databases on. The scratch
database is dropped afterwards; the database in DATABASE_URL is not touched.
"""

from __future__ import annotations

import os
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit, urlunsplit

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


async def test_example_pack_plays_a_year():
    base = os.environ.get("DATABASE_URL")
    if not base:
        pytest.skip("DATABASE_URL is not set")
    name = f"pack_test_{uuid.uuid4().hex[:8]}"
    url = urlunsplit(urlsplit(base)._replace(path=f"/{name}"))
    admin = await asyncpg.connect(base)
    await admin.execute(f'CREATE DATABASE "{name}"')
    try:
        await run_migrations(url)
        with use_pack("norse") as pack:
            await _play(url, pack)
    finally:
        await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await admin.close()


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
            "UPDATE armies SET location='Kaupang', sword_levies=40 WHERE army_name=$1",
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
