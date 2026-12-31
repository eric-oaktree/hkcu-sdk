"""Integration tests: round-trip tests for all query modules."""

import pytest

from bot.services.queries import (
    armies,
    characters,
    clans,
    game_state,
    knowledge,
    letters,
    provinces,
    queues,
    reference,
)

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# characters
# ---------------------------------------------------------------------------


async def test_get_character(db, seed_data):
    """get_character returns the expected row by discord_id."""
    char = seed_data["first_character"]
    result = await characters.get_character(db, char["discord_id"])
    assert result is not None
    assert result["discord_id"] == char["discord_id"]
    assert result["character_name"] == char["character_name"]


async def test_get_character_missing(db):
    """get_character returns None for a nonexistent discord_id."""
    result = await characters.get_character(db, "nonexistent_id_99999")
    assert result is None


async def test_get_all_characters(db, seed_data):
    """get_all_characters returns at least as many rows as the seed."""
    result = await characters.get_all_characters(db)
    assert isinstance(result, list)
    assert len(result) >= len(seed_data["characters"])


async def test_get_active_characters(db):
    """get_active_characters excludes dead characters."""
    result = await characters.get_active_characters(db)
    assert isinstance(result, list)
    for char in result:
        assert char["status"] != "dead"


async def test_update_character_roundtrip(db, seed_data):
    """update_character persists a field change that is then read back."""
    char = seed_data["first_character"]
    discord_id = char["discord_id"]
    original_score = char["score"]

    new_score = (original_score or 0) + 1
    await characters.update_character(db, discord_id, score=new_score)

    updated = await characters.get_character(db, discord_id)
    assert updated["score"] == new_score

    # restore
    await characters.update_character(db, discord_id, score=original_score)
    restored = await characters.get_character(db, discord_id)
    assert restored["score"] == original_score


async def test_upsert_character_insert_and_update(db, db_pool):
    """upsert_character inserts a new row and then updates it without error."""
    test_id = "upsert_test_discord_id_integration"

    # Clean up any leftover from a previous failed run
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM characters WHERE discord_id = $1", test_id)

    await characters.upsert_character(
        db,
        test_id,
        character_name="Test Character",
        faction="TestClan",
        status="active",
        location="Kyoto",
        current_location="Kyoto",
        mission="",
        order_meta="",
        authority=0,
        score=0,
        title="",
    )

    result = await characters.get_character(db, test_id)
    assert result is not None
    assert result["character_name"] == "Test Character"

    # Update via upsert
    await characters.upsert_character(db, test_id, character_name="Updated Character")
    updated = await characters.get_character(db, test_id)
    assert updated["character_name"] == "Updated Character"

    # Cleanup
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM characters WHERE discord_id = $1", test_id)


async def test_update_characters_bulk(db, seed_data):
    """update_characters_bulk applies multiple updates in one transaction."""
    chars = seed_data["characters"]
    if len(chars) < 2:
        pytest.skip("Need at least 2 characters for bulk update test")

    original_scores = [(c["discord_id"], c["score"]) for c in chars[:2]]
    updates = [
        (discord_id, {"score": (score or 0) + 10})
        for discord_id, score in original_scores
    ]

    await characters.update_characters_bulk(db, updates)

    for discord_id, original_score in original_scores:
        result = await characters.get_character(db, discord_id)
        assert result["score"] == (original_score or 0) + 10

    # Restore
    restore = [(discord_id, {"score": score}) for discord_id, score in original_scores]
    await characters.update_characters_bulk(db, restore)


# ---------------------------------------------------------------------------
# clans
# ---------------------------------------------------------------------------


async def test_get_clan(db, seed_data):
    """get_clan returns the expected row by clan_name."""
    clan = seed_data["first_clan"]
    result = await clans.get_clan(db, clan["clan_name"])
    assert result is not None
    assert result["clan_name"] == clan["clan_name"]


async def test_get_clan_missing(db):
    """get_clan returns None for a nonexistent clan."""
    result = await clans.get_clan(db, "Nonexistent Clan 99999")
    assert result is None


async def test_get_all_clans(db, seed_data):
    """get_all_clans returns at least as many rows as the seed."""
    result = await clans.get_all_clans(db)
    assert isinstance(result, list)
    assert len(result) >= len(seed_data["clans"])


async def test_update_clan_roundtrip(db, seed_data):
    """update_clan persists a field change that is then read back."""
    clan = seed_data["first_clan"]
    clan_name = clan["clan_name"]
    original_treasury = clan["treasury_mon"]

    new_treasury = (original_treasury or 0) + 50
    await clans.update_clan(db, clan_name, treasury_mon=new_treasury)

    updated = await clans.get_clan(db, clan_name)
    assert updated["treasury_mon"] == new_treasury

    # restore
    await clans.update_clan(db, clan_name, treasury_mon=original_treasury)


async def test_get_all_alliances(db):
    """get_all_alliances returns a list (possibly empty)."""
    result = await clans.get_all_alliances(db)
    assert isinstance(result, list)


async def test_set_and_clear_alliance(db, seed_data):
    """set_alliance and clear_alliance round-trip correctly."""
    clans_list = seed_data["clans"]
    if len(clans_list) < 2:
        pytest.skip("Need at least 2 clans for alliance test")

    clan_a = clans_list[0]["clan_name"]
    clan_b = clans_list[1]["clan_name"]

    # Ensure clean state
    await clans.clear_alliance(db, clan_a, clan_b)

    await clans.set_alliance(db, clan_a, clan_b)
    all_alliances = await clans.get_all_alliances(db)
    pairs = [(r["clan"], r["target"]) for r in all_alliances]
    assert tuple(sorted((clan_a, clan_b))) in pairs

    # Idempotent insert should not error
    await clans.set_alliance(db, clan_a, clan_b)

    await clans.clear_alliance(db, clan_a, clan_b)
    all_alliances_after = await clans.get_all_alliances(db)
    pairs_after = [(r["clan"], r["target"]) for r in all_alliances_after]
    assert tuple(sorted((clan_a, clan_b))) not in pairs_after


async def test_update_clans_bulk(db, seed_data):
    """update_clans_bulk applies multiple updates in one transaction."""
    clans_list = seed_data["clans"]
    if len(clans_list) < 2:
        pytest.skip("Need at least 2 clans for bulk update test")

    originals = [(c["clan_name"], c["treasury_mon"]) for c in clans_list[:2]]
    updates = [(name, {"treasury_mon": (mon or 0) + 100}) for name, mon in originals]

    await clans.update_clans_bulk(db, updates)

    for name, original_mon in originals:
        result = await clans.get_clan(db, name)
        assert result["treasury_mon"] == (original_mon or 0) + 100

    # Restore
    restore = [(name, {"treasury_mon": mon}) for name, mon in originals]
    await clans.update_clans_bulk(db, restore)


# ---------------------------------------------------------------------------
# provinces
# ---------------------------------------------------------------------------


async def test_get_province(db, seed_data):
    """get_province returns the expected row by province_name."""
    prov = seed_data["first_province"]
    result = await provinces.get_province(db, prov["province_name"])
    assert result is not None
    assert result["province_name"] == prov["province_name"]


async def test_get_province_missing(db):
    """get_province returns None for a nonexistent province."""
    result = await provinces.get_province(db, "Nonexistent Province 99999")
    assert result is None


async def test_get_all_provinces(db, seed_data):
    """get_all_provinces returns at least as many rows as the seed."""
    result = await provinces.get_all_provinces(db)
    assert isinstance(result, list)
    assert len(result) >= len(seed_data["provinces"])


async def test_update_province_roundtrip(db, seed_data):
    """update_province persists a field change that is then read back."""
    prov = seed_data["first_province"]
    province_name = prov["province_name"]
    original_stockpile = prov["tax_stockpile_current"]

    new_stockpile = (original_stockpile or 0) + 10
    await provinces.update_province(
        db, province_name, tax_stockpile_current=new_stockpile
    )

    updated = await provinces.get_province(db, province_name)
    assert updated["tax_stockpile_current"] == new_stockpile

    # restore
    await provinces.update_province(
        db, province_name, tax_stockpile_current=original_stockpile
    )


async def test_get_all_connections(db):
    """get_all_connections returns a list of province connection rows."""
    result = await provinces.get_all_connections(db)
    assert isinstance(result, list)
    assert len(result) >= 5
    for row in result:
        assert "province_a" in row
        assert "province_b" in row


async def test_get_all_fortress_status(db):
    """get_all_fortress_status returns a list (possibly empty)."""
    result = await provinces.get_all_fortress_status(db)
    assert isinstance(result, list)


async def test_update_provinces_bulk(db, seed_data):
    """update_provinces_bulk applies multiple updates in one transaction."""
    provs = seed_data["provinces"]
    if len(provs) < 2:
        pytest.skip("Need at least 2 provinces for bulk update test")

    originals = [(p["province_name"], p["tax_stockpile_current"]) for p in provs[:2]]
    updates = [
        (name, {"tax_stockpile_current": (val or 0) + 5}) for name, val in originals
    ]

    await provinces.update_provinces_bulk(db, updates)

    for name, original_val in originals:
        result = await provinces.get_province(db, name)
        assert result["tax_stockpile_current"] == (original_val or 0) + 5

    # Restore
    restore = [(name, {"tax_stockpile_current": val}) for name, val in originals]
    await provinces.update_provinces_bulk(db, restore)


# ---------------------------------------------------------------------------
# knowledge
# ---------------------------------------------------------------------------


async def test_get_all_knowledge(db, seed_data):
    """get_all_knowledge returns one row per clan."""
    result = await knowledge.get_all_knowledge(db)
    assert isinstance(result, list)
    assert len(result) == len(seed_data["clans"])


async def test_get_clan_knowledge(db, seed_data):
    """get_clan_knowledge returns the row for a specific clan."""
    clan = seed_data["first_clan"]
    result = await knowledge.get_clan_knowledge(db, clan["clan_name"])
    assert result is not None
    assert result["clan"] == clan["clan_name"]


async def test_get_clan_knowledge_missing(db):
    """get_clan_knowledge returns None for a nonexistent clan."""
    result = await knowledge.get_clan_knowledge(db, "Nonexistent Clan 99999")
    assert result is None


async def test_update_clan_knowledge_roundtrip(db, seed_data):
    """update_clan_knowledge persists a field change that is then read back."""
    clan = seed_data["first_clan"]
    clan_name = clan["clan_name"]

    original = await knowledge.get_clan_knowledge(db, clan_name)
    original_knowledge = original["knowledge"]

    new_knowledge = (original_knowledge or 0) + 1
    await knowledge.update_clan_knowledge(db, clan_name, knowledge=new_knowledge)

    updated = await knowledge.get_clan_knowledge(db, clan_name)
    assert updated["knowledge"] == new_knowledge

    # restore
    await knowledge.update_clan_knowledge(db, clan_name, knowledge=original_knowledge)


# ---------------------------------------------------------------------------
# game_state
# ---------------------------------------------------------------------------


async def test_get_game_state(db, seed_data):
    """get_game_state returns the singleton row."""
    result = await game_state.get_game_state(db)
    assert result is not None
    assert result["current_turn"] >= 1
    assert result["current_year"] >= 1


async def test_set_turn_year_roundtrip(db, seed_data):
    """set_turn_year updates turn and year, then restores them."""
    original = await game_state.get_game_state(db)
    original_turn = original["current_turn"]
    original_year = original["current_year"]

    await game_state.set_turn_year(
        db, new_turn=original_turn + 1, new_year=original_year + 1
    )

    updated = await game_state.get_game_state(db)
    assert updated["current_turn"] == original_turn + 1
    assert updated["current_year"] == original_year + 1

    # restore
    await game_state.set_turn_year(db, new_turn=original_turn, new_year=original_year)


async def test_set_locked_roundtrip(db):
    """set_locked toggles the locked flag and restores it."""
    original = await game_state.get_game_state(db)
    original_locked = original["locked"]

    await game_state.set_locked(db, not original_locked)
    updated = await game_state.get_game_state(db)
    assert updated["locked"] == (not original_locked)

    # restore
    await game_state.set_locked(db, original_locked)


# ---------------------------------------------------------------------------
# armies
# ---------------------------------------------------------------------------


async def test_get_all_armies(db):
    """get_all_armies returns a list (possibly empty if no armies seeded)."""
    result = await armies.get_all_armies(db)
    assert isinstance(result, list)


async def test_create_and_update_army(db, seed_data, db_pool):
    """create_army inserts a row, update_army modifies it, then clean up."""
    clan = seed_data["first_clan"]["clan_name"]
    prov = seed_data["first_province"]["province_name"]
    army_name = "test_integration_army_001"

    # Clean up any leftover
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM armies WHERE army_name = $1", army_name)

    await armies.create_army(
        db,
        {
            "army_name": army_name,
            "location": prov,
            "leader_id": None,
            "clan": clan,
            "spear_levies": 0,
            "sword_levies": 0,
            "archer_levies": 0,
            "cavalry": 0,
            "firearm_levies": 0,
            "samurai": 0,
            "siege_weapons": 0,
            "retreated": False,
        },
    )

    all_armies = await armies.get_all_armies(db)
    names = [a["army_name"] for a in all_armies]
    assert army_name in names

    await armies.update_army(db, army_name, spear_levies=5)
    all_armies_after = await armies.get_all_armies(db)
    updated = next(a for a in all_armies_after if a["army_name"] == army_name)
    assert updated["spear_levies"] == 5

    # Cleanup
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM armies WHERE army_name = $1", army_name)


async def test_get_clan_army_at_province(db, seed_data, db_pool):
    """get_clan_army_at_province returns None when no army present."""
    clan = seed_data["first_clan"]["clan_name"]
    prov = seed_data["first_province"]["province_name"]
    # We can't guarantee an army is at this province; just assert no crash
    result = await armies.get_clan_army_at_province(db, clan, prov)
    assert result is None or isinstance(result, dict)


async def test_create_army_idempotent(db, seed_data, db_pool):
    """create_army ON CONFLICT DO NOTHING means re-insert is a no-op."""
    clan = seed_data["first_clan"]["clan_name"]
    prov = seed_data["first_province"]["province_name"]
    army_name = "test_idempotent_army_002"

    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM armies WHERE army_name = $1", army_name)

    data = {
        "army_name": army_name,
        "location": prov,
        "leader_id": None,
        "clan": clan,
        "spear_levies": 3,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
        "retreated": False,
    }
    await armies.create_army(db, data)
    # Second insert should not raise
    await armies.create_army(db, data)

    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM armies WHERE army_name = $1", army_name)


# ---------------------------------------------------------------------------
# reference
# ---------------------------------------------------------------------------


async def test_get_all_building_types(db):
    """get_all_building_types returns a list of building type dicts."""
    result = await reference.get_all_building_types(db)
    assert isinstance(result, list)
    if result:
        assert "building_key" in result[0]


async def test_get_all_terrain_types(db):
    """get_all_terrain_types returns a list of terrain type dicts."""
    result = await reference.get_all_terrain_types(db)
    assert isinstance(result, list)
    if result:
        assert "terrain_name" in result[0]


async def test_get_all_titles(db):
    """get_all_titles returns a list of title name strings."""
    result = await reference.get_all_titles(db)
    assert isinstance(result, list)
    # Each element should be a string
    for title in result:
        assert isinstance(title, str)


# ---------------------------------------------------------------------------
# letters — full create → fetch → mark-sent cycle
# ---------------------------------------------------------------------------


async def test_letters_create_fetch_mark_sent(db, seed_data, db_pool):
    """Create a letter, fetch pending, mark sent, verify status change."""
    clan = seed_data["first_clan"]["clan_name"]
    char = seed_data["first_character"]

    letter_data = {
        "sender_discord_id": char["discord_id"],
        "sender_character": char["character_name"],
        "sender_title": char.get("title") or "",
        "sender_clan": char["faction"],
        "recipient_clan": clan,
        "content": "Integration test letter — delete me",
        "status": "pending",
    }

    letter_id = await letters.create_letter(db, letter_data)
    assert isinstance(letter_id, int)

    pending = await letters.get_pending_letters(db)
    pending_ids = [r["id"] for r in pending]
    assert letter_id in pending_ids

    await letters.mark_letter_sent(db, letter_id)

    pending_after = await letters.get_pending_letters(db)
    pending_ids_after = [r["id"] for r in pending_after]
    assert letter_id not in pending_ids_after

    # Cleanup
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM letters WHERE id = $1", letter_id)


async def test_get_letter_thread(db, seed_data):
    """get_letter_thread returns a string (possibly empty) for a known clan."""
    clan = seed_data["first_clan"]["clan_name"]
    result = await letters.get_letter_thread(db, clan)
    assert isinstance(result, str)


async def test_set_letter_thread_roundtrip(db, seed_data):
    """set_letter_thread persists a thread ID that get_letter_thread reads back."""
    clan = seed_data["first_clan"]["clan_name"]
    original_thread = await letters.get_letter_thread(db, clan)

    test_thread_id = "999888777666555444"
    await letters.set_letter_thread(db, clan, test_thread_id)

    retrieved = await letters.get_letter_thread(db, clan)
    assert retrieved == test_thread_id

    # restore
    await letters.set_letter_thread(db, clan, original_thread or "")


# ---------------------------------------------------------------------------
# queues (murder_queue)
# ---------------------------------------------------------------------------


async def test_get_murder_queue_empty_or_list(db):
    """get_murder_queue returns a list."""
    result = await queues.get_murder_queue(db)
    assert isinstance(result, list)


async def test_add_and_delete_murder_entry(db, seed_data, db_pool):
    """add_murder_entry inserts a row; delete_murder_entry removes it."""
    char = seed_data["first_character"]
    chars = seed_data["characters"]
    if len(chars) < 2:
        pytest.skip("Need at least 2 characters for murder queue test")

    executor_id = chars[0]["discord_id"]
    target_id = chars[1]["discord_id"]

    # Ensure clean state
    async with db_pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM murder_queue WHERE discord_id = $1 AND target_discord_id = $2",
            executor_id,
            target_id,
        )

    await queues.add_murder_entry(
        db, executor_id, target_id, secret=False, entry_type="execute"
    )

    queue = await queues.get_murder_queue(db)
    entries = [
        r
        for r in queue
        if r["discord_id"] == executor_id and r["target_discord_id"] == target_id
    ]
    assert len(entries) >= 1
    assert entries[0]["entry_type"] == "execute"

    await queues.delete_murder_entry(db, executor_id, target_id)

    queue_after = await queues.get_murder_queue(db)
    remaining = [
        r
        for r in queue_after
        if r["discord_id"] == executor_id
        and r["target_discord_id"] == target_id
        and r["entry_type"] != "capture_done"
    ]
    assert len(remaining) == 0


async def test_add_murder_entry_tombstone_not_deleted(db, seed_data, db_pool):
    """delete_murder_entry must not remove capture_done tombstones."""
    chars = seed_data["characters"]
    if len(chars) < 2:
        pytest.skip("Need at least 2 characters for tombstone test")

    executor_id = chars[0]["discord_id"]
    target_id = chars[1]["discord_id"]

    # Ensure clean state
    async with db_pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM murder_queue WHERE discord_id = $1 AND target_discord_id = $2",
            executor_id,
            target_id,
        )

    await queues.add_murder_entry(
        db, executor_id, target_id, secret=False, entry_type="capture_done"
    )

    await queues.delete_murder_entry(db, executor_id, target_id)

    queue = await queues.get_murder_queue(db)
    tombstones = [
        r
        for r in queue
        if r["discord_id"] == executor_id
        and r["target_discord_id"] == target_id
        and r["entry_type"] == "capture_done"
    ]
    assert len(tombstones) == 1, "Tombstone should NOT have been deleted"

    # Cleanup tombstone
    async with db_pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM murder_queue WHERE discord_id = $1 AND target_discord_id = $2",
            executor_id,
            target_id,
        )


async def test_clear_murder_queue(db, seed_data, db_pool):
    """clear_murder_queue removes all entries."""
    chars = seed_data["characters"]
    if len(chars) < 2:
        pytest.skip("Need at least 2 characters for clear queue test")

    executor_id = chars[0]["discord_id"]
    target_id = chars[1]["discord_id"]

    await queues.add_murder_entry(
        db, executor_id, target_id, secret=True, entry_type="execute"
    )

    await queues.clear_murder_queue(db)

    queue = await queues.get_murder_queue(db)
    assert len(queue) == 0
