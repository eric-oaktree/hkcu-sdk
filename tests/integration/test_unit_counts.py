"""Unit counts in a real database: the migration, seeding and queries."""

from __future__ import annotations

import json

import asyncpg
import pytest

from bot.game import game, use_pack
from bot.game.seed import admin_rules, seed, sync_pack, sync_unit_types
from bot.services.db import DatabaseService
from bot.services.queries import armies, provinces
from migrations import runner
from tests.test_pack_units import UNITS, make_pack

pytestmark = pytest.mark.integration


async def test_migration_keeps_units(empty_url, tmp_path, monkeypatch):
    versions = runner.VERSIONS_DIR
    for old in sorted(versions.glob("00[12]_*.sql")):
        (tmp_path / old.name).write_text(old.read_text())
    monkeypatch.setattr(runner, "VERSIONS_DIR", tmp_path)
    await runner.run_migrations(empty_url)
    conn = await asyncpg.connect(empty_url)
    await conn.execute("INSERT INTO clans (clan_name) VALUES ('Oda')")
    await conn.execute(
        "INSERT INTO provinces (province_name, province_owner, controlled_by) "
        "VALUES ('Owari', 'Oda', 'Oda')"
    )
    await conn.execute(
        "INSERT INTO armies (army_name, location, clan, spear_levies, samurai, "
        "siege_weapons) VALUES ('First', 'Owari', 'Oda', 5, 2, 1)"
    )
    await conn.execute(
        "INSERT INTO fortress_status (province_name, fortress_level, cavalry) "
        "VALUES ('Owari', 2, 3)"
    )
    monkeypatch.setattr(runner, "VERSIONS_DIR", versions)
    await runner.run_migrations(empty_url)
    await conn.close()

    async with asyncpg.create_pool(empty_url) as pool:
        db = DatabaseService(pool)
        army = (await armies.get_all_armies(db))[0]
        fortress = await provinces.get_fortress(db, "Owari")
    assert {u: army[u] for u in game().units if army[u]} == {
        "spear_levies": 5,
        "samurai": 2,
        "siege_weapons": 1,
    }
    assert army["location"] == "Owari"
    assert (fortress["fortress_level"], fortress["cavalry"]) == (2, 3)
    assert fortress["samurai"] == 0


async def test_a_packs_own_units(empty_url, tmp_path):
    pack = make_pack(tmp_path)
    await runner.run_migrations(empty_url)
    with use_pack(pack):
        await seed(empty_url, pack)
        async with asyncpg.create_pool(empty_url) as pool:
            db = DatabaseService(pool)
            rows = await armies.get_all_armies(db)
            assert all(set(UNITS) <= set(r) for r in rows)
            name = rows[0]["army_name"]
            await armies.update_army(db, name, towers=2, champions=1)
            await armies.update_armies_bulk(db, [(name, {"towers": 1})])
            await armies.create_army(
                db,
                {"army_name": "New", "location": rows[0]["location"], "rams": 4}
                | {"clan": rows[0]["clan"]},
            )
            after = {r["army_name"]: r for r in await armies.get_all_armies(db)}
            assert (after[name]["towers"], after[name]["champions"]) == (1, 1)
            assert after[name]["militia"] == rows[0]["militia"]
            assert after["New"]["rams"] == 4 and after["New"]["guard"] == 0

            where = (await provinces.get_all_fortress_status(db))[0]["province_name"]
            await provinces.update_fortress(db, where, champions=3)
            await provinces.upsert_fortress(db, where, fortress_level=2, militia=6)
            row = await provinces.get_fortress(db, where)
            assert (row["champions"], row["militia"], row["fortress_level"]) == (
                3,
                6,
                2,
            )

            async with db.acquire() as conn:
                keys = "SELECT array_agg(unit_key ORDER BY position) FROM unit_types"
                assert await conn.fetchval(keys) == list(UNITS)
                rules = "SELECT rules FROM pack_rules"
                assert json.loads(await conn.fetchval(rules)) == admin_rules(pack)
                pack.combat["leader_strength"] = 9
                await sync_pack(conn, pack)
                found = json.loads(await conn.fetchval(rules))
                assert found["combat"]["leader_strength"] == 9
                del pack.units["rams"]
                await sync_unit_types(conn, pack)
                assert "rams" not in await conn.fetchval(keys)
