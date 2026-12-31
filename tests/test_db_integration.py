"""Integration tests: require a real Postgres DB (DATABASE_URL env var).

Skipped automatically when DATABASE_URL is not set.
These run as part of the Railway pre-deploy test gate.
"""

from __future__ import annotations
import os
import pytest
import asyncpg

DATABASE_URL = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL, reason="DATABASE_URL not set — skipping integration tests"
)

EXPECTED_TABLES = {
    "game_state",
    "clans",
    "clan_relations",
    "diplo_queue",
    "characters",
    "provinces",
    "province_connections",
    "fortress_status",
    "armies",
    "clan_knowledge",
    "murder_queue",
    "letters",
    "building_types",
    "terrain_types",
    "titles",
    "mission_log",
    "character_log",
    "clan_log",
    "schema_migrations",
}


@pytest.fixture
async def conn():
    connection = await asyncpg.connect(DATABASE_URL)
    yield connection
    await connection.close()


async def test_database_is_reachable(conn):
    result = await conn.fetchval("SELECT 1")
    assert result == 1


async def test_all_expected_tables_exist(conn):
    rows = await conn.fetch("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema = 'public'
    """)
    existing = {r["table_name"] for r in rows}
    missing = EXPECTED_TABLES - existing
    assert not missing, f"Missing tables: {missing}"


async def test_game_state_has_one_row(conn):
    count = await conn.fetchval("SELECT COUNT(*) FROM game_state")
    assert count == 1


async def test_game_state_round_trip(conn):
    row = await conn.fetchrow("SELECT * FROM game_state")
    assert row is not None
    assert "current_turn" in row.keys()
    assert "current_year" in row.keys()
    assert "locked" in row.keys()


async def test_no_pending_migrations(conn):
    """Schema must be fully up to date — no pending migration files."""
    from pathlib import Path
    import sys

    sys.path.insert(0, str(Path(__file__).parent.parent))
    from migrations.runner import VERSIONS_DIR, _applied

    applied = await _applied(conn)
    all_files = {f.name for f in sorted(VERSIONS_DIR.glob("*.sql"))}
    pending = all_files - applied
    assert not pending, f"Pending migrations not yet applied: {pending}"
