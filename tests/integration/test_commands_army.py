"""Integration tests for bot/cogs/army_orders.py — ArmyOrdersCog command handlers."""

from __future__ import annotations

import pytest

from bot.cogs.army_orders import ArmyOrdersCog
from bot.services.queries import characters as char_queries
from bot.services.queries import armies as army_queries
from bot.services.queries import provinces as prov_queries
from bot.services.queries import game_state as gs_queries

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cog(bot) -> ArmyOrdersCog:
    return ArmyOrdersCog(bot)


async def _clear_mission(db, discord_id: str) -> None:
    """Reset a character's mission fields to empty."""
    await char_queries.update_character(
        db, discord_id, mission="", location="", order_meta=""
    )


# ---------------------------------------------------------------------------
# /army known-armies
# ---------------------------------------------------------------------------


async def test_known_armies_registered_user(db, seed_data, make_bot, make_interaction):
    """A registered active user receives an embed with army intel."""
    char = seed_data["first_character"]
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.known_armies.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args
    embed = call_kwargs.kwargs.get("embed")
    assert embed is not None
    assert "Army Intelligence" in embed.title


async def test_known_armies_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user gets an error message."""
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001001", bot)

    await cog.known_armies.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


# ---------------------------------------------------------------------------
# /army count-guns
# ---------------------------------------------------------------------------


async def test_count_guns_registered_user(db, seed_data, make_bot, make_interaction):
    """A registered active user receives their clan's gun stockpile."""
    char = seed_data["first_character"]
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(char["discord_id"], bot)

    await cog.count_guns.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    faction = char.get("faction", "")
    assert faction in msg
    assert "gun stockpile" in msg.lower()


async def test_count_guns_unregistered_user(db, seed_data, make_bot, make_interaction):
    """An unregistered user gets an error message."""
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001002", bot)

    await cog.count_guns.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


# ---------------------------------------------------------------------------
# /army hire-samurai
# ---------------------------------------------------------------------------


async def test_hire_samurai_sets_mission(db, seed_data, make_bot, make_interaction):
    """hire_samurai sets the character mission when the province is valid."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    # Find a province owned and controlled by the character's faction
    all_provinces = await prov_queries.get_all_provinces(db)
    owned_controlled = [
        p
        for p in all_provinces
        if p.get("province_owner") == faction and p.get("controlled_by") == faction
    ]
    if not owned_controlled:
        pytest.skip(f"No owned+controlled province for faction {faction}")

    province_name = owned_controlled[0]["province_name"]
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    # Ensure character starts with no mission
    await _clear_mission(db, discord_id)

    try:
        await cog.hire_samurai.callback(
            cog, interaction, province=province_name, count=1
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "hire samurai" in msg.lower()

        # Verify DB was updated
        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "hire_samurai"
        assert updated["location"] == province_name
        assert updated["order_meta"] == "1"
    finally:
        await _clear_mission(db, discord_id)


async def test_hire_samurai_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user gets 'not on the roster'."""
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001003", bot)

    province = seed_data["first_province"]["province_name"]
    await cog.hire_samurai.callback(cog, interaction, province=province, count=1)

    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


async def test_hire_samurai_wrong_province(db, seed_data, make_bot, make_interaction):
    """hire_samurai rejects provinces not controlled by the character's faction."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    # Find a province NOT controlled by this faction
    all_provinces = await prov_queries.get_all_provinces(db)
    foreign = next(
        (p for p in all_provinces if p.get("controlled_by") != faction),
        None,
    )
    if not foreign:
        pytest.skip("No foreign-controlled province in seed data")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.hire_samurai.callback(
            cog, interaction, province=foreign["province_name"], count=1
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not controlled by your clan" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


# ---------------------------------------------------------------------------
# /army produce-siege-weapons
# ---------------------------------------------------------------------------


async def test_produce_siege_weapons_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """produce_siege_weapons sets the mission when a valid province is given."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    # Find a province owned+controlled by the faction that has a Siege Works building
    all_provinces = await prov_queries.get_all_provinces(db)
    building_slots = (
        "building_slot_1",
        "building_slot_2",
        "building_slot_3",
        "building_slot_4",
        "building_slot_5",
    )
    siege_provinces = [
        p
        for p in all_provinces
        if p.get("province_owner") == faction
        and p.get("controlled_by") == faction
        and any(p.get(slot) == "Siege Works" for slot in building_slots)
    ]

    if not siege_provinces:
        pytest.skip(f"No Siege Works province for faction {faction}")

    province_name = siege_provinces[0]["province_name"]
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.produce_siege_weapons.callback(
            cog, interaction, province=province_name
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "produce siege weapons" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "produce_siege_weapons"
        assert updated["location"] == province_name
    finally:
        await _clear_mission(db, discord_id)


async def test_produce_siege_weapons_wrong_province(
    db, seed_data, make_bot, make_interaction
):
    """produce_siege_weapons rejects provinces not controlled by the faction."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_provinces = await prov_queries.get_all_provinces(db)
    foreign = next(
        (p for p in all_provinces if p.get("controlled_by") != faction),
        None,
    )
    if not foreign:
        pytest.skip("No foreign-controlled province in seed data")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.produce_siege_weapons.callback(
            cog, interaction, province=foreign["province_name"]
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not controlled by your clan" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


async def test_produce_siege_weapons_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user gets 'not on the roster'."""
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001004", bot)

    province = seed_data["first_province"]["province_name"]
    await cog.produce_siege_weapons.callback(cog, interaction, province=province)

    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


# ---------------------------------------------------------------------------
# /army lead-army
# ---------------------------------------------------------------------------


async def test_lead_army_sets_mission(db, seed_data, make_bot, make_interaction):
    """lead_army sets the mission when army and connected province are valid."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    # Find an army belonging to the faction
    all_armies = await army_queries.get_all_armies(db)
    clan_armies = [a for a in all_armies if a.get("clan") == faction]
    if not clan_armies:
        pytest.skip(f"No armies for faction {faction}")

    army_row = clan_armies[0]
    army_name = army_row["army_name"]
    army_location = army_row.get("location", "")

    # Find a province connected to the army's location
    connections = await prov_queries.get_all_connections(db)
    connected = set()
    for edge in connections:
        a, b = edge["province_a"], edge["province_b"]
        if a == army_location:
            connected.add(b)
        elif b == army_location:
            connected.add(a)

    if not connected:
        pytest.skip(
            f"Army '{army_name}' at '{army_location}' has no connected provinces"
        )

    target_province = next(iter(connected))

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.lead_army.callback(
            cog, interaction, army=army_name, province=target_province
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "lead army" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "move_army"
        assert updated["location"] == target_province
        assert updated["order_meta"] == army_name
    finally:
        await _clear_mission(db, discord_id)


async def test_lead_army_wrong_faction_army(db, seed_data, make_bot, make_interaction):
    """lead_army rejects an army that does not belong to the character's faction."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_armies = await army_queries.get_all_armies(db)
    foreign_army = next(
        (a for a in all_armies if a.get("clan") != faction),
        None,
    )
    if not foreign_army:
        pytest.skip("No foreign army in seed data")

    # Need any connected province — borrow the army's location itself or adjacent; any string works
    # for this rejection path (the faction check fires first)
    connections = await prov_queries.get_all_connections(db)
    army_location = foreign_army.get("location", "")
    connected = set()
    for edge in connections:
        a, b = edge["province_a"], edge["province_b"]
        if a == army_location:
            connected.add(b)
        elif b == army_location:
            connected.add(a)
    province = next(iter(connected)) if connected else "SomeProvince"

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.lead_army.callback(
            cog, interaction, army=foreign_army["army_name"], province=province
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not found" in msg.lower() or "does not belong" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


async def test_lead_army_disconnected_province(
    db, seed_data, make_bot, make_interaction
):
    """lead_army rejects a province not connected to the army's current location."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_armies = await army_queries.get_all_armies(db)
    clan_armies = [a for a in all_armies if a.get("clan") == faction]
    if not clan_armies:
        pytest.skip(f"No armies for faction {faction}")

    army_row = clan_armies[0]
    army_name = army_row["army_name"]
    army_location = army_row.get("location", "")

    # Build connected set and find a province that is NOT connected
    connections = await prov_queries.get_all_connections(db)
    connected = set()
    for edge in connections:
        a, b = edge["province_a"], edge["province_b"]
        if a == army_location:
            connected.add(b)
        elif b == army_location:
            connected.add(a)
    connected.add(army_location)

    all_provinces = await prov_queries.get_all_provinces(db)
    disconnected = next(
        (
            p["province_name"]
            for p in all_provinces
            if p["province_name"] not in connected
        ),
        None,
    )
    if not disconnected:
        pytest.skip("All provinces are connected to the army's location")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.lead_army.callback(
            cog, interaction, army=army_name, province=disconnected
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not connected" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


async def test_lead_army_unregistered_user(db, seed_data, make_bot, make_interaction):
    """An unregistered user gets 'not on the roster'."""
    all_armies = await army_queries.get_all_armies(db)
    if not all_armies:
        pytest.skip("No armies in seed data")

    army = all_armies[0]
    connections = await prov_queries.get_all_connections(db)
    army_location = army.get("location", "")
    connected = set()
    for edge in connections:
        a, b = edge["province_a"], edge["province_b"]
        if a == army_location:
            connected.add(b)
        elif b == army_location:
            connected.add(a)
    province = next(iter(connected)) if connected else "SomeProvince"

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001005", bot)

    await cog.lead_army.callback(
        cog, interaction, army=army["army_name"], province=province
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


# ---------------------------------------------------------------------------
# /army firearm-drill
# ---------------------------------------------------------------------------


async def test_firearm_drill_sets_mission(db, seed_data, make_bot, make_interaction):
    """firearm_drill sets the mission when the army belongs to the faction."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_armies = await army_queries.get_all_armies(db)
    clan_armies = [a for a in all_armies if a.get("clan") == faction]
    if not clan_armies:
        pytest.skip(f"No armies for faction {faction}")

    army_row = clan_armies[0]
    army_name = army_row["army_name"]
    army_location = army_row.get("location", "")

    levy_type = "Spear Levies"  # A common valid levy type

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.firearm_drill.callback(
            cog, interaction, army=army_name, levy_type=levy_type, count=5
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "firearm drill" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "firearm_drill"
        assert updated["location"] == army_location
        assert updated["order_meta"] == f"{army_name};{levy_type};5"
    finally:
        await _clear_mission(db, discord_id)


async def test_firearm_drill_wrong_faction_army(
    db, seed_data, make_bot, make_interaction
):
    """firearm_drill rejects an army not belonging to the character's faction."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_armies = await army_queries.get_all_armies(db)
    foreign_army = next(
        (a for a in all_armies if a.get("clan") != faction),
        None,
    )
    if not foreign_army:
        pytest.skip("No foreign army in seed data")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.firearm_drill.callback(
            cog,
            interaction,
            army=foreign_army["army_name"],
            levy_type="Spear Levies",
            count=5,
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not found" in msg.lower() or "does not belong" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


async def test_firearm_drill_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user gets 'not on the roster'."""
    all_armies = await army_queries.get_all_armies(db)
    if not all_armies:
        pytest.skip("No armies in seed data")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001006", bot)

    await cog.firearm_drill.callback(
        cog,
        interaction,
        army=all_armies[0]["army_name"],
        levy_type="Spear Levies",
        count=5,
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


# ---------------------------------------------------------------------------
# /army bribe-hostile-army
# ---------------------------------------------------------------------------


async def test_bribe_hostile_army_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """bribe_hostile_army sets the mission when a foreign army is provided."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_armies = await army_queries.get_all_armies(db)
    foreign_army = next(
        (a for a in all_armies if a.get("clan") != faction),
        None,
    )
    if not foreign_army:
        pytest.skip("No foreign army in seed data")

    army_name = foreign_army["army_name"]
    army_location = foreign_army.get("location", "")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.bribe_hostile_army.callback(
            cog, interaction, army=army_name, bribe_amount=10
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "bribe hostile army" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "bribe_army"
        assert updated["location"] == army_location
        assert updated["order_meta"] == f"{army_name};10"
    finally:
        await _clear_mission(db, discord_id)


async def test_bribe_hostile_army_own_faction_rejected(
    db, seed_data, make_bot, make_interaction
):
    """bribe_hostile_army rejects an army that belongs to the character's own faction."""
    char = seed_data["first_character"]
    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    all_armies = await army_queries.get_all_armies(db)
    own_army = next(
        (a for a in all_armies if a.get("clan") == faction),
        None,
    )
    if not own_army:
        pytest.skip(f"No armies for faction {faction}")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.bribe_hostile_army.callback(
            cog, interaction, army=own_army["army_name"], bribe_amount=10
        )

        msg = interaction.followup.send.call_args.args[0]
        assert "not found" in msg.lower() or "belongs to your faction" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


async def test_bribe_hostile_army_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user gets 'not on the roster'."""
    all_armies = await army_queries.get_all_armies(db)
    if not all_armies:
        pytest.skip("No armies in seed data")

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001007", bot)

    await cog.bribe_hostile_army.callback(
        cog, interaction, army=all_armies[0]["army_name"], bribe_amount=10
    )

    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()


# ---------------------------------------------------------------------------
# /army rally-samurai  (Shogunate only)
# ---------------------------------------------------------------------------


async def test_rally_samurai_non_shogunate_rejected(
    db, seed_data, make_bot, make_interaction
):
    """rally_samurai rejects characters whose faction is not the Shogunate."""
    gs = await gs_queries.get_game_state(db)
    shogun_clan = (gs.get("shogun_clan") or "").strip() if gs else ""

    # Find a character NOT in the shogunate
    char = next(
        (c for c in seed_data["characters"] if c.get("faction", "") != shogun_clan),
        None,
    )
    if char is None:
        pytest.skip("All seed characters are in the Shogunate")

    faction = char.get("faction", "")
    discord_id = str(char["discord_id"])

    # Find a province owned+controlled by this faction (needed to pass the province check)
    all_provinces = await prov_queries.get_all_provinces(db)
    owned_controlled = [
        p
        for p in all_provinces
        if p.get("province_owner") == faction and p.get("controlled_by") == faction
    ]
    province = (
        owned_controlled[0]["province_name"] if owned_controlled else "AnyProvince"
    )

    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.rally_samurai.callback(cog, interaction, province=province, count=2)

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "shogunate" in msg.lower()
    finally:
        await _clear_mission(db, discord_id)


async def test_rally_samurai_shogunate_sets_mission(
    db, seed_data, make_bot, make_interaction
):
    """rally_samurai sets the mission for a Shogunate faction character."""
    gs = await gs_queries.get_game_state(db)
    shogun_clan = (gs.get("shogun_clan") or "").strip() if gs else ""

    if not shogun_clan:
        pytest.skip("No Shogunate clan set in game_state")

    char = next(
        (c for c in seed_data["characters"] if c.get("faction", "") == shogun_clan),
        None,
    )
    if char is None:
        pytest.skip(f"No seed character in the Shogunate clan '{shogun_clan}'")

    discord_id = str(char["discord_id"])

    # Find a province owned+controlled by the Shogunate
    all_provinces = await prov_queries.get_all_provinces(db)
    owned_controlled = [
        p
        for p in all_provinces
        if p.get("province_owner") == shogun_clan
        and p.get("controlled_by") == shogun_clan
    ]
    if not owned_controlled:
        pytest.skip(f"No owned+controlled province for Shogunate faction {shogun_clan}")

    province_name = owned_controlled[0]["province_name"]
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction(discord_id, bot)

    await _clear_mission(db, discord_id)
    try:
        await cog.rally_samurai.callback(
            cog, interaction, province=province_name, count=3
        )

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        interaction.followup.send.assert_called_once()
        msg = interaction.followup.send.call_args.args[0]
        assert "rally samurai" in msg.lower()

        updated = await char_queries.get_character(db, discord_id)
        assert updated["mission"] == "rally_samurai"
        assert updated["location"] == province_name
        assert updated["order_meta"] == "3"
    finally:
        await _clear_mission(db, discord_id)


async def test_rally_samurai_unregistered_user(
    db, seed_data, make_bot, make_interaction
):
    """An unregistered user gets 'not on the roster'."""
    province = seed_data["first_province"]["province_name"]
    bot = make_bot()
    bot.game_locked = False
    cog = _make_cog(bot)
    interaction = make_interaction("999000000000001008", bot)

    await cog.rally_samurai.callback(cog, interaction, province=province, count=1)

    msg = interaction.followup.send.call_args.args[0]
    assert "not on the roster" in msg.lower()
