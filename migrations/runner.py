#!/usr/bin/env python3
"""Versioned SQL migration runner.

Usage:
    uv run python migrations/runner.py           # apply pending
    uv run python migrations/runner.py --status  # show status
"""

from __future__ import annotations
import argparse
import asyncio
import os
import sys
from pathlib import Path

import asyncpg

VERSIONS_DIR = Path(__file__).parent / "versions"


async def _ensure_migrations_table(conn: asyncpg.Connection) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            filename TEXT PRIMARY KEY,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
    """)


async def _applied(conn: asyncpg.Connection) -> set[str]:
    rows = await conn.fetch("SELECT filename FROM schema_migrations")
    return {r["filename"] for r in rows}


async def run_migrations(database_url: str, status_only: bool = False) -> None:
    conn = await asyncpg.connect(database_url)
    try:
        await _ensure_migrations_table(conn)
        applied = await _applied(conn)

        files = sorted(f for f in VERSIONS_DIR.glob("*.sql"))
        pending = [f for f in files if f.name not in applied]

        if status_only:
            for f in files:
                mark = "✓" if f.name in applied else "○"
                print(f"  {mark} {f.name}")
            print(f"\n{len(applied)} applied, {len(pending)} pending")
            return

        if not pending:
            print("No pending migrations.")
            return

        for f in pending:
            print(f"Applying {f.name}...")
            # Drop full-line comments before splitting: a ';' inside a comment
            # would otherwise split a statement in half. Comment-only fragments
            # also break asyncpg (Postgres returns no command tag).
            sql = "\n".join(
                line
                for line in f.read_text().splitlines()
                if not line.strip().startswith("--")
            )
            # asyncpg.execute() only runs the first statement in a multi-statement string.
            # Split on ';' and execute each statement individually.
            for stmt in sql.split(";"):
                stmt = stmt.strip()
                if not stmt:
                    continue
                await conn.execute(stmt)
            await conn.execute(
                "INSERT INTO schema_migrations (filename) VALUES ($1)", f.name
            )
            print(f"  ✓ {f.name}")

        print(f"\nApplied {len(pending)} migration(s).")
    finally:
        await conn.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()

    url = os.environ.get("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL is not set.", file=sys.stderr)
        sys.exit(1)

    asyncio.run(run_migrations(url, status_only=args.status))


if __name__ == "__main__":
    main()
