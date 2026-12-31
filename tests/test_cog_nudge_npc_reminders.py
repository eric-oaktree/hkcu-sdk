"""Tests for NPC order reminders sent to the Daimyo by _send_order_reminders."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs import nudge


def _bot():
    bot = MagicMock()
    bot.config.channels = {"oda_orders": 1}
    channel = AsyncMock()
    bot.get_channel = MagicMock(return_value=channel)
    return bot, channel


def _chars(*rows):
    return patch(
        "bot.services.queries.characters.get_all_characters",
        AsyncMock(return_value=list(rows)),
    )


DAIMYO = {
    "discord_id": "100",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "title": "Daimyo",
    "mission": "muster",
}
NPC = {"discord_id": "npc:abc", "character_name": "Hideyoshi", "faction": "Oda"}


async def test_daimyo_pinged_for_unordered_npc():
    bot, channel = _bot()
    with _chars(DAIMYO, NPC):
        await nudge._send_order_reminders(bot, "6-hour")
    channel.send.assert_awaited_once()
    msg = channel.send.await_args.args[0]
    assert "<@100>" in msg and "**Hideyoshi**" in msg and "6-hour" in msg


async def test_no_npc_ping_when_npc_has_orders():
    bot, channel = _bot()
    with _chars(DAIMYO, {**NPC, "mission": "muster"}):
        await nudge._send_order_reminders(bot, "6-hour")
    channel.send.assert_not_awaited()


async def test_player_and_npc_reminders_sent_separately():
    bot, channel = _bot()
    player = {"discord_id": "200", "character_name": "Ieyasu", "faction": "Oda"}
    with _chars({**DAIMYO, "mission": ""}, player, NPC):
        await nudge._send_order_reminders(bot, "1-hour")
    msgs = [c.args[0] for c in channel.send.await_args_list]
    assert len(msgs) == 2
    assert "<@100>" in msgs[0] and "<@200>" in msgs[0]
    assert "Hideyoshi" in msgs[1] and "<@100>" in msgs[1]


async def test_no_npc_ping_without_player_daimyo():
    bot, channel = _bot()
    for daimyo in (
        {**DAIMYO, "status": "captured"},
        {**DAIMYO, "discord_id": "npc:xyz"},
        {**DAIMYO, "title": "Samurai"},
    ):
        with _chars(daimyo, NPC):
            await nudge._send_order_reminders(bot, "24-hour")
    channel.send.assert_not_awaited()


async def test_dead_npc_ignored():
    bot, channel = _bot()
    with _chars(DAIMYO, {**NPC, "status": "dead"}):
        await nudge._send_order_reminders(bot, "24-hour")
    channel.send.assert_not_awaited()
