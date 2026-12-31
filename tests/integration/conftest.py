"""A throwaway Postgres server, and a small game in progress for every test.

`uv run pytest tests/integration` starts a Postgres container and removes it at the
end, so it needs Docker and nothing else. Without Docker, point TEST_DATABASE_URL at a
server where the user may create databases: only new, randomly named databases are used
there, and they are dropped again.

Each test gets its own copy of the game, so it can change anything without cleaning up.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import uuid
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import urlsplit, urlunsplit

import asyncpg
import pytest
import pytest_asyncio

from bot.config import load_config
from bot.game import game
from bot.game.seed import seed
from bot.services.db import DatabaseService
from migrations.runner import run_migrations

ADMIN_USER_ID = 100000000000000002  # from config.yaml
IMAGE = "postgres:16-alpine"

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


def _docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    if done.returncode:
        pytest.exit(f"docker {args[0]} failed: {done.stderr.strip()}", returncode=1)
    return done.stdout.strip()


async def _wait_for(url: str) -> None:
    for _ in range(150):
        try:
            await (await asyncpg.connect(url)).close()
            return
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(0.2)
    pytest.exit("The test Postgres server did not start in 30 seconds.", returncode=1)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def server_url():
    """URL of a Postgres server to create test databases on."""
    if url := os.environ.get("TEST_DATABASE_URL"):
        yield url
        return
    if not shutil.which("docker"):
        pytest.exit("Integration tests need Docker or TEST_DATABASE_URL.", returncode=1)
    name = f"hegemon-test-{uuid.uuid4().hex[:8]}"
    try:
        _docker(
            *("run", "--detach", "--rm", "--name", name),
            *("--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data"),
            *("--env", "POSTGRES_PASSWORD=test", IMAGE, "-c", "fsync=off"),
        )
        port = _docker("port", name, "5432/tcp").splitlines()[0].rpartition(":")[2]
        url = f"postgresql://postgres:test@127.0.0.1:{port}/postgres"
        await _wait_for(url)
        yield url
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True)


@asynccontextmanager
async def _database(server_url: str, template: str = "template1"):
    name = f"hegemon_test_{uuid.uuid4().hex[:12]}"
    admin = await asyncpg.connect(server_url)
    try:
        await admin.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
        try:
            yield urlunsplit(urlsplit(server_url)._replace(path=f"/{name}"))
        finally:
            await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        await admin.close()


@pytest_asyncio.fixture(loop_scope="session")
async def empty_url(server_url):
    """URL of a new database without any tables."""
    async with _database(server_url) as url:
        yield url


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def game_template(server_url):
    """Name of a database holding the reference pack's game in progress."""
    async with _database(server_url) as url:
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
    async with _database(server_url, game_template) as url:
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
