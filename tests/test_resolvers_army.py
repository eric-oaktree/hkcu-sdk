from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_cog():
    cog = MagicMock()
    cog.bot.db = MagicMock()
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    return cog


def make_state(**overrides):
    from bot.cogs.resolvers import GameState

    defaults = dict(
        armies=[],
        clans=[],
        provinces=[],
        knowledge=[],
    )
    defaults.update(overrides)
    return GameState(**defaults)


# ---------------------------------------------------------------------------
# _add_levies_to_province_army — behavior tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_levies_no_target_army_always_creates():
    """Default (no target_army_name): always creates a new army even if one exists at province."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    # An army already exists at Kyoto — but with no target_army_name we should still create.
    existing = {
        "army_name": "Existing Army",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": 2,
    }
    state = make_state(armies=[existing])
    created_armies: list[dict] = []

    async def fake_create_army(_db, army_data: dict) -> None:
        created_armies.append(dict(army_data))

    with (
        patch("bot.services.queries.armies.create_army", side_effect=fake_create_army),
        patch("bot.cogs.resolvers.generate_name", return_value="New Army"),
    ):
        await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="spear_levies",
            units_recruited=3,
        )

    assert len(created_armies) == 1
    assert created_armies[0]["spear_levies"] == 3


@pytest.mark.asyncio
async def test_add_levies_new_army_samurai_column_sets_correct_count():
    """Regression: when creating with levy_column='samurai', samurai count must equal units_recruited."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    state = make_state()
    created_armies: list[dict] = []

    async def fake_create_army(_db, army_data: dict) -> None:
        created_armies.append(dict(army_data))

    with (
        patch("bot.services.queries.armies.create_army", side_effect=fake_create_army),
        patch("bot.cogs.resolvers.generate_name", return_value="Test Army"),
    ):
        await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="samurai",
            units_recruited=3,
        )

    assert len(created_armies) == 1
    assert (
        created_armies[0]["samurai"] == 3
    ), "samurai count should equal units_recruited (3), not 0"


@pytest.mark.asyncio
async def test_add_levies_new_army_non_samurai_column_initialises_samurai_to_zero():
    """When creating a new army with a non-samurai levy_column, the samurai field is 0."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    state = make_state()
    created_armies: list[dict] = []

    async def fake_create_army(_db, army_data: dict) -> None:
        created_armies.append(dict(army_data))

    with (
        patch("bot.services.queries.armies.create_army", side_effect=fake_create_army),
        patch("bot.cogs.resolvers.generate_name", return_value="Test Army"),
    ):
        await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="spear_levies",
            units_recruited=5,
        )

    assert len(created_armies) == 1
    assert created_armies[0]["spear_levies"] == 5
    assert created_armies[0].get("samurai", 0) == 0


# ---------------------------------------------------------------------------
# firearm_drill + move_army conflict tests
# ---------------------------------------------------------------------------


def _make_army(**kwargs) -> dict:
    base = {
        "army_name": "Iron Army",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": "10",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    base.update(kwargs)
    return base


def _make_character(**kwargs) -> dict:
    base = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "move_army",
        "order_meta": "Iron Army",
        "location": "Osaka",
        "current_location": "Kyoto",
        "authority": "0",
    }
    base.update(kwargs)
    return base


@pytest.mark.asyncio
async def test_move_army_blocked_when_army_had_firearm_drill_same_turn():
    """move_army fails for an army that already had firearm_drill resolved this turn."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._drilled_armies = {"Iron Army"}
    cog._assaulting_armies = set()
    cog._army_previous_locations = {}

    army = _make_army()
    character = _make_character()
    state = make_state(
        armies=[army],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
        updates, _ = await resolve_move_army(cog, [character], state)

    assert len(updates) == 1
    char_id, update = updates[0]
    assert char_id == "111"
    # Character stays at the army's origin, not moved to target
    assert update["current_location"] == "Kyoto"
    assert update["mission"] == ""
    # Army must not have moved
    assert army["location"] == "Kyoto"


@pytest.mark.asyncio
async def test_move_army_proceeds_when_different_army_was_drilled():
    """move_army succeeds when a *different* army had firearm_drill; only same-army conflicts block."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._drilled_armies = {"Other Army"}  # different army drilled, not "Iron Army"
    cog._assaulting_armies = set()
    cog._army_previous_locations = {}

    army = _make_army()
    character = _make_character()
    state = make_state(
        armies=[army],
        fortress_status=[],
        diplo_grid=[],
    )

    with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
        updates, _ = await resolve_move_army(cog, [character], state)

    # Successful move: character gets authority bump + movement update (2 entries)
    char_updates = [upd for cid, upd in updates if cid == "111"]
    assert (
        len(char_updates) == 2
    ), "Expected authority update + movement update for a successful move"
    movement_update = char_updates[-1]
    assert movement_update["current_location"] == "Osaka"  # moved to target


@pytest.mark.asyncio
async def test_firearm_drill_populates_drilled_armies_set():
    """A successful firearm_drill adds the army name to cog._drilled_armies."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    army = _make_army(spear_levies="5", firearm_levies="0")
    clan = {"clan_name": "Oda", "gun_stockpile": "10"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;firearm_levies;spear_levies=3",
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    with (
        patch("bot.services.queries.armies.update_army", AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await resolve_firearm_drill(cog, [character], state)

    assert "Iron Army" in cog._drilled_armies


@pytest.mark.asyncio
async def test_add_levies_target_army_found_updates_it():
    """When target_army_name is provided and found in state.armies, units are added to that army."""
    from bot.cogs.resolvers import ResolversCog

    existing = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Kyoto",
        "spear_levies": 2,
    }
    state = make_state(armies=[existing])
    cog = make_cog()

    with patch(
        "bot.services.queries.armies.update_army", new_callable=AsyncMock
    ) as mock_update:
        await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="spear_levies",
            units_recruited=3,
            target_army_name="Oda Army 1",
        )

    mock_update.assert_awaited_once()
    _, kwargs = mock_update.call_args
    assert kwargs.get("spear_levies") == 5  # 2 existing + 3 recruited
    assert mock_update.call_args[0][1] == "Oda Army 1"  # correct army targeted


@pytest.mark.asyncio
async def test_add_levies_target_army_not_found_creates_fallback():
    """When target_army_name is provided but not found in state.armies, falls back to create."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    state = make_state(armies=[])
    created_armies: list[dict] = []

    async def fake_create_army(_db, army_data: dict) -> None:
        created_armies.append(dict(army_data))

    with (
        patch("bot.services.queries.armies.create_army", side_effect=fake_create_army),
        patch("bot.cogs.resolvers.generate_name", return_value="New Army"),
    ):
        await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="spear_levies",
            units_recruited=3,
            target_army_name="Ghost Army",  # not in state.armies
        )

    assert len(created_armies) == 1
    assert created_armies[0]["spear_levies"] == 3


# ---------------------------------------------------------------------------
# resolve_hire_samurai — attach parsing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_hire_samurai_with_attach_passes_target_army():
    """order_meta 'count;army_name' → target_army_name passed to _add_levies_to_province_army."""
    from bot.cogs._resolvers_army import resolve_hire_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "2;Oda Army 1",
        "authority": 5,
    }
    state = make_state(
        provinces=[
            {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"}
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 50}],
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await resolve_hire_samurai(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Oda Army 1"


@pytest.mark.asyncio
async def test_resolve_hire_samurai_no_attach_passes_none_target():
    """order_meta with count only → target_army_name=None passed to _add_levies_to_province_army."""
    from bot.cogs._resolvers_army import resolve_hire_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "2",
        "authority": 5,
    }
    state = make_state(
        provinces=[
            {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"}
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 50}],
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await resolve_hire_samurai(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] is None


# ---------------------------------------------------------------------------
# resolve_hire_samurai — Estate building cost reduction
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_hire_samurai_estate_reduces_cost_by_2():
    """Hiring Samurai in a province with an Estate costs 5 Mon each instead of 7."""
    from bot.cogs._resolvers_army import resolve_hire_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock(return_value="Oda Army 1")

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "2",
        "authority": 5,
    }
    # Province has an Estate in slot 1; treasury has exactly 10 Mon (enough for 2 at 5 each, not at 7 each)
    state = make_state(
        provinces=[
            {
                "province_name": "Kyoto",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "building_slot_1": "Estate",
                "building_slot_2": "",
                "building_slot_3": "",
                "building_slot_4": "",
                "building_slot_5": "",
            }
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 10}],
    )

    clan_updates_seen: list = []

    async def fake_update_bulk(_db, updates):
        clan_updates_seen.extend(updates)

    with patch(
        "bot.services.queries.clans.update_clans_bulk", side_effect=fake_update_bulk
    ):
        await resolve_hire_samurai(cog, [character], state)

    # Should have recruited 2 Samurai (10 Mon // 5 = 2 affordable), not 1 (10 // 7 = 1)
    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert (
        kwargs["units_recruited"] == 2
    ), "Estate should reduce cost to 5 Mon, allowing 2 recruits for 10 Mon"

    # Treasury deducted 10 Mon (2 × 5), not 7 Mon (1 × 7)
    assert len(clan_updates_seen) == 1
    faction, update = clan_updates_seen[0]
    assert faction == "Oda"
    assert update["treasury_mon"] == 0, "10 Mon − (2 × 5) = 0 remaining"


# ---------------------------------------------------------------------------
# resolve_rally_samurai — attach parsing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_rally_samurai_with_attach_passes_target_army():
    """order_meta 'count;army_name' → target_army_name passed to _add_levies_to_province_army."""
    from bot.cogs._resolvers_army import resolve_rally_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "3;Oda Army 1",
    }
    state = make_state(
        provinces=[
            {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"}
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 50}],
        shogun_clan="Oda",
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await resolve_rally_samurai(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Oda Army 1"


@pytest.mark.asyncio
async def test_resolve_rally_samurai_no_attach_passes_none_target():
    """order_meta with count only → target_army_name=None."""
    from bot.cogs._resolvers_army import resolve_rally_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "3",
    }
    state = make_state(
        provinces=[
            {"province_name": "Kyoto", "province_owner": "Oda", "controlled_by": "Oda"}
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 50}],
        shogun_clan="Oda",
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await resolve_rally_samurai(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] is None


# ---------------------------------------------------------------------------
# resolve_rally_samurai — Estate building cost reduction
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_rally_samurai_estate_reduces_cost_by_2():
    """Rallying Samurai in a province with an Estate costs 4 Mon each instead of 6."""
    from bot.cogs._resolvers_army import resolve_rally_samurai

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "3",
    }
    # Province has an Estate; treasury has exactly 12 Mon (enough for 3 at 4 each, not at 6 each)
    state = make_state(
        provinces=[
            {
                "province_name": "Kyoto",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "building_slot_1": "Estate",
                "building_slot_2": "",
                "building_slot_3": "",
                "building_slot_4": "",
                "building_slot_5": "",
            }
        ],
        clans=[{"clan_name": "Oda", "treasury_mon": 12}],
        shogun_clan="Oda",
    )

    clan_updates_seen: list = []

    async def fake_update_bulk(_db, updates):
        clan_updates_seen.extend(updates)

    with patch(
        "bot.services.queries.clans.update_clans_bulk", side_effect=fake_update_bulk
    ):
        await resolve_rally_samurai(cog, [character], state)

    # Should have recruited 3 Samurai (12 Mon // 4 = 3 affordable), not 2 (12 // 6 = 2)
    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert (
        kwargs["units_recruited"] == 3
    ), "Estate should reduce cost to 4 Mon, allowing 3 recruits for 12 Mon"

    # Treasury deducted 12 Mon (3 × 4), leaving 0
    assert len(clan_updates_seen) == 1
    faction, update = clan_updates_seen[0]
    assert faction == "Oda"
    assert update["treasury_mon"] == 0, "12 Mon − (3 × 4) = 0 remaining"


# ---------------------------------------------------------------------------
# resolve_produce_siege_weapons — attach parsing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_produce_siege_weapons_with_attach_passes_target_army():
    """order_meta = army_name → target_army_name passed to _add_levies_to_province_army."""
    from bot.cogs._resolvers_army import resolve_produce_siege_weapons

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "Oda Army 1",
    }
    province_row = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "building_slot_1": "Siege Works",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = make_state(
        provinces=[province_row],
        clans=[{"clan_name": "Oda", "treasury_mon": 50}],
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await resolve_produce_siege_weapons(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Oda Army 1"


@pytest.mark.asyncio
async def test_resolve_produce_siege_weapons_no_attach_passes_none_target():
    """order_meta = '' → target_army_name=None."""
    from bot.cogs._resolvers_army import resolve_produce_siege_weapons

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "",
    }
    province_row = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "building_slot_1": "Siege Works",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = make_state(
        provinces=[province_row],
        clans=[{"clan_name": "Oda", "treasury_mon": 50}],
    )

    with patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock):
        await resolve_produce_siege_weapons(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] is None


# ---------------------------------------------------------------------------
# resolve_bribe_army + resolve_battles integration
# ---------------------------------------------------------------------------


def _make_bribe_integration_cog():
    """ResolversCog with all attributes needed for bribe+battle integration tests."""
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.db = MagicMock()
    bot.config.guild_id = 999
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._army_previous_locations = {}
    cog._assaulting_armies = set()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    return cog


@pytest.mark.asyncio
async def test_bribe_success_uncontested_flips_province():
    """Successful bribe of the only hostile army in a province causes province
    control to flip to the bribing faction (uncontested occupation via resolve_battles).
    """
    from bot.cogs._resolvers_army import resolve_bribe_army
    from bot.cogs._resolvers_battles import resolve_battles

    cog = _make_bribe_integration_cog()

    province_row = {
        "province_name": "Kyoto",
        "province_terrain": "Plains",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "tax_stockpile_current": "0",
    }
    target_army = {
        "army_name": "TK-1",
        "clan": "Tokugawa",
        "location": "Kyoto",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    character = {
        "discord_id": "oda-1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "mission": "bribe_army",
        "order_meta": "Kyoto;10",
        "authority": "3",
    }
    state = make_state(
        armies=[target_army],
        provinces=[
            province_row,
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            },
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "100"},
            {"clan_name": "Tokugawa", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Tokugawa", "learning": "0", "warfare": "0", "piety": "0"},
        ],
        roster=[character],
        diplo_grid=[],
        fortress_status=[],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_province", new_callable=AsyncMock
        ) as mock_update_prov,
        patch("bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.armies.delete_army", new_callable=AsyncMock),
    ):
        await resolve_bribe_army(cog, [character], state)
        assert (
            target_army["clan"] == "Oda"
        ), "Army should be bribed to Oda before battle phase"
        await resolve_battles(cog, state)

    controlled_by_updated = any(
        c.kwargs.get("controlled_by") == "Oda" for c in mock_update_prov.call_args_list
    )
    assert (
        controlled_by_updated
    ), "Province should flip to Oda after uncontested bribe occupation"


@pytest.mark.asyncio
async def test_bribe_success_with_immune_army_triggers_battle():
    """Successful bribe when an immune hostile army (led + Warfare 5) is also present
    triggers a battle between the newly-bribed army and the immune army."""
    from bot.cogs._resolvers_army import resolve_bribe_army
    from bot.cogs._resolvers_battles import resolve_battles

    cog = _make_bribe_integration_cog()

    province_row = {
        "province_name": "Kyoto",
        "province_terrain": "Plains",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "tax_stockpile_current": "0",
    }
    # Eligible army: no leader → will be bribed
    eligible_army = {
        "army_name": "TK-eligible",
        "clan": "Tokugawa",
        "location": "Kyoto",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "",
        "retreated": False,
    }
    # Immune army: has a leader + clan Warfare 5 → immune to bribe
    immune_army = {
        "army_name": "TK-immune",
        "clan": "Tokugawa",
        "location": "Kyoto",
        "spear_levies": "5",
        "sword_levies": "0",
        "archer_levies": "0",
        "cavalry": "0",
        "firearm_levies": "0",
        "samurai": "0",
        "siege_weapons": "0",
        "leader_id": "999",
        "retreated": False,
    }
    immune_leader = {
        "discord_id": "999",
        "character_name": "Ieyasu",
        "faction": "Tokugawa",
        "status": "",
        "title": "",
        "authority": "3",
        "mission": "move_army",
        "order_meta": "TK-immune",
    }
    character = {
        "discord_id": "oda-1",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "mission": "bribe_army",
        "order_meta": "Kyoto;10",
        "authority": "3",
    }
    state = make_state(
        armies=[eligible_army, immune_army],
        provinces=[
            province_row,
            {
                "province_name": "Nara",
                "province_terrain": "Plains",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "tax_stockpile_current": "0",
            },
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": "100"},
            {"clan_name": "Tokugawa", "treasury_mon": "0"},
        ],
        knowledge=[
            {"clan": "Oda", "learning": "6", "warfare": "0", "piety": "0"},
            {"clan": "Tokugawa", "learning": "0", "warfare": "5", "piety": "0"},
        ],
        roster=[character, immune_leader],
        diplo_grid=[],
        fortress_status=[],
        province_connections=[{"province_a": "Nara", "province_b": "Kyoto"}],
    )

    with (
        patch("random.randint", return_value=10),
        patch("bot.services.queries.armies.update_army", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.services.queries.provinces.update_province", new_callable=AsyncMock),
        patch(
            "bot.services.queries.armies.update_armies_bulk", new_callable=AsyncMock
        ) as mock_bulk,
        patch("bot.services.queries.armies.delete_army", new_callable=AsyncMock),
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ),
    ):
        await resolve_bribe_army(cog, [character], state)
        assert eligible_army["clan"] == "Oda", "Eligible army should be bribed to Oda"
        assert immune_army["clan"] == "Tokugawa", "Immune army should remain Tokugawa"

        await resolve_battles(cog, state)

    assert mock_bulk.called, (
        "Battle should have occurred (update_armies_bulk called) between bribed Oda army "
        "and immune Tokugawa army"
    )


@pytest.mark.asyncio
async def test_firearm_drill_sets_character_as_army_leader():
    """A successful firearm_drill sets the executing character as the army's leader_id."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    army = _make_army(spear_levies="5", firearm_levies="0", leader_id="")
    clan = {"clan_name": "Oda", "gun_stockpile": "10"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;firearm_levies;spear_levies=3",
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    captured_update_kwargs: dict = {}

    async def fake_update_army(_db, army_name, **kwargs):
        captured_update_kwargs.update(kwargs)

    with (
        patch("bot.services.queries.armies.update_army", side_effect=fake_update_army),
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await resolve_firearm_drill(cog, [character], state)

    assert captured_update_kwargs.get("leader_id") == "111"
    assert army["leader_id"] == "111"


@pytest.mark.asyncio
async def test_firearm_drill_skips_malformed_order_meta():
    """order_meta with wrong number of parts is silently skipped (no update_army call)."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    army = _make_army(spear_levies="5")
    clan = {"clan_name": "Oda", "gun_stockpile": "10"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;spear_levies;3",  # old 3-part format — should be rejected
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    with patch(
        "bot.services.queries.armies.update_army", new_callable=AsyncMock
    ) as mock_update:
        updates, _ = await resolve_firearm_drill(cog, [character], state)

    mock_update.assert_not_awaited()
    assert len(updates) == 1  # movement update still appended


@pytest.mark.asyncio
async def test_firearm_drill_skips_all_zero_counts():
    """order_meta with all zero counts is skipped (no conversion attempted)."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    army = _make_army(spear_levies="5")
    clan = {"clan_name": "Oda", "gun_stockpile": "10"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;firearm_levies;",
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    with patch(
        "bot.services.queries.armies.update_army", new_callable=AsyncMock
    ) as mock_update:
        updates, _ = await resolve_firearm_drill(cog, [character], state)

    mock_update.assert_not_awaited()


@pytest.mark.asyncio
async def test_firearm_drill_caps_to_available_army_levies():
    """Each type is capped at what the army actually has, not what was requested."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    # Army has 2 spear and 3 archer; player requests 5 spear and 5 archer
    army = _make_army(spear_levies="2", archer_levies="3", firearm_levies="0")
    clan = {"clan_name": "Oda", "gun_stockpile": "20"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;firearm_levies;spear_levies=5,archer_levies=5",
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    captured_kwargs: dict = {}

    async def fake_update_army(_db, army_name, **kwargs):
        captured_kwargs.update(kwargs)

    with (
        patch("bot.services.queries.armies.update_army", side_effect=fake_update_army),
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await resolve_firearm_drill(cog, [character], state)

    # spear capped at 2, archer capped at 3, total 5 firearm
    assert captured_kwargs["spear_levies"] == 0  # 2 - 2
    assert captured_kwargs["archer_levies"] == 0  # 3 - 3
    assert captured_kwargs["firearm_levies"] == 5  # 0 + 5


@pytest.mark.asyncio
async def test_firearm_drill_gun_shortage_fills_in_declaration_order():
    """When guns are scarce, spear is filled first, then sword, archer, cavalry."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    # Army has 5 of each type; player wants 3 spear + 3 sword + 3 archer + 3 cav = 12 total
    # But only 5 guns available → fill spear(3), sword(2), archer(0), cav(0)
    army = _make_army(
        spear_levies="5",
        sword_levies="5",
        archer_levies="5",
        cavalry="5",
        firearm_levies="0",
    )
    clan = {"clan_name": "Oda", "gun_stockpile": "5"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;firearm_levies;spear_levies=3,sword_levies=3,archer_levies=3,cavalry=3",
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    captured_kwargs: dict = {}

    async def fake_update_army(_db, army_name, **kwargs):
        captured_kwargs.update(kwargs)

    with (
        patch("bot.services.queries.armies.update_army", side_effect=fake_update_army),
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await resolve_firearm_drill(cog, [character], state)

    # spear: 3 used (5 guns → 2 left), sword: 2 used (2 guns → 0 left), archer: 0, cav: 0
    assert captured_kwargs["spear_levies"] == 2  # 5 - 3
    assert captured_kwargs["sword_levies"] == 3  # 5 - 2
    assert captured_kwargs["archer_levies"] == 5  # unchanged
    assert captured_kwargs["cavalry"] == 5  # unchanged
    assert captured_kwargs["firearm_levies"] == 5  # 0 + 5


@pytest.mark.asyncio
async def test_firearm_drill_multi_type_posts_conversion_summary():
    """Successful multi-type drill posts a message listing each converted type."""
    from bot.cogs._resolvers_army import resolve_firearm_drill

    cog = make_cog()
    cog._drilled_armies = set()

    army = _make_army(spear_levies="3", archer_levies="4", firearm_levies="0")
    clan = {"clan_name": "Oda", "gun_stockpile": "20"}
    character = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "mission": "firearm_drill",
        "order_meta": "Iron Army;firearm_levies;spear_levies=3,archer_levies=4",
        "location": "Kyoto",
        "current_location": "Kyoto",
    }
    state = make_state(armies=[army], clans=[clan])

    with (
        patch("bot.services.queries.armies.update_army", AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await resolve_firearm_drill(cog, [character], state)

    post_call = cog._post_to_channel.call_args
    msg = post_call.args[1] if post_call else ""
    assert "Spear Levies" in msg
    assert "Archer Levies" in msg
    assert "7" in msg  # total firearm levies converted


# ---------------------------------------------------------------------------
# _delete_zero_unit_armies
# ---------------------------------------------------------------------------


def _make_full_cog():
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.db = MagicMock()
    bot.config.guild_id = 999
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._army_previous_locations = {}
    cog._assaulting_armies = set()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    return cog


@pytest.mark.asyncio
async def test_delete_zero_unit_armies_removes_empty_army():
    """An army with zero units across all columns is deleted at end of turn."""
    from bot.cogs.resolvers import ResolversCog

    cog = _make_full_cog()

    empty_army = _make_army(
        army_name="Ghost Army",
        spear_levies="0",
        sword_levies="0",
        archer_levies="0",
        cavalry="0",
        firearm_levies="0",
        samurai="0",
        siege_weapons="0",
    )
    full_army = _make_army(
        army_name="Iron Army",
        spear_levies="5",
    )
    state = make_state(armies=[empty_army, full_army])

    with patch(
        "bot.services.queries.armies.delete_army", new_callable=AsyncMock
    ) as mock_delete:
        await ResolversCog._delete_zero_unit_armies(cog, state)

    mock_delete.assert_awaited_once_with(cog.bot.db, "Ghost Army")


@pytest.mark.asyncio
async def test_delete_zero_unit_armies_preserves_armies_with_units():
    """An army with at least one unit is NOT deleted."""
    from bot.cogs.resolvers import ResolversCog

    cog = _make_full_cog()

    army = _make_army(army_name="Iron Army", samurai="1")
    state = make_state(armies=[army])

    with patch(
        "bot.services.queries.armies.delete_army", new_callable=AsyncMock
    ) as mock_delete:
        await ResolversCog._delete_zero_unit_armies(cog, state)
        mock_delete.assert_not_awaited()


# ---------------------------------------------------------------------------
# resolve_sally_out
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sally_out_happy_path():
    """Garrison units transfer to a new field army; fortress zeroed; siege cleared; no_retreat set."""
    from bot.cogs._resolvers_army import resolve_sally_out

    cog = make_cog()
    character = {
        "discord_id": "111",
        "character_name": "Takeda",
        "faction": "Takeda",
        "location": "Kai",
        "mission": "sally_out",
        "order_meta": "",
        "current_location": "Kai",
    }
    fortress_row = {
        "province_name": "Kai",
        "siege_status": "Besieged",
        "fortress_level": 2,
        "spear_levies": 5,
        "sword_levies": 3,
        "archer_levies": 0,
        "cavalry": 2,
        "firearm_levies": 0,
        "samurai": 1,
    }
    province_row = {
        "province_name": "Kai",
        "province_owner": "Takeda",
        "controlled_by": "Takeda",
        "fortress_no_retreat": False,
    }
    state = make_state(
        armies=[],
        provinces=[province_row],
        fortress_status=[fortress_row],
        roster=[character],
    )

    created_armies: list[dict] = []
    fortress_updates: list[dict] = []
    province_updates: list[dict] = []

    async def fake_create_army(_db, data):
        created_armies.append(dict(data))

    async def fake_update_fortress(_db, prov, **fields):
        fortress_updates.append({"province": prov, **fields})

    async def fake_update_province(_db, prov, **fields):
        province_updates.append({"province": prov, **fields})

    with (
        patch("bot.services.queries.armies.create_army", side_effect=fake_create_army),
        patch(
            "bot.services.queries.provinces.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.services.queries.provinces.update_province",
            side_effect=fake_update_province,
        ),
        patch("bot.services.namegen.generate_name", return_value="Kai Garrison"),
    ):
        updates, messages = await resolve_sally_out(cog, [character], state)

    # A new army was created
    assert len(created_armies) == 1
    army = created_armies[0]
    assert army["army_name"] == "Kai Garrison"
    assert army["clan"] == "Takeda"
    assert army["location"] == "Kai"
    assert army["leader_id"] == "111"
    assert army["spear_levies"] == 5
    assert army["samurai"] == 1

    # Fortress was cleared and siege lifted
    fortress_clear = next(u for u in fortress_updates if u.get("siege_status") == "")
    assert fortress_clear["spear_levies"] == 0
    assert fortress_clear["samurai"] == 0

    # Province no_retreat flag set
    assert any(u.get("fortress_no_retreat") is True for u in province_updates)

    # Character update clears mission
    assert len(updates) == 1
    char_id, char_update = updates[0]
    assert char_id == "111"
    assert char_update["mission"] == ""
    assert char_update["current_location"] == "Kai"


@pytest.mark.asyncio
async def test_sally_out_not_besieged_noop():
    """No army created if fortress is not besieged at resolve time."""
    from bot.cogs._resolvers_army import resolve_sally_out

    cog = make_cog()
    character = {
        "discord_id": "222",
        "character_name": "Oda",
        "faction": "Oda",
        "location": "Owari",
        "mission": "sally_out",
        "order_meta": "",
        "current_location": "Owari",
    }
    fortress_row = {
        "province_name": "Owari",
        "siege_status": "",  # siege already lifted
        "fortress_level": 1,
        "spear_levies": 4,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[],
        provinces=[
            {"province_name": "Owari", "province_owner": "Oda", "controlled_by": "Oda"}
        ],
        fortress_status=[fortress_row],
        roster=[character],
    )

    created_armies: list[dict] = []

    async def fake_create_army(_db, data):
        created_armies.append(data)

    with patch("bot.services.queries.armies.create_army", side_effect=fake_create_army):
        updates, messages = await resolve_sally_out(cog, [character], state)

    assert len(created_armies) == 0
    assert len(updates) == 1  # mission cleared even on guard path
    assert updates[0][1]["mission"] == ""


@pytest.mark.asyncio
async def test_sally_out_empty_garrison_noop():
    """No army created if garrison has zero units."""
    from bot.cogs._resolvers_army import resolve_sally_out

    cog = make_cog()
    character = {
        "discord_id": "333",
        "character_name": "Uesugi",
        "faction": "Uesugi",
        "location": "Echigo",
        "mission": "sally_out",
        "order_meta": "",
        "current_location": "Echigo",
    }
    fortress_row = {
        "province_name": "Echigo",
        "siege_status": "Besieged",
        "fortress_level": 1,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    state = make_state(
        armies=[],
        provinces=[
            {
                "province_name": "Echigo",
                "province_owner": "Uesugi",
                "controlled_by": "Uesugi",
            }
        ],
        fortress_status=[fortress_row],
        roster=[character],
    )

    created_armies: list[dict] = []

    async def fake_create_army(_db, data):
        created_armies.append(data)

    with patch("bot.services.queries.armies.create_army", side_effect=fake_create_army):
        updates, messages = await resolve_sally_out(cog, [character], state)

    assert len(created_armies) == 0
    assert len(updates) == 1  # mission cleared even on guard path
    assert updates[0][1]["mission"] == ""


# ---------------------------------------------------------------------------
# _add_levies_to_province_army — garrison sentinel
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_levies_garrison_sentinel_updates_fortress():
    """target_army_name='Garrison' + fortress present → write to garrison, not field army."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    fortress = {
        "province_name": "Kyoto",
        "fortress_level": 1,
        "spear_levies": 2,
        "samurai": 0,
    }
    state = make_state(fortress_status=[fortress])

    with patch(
        "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
    ) as mock_update:
        result = await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="spear_levies",
            units_recruited=3,
            target_army_name="Garrison",
        )

    mock_update.assert_awaited_once()
    assert mock_update.call_args[0][1] == "Kyoto"
    assert mock_update.call_args[1]["spear_levies"] == 5  # 2 existing + 3 recruited
    assert result == "Kyoto"
    # In-memory fortress row updated
    assert fortress["spear_levies"] == 5


# ---------------------------------------------------------------------------
# Ally-pinning regression tests (GitHub: fortress in ally-controlled province)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_move_army_not_pinned_by_fortress_in_ally_controlled_province():
    """Army must not be pinned when the origin fortress belongs to a mutual-ally province.

    Reproduces two live bugs:
    - Bungo: pre-existing level-1 fortress in ally-controlled province
    - Sagami: fortress built in-memory during the same resolution turn
      (oversee_construction appends to state.fortress_status before resolve_move_army runs)
    """
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._drilled_armies = set()
    cog._assaulting_armies = set()
    cog._army_previous_locations = {}

    moving_army = _make_army(army_name="Imagawa ED", clan="Imagawa", location="Sagami")
    ally_army = _make_army(army_name="Hojo Guard", clan="Hojo", location="Sagami")

    character = _make_character(
        discord_id="999",
        character_name="Katsunaga",
        faction="Imagawa",
        order_meta="Imagawa ED",
        location="Kotsuke",  # target
        current_location="Sagami",
    )

    diplo_grid = [
        {"Clan": "Imagawa", "Hojo": "A"},
        {"Clan": "Hojo", "Imagawa": "A"},
        {"Clan": "Arima"},
    ]
    provinces = [
        {"province_name": "Sagami", "controlled_by": "Hojo"},
        {"province_name": "Kotsuke", "controlled_by": "Arima"},
    ]
    # Fortress in Sagami — as if built in-memory by oversee_construction this same turn
    fortress_status = [
        {"province_name": "Sagami", "fortress_level": 1, "siege_status": ""}
    ]

    state = make_state(
        armies=[moving_army, ally_army],
        provinces=provinces,
        fortress_status=fortress_status,
        diplo_grid=diplo_grid,
    )

    with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
        updates, _ = await resolve_move_army(cog, [character], state)

    char_updates = [upd for cid, upd in updates if cid == "999"]
    movement = char_updates[-1]
    assert (
        movement["current_location"] == "Kotsuke"
    ), "Army should move to Kotsuke, not be pinned by an ally-controlled fortress"


@pytest.mark.asyncio
async def test_move_army_still_pinned_by_fortress_in_hostile_province():
    """Fortress pin must still fire when the origin province is controlled by a genuine enemy."""
    from bot.cogs._resolvers_army import resolve_move_army

    cog = make_cog()
    cog._drilled_armies = set()
    cog._assaulting_armies = set()
    cog._army_previous_locations = {}

    moving_army = _make_army(army_name="Iron Army", clan="Oda", location="Kyoto")

    character = _make_character(
        discord_id="111",
        faction="Oda",
        order_meta="Iron Army",
        location="Osaka",  # target
        current_location="Kyoto",
    )

    diplo_grid = [
        {"Clan": "Oda"},
        {"Clan": "Ashikaga"},
        {"Clan": "Imagawa"},
    ]
    provinces = [
        {"province_name": "Kyoto", "controlled_by": "Ashikaga"},
        {"province_name": "Osaka", "controlled_by": "Imagawa"},
    ]
    fortress_status = [
        {"province_name": "Kyoto", "fortress_level": 1, "siege_status": ""}
    ]

    state = make_state(
        armies=[moving_army],
        provinces=provinces,
        fortress_status=fortress_status,
        diplo_grid=diplo_grid,
    )

    with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
        updates, _ = await resolve_move_army(cog, [character], state)

    char_updates = [upd for cid, upd in updates if cid == "111"]
    movement = char_updates[-1]
    assert (
        movement["current_location"] == "Kyoto"
    ), "Army should be pinned by hostile fortress and remain at origin"
    assert movement["mission"] == ""


@pytest.mark.asyncio
async def test_add_levies_garrison_no_fortress_creates_field_army():
    """target_army_name='Garrison' but no fortress → fall back to creating a field army."""
    from bot.cogs.resolvers import ResolversCog

    cog = make_cog()
    state = make_state(fortress_status=[])
    created: list[dict] = []

    async def fake_create(_db, data: dict) -> None:
        created.append(dict(data))

    with (
        patch("bot.services.queries.armies.create_army", side_effect=fake_create),
        patch("bot.cogs.resolvers.generate_name", return_value="New Army"),
    ):
        await ResolversCog._add_levies_to_province_army(
            cog,
            faction="Oda",
            province_name="Kyoto",
            discord_id="123",
            state=state,
            levy_column="spear_levies",
            units_recruited=3,
            target_army_name="Garrison",
        )

    assert len(created) == 1
    assert created[0]["spear_levies"] == 3
    assert created[0]["location"] == "Kyoto"
