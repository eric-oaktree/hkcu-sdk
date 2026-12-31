from __future__ import annotations
import os
import logging
from pathlib import Path
import asyncpg
import discord
from discord import app_commands
from discord.ext import commands
from bot.game import game, vocab
from bot.game.seed import sync_pack
from bot.config import load_config, Config
from bot.services.db import DatabaseService
from bot.services.webhooks import WebhookService
from bot.services.github import GitHubService

logger = logging.getLogger(__name__)


class GameBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True  # Required for guild.get_member() to work reliably
        # Privileged: umpire.py reads @Umpire pings to forward them to the umpire channel
        intents.message_content = True
        super().__init__(command_prefix="/", intents=intents)

        self.config: Config = load_config("config.yaml")
        self.webhooks: WebhookService = WebhookService()
        self.github: GitHubService = GitHubService(
            token=os.environ.get("GITHUB_TOKEN", ""),
            repo=os.environ.get("GITHUB_REPO", ""),
        )
        self.game_locked: bool = False

    async def _sync_pack(self) -> None:
        """Give the admin site the pack's current units, rules and wording."""
        async with self.db.acquire() as conn, conn.transaction():
            await sync_pack(conn, game())

    async def _load_game_locked(self) -> None:
        """Read the lock state from the database and set self.game_locked."""
        from bot.services.queries import game_state as gs_queries

        try:
            state = await gs_queries.get_game_state(self.db)
            self.game_locked = bool(state and state.get("locked"))
            logger.info("game_locked loaded: %s", self.game_locked)
        except Exception:
            logger.warning(
                "Failed to load game_locked from DB; defaulting to False", exc_info=True
            )
            self.game_locked = False

    async def _load_dynamic_clan_channels(self) -> None:
        """Register channels of rally-peasants clans under {clan}_orders / {clan}_team_chat.

        Static clans are in config.yaml; clans founded mid-game store their channel IDs
        on the clans row. Config entries win if both exist.
        """
        try:
            rows = await self.db.fetch(
                "SELECT clan_name, orders_channel_id, team_chat_channel_id FROM clans "
                "WHERE NOT eliminated "
                "AND (orders_channel_id IS NOT NULL OR team_chat_channel_id IS NOT NULL)"
            )
        except Exception:
            logger.warning("Failed to load dynamic clan channels", exc_info=True)
            return
        for row in rows:
            key = row["clan_name"].lower()
            if row["orders_channel_id"]:
                self.config.channels.setdefault(
                    f"{key}_orders", row["orders_channel_id"]
                )
            if row["team_chat_channel_id"]:
                self.config.channels.setdefault(
                    f"{key}_team_chat", row["team_chat_channel_id"]
                )
        if rows:
            logger.info(
                "Registered dynamic clan channels: %s", [r["clan_name"] for r in rows]
            )

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        """Tree-level error handler: surfaces error messages to the user."""
        if isinstance(error, app_commands.CheckFailure):
            msg = str(error)
        else:
            logger.exception("Unhandled app command error", exc_info=error)
            msg = f"An unexpected error occurred: {error}"
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except Exception:
            logger.exception("Failed to send error response to interaction")

    async def setup_hook(self) -> None:
        """Called by discord.py after login, before connecting to gateway."""
        pool = await asyncpg.create_pool(os.environ["DATABASE_URL"])
        # Raises if DATABASE_URL is unset or connection fails — intentional fail-fast
        self.db = DatabaseService(pool)
        await self._sync_pack()
        await self._load_cogs()
        vocab.remove_commands(self.tree, game())
        vocab.install(self.tree)
        await self._load_game_locked()
        await self._load_dynamic_clan_channels()
        self.tree.error(self._on_app_command_error)
        guild = discord.Object(id=self.config.guild_id)
        self.tree.copy_global_to(guild=guild)
        self.tree.clear_commands(guild=None)
        await self.tree.sync()  # clears global commands from Discord
        synced = await self.tree.sync(guild=guild)
        logger.info("Slash commands synced: %s", [c.name for c in synced])

    async def _load_cogs(self) -> None:
        cogs_dir = Path(__file__).parent / "cogs"
        for cog_file in cogs_dir.glob("*.py"):
            if cog_file.name.startswith("_"):
                continue
            module = f"bot.cogs.{cog_file.stem}"
            await self.load_extension(module)
            logger.info(f"Loaded cog: {module}")

    async def on_ready(self) -> None:
        logger.info(f"Bot ready. Logged in as {self.user} ({self.user.id})")
