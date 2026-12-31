from __future__ import annotations
import os
import asyncpg

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://hegemon:hegemon@localhost:5432/hegemon"
)


class DatabaseService:
    """Async database access via asyncpg connection pool."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    def acquire(self):
        """Return an async context manager yielding a connection."""
        return self._pool.acquire()

    async def execute(self, query: str, *args, **kwargs):
        return await self._pool.execute(query, *args, **kwargs)

    async def fetchrow(self, query: str, *args, **kwargs):
        return await self._pool.fetchrow(query, *args, **kwargs)

    async def fetch(self, query: str, *args, **kwargs):
        return await self._pool.fetch(query, *args, **kwargs)

    async def fetchval(self, query: str, *args, **kwargs):
        return await self._pool.fetchval(query, *args, **kwargs)
