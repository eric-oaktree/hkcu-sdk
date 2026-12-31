"""Integration tests for bot/cogs/status.py — StatusCog command handlers."""

from __future__ import annotations

import pytest

from bot.services.queries import characters as char_queries
from bot.services.queries import clans as clan_queries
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
# /clan designate-ally  (Daimyo only, writes to diplo_queue)
# ---------------------------------------------------------------------------


async def test_designate_ally_non_daimyo_rejected(
    db, seed_data, make_bot, make_interaction
):
    char = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() != "daimyo"
        ),
        None,
    )
    if char is None:
        pytest.skip("No non-Daimyo character in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    # Pick a clan different from the character's faction
    other_clan = next(
        (
            cl["clan_name"]
            for cl in seed_data["clans"]
            if cl["clan_name"] != char.get("faction")
        ),
        seed_data["clans"][0]["clan_name"],
    )

    await cog.designate_ally.callback(
        cog, interaction, target_clan=other_clan, ally=True
    )

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "daimyo" in msg.lower()


async def test_designate_ally_daimyo_writes_diplo_queue(
    db, seed_data, make_bot, make_interaction
):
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

    faction = daimyo.get("faction", "")
    other_clan = next(
        (cl["clan_name"] for cl in seed_data["clans"] if cl["clan_name"] != faction),
        None,
    )
    if other_clan is None:
        pytest.skip("No other clan available")

    try:
        await cog.designate_ally.callback(
            cog, interaction, target_clan=other_clan, ally=True
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "queued" in msg.lower() or "allied" in msg.lower()

        # Verify the diplo_queue row was written
        queue = await clan_queries.get_diplo_queue(db)
        matching = [
            e
            for e in queue
            if e.get("clan") == faction and e.get("target") == other_clan
        ]
        assert len(matching) >= 1
        assert matching[-1]["change"] in ("Ally", "Secret Ally")
    finally:
        await clan_queries.clear_diplo_queue(db)


# ---------------------------------------------------------------------------
# /clan execute  (Daimyo only, writes to murder_queue)
# ---------------------------------------------------------------------------


async def test_execute_non_daimyo_rejected(db, seed_data, make_bot, make_interaction):
    char = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() != "daimyo"
        ),
        None,
    )
    if char is None:
        pytest.skip("No non-Daimyo character in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.execute.callback(
        cog, interaction, target="999999999999999999", murder=True
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "daimyo" in msg.lower()


async def test_execute_target_not_found(db, seed_data, make_bot, make_interaction):
    """Execution against a nonexistent target is rejected with a sensible message."""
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

    await cog.execute.callback(
        cog, interaction, target="888000000000000099", murder=True
    )

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    # Could be "Target not found" or "already been targeted"
    assert "target" in msg.lower() or "not found" in msg.lower()


async def test_execute_same_faction_member_queued(
    db, seed_data, make_bot, make_interaction
):
    """A Daimyo can queue an execution against a same-faction member."""
    daimyo = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() == "daimyo"
        ),
        None,
    )
    if daimyo is None:
        pytest.skip("No Daimyo in seed data")

    faction = daimyo.get("faction", "")
    # Find a non-Daimyo same-faction target
    target = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("faction") == faction
            and c.get("title", "").strip().lower() != "daimyo"
            and c.get("discord_id") != daimyo["discord_id"]
        ),
        None,
    )
    if target is None:
        pytest.skip("No same-faction non-Daimyo target available")

    executor_id = str(daimyo["discord_id"])
    target_id = str(target["discord_id"])

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(executor_id, bot)

    try:
        await cog.execute.callback(cog, interaction, target=target_id, murder=True)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        # Should confirm the order or mention the target was already targeted
        assert any(
            phrase in msg.lower()
            for phrase in ("execution order", "already been targeted")
        )

        # If successful, the queue entry should exist
        murder_rows = await queues.get_murder_queue(db)
        entries = [
            r
            for r in murder_rows
            if r.get("discord_id") == executor_id
            and r.get("target_discord_id") == target_id
            and r.get("entry_type") == "execute"
        ]
        if "execution order" in msg.lower():
            assert len(entries) >= 1
    finally:
        await queues.clear_murder_queue(db)


# ---------------------------------------------------------------------------
# /clan capture  (Daimyo only, resolves immediately)
# ---------------------------------------------------------------------------


async def test_capture_non_daimyo_rejected(db, seed_data, make_bot, make_interaction):
    char = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() != "daimyo"
        ),
        None,
    )
    if char is None:
        pytest.skip("No non-Daimyo character in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.capture.callback(
        cog, interaction, target="999999999999999999", capture=True
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "daimyo" in msg.lower()


async def test_capture_target_not_found(db, seed_data, make_bot, make_interaction):
    daimyo = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() == "daimyo"
        ),
        None,
    )
    if daimyo is None:
        pytest.skip("No Daimyo in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(daimyo["discord_id"], bot)

    await cog.capture.callback(
        cog, interaction, target="888000000000000099", capture=True
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "target" in msg.lower() or "not found" in msg.lower()


async def test_capture_same_faction_member_resolves(
    db, seed_data, make_bot, make_interaction
):
    """A Daimyo can attempt to capture a same-faction member; resolves immediately."""
    daimyo = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() == "daimyo"
        ),
        None,
    )
    if daimyo is None:
        pytest.skip("No Daimyo in seed data")

    faction = daimyo.get("faction", "")
    target = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("faction") == faction
            and c.get("title", "").strip().lower() != "daimyo"
            and c.get("discord_id") != daimyo["discord_id"]
        ),
        None,
    )
    if target is None:
        pytest.skip("No same-faction non-Daimyo target available")

    executor_id = str(daimyo["discord_id"])
    target_id = str(target["discord_id"])

    bot = make_bot()
    # Ensure bot.get_channel returns None (no real Discord) so channel sends are skipped
    bot.get_channel.return_value = None
    bot.get_guild.return_value = None
    cog = _make_cog(bot)
    interaction = make_interaction(executor_id, bot)

    try:
        await cog.capture.callback(cog, interaction, target=target_id, capture=True)

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]

        # Either success or failure — both are valid roll outcomes
        assert (
            "captured" in msg.lower()
            or "failed" in msg.lower()
            or "targeted" in msg.lower()
        )

        # Tombstone should have been written (success or failure)
        murder_rows = await queues.get_murder_queue(db)
        tombstones = [
            r
            for r in murder_rows
            if r.get("discord_id") == executor_id
            and r.get("target_discord_id") == target_id
            and r.get("entry_type") == "capture_done"
        ]
        if "captured" in msg.lower() or "failed" in msg.lower():
            assert len(tombstones) >= 1
    finally:
        # Restore target to active if captured
        await char_queries.update_character(db, target_id, status="active")
        await queues.clear_murder_queue(db)


# ---------------------------------------------------------------------------
# /clan assign-title  (Daimyo only, writes to characters table)
# ---------------------------------------------------------------------------


async def test_assign_title_non_daimyo_rejected(
    db, seed_data, make_bot, make_interaction
):
    char = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() != "daimyo"
        ),
        None,
    )
    if char is None:
        pytest.skip("No non-Daimyo character in seed data")

    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.assign_title.callback(cog, interaction, member="anything", title="Bugyo")

    msg = interaction.followup.send.call_args.args[0]
    assert "daimyo" in msg.lower()


async def test_assign_title_daimyo_updates_character(
    db, seed_data, make_bot, make_interaction
):
    """Daimyo can assign a valid title to a same-faction member."""
    daimyo = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() == "daimyo"
        ),
        None,
    )
    if daimyo is None:
        pytest.skip("No Daimyo in seed data")

    faction = daimyo.get("faction", "")
    target = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("faction") == faction
            and c.get("title", "").strip().lower() != "daimyo"
            and c.get("discord_id") != daimyo["discord_id"]
        ),
        None,
    )
    if target is None:
        pytest.skip("No same-faction non-Daimyo target available")

    from bot.services.queries import reference

    valid_titles = await reference.get_all_titles(db)
    assignable = [t for t in valid_titles if t.strip().lower() not in ("daimyo", "")]
    if not assignable:
        pytest.skip("No assignable titles in DB")

    title_to_assign = assignable[0]
    old_title = target.get("title", "")
    target_id = str(target["discord_id"])

    bot = make_bot()
    # guild.get_member returns None (no real Discord)
    bot.get_guild.return_value = None
    cog = _make_cog(bot)
    interaction = make_interaction(daimyo["discord_id"], bot)

    try:
        await cog.assign_title.callback(
            cog, interaction, member=target_id, title=title_to_assign
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]

        if "requires" in msg.lower():
            # Tech requirement not met — acceptable outcome, skip DB check
            pytest.skip(f"Tech requirement not met for '{title_to_assign}'")

        assert "granted" in msg.lower() or title_to_assign.lower() in msg.lower()

        # Verify DB was updated
        updated = await char_queries.get_character(db, target_id)
        assert updated["title"] == title_to_assign
    finally:
        # Restore old title
        await char_queries.update_character(db, target_id, title=old_title)


async def test_assign_title_invalid_title_rejected(
    db, seed_data, make_bot, make_interaction
):
    """Assigning a nonexistent title should be rejected."""
    daimyo = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("title", "").strip().lower() == "daimyo"
        ),
        None,
    )
    if daimyo is None:
        pytest.skip("No Daimyo in seed data")

    faction = daimyo.get("faction", "")
    target = next(
        (
            c
            for c in seed_data["characters"]
            if c.get("faction") == faction
            and c.get("title", "").strip().lower() != "daimyo"
        ),
        None,
    )
    if target is None:
        pytest.skip("No non-Daimyo same-faction member in seed data")

    bot = make_bot()
    bot.get_guild.return_value = None
    cog = _make_cog(bot)
    interaction = make_interaction(daimyo["discord_id"], bot)

    await cog.assign_title.callback(
        cog, interaction, member=str(target["discord_id"]), title="FakeTitle_XYZ"
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "not a valid" in msg.lower() or "invalid" in msg.lower()
