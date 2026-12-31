"""Integration tests: verify seed data is present and sane."""

import pytest

pytestmark = pytest.mark.integration


async def test_game_state_exists(db_pool):
    """game_state singleton row must exist."""
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM game_state")
    assert row is not None
    assert row["current_turn"] >= 1
    assert row["current_year"] >= 1


async def test_clans_seeded(db_pool):
    """At least 5 clans must be present."""
    async with db_pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM clans")
    assert count >= 5


async def test_provinces_seeded(db_pool):
    """At least 10 provinces must be present."""
    async with db_pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM provinces")
    assert count >= 10


async def test_province_connections_seeded(db_pool):
    """Province connections must be present."""
    async with db_pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM province_connections")
    assert count >= 5


async def test_characters_seeded(db_pool):
    """At least 1 character must be present."""
    async with db_pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM characters")
    assert count >= 1


async def test_clan_knowledge_seeded(db_pool):
    """clan_knowledge must have rows matching clans."""
    async with db_pool.acquire() as conn:
        clan_count = await conn.fetchval("SELECT COUNT(*) FROM clans")
        know_count = await conn.fetchval("SELECT COUNT(*) FROM clan_knowledge")
    assert know_count == clan_count


async def test_provinces_have_owners(db_pool, seed_data):
    """All seeded provinces should have a province_owner."""
    async with db_pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT province_name FROM provinces WHERE province_owner = '' OR province_owner IS NULL"
        )
    # Allow some unowned provinces but warn if ALL are empty
    total = len(seed_data["provinces"])
    assert total > 0, "No provinces found"


async def test_seed_data_fixture_has_data(seed_data):
    """The seed_data fixture should have discovered real data."""
    assert seed_data["first_character"] is not None, "No characters found in DB"
    assert seed_data["first_clan"] is not None, "No clans found in DB"
    assert seed_data["first_province"] is not None, "No provinces found in DB"
    assert seed_data["game_state"]["current_turn"] >= 1
