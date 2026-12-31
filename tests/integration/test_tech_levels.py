"""Tech levels in a real database: the migration, seeding and queries."""

from __future__ import annotations

import asyncpg
import pytest

from bot.game import load_pack, use_pack
from bot.game.pack import GAMES_DIR, Tree
from bot.game.seed import seed
from bot.services.db import DatabaseService
from bot.services.queries import knowledge
from migrations import runner

pytestmark = pytest.mark.integration


async def test_migration_keeps_levels(empty_url, tmp_path, monkeypatch):
    versions = runner.VERSIONS_DIR
    first = versions / "001_initial_schema.sql"
    (tmp_path / first.name).write_text(first.read_text())
    monkeypatch.setattr(runner, "VERSIONS_DIR", tmp_path)
    await runner.run_migrations(empty_url)
    conn = await asyncpg.connect(empty_url)
    await conn.execute("INSERT INTO clans (clan_name) VALUES ('Oda')")
    await conn.execute(
        "INSERT INTO clan_knowledge (clan, knowledge, warfare, learning) "
        "VALUES ('Oda', 9, 3, 1)"
    )
    monkeypatch.setattr(runner, "VERSIONS_DIR", versions)
    await runner.run_migrations(empty_url)
    await conn.close()

    async with asyncpg.create_pool(empty_url) as pool:
        row = await knowledge.get_clan_knowledge(DatabaseService(pool), "Oda")
    assert row == {
        "clan": "Oda",
        "knowledge": 9,
        "techs_unlocked": 0,
        "expansion": 0,
        "development": 0,
        "warfare": 3,
        "piety": 0,
        "learning": 1,
    }


async def test_added_tree_is_seeded_and_updated(empty_url):
    pack = load_pack(GAMES_DIR / "norse")
    pack.trees["sea_lore"] = Tree("sea_lore", "Sea Lore", "🌊", {1: {"buy_guns": 1}})
    await runner.run_migrations(empty_url)
    with use_pack(pack):
        await seed(empty_url, pack)
        async with asyncpg.create_pool(empty_url) as pool:
            db = DatabaseService(pool)
            rows = await knowledge.get_all_knowledge(db)
            assert len(rows) == len(pack.factions)
            assert all(r["sea_lore"] == 0 for r in rows)

            await knowledge.update_clan_knowledge(
                db, "Vestfold", knowledge=7, sea_lore=1
            )
            row = await knowledge.get_clan_knowledge(db, "Vestfold")
            assert (row["knowledge"], row["sea_lore"], row["warfare"]) == (7, 1, 0)
            assert pack.tech(row, "buy_guns") == 1

            async with db.acquire() as conn:
                await conn.execute("INSERT INTO clans (clan_name) VALUES ('New')")
                blank = await knowledge.create_clan_knowledge(conn, "New")
            assert blank == await knowledge.get_clan_knowledge(db, "New")
