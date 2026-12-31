"""A throwaway Postgres server for simulations and the integration tests.

Docker runs it on a free port, in memory, and removes it afterwards. A server given by
URL can be used instead: only new, randomly named databases are created there, and they
are dropped again.
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import uuid
from contextlib import asynccontextmanager
from urllib.parse import urlsplit, urlunsplit

import asyncpg

IMAGE = "postgres:16-alpine"


class ScratchError(RuntimeError):
    """No throwaway server could be started."""


def _docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    if done.returncode:
        raise ScratchError(f"docker {args[0]} failed: {done.stderr.strip()}")
    return done.stdout.strip()


async def _wait_for(url: str) -> None:
    for _ in range(150):
        try:
            await (await asyncpg.connect(url)).close()
            return
        except (OSError, asyncpg.PostgresError):
            await asyncio.sleep(0.2)
    raise ScratchError("The Postgres container did not start in 30 seconds.")


@asynccontextmanager
async def server(url: str | None = None):
    """URL of a server to create databases on: the one given, or a new container."""
    if url:
        yield url
        return
    if not shutil.which("docker"):
        raise ScratchError("Docker isn't installed.")
    name = f"hegemon-scratch-{uuid.uuid4().hex[:8]}"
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
async def database(server_url: str, template: str = "template1"):
    """URL of a new database on the server, dropped at the end."""
    name = f"hegemon_scratch_{uuid.uuid4().hex[:12]}"
    admin = await asyncpg.connect(server_url)
    try:
        await admin.execute(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')
        try:
            yield urlunsplit(urlsplit(server_url)._replace(path=f"/{name}"))
        finally:
            await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        await admin.close()
