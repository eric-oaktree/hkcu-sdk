import asyncio
import logging
import os
import sys
from bot.core import GameBot
from migrations.runner import run_migrations

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
logging.getLogger("bot.cogs._resolvers_battles").setLevel(logging.DEBUG)


async def main():
    db_url = os.environ["DATABASE_URL"]
    await run_migrations(db_url)
    token = os.environ["DISCORD_BOT_TOKEN"]
    bot = GameBot()
    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    asyncio.run(main())
