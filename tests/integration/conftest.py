from __future__ import annotations

import os
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import pytest
import pytest_asyncio

from bot.config import load_config
from bot.services.db import DatabaseService

ADMIN_USER_ID = 100000000000000002  # from config.yaml


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db_pool():
    url = os.environ.get(
        "DATABASE_URL", "postgresql://postgres:hegemon@localhost:5433/hegemon"
    )
    pool = await asyncpg.create_pool(url)
    yield pool
    await pool.close()


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db(db_pool):
    return DatabaseService(db_pool)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def seed_data(db_pool):
    """Discover real data from the seeded DB for use in tests."""
    async with db_pool.acquire() as conn:
        characters = [
            dict(r)
            for r in await conn.fetch(
                "SELECT * FROM characters WHERE status = 'active' LIMIT 10"
            )
        ]
        clans = [dict(r) for r in await conn.fetch("SELECT * FROM clans")]
        provinces = [
            dict(r) for r in await conn.fetch("SELECT * FROM provinces LIMIT 10")
        ]
        game_state = dict(await conn.fetchrow("SELECT * FROM game_state"))

    return {
        "characters": characters,
        "clans": clans,
        "provinces": provinces,
        "game_state": game_state,
        # convenience accessors:
        "first_character": characters[0] if characters else None,
        "first_clan": clans[0] if clans else None,
        "first_province": provinces[0] if provinces else None,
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
