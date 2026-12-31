#!/usr/bin/env python3
"""One-time seed script: writes order_channel_id and team_chat_id into the clans table
from the channel IDs defined in config.yaml.

letter_thread_id is auto-created by the bot on first /letter use — no seeding needed.

Usage:
    DATABASE_URL=... uv run python scripts/seed_clan_channels.py
"""

import asyncio
import asyncpg
import os
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent.parent))

CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://hegemon:hegemon@localhost:5432/hegemon",
)


async def main() -> None:
    with open(CONFIG_PATH) as f:
        config = yaml.safe_load(f)

    channels: dict[str, int] = config.get("channels", {})

    conn = await asyncpg.connect(DATABASE_URL)
    try:
        clan_names: list[str] = [
            r["clan_name"]
            for r in await conn.fetch("SELECT clan_name FROM clans ORDER BY clan_name")
        ]
        if not clan_names:
            print("No clans found in DB — run `python -m bot.game seed` first.")
            return

        updated = 0
        skipped = 0
        for clan_name in clan_names:
            key = clan_name.lower()
            order_channel_id = str(channels.get(f"{key}_orders", ""))
            team_chat_id = str(channels.get(f"{key}_team_chat", ""))

            if not order_channel_id and not team_chat_id:
                print(f"  SKIP {clan_name!r}: no matching keys in config.yaml")
                skipped += 1
                continue

            await conn.execute(
                """
                UPDATE clans
                   SET order_channel_id = $1,
                       team_chat_id     = $2
                 WHERE clan_name = $3
                """,
                order_channel_id,
                team_chat_id,
                clan_name,
            )
            print(
                f"  OK   {clan_name}: orders={order_channel_id or '(missing)'} team_chat={team_chat_id or '(missing)'}"
            )
            updated += 1

        print(f"\nDone: {updated} updated, {skipped} skipped.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
