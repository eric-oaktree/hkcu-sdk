from __future__ import annotations
import discord
from datetime import datetime, timezone
from discord import app_commands
from discord.ext import commands


class BugReportCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(
        name="bug-report", description="Submit a bug report as a GitHub issue."
    )
    async def bug_report(
        self, interaction: discord.Interaction, description: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            reporter = interaction.user.name
            reporter_id = interaction.user.id
            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
            body = (
                f"**Reporter:** {reporter} (Discord ID: {reporter_id})\n"
                f"**Time:** {timestamp}\n\n"
                f"**Description:**\n{description}"
            )
            await self.bot.github.create_issue(
                title=f"Bug Report from {reporter}",
                body=body,
            )
            await interaction.followup.send(
                content="Bug report submitted. Thank you!",
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(content=f"Error: {e}", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(BugReportCog(bot))
