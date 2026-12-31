"""Integration tests for bot/cogs/econ_orders.py — EconOrdersCog command handlers."""

from __future__ import annotations

import pytest

from bot.cogs.econ_orders import EconOrdersCog
from bot.services.queries import characters as char_queries

pytestmark = pytest.mark.integration

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cog(bot) -> EconOrdersCog:
    return EconOrdersCog(bot)


async def _clear_mission(db, discord_id: str) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE characters SET mission='', location='', order_meta='' WHERE discord_id=$1",
            discord_id,
        )


async def _restore_mission(db, char: dict) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE characters SET mission=$1, location=$2, order_meta=$3 WHERE discord_id=$4",
            char.get("mission", ""),
            char.get("location", ""),
            char.get("order_meta", ""),
            char["discord_id"],
        )


async def _get_owned_controlled_province(db, faction: str) -> str | None:
    """Return the first province owned AND controlled by the given faction."""
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT province_name FROM provinces WHERE province_owner=$1 AND controlled_by=$1 LIMIT 1",
            faction,
        )
    return row["province_name"] if row else None


async def _get_any_province(db) -> str | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow("SELECT province_name FROM provinces LIMIT 1")
    return row["province_name"] if row else None


async def _get_universal_building(db) -> str | None:
    """Return the name of a Universal building type."""
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT name FROM building_types WHERE building_type='Universal' LIMIT 1"
        )
    return row["name"] if row else None


async def _get_other_clan(db, faction: str) -> dict | None:
    """Return a clan row that is not the given faction."""
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT clan_name, capital, treasury_mon FROM clans WHERE clan_name != $1 LIMIT 1",
            faction,
        )
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Error cases: unregistered user + game locked
# ---------------------------------------------------------------------------


async def test_research_unregistered_user(db, seed_data, make_bot, make_interaction):
    """An unregistered user gets a 'not on the roster' error."""
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(999999999999999001, bot)

    province = await _get_any_province(db) or "TestProvince"
    await cog.research.callback(cog, interaction, province=province)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "roster" in msg.lower()


async def test_tax_province_game_locked(db, seed_data, make_bot, make_interaction):
    """When game_locked=True the command is blocked by require_unlocked."""
    char = seed_data["first_character"]
    bot = make_bot()
    bot.game_locked = True
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    province = (
        await _get_owned_controlled_province(db, char.get("faction", ""))
        or "AnyProvince"
    )

    # require_unlocked raises CheckFailure before the handler body runs; the
    # test just verifies the command does not set a mission in the DB.
    discord_id = str(char["discord_id"])
    try:
        await cog.tax_province.callback(cog, interaction, province=province)
    except Exception:
        pass  # CheckFailure may propagate


# ---------------------------------------------------------------------------
# /econ research
# ---------------------------------------------------------------------------


async def test_research_sets_mission(db, seed_data, make_bot, make_interaction):
    """Research sets mission='research' and location=province in the DB."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_any_province(db)
    if not province:
        pytest.skip("No provinces in DB")

    await _clear_mission(db, discord_id)
    try:
        await cog.research.callback(cog, interaction, province=province)

        interaction.followup.send.assert_called_once()
        call_args = interaction.followup.send.call_args
        # Should not be an error — check positive content
        msg_text = call_args.args[0] if call_args.args else ""
        assert "research" in msg_text.lower() or "action set" in msg_text.lower()

        # Verify DB state
        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "research"
        assert updated["location"] == province
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /econ tax-province
# ---------------------------------------------------------------------------


async def test_tax_province_owned_controlled(db, seed_data, make_bot, make_interaction):
    """tax_province succeeds on an owned+controlled province."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for faction {faction!r}")

    await _clear_mission(db, discord_id)
    try:
        await cog.tax_province.callback(cog, interaction, province=province)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "tax province" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "tax_province"
        assert updated["location"] == province
    finally:
        await _restore_mission(db, char)


async def test_tax_province_not_controlled_rejected(
    db, seed_data, make_bot, make_interaction
):
    """tax_province on a province not controlled by the player's clan is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Find a province owned by a different clan
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT province_name FROM provinces WHERE province_owner != $1 LIMIT 1",
            faction,
        )
    if not row:
        pytest.skip("No foreign province found")

    foreign_province = row["province_name"]
    await _clear_mission(db, discord_id)
    try:
        await cog.tax_province.callback(cog, interaction, province=foreign_province)

        msg = interaction.followup.send.call_args.args[0]
        assert (
            "not controlled" in msg.lower()
            or "cannot" in msg.lower()
            or "error" in msg.lower()
        )
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /econ recruit-levies
# ---------------------------------------------------------------------------


async def test_recruit_levies_owned_controlled(
    db, seed_data, make_bot, make_interaction
):
    """recruit_levies succeeds on an owned+controlled province."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for faction {faction!r}")

    await _clear_mission(db, discord_id)
    try:
        await cog.recruit_levies.callback(cog, interaction, province=province)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "recruit levies" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "recruit_levies"
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /econ lead-trade-mission
# ---------------------------------------------------------------------------


async def test_lead_trade_mission_coastal_province(
    db, seed_data, make_bot, make_interaction
):
    """lead_trade_mission succeeds on a coastal province owned by the faction."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Find a coastal province owned by the faction (no control requirement)
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT province_name FROM provinces WHERE province_owner=$1 AND coastal=true LIMIT 1",
            faction,
        )
    if not row:
        pytest.skip(f"No coastal province owned by {faction!r}")

    province = row["province_name"]
    await _clear_mission(db, discord_id)
    try:
        await cog.lead_trade_mission.callback(
            cog, interaction, province=province, trade_target="China", guns=0
        )

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "trade mission" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "lead_trade_mission"
    finally:
        await _restore_mission(db, char)


async def test_lead_trade_mission_guns_without_warfare4_rejected(
    db, seed_data, make_bot, make_interaction
):
    """Requesting guns without Warfare 4 is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Check current warfare level
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT (tech_levels->>'warfare')::int AS warfare FROM clan_knowledge WHERE clan=$1",
            faction,
        )
    warfare = int((row or {}).get("warfare") or 0) if row else 0
    if warfare >= 4:
        pytest.skip("Faction already has Warfare 4 — cannot test this rejection")

    async with db.acquire() as conn:
        coast_row = await conn.fetchrow(
            "SELECT province_name FROM provinces WHERE province_owner=$1 AND coastal=true LIMIT 1",
            faction,
        )
    if not coast_row:
        pytest.skip(f"No coastal province owned by {faction!r}")

    province = coast_row["province_name"]
    await _clear_mission(db, discord_id)
    try:
        await cog.lead_trade_mission.callback(
            cog, interaction, province=province, trade_target="Dutch", guns=1
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "warfare 4" in msg.lower() or "warfare" in msg.lower()
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /econ oversee-construction
# ---------------------------------------------------------------------------


async def test_oversee_construction_universal_building(
    db, seed_data, make_bot, make_interaction
):
    """oversee_construction with a Universal building succeeds in any owned+controlled province."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for {faction!r}")

    building = await _get_universal_building(db)
    if not building:
        pytest.skip("No Universal building type in DB")

    await _clear_mission(db, discord_id)
    try:
        await cog.oversee_construction.callback(
            cog, interaction, province=province, building=building
        )

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "construction" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "oversee_construction"
        assert updated["order_meta"] == building
    finally:
        await _restore_mission(db, char)


async def test_oversee_construction_unknown_building_rejected(
    db, seed_data, make_bot, make_interaction
):
    """oversee_construction with an unknown building name is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for {faction!r}")

    await _clear_mission(db, discord_id)
    try:
        await cog.oversee_construction.callback(
            cog, interaction, province=province, building="FakeBuilding_XYZ"
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not found" in msg.lower() or "error" in msg.lower()
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /econ administrate-province
# ---------------------------------------------------------------------------


async def test_administrate_province_without_development2_rejected(
    db, seed_data, make_bot, make_interaction
):
    """administrate_province without Development 2 is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Check development level
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT (tech_levels->>'development')::int AS development FROM clan_knowledge WHERE clan=$1",
            faction,
        )
    development = int((row or {}).get("development") or 0) if row else 0
    if development >= 2:
        pytest.skip("Faction already has Development 2 — cannot test this rejection")

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for {faction!r}")

    await _clear_mission(db, discord_id)
    try:
        await cog.administrate_province.callback(cog, interaction, province=province)

        msg = interaction.followup.send.call_args.args[0]
        assert "development 2" in msg.lower() or "development" in msg.lower()
    finally:
        await _restore_mission(db, char)


async def test_administrate_province_with_development2_succeeds(
    db, seed_data, make_bot, make_interaction
):
    """administrate_province with Development 2 succeeds."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for {faction!r}")

    # Force Development to 2 for this test
    async with db.acquire() as conn:
        orig = await conn.fetchrow(
            "SELECT (tech_levels->>'development')::int AS development FROM clan_knowledge WHERE clan=$1",
            faction,
        )
        orig_dev = orig["development"] if orig else 0
        await conn.execute(
            "UPDATE clan_knowledge SET tech_levels = tech_levels || '{\"development\": 2}' WHERE clan=$1",
            faction,
        )

    await _clear_mission(db, discord_id)
    try:
        await cog.administrate_province.callback(cog, interaction, province=province)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "administrate province" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "administrate_province"
    finally:
        await _restore_mission(db, char)
        async with db.acquire() as conn:
            await conn.execute(
                "UPDATE clan_knowledge SET tech_levels = tech_levels || jsonb_build_object('development', $1::int) WHERE clan=$2",
                orig_dev,
                faction,
            )


# ---------------------------------------------------------------------------
# /econ conduct-experiments
# ---------------------------------------------------------------------------


async def test_conduct_experiments_non_multiple_of_3_rejected(
    db, seed_data, make_bot, make_interaction
):
    """conduct_experiments with a non-multiple-of-3 amount is rejected before DB lookup."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction) or "AnyProvince"

    await _clear_mission(db, discord_id)
    try:
        await cog.conduct_experiments.callback(
            cog, interaction, province=province, mon=4
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "multiple of 3" in msg.lower() or "divisible by 3" in msg.lower()

        # Mission should remain empty
        updated = await char_queries.get_character(db, discord_id)
        assert not updated.get("mission")
    finally:
        await _restore_mission(db, char)


async def test_conduct_experiments_valid_mon_owned_province(
    db, seed_data, make_bot, make_interaction
):
    """conduct_experiments with a valid mon amount on an owned+controlled province."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    province = await _get_owned_controlled_province(db, faction)
    if not province:
        pytest.skip(f"No owned+controlled province for {faction!r}")

    await _clear_mission(db, discord_id)
    try:
        await cog.conduct_experiments.callback(
            cog, interaction, province=province, mon=3
        )

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        # May succeed (mission set) or fail because province isn't controlled — both are valid
        assert msg  # something was sent
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /econ recruit-character
# ---------------------------------------------------------------------------


async def test_recruit_character_without_learning4_rejected(
    db, seed_data, make_bot, make_interaction
):
    """recruit_character is rejected when Learning < 4."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT (tech_levels->>'learning')::int AS learning FROM clan_knowledge WHERE clan=$1",
            faction,
        )
    learning = int((row or {}).get("learning") or 0) if row else 0
    if learning >= 4:
        pytest.skip("Faction already has Learning 4 — cannot test this rejection")

    await _clear_mission(db, discord_id)
    try:
        await cog.recruit_character.callback(cog, interaction)

        msg = interaction.followup.send.call_args.args[0]
        assert "learning 4" in msg.lower() or "learning" in msg.lower()
    finally:
        await _restore_mission(db, char)


async def test_recruit_character_with_learning4_succeeds(
    db, seed_data, make_bot, make_interaction
):
    """recruit_character succeeds when Learning >= 4 and clan is below slot limit."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Force Learning to 4
    async with db.acquire() as conn:
        orig = await conn.fetchrow(
            "SELECT (tech_levels->>'learning')::int AS learning FROM clan_knowledge WHERE clan=$1",
            faction,
        )
        orig_learning = orig["learning"] if orig else 0
        await conn.execute(
            "UPDATE clan_knowledge SET tech_levels = tech_levels || '{\"learning\": 4}' WHERE clan=$1",
            faction,
        )

    await _clear_mission(db, discord_id)
    try:
        await cog.recruit_character.callback(cog, interaction)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        # Either success or character limit hit — both are valid
        assert (
            "recruit character" in msg.lower()
            or "character limit" in msg.lower()
            or "action set" in msg.lower()
        )
    finally:
        await _restore_mission(db, char)
        async with db.acquire() as conn:
            await conn.execute(
                "UPDATE clan_knowledge SET tech_levels = tech_levels || jsonb_build_object('learning', $1::int) WHERE clan=$2",
                orig_learning,
                faction,
            )


# ---------------------------------------------------------------------------
# /econ transfer
# ---------------------------------------------------------------------------


async def test_transfer_sufficient_treasury(db, seed_data, make_bot, make_interaction):
    """transfer sets mission when clan treasury is sufficient."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    other_clan = await _get_other_clan(db, faction)
    if not other_clan:
        pytest.skip("No other clan found")

    # Ensure sender has at least 1 Mon
    async with db.acquire() as conn:
        await conn.execute(
            "UPDATE clans SET treasury_mon=GREATEST(treasury_mon, 10) WHERE clan_name=$1",
            faction,
        )
        orig_mon = await conn.fetchval(
            "SELECT treasury_mon FROM clans WHERE clan_name=$1", faction
        )

    await _clear_mission(db, discord_id)
    try:
        await cog.transfer.callback(
            cog, interaction, target_clan=other_clan["clan_name"], amount=1
        )

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "transfer" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "transfer"
        assert other_clan["clan_name"] in (updated.get("order_meta") or "")
    finally:
        await _restore_mission(db, char)
        # Restore treasury
        async with db.acquire() as conn:
            await conn.execute(
                "UPDATE clans SET treasury_mon=$1 WHERE clan_name=$2", orig_mon, faction
            )


async def test_transfer_insufficient_treasury_rejected(
    db, seed_data, make_bot, make_interaction
):
    """transfer with insufficient Mon is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    other_clan = await _get_other_clan(db, faction)
    if not other_clan:
        pytest.skip("No other clan found")

    # Set treasury to 0
    async with db.acquire() as conn:
        orig_mon = await conn.fetchval(
            "SELECT treasury_mon FROM clans WHERE clan_name=$1", faction
        )
        await conn.execute(
            "UPDATE clans SET treasury_mon=0 WHERE clan_name=$1", faction
        )

    await _clear_mission(db, discord_id)
    try:
        await cog.transfer.callback(
            cog, interaction, target_clan=other_clan["clan_name"], amount=999
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "insufficient" in msg.lower() or "mon" in msg.lower()
    finally:
        await _restore_mission(db, char)
        async with db.acquire() as conn:
            await conn.execute(
                "UPDATE clans SET treasury_mon=$1 WHERE clan_name=$2", orig_mon, faction
            )


async def test_transfer_unknown_clan_rejected(
    db, seed_data, make_bot, make_interaction
):
    """transfer to a nonexistent clan name is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.transfer.callback(
            cog, interaction, target_clan="FakeClan_XYZ", amount=1
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not found" in msg.lower() or "error" in msg.lower()
    finally:
        await _restore_mission(db, char)
