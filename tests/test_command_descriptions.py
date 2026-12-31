"""Test that all slash command descriptions are between 1 and 100 characters."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from unittest.mock import AsyncMock, MagicMock

from discord import app_commands
from discord.ext import commands

import bot.cogs as cogs_package


def make_bot():
    mock_bot = MagicMock()
    mock_bot.config.admin_user_ids = [111111111111111111]
    mock_bot.config.sheets = {"sheet_id": "fake_sheet_id"}
    mock_bot.sheets = AsyncMock()
    mock_bot.webhooks = AsyncMock()
    return mock_bot


def collect_descriptions(app_commands_list) -> list[tuple[str, str]]:
    """Walk an app_commands list recursively, returning (qualified_name, description) pairs."""
    results = []
    for cmd in app_commands_list:
        results.append((cmd.qualified_name, cmd.description))
        if isinstance(cmd, app_commands.Group):
            results.extend(collect_descriptions(cmd.commands))
    return results


def test_all_command_descriptions_valid_length():
    mock_bot = make_bot()
    all_descriptions: list[tuple[str, str]] = []

    for module_info in pkgutil.iter_modules(cogs_package.__path__):
        if module_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"bot.cogs.{module_info.name}")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, commands.Cog)
                and obj is not commands.Cog
                and obj.__module__ == module.__name__
            ):
                cog = obj(mock_bot)
                all_descriptions.extend(collect_descriptions(cog.__cog_app_commands__))

    assert all_descriptions, "No commands found — check cog discovery logic"

    invalid = [
        (name, desc, len(desc))
        for name, desc in all_descriptions
        if not (1 <= len(desc) <= 100)
    ]

    if invalid:
        lines = "\n".join(
            f"  {name!r}: {length} chars — {desc!r}" for name, desc, length in invalid
        )
        raise AssertionError(
            f"{len(invalid)} command(s) have descriptions outside 1–100 chars:\n{lines}"
        )
