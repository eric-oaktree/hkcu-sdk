"""A throwaway Postgres server, and a small game in progress for every test.

`uv run pytest tests/integration` starts a Postgres container and removes it at the
end, so it needs Docker and nothing else. Without Docker, point TEST_DATABASE_URL at a
server where the user may create databases: only new, randomly named databases are used
there, and they are dropped again.

Each test gets its own copy of the game, so it can change anything without cleaning up.
"""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit

import asyncpg
import pytest
import pytest_asyncio

from bot.config import load_config
from bot.game import game, scratch_db
from bot.game.seed import seed
from bot.services.db import DatabaseService
from migrations.runner import run_migrations

ADMIN_USER_ID = 100000000000000002  # from config.yaml

# discord_id, name, clan, title, location
CHARACTERS = [
    ("200000000000000001", "Akira", "Red", "Daimyo", "Redcastle"),
    ("200000000000000002", "Botan", "Red", "", "Redcastle"),
    ("200000000000000003", "Chiyo", "Red", "", "Redfield"),
    ("200000000000000004", "Daichi", "Blue", "Daimyo", "Bluehaven"),
    ("200000000000000005", "Emi", "Blue", "", "Bluehaven"),
]


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Fail skipped tests: the game has all they need, so a skip hides a broken test."""
    report = yield
    if report.skipped and not hasattr(report, "wasxfail"):
        report.outcome = "failed"
        report.longrepr = f"skipped, but nothing may be missing here: {report.longrepr}"
    return report


# ---------------------------------------------------------------------------
# Server and databases
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def server_url():
    """URL of a Postgres server to create test databases on."""
    try:
        async with scratch_db.server(os.environ.get("TEST_DATABASE_URL")) as url:
            yield url
    except scratch_db.ScratchError as e:
        pytest.exit(
            f"Integration tests need Docker or TEST_DATABASE_URL. {e}", returncode=1
        )


@pytest_asyncio.fixture(loop_scope="session")
async def empty_url(server_url):
    """URL of a new database without any tables."""
    async with scratch_db.database(server_url) as url:
        yield url


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def game_template(server_url):
    """Name of a database holding the reference pack's game in progress."""
    async with scratch_db.database(server_url) as url:
        await run_migrations(url)
        await seed(url, game())
        conn = await asyncpg.connect(url)
        await conn.executemany(
            "INSERT INTO characters (discord_id, character_name, faction, title, "
            "current_location, authority) VALUES ($1, $2, $3, $4, $5, 5)",
            CHARACTERS,
        )
        await conn.execute("UPDATE game_state SET shogun_clan = 'Blue'")
        await conn.execute(
            "UPDATE provinces SET building_slot_1 = 'Siege Works' "
            "WHERE province_name = 'Redfield'"
        )
        # Enough for every officer title, and for no order that needs a higher level.
        await conn.execute(
            "UPDATE clan_knowledge SET tech_levels = tech_levels || "
            """'{"warfare": 1, "expansion": 2, "learning": 3}' WHERE clan = 'Red'"""
        )
        await conn.close()
        yield urlsplit(url).path[1:]


@pytest_asyncio.fixture(loop_scope="session")
async def db_pool(server_url, game_template):
    async with scratch_db.database(server_url, game_template) as url:
        async with asyncpg.create_pool(url, min_size=1) as pool:
            yield pool


@pytest_asyncio.fixture(loop_scope="session")
async def db(db_pool):
    return DatabaseService(db_pool)


@pytest_asyncio.fixture(loop_scope="session")
async def seed_data(db_pool):
    """The game's rows, for tests to pick from. The first character is Red's Daimyo."""

    async def rows(table: str, order: str) -> list[dict]:
        found = await db_pool.fetch(f"SELECT * FROM {table} ORDER BY {order}")
        return [dict(r) for r in found]

    characters = await rows("characters", "discord_id")
    clans = await rows("clans", "clan_name")
    provinces = await rows("provinces", "province_name")
    return {
        "characters": characters,
        "clans": clans,
        "provinces": provinces,
        "game_state": dict(await db_pool.fetchrow("SELECT * FROM game_state")),
        "first_character": characters[0],
        "first_clan": clans[0],
        "first_province": provinces[0],
    }


@pytest.fixture(scope="session")
def real_config():
    return load_config("config.yaml")


@pytest.fixture
def make_bot(db, real_config):
    """Return a factory that creates a mock bot with real DB and config."""

    def _make(admin_ids=None):
        bot = MagicMock()
        bot.db = db
        bot.config = real_config
        if admin_ids is not None:
            bot.config = MagicMock()
            bot.config.admin_user_ids = admin_ids
            bot.config.guild_id = real_config.guild_id
            bot.config.channels = real_config.channels
        bot.webhooks = AsyncMock()
        bot.game_locked = False
        return bot

    return _make


@pytest.fixture
def make_interaction():
    """Return a factory that creates a mock Discord interaction."""

    def _make(user_id: int | str, bot=None, guild_id: int = 100000000000000001):
        user_id = int(user_id)
        interaction = AsyncMock()
        interaction.user.id = user_id
        interaction.user.name = f"TestUser_{user_id}"
        interaction.user.mention = f"<@{user_id}>"
        interaction.guild_id = guild_id
        interaction.guild = MagicMock()
        interaction.guild.id = guild_id
        interaction.client = bot
        interaction.response.defer = AsyncMock()
        interaction.response.send_message = AsyncMock()
        interaction.response.send_modal = AsyncMock()
        interaction.followup.send = AsyncMock()
        return interaction

    return _make


@pytest.fixture(scope="session")
def admin_user_id():
    return ADMIN_USER_ID
