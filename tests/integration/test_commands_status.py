"""Integration tests for bot/cogs/status.py — StatusCog command handlers."""

from __future__ import annotations

import pytest

from bot.services.queries import characters as char_queries
from bot.services.queries import queues

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cog(bot):
    from bot.cogs.status import StatusCog

    return StatusCog(bot)


# ---------------------------------------------------------------------------
# /time
# ---------------------------------------------------------------------------


async def test_time_returns_embed(db, seed_data, make_bot, make_interaction):
    bot = make_bot()
    cog = _make_cog(bot)
    char = seed_data["first_character"]
    interaction = make_interaction(char["discord_id"], bot)

    await cog.time.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args
    embed = call_kwargs.kwargs.get("embed") or (
        call_kwargs.args[0] if call_kwargs.args else None
    )
    assert embed is not None
    assert embed.title == "Current Time"


# ---------------------------------------------------------------------------
# /player register
# ---------------------------------------------------------------------------


async def test_player_register_new_user(db, seed_data, make_bot, make_interaction):
    """Registering a brand-new user inserts a character row."""
    new_discord_id = "999000000000000001"
    bot = make_bot()
    cog = _make_cog(bot)

    interaction = make_interaction(new_discord_id, bot)
    # Give the mock user a display name and roles list
    interaction.user.display_name = "TestNewUser"
    interaction.user.roles = []

    try:
        await cog.player_register.callback(cog, interaction)

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "registered" in msg.lower()

        # Verify DB row was created
        row = await char_queries.get_character(db, new_discord_id)
        assert row is not None
        assert row["discord_id"] == new_discord_id
    finally:
        # Clean up
        async with db.acquire() as conn:
            await conn.execute(
                "DELETE FROM characters WHERE discord_id = $1", new_discord_id
            )


async def test_player_register_existing_user(db, seed_data, make_bot, make_interaction):
    """Registering an already-registered user returns an 'updated' message."""
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)

    interaction = make_interaction(char["discord_id"], bot)
    interaction.user.display_name = char.get("character_name", "ExistingUser")
    interaction.user.roles = []

    await cog.player_register.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "updated" in msg.lower()


# ---------------------------------------------------------------------------
# /player status
# ---------------------------------------------------------------------------


async def test_player_status_registered_user(db, seed_data, make_bot, make_interaction):
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.player_status.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args
    embed = call_kwargs.kwargs.get("embed")
    assert embed is not None
    assert embed.title == "Player Status"


async def test_player_status_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction("888000000000000001", bot)

    await cog.player_status.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not registered" in msg.lower()


# ---------------------------------------------------------------------------
# /clan treasury
# ---------------------------------------------------------------------------


async def test_clan_treasury_shows_mon(db, seed_data, make_bot, make_interaction):
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.clan_treasury.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args
    embed = call_kwargs.kwargs.get("embed")
    assert embed is not None
    assert "Treasury" in embed.title


async def test_clan_treasury_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction("888000000000000002", bot)

    await cog.clan_treasury.callback(cog, interaction)

    msg = interaction.followup.send.call_args.args[0]
    assert "not registered" in msg.lower()


# ---------------------------------------------------------------------------
# /clan members
# ---------------------------------------------------------------------------


async def test_clan_members_shows_embed(db, seed_data, make_bot, make_interaction):
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.clan_members.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    embed = interaction.followup.send.call_args.kwargs.get("embed")
    assert embed is not None
    faction = char.get("faction", "")
    assert faction in embed.title


# ---------------------------------------------------------------------------
# /clan check-knowledge
# ---------------------------------------------------------------------------


async def test_clan_check_knowledge_shows_embed(
    db, seed_data, make_bot, make_interaction
):
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.clan_check_knowledge.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    embed = interaction.followup.send.call_args.kwargs.get("embed")
    assert embed is not None
    assert "Knowledge" in embed.title


# ---------------------------------------------------------------------------
# /clan holdings
# ---------------------------------------------------------------------------


async def test_clan_holdings_shows_embed(db, seed_data, make_bot, make_interaction):
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.clan_holdings.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    embed = interaction.followup.send.call_args.kwargs.get("embed")
    assert embed is not None
    assert "Holdings" in embed.title


# ---------------------------------------------------------------------------
# /clan mission-status  (Daimyo only)
# ---------------------------------------------------------------------------


async def test_clan_mission_status_non_daimyo_rejected(
    db, seed_data, make_bot, make_interaction
):
    """A non-Daimyo character should receive an error message."""
    # Find a character who is NOT the Daimyo (or any active character — most won't be)
    char = None
    for c in seed_data["characters"]:
        if c.get("title", "").strip().lower() != "daimyo":
            char = c
            break

    if char is None:
        pytest.skip("No non-Daimyo character available in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.clan_mission_status.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "daimyo" in msg.lower()


async def test_clan_mission_status_daimyo_sees_embed(
    db, seed_data, make_bot, make_interaction
):
    """A Daimyo character should see the mission status embed."""
    daimyo = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() == "daimyo"
        ),
        None,
    )
    if daimyo is None:
        pytest.skip("No Daimyo character in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(daimyo["discord_id"], bot)

    await cog.clan_mission_status.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    embed = interaction.followup.send.call_args.kwargs.get("embed")
    assert embed is not None
    assert "Mission Status" in embed.title


# ---------------------------------------------------------------------------
# /clan province-detail
# ---------------------------------------------------------------------------


async def test_province_detail_known_province(
    db, seed_data, make_bot, make_interaction
):
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    province = next(
        (p for p in seed_data["provinces"] if p.get("controlled_by") == faction),
        None,
    )
    if province is None:
        pytest.skip(f"No province controlled by faction '{faction}' in seed data")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    province_name = province["province_name"]
    await cog.province_detail.callback(cog, interaction, province=province_name)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    embed = interaction.followup.send.call_args.kwargs.get("embed")
    assert embed is not None
    assert embed.title == province_name


async def test_province_detail_unknown_province(
    db, seed_data, make_bot, make_interaction
):
    char = seed_data["first_character"]
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.province_detail.callback(
        cog, interaction, province="NonExistentProvince_XYZ"
    )

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not found" in msg.lower()


# ---------------------------------------------------------------------------
# /clan execute and /clan capture
# The commands open a panel; its buttons call the helpers tested here.
# ---------------------------------------------------------------------------

DAIMYO, MEMBER = "200000000000000001", "200000000000000002"
NOBODY = "888000000000000099"


async def _queue(db, entry_type: str) -> list[tuple[str, str]]:
    return [
        (r["discord_id"], r["target_discord_id"])
        for r in await queues.get_murder_queue(db)
        if r["entry_type"] == entry_type
    ]


@pytest.mark.parametrize("command", ["execute", "capture"])
async def test_target_panel_is_for_the_daimyo(
    seed_data, make_bot, make_interaction, command
):
    bot = make_bot()
    cog = _make_cog(bot)

    refused = make_interaction(MEMBER, bot)
    await getattr(cog, command).callback(cog, refused)
    assert "daimyo" in refused.followup.send.call_args.args[0].lower()

    opened = make_interaction(DAIMYO, bot)
    await getattr(cog, command).callback(cog, opened)
    assert opened.followup.send.call_args.kwargs.get("view") is not None


@pytest.mark.parametrize("helper", ["_queue_execution", "_attempt_capture"])
async def test_target_must_exist_and_invoker_be_daimyo(seed_data, make_bot, helper):
    attempt = getattr(_make_cog(make_bot()), helper)
    assert "not found" in (await attempt(DAIMYO, NOBODY, False)).lower()
    assert "daimyo" in (await attempt(MEMBER, DAIMYO, False)).lower()


async def test_execution_is_queued(db, seed_data, make_bot):
    msg = await _make_cog(make_bot())._queue_execution(DAIMYO, MEMBER, False)
    assert await _queue(db, "execute") == [(DAIMYO, MEMBER)], msg


@pytest.mark.parametrize("roll, status", [(1, "captured"), (100, "active")])
async def test_capture_resolves_at_once(
    db, seed_data, make_bot, monkeypatch, roll, status
):
    monkeypatch.setattr("random.randint", lambda low, high: min(max(roll, low), high))
    bot = make_bot()
    bot.get_channel.return_value = None
    bot.get_guild.return_value = None
    cog = _make_cog(bot)

    msg = await cog._attempt_capture(DAIMYO, MEMBER, False)

    assert (await char_queries.get_character(db, MEMBER))["status"] == status, msg
    assert await _queue(db, "capture_done") == [(DAIMYO, MEMBER)]
    again = await cog._attempt_capture(DAIMYO, MEMBER, False)
    assert "already been targeted" in again


# ---------------------------------------------------------------------------
# /clan titles (the panel's Grant button)
# ---------------------------------------------------------------------------


async def test_grant_title(db, seed_data, make_bot):
    bot = make_bot()
    bot.get_channel.return_value = None
    bot.get_guild.return_value = None
    cog = _make_cog(bot)

    assert "granted" in await cog._grant_title(DAIMYO, MEMBER, "Hyobu Kyo")
    assert (await char_queries.get_character(db, MEMBER))["title"] == "Hyobu Kyo"

    assert "not a valid" in await cog._grant_title(DAIMYO, MEMBER, "FakeTitle_XYZ")
    assert "Daimyo" in await cog._grant_title(MEMBER, DAIMYO, "Hyobu Kyo")


async def test_grant_title_checks_tech(db, seed_data, make_bot):
    await db.execute(
        "UPDATE clan_knowledge SET tech_levels = tech_levels || '{\"warfare\": 0}'"
    )
    msg = await _make_cog(make_bot())._grant_title(DAIMYO, MEMBER, "Hyobu Kyo")
    assert "requires warfare 1" in msg
    assert (await char_queries.get_character(db, MEMBER))["title"] == ""
