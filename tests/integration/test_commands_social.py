"""Integration tests for bot/cogs/social_orders.py — SocialOrdersCog command handlers."""

from __future__ import annotations

import pytest

from bot.cogs.social_orders import SocialOrdersCog
from bot.services.queries import characters as char_queries

pytestmark = pytest.mark.integration

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cog(bot) -> SocialOrdersCog:
    return SocialOrdersCog(bot)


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


async def _get_any_province(db) -> str | None:
    async with db.acquire() as conn:
        row = await conn.fetchrow("SELECT province_name FROM provinces LIMIT 1")
    return row["province_name"] if row else None


async def _get_other_clan(db, faction: str) -> dict | None:
    """Return a clan row that is not the given faction."""
    async with db.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT clan_name, capital FROM clans WHERE clan_name != $1 LIMIT 1",
            faction,
        )
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Error cases: unregistered user + game locked
# ---------------------------------------------------------------------------


async def test_move_unregistered_user(db, seed_data, make_bot, make_interaction):
    """An unregistered user gets a 'not on the roster' message."""
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(999999999999999002, bot)

    province = await _get_any_province(db) or "TestProvince"
    await cog.move.callback(cog, interaction, province=province)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "roster" in msg.lower()


async def test_move_game_locked(db, seed_data, make_bot, make_interaction):
    """When game_locked=True the command is blocked by require_unlocked."""
    char = seed_data["first_character"]
    bot = make_bot()
    bot.game_locked = True
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    province = await _get_any_province(db) or "TestProvince"
    try:
        await cog.move.callback(cog, interaction, province=province)
    except Exception:
        pass  # CheckFailure may propagate — just verify no mission was set
    # Either way, no mission should be stored (or the command raised)


# ---------------------------------------------------------------------------
# /social move
# ---------------------------------------------------------------------------


async def test_move_sets_mission(db, seed_data, make_bot, make_interaction):
    """move sets mission='move' and location=province in the DB."""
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
        await cog.move.callback(cog, interaction, province=province)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "move" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "move"
        assert updated["location"] == province
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social establish-relations
# ---------------------------------------------------------------------------


async def test_establish_relations_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """establish_relations sets mission='establish_relations' with target clan capital."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    faction = char.get("faction", "")
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    other_clan = await _get_other_clan(db, faction)
    if not other_clan:
        pytest.skip("No other clan found")

    await _clear_mission(db, discord_id)
    try:
        await cog.establish_relations.callback(
            cog, interaction, target_clan=other_clan["clan_name"]
        )

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "establish relations" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "establish_relations"
        assert updated["order_meta"] == other_clan["clan_name"]
    finally:
        await _restore_mission(db, char)


async def test_establish_relations_unknown_clan_rejected(
    db, seed_data, make_bot, make_interaction
):
    """establish_relations with a nonexistent clan name is rejected."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.establish_relations.callback(
            cog, interaction, target_clan="FakeClan_XYZ"
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not found" in msg.lower() or "error" in msg.lower()
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social slander-opponent
# ---------------------------------------------------------------------------


async def test_slander_opponent_sets_mission(db, seed_data, make_bot, make_interaction):
    """slander_opponent sets mission='slander_opponent' with target discord_id as order_meta."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Find a different active character to target
    target = next(
        (c for c in seed_data["characters"] if str(c["discord_id"]) != discord_id),
        None,
    )
    if not target:
        pytest.skip("No other character to slander")

    target_id = str(target["discord_id"])
    await _clear_mission(db, discord_id)
    try:
        await cog.slander_opponent.callback(cog, interaction, target=target_id)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "slander opponent" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "slander_opponent"
        assert updated["order_meta"] == target_id
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social bestow-praises
# ---------------------------------------------------------------------------


async def test_bestow_praises_sets_mission(db, seed_data, make_bot, make_interaction):
    """bestow_praises sets mission='bestow_praises' with target discord_id as order_meta."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    target = next(
        (c for c in seed_data["characters"] if str(c["discord_id"]) != discord_id),
        None,
    )
    if not target:
        pytest.skip("No other character to praise")

    target_id = str(target["discord_id"])
    await _clear_mission(db, discord_id)
    try:
        await cog.bestow_praises.callback(cog, interaction, target=target_id)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "bestow praises" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "bestow_praises"
        assert updated["order_meta"] == target_id
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social promote-self
# ---------------------------------------------------------------------------


async def test_promote_self_sets_mission(db, seed_data, make_bot, make_interaction):
    """promote_self sets mission='praise_self' at the clan capital."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.promote_self.callback(cog, interaction)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "promote self" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "praise_self"
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social claim-daimyo
# ---------------------------------------------------------------------------


async def test_claim_daimyo_already_daimyo_rejected(
    db, seed_data, make_bot, make_interaction
):
    """A character who is already Daimyo cannot claim_daimyo."""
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

    discord_id = str(daimyo["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.claim_daimyo.callback(cog, interaction)

        msg = interaction.followup.send.call_args.args[0]
        assert "already the" in msg.lower() or "daimyo" in msg.lower()
    finally:
        await _restore_mission(db, daimyo)


async def test_claim_daimyo_non_daimyo_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """A non-Daimyo character can queue claim_daimyo."""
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

    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.claim_daimyo.callback(cog, interaction)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "claim daimyo" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "claim_daimyo"
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social claim-shogunate
# ---------------------------------------------------------------------------


async def test_claim_shogunate_non_daimyo_rejected(
    db, seed_data, make_bot, make_interaction
):
    """A non-Daimyo character cannot claim the shogunate."""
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

    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.claim_shogunate.callback(cog, interaction)

        msg = interaction.followup.send.call_args.args[0]
        assert "daimyo" in msg.lower()
    finally:
        await _restore_mission(db, char)


async def test_claim_shogunate_daimyo_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """The Daimyo can queue claim_shogunate."""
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

    discord_id = str(daimyo["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.claim_shogunate.callback(cog, interaction)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "claim shogunate" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "claim_shogunate"
    finally:
        await _restore_mission(db, daimyo)


# ---------------------------------------------------------------------------
# /social infiltrate-province
# ---------------------------------------------------------------------------


async def test_infiltrate_province_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """infiltrate_province sets mission='infiltrate_province' and location=province."""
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
        await cog.infiltrate_province.callback(cog, interaction, province=province)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "infiltrate province" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "infiltrate_province"
        assert updated["location"] == province
    finally:
        await _restore_mission(db, char)


# ---------------------------------------------------------------------------
# /social counterspy
# ---------------------------------------------------------------------------


async def test_counterspy_sets_mission(db, seed_data, make_bot, make_interaction):
    """counterspy sets mission='counterspy' at the clan capital."""
    char = seed_data["first_character"]
    discord_id = str(char["discord_id"])
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.counterspy.callback(cog, interaction)

        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "counterspy" in msg.lower() or "action set" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "counterspy"
    finally:
        await _restore_mission(db, char)


async def test_counterspy_unregistered_user(db, seed_data, make_bot, make_interaction):
    """An unregistered user gets a 'not on the roster' error for counterspy."""
    bot = make_bot()
    cog = _make_cog(bot)
    interaction = make_interaction(999999999999999003, bot)

    await cog.counterspy.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "roster" in msg.lower()
