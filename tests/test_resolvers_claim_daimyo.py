"""Tests for resolve_claim_daimyo when the title is vacant or already the claimant's."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs._resolvers_social import resolve_claim_daimyo


def make_cog(guild=None):
    cog = MagicMock()
    cog.bot.get_guild.return_value = guild
    cog._get_named_channel.side_effect = lambda name: name
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    return cog


def make_state(roster):
    from bot.cogs.resolvers import GameState

    return GameState(roster=roster, clans=[{"clan_name": "Oda", "capital": "Owari"}])


def make_char(discord_id, authority=10, **overrides):
    return {
        "discord_id": discord_id,
        "character_name": f"Char {discord_id}",
        "faction": "Oda",
        "title": "",
        "authority": authority,
        "status": "active",
        "mission": "claim_daimyo",
        "location": "Owari",
        "current_location": "Kyoto",
        "order_meta": "",
        **overrides,
    }


def merged(updates, discord_id):
    out = {}
    for uid, fields in updates:
        if uid == discord_id:
            out.update(fields)
    return out


@pytest.mark.parametrize(
    "holder",
    [
        None,
        make_char("9", 99, title="Daimyo", status="dead", mission=""),
        make_char("npc:9", 99, title="", mission=""),
    ],
)
async def test_vacant_title_goes_to_highest_authority_claimant(holder):
    top, low = make_char("1", 30, title="Hyobu Kyo"), make_char("2", 5)
    cog = make_cog()
    state = make_state([low, top] + ([holder] if holder else []))

    updates, _ = await resolve_claim_daimyo(cog, [low, top], state)

    won = merged(updates, "1")
    assert won["title"] == "Daimyo"
    assert won["mission"] == ""
    assert "status" not in won
    assert top["title"] == "Daimyo"
    assert "title" not in merged(updates, "2")
    assert merged(updates, "2")["mission"] == ""
    assert "world_decs" in [c.args[0] for c in cog._post_to_channel.call_args_list]


async def test_vacant_title_swaps_discord_roles():
    daimyo_role, old_role = MagicMock(), MagicMock()
    daimyo_role.name, old_role.name = "Daimyo", "Hyobu Kyo"
    member = MagicMock(add_roles=AsyncMock(), remove_roles=AsyncMock())
    guild = MagicMock(roles=[daimyo_role, old_role])
    guild.get_member.return_value = member
    char = make_char("1", title="Hyobu Kyo")

    await resolve_claim_daimyo(make_cog(guild), [char], make_state([char]))

    member.add_roles.assert_awaited_once_with(daimyo_role)
    member.remove_roles.assert_awaited_once_with(old_role)


async def test_npc_cannot_take_vacant_title():
    npc, player = make_char("npc:1", 50), make_char("2", 1)

    updates, _ = await resolve_claim_daimyo(
        make_cog(), [npc, player], make_state([npc, player])
    )
    assert merged(updates, "2")["title"] == "Daimyo"
    assert "title" not in merged(updates, "npc:1")

    npc = make_char("npc:1", 50)
    updates, _ = await resolve_claim_daimyo(make_cog(), [npc], make_state([npc]))
    assert "title" not in merged(updates, "npc:1")
    assert merged(updates, "npc:1")["mission"] == ""


async def test_sitting_daimyo_does_not_fight_themselves():
    daimyo = make_char("1", title="Daimyo")

    updates, _ = await resolve_claim_daimyo(make_cog(), [daimyo], make_state([daimyo]))

    result = merged(updates, "1")
    assert result["mission"] == ""
    assert "status" not in result
    assert "title" not in result
    assert "faction" not in result
