from __future__ import annotations

import io
import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.checks import require_admin
from bot.cogs._mapping import render_map_png

logger = logging.getLogger(__name__)


class MapCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="map", description="Show the current province map.")
    @require_admin()
    async def map_command(self, interaction: discord.Interaction):
        await interaction.response.defer()
        try:
            png_bytes = await render_map_png(self.bot.db)
            await interaction.followup.send(
                file=discord.File(io.BytesIO(png_bytes), "map.png")
            )
        except Exception as e:
            logger.exception("Map render failed")
            msg = f"Failed to render map: {e}"
            await interaction.followup.send(msg[:1900], ephemeral=True)

    async def post_map(self, channel: discord.TextChannel) -> None:
        try:
            png_bytes = await render_map_png(self.bot.db)
            await channel.send(file=discord.File(io.BytesIO(png_bytes), "map.png"))
        except Exception as e:
            logger.warning("post_map failed: %s", e)


async def setup(bot):
    await bot.add_cog(MapCog(bot))
