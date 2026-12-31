from __future__ import annotations
import discord
from discord import app_commands


async def is_admin(interaction: discord.Interaction) -> bool:
    """App commands check: passes only for users in the admin list."""
    admin_ids: list[int] = interaction.client.config.admin_user_ids
    if interaction.user.id in admin_ids:
        return True
    raise app_commands.CheckFailure("You do not have permission to use this command.")


def require_admin():
    """Decorator: restricts a slash command to admin users."""
    return app_commands.check(is_admin)


async def is_unlocked(interaction: discord.Interaction) -> bool:
    """App commands check: passes only when the game is not locked."""
    if not interaction.client.game_locked:
        return True
    raise app_commands.CheckFailure("The game is currently locked.")


def require_unlocked():
    """Decorator: blocks a slash command when the game is locked."""
    return app_commands.check(is_unlocked)
