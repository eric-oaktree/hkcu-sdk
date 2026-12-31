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
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    return cog


def make_state(
    provinces=None, clans=None, knowledge=None, buildings=None, current_turn=4
):
    from bot.cogs.resolvers import GameState

    return GameState(
        provinces=list(provinces or []),
        clans=list(clans or []),
        knowledge=list(knowledge or []),
        buildings=list(buildings or []),
        current_turn=current_turn,
    )


def make_province(**overrides):
    base = {
        "province_name": "Nara",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "province_type": "Village",
        "rgo_type": "Wood",
        "building_slot_1": "",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    base.update(overrides)
    return base


def make_character(**overrides):
    base = {
        "discord_id": "111",
        "character_name": "Builder",
        "faction": "Oda",
        "location": "Nara",
        "current_location": "Nara",
        "mission": "oversee_construction",
        "order_meta": "Shrine",
        "authority": 0,
        "title": "",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# resolve_oversee_construction — Workshops discount
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_workshops_applies_minus_2_to_building_cost():
    """Workshops building in a province reduces construction cost by 2 Mon."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province(building_slot_1="Workshops")
    clan = {"clan_name": "Oda", "treasury_mon": 10, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}  # base cost 4, Workshops → 2

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,  # Spring — no summer discount
    )
    character = make_character()
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_update,
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        updates, messages = await resolve_oversee_construction(cog, [character], state)

    # After Workshops -2 discount, cost should be 4 - 2 = 2 Mon
    assert (
        clan["treasury_mon"] == 8
    ), f"Expected treasury 8 (10 - 2) with Workshops discount, got {clan['treasury_mon']}"


@pytest.mark.asyncio
async def test_workshops_note_in_channel_message():
    """The resolution message mentions the Workshops discount."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province(building_slot_1="Workshops")
    clan = {"clan_name": "Oda", "treasury_mon": 10, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    character = make_character()
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    posted_msgs = [call.args[1] for call in cog._post_to_channel.call_args_list]
    assert any(
        "Workshops" in msg or "workshop" in msg.lower() for msg in posted_msgs
    ), f"Expected 'Workshops' mentioned in channel message, got: {posted_msgs}"


@pytest.mark.asyncio
async def test_workshops_and_expansion_stack():
    """Workshops (-2) and Expansion 1 (-1) discounts stack."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province(building_slot_1="Workshops")
    clan = {"clan_name": "Oda", "treasury_mon": 20, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 1, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 5}  # 5 - 1 (exp) - 2 (workshops) = 2

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    character = make_character()
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 18
    ), f"Expected treasury 18 (20 - 2 net cost) with Expansion+Workshops, got {clan['treasury_mon']}"


@pytest.mark.asyncio
async def test_no_workshops_no_discount():
    """Without Workshops, no extra discount applies."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()  # no buildings
    clan = {"clan_name": "Oda", "treasury_mon": 10, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    character = make_character()
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 6
    ), f"Expected treasury 6 (10 - 4) without Workshops, got {clan['treasury_mon']}"


# ---------------------------------------------------------------------------
# Initial Fortress construction: null → level 1
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_initial_fortress_construction_costs_10_mon_and_3_fp():
    """Building a Fortress for the first time (null → level 1) costs 10 Mon and 3 Fortress Points."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()  # no fortress in any slot
    clan = {"clan_name": "Oda", "treasury_mon": 15, "fortress_points": 5}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 10}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,  # Spring — no summer discount
    )
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 5
    ), f"Expected treasury 5 (15 - 10) after Fortress construction, got {clan['treasury_mon']}"
    assert (
        clan["fortress_points"] == 2
    ), f"Expected fortress_points 2 (5 - 3) after Fortress construction, got {clan['fortress_points']}"


@pytest.mark.asyncio
async def test_initial_fortress_construction_upserts_fortress_status_at_level_1():
    """Building a new Fortress upserts fortress_status with fortress_level=1 (not UPDATE-only)."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()
    clan = {"clan_name": "Oda", "treasury_mon": 15, "fortress_points": 5}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 10}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.upsert_fortress", new_callable=AsyncMock
        ) as mock_upsert,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    mock_upsert.assert_called_once()
    call_args = mock_upsert.call_args
    assert (
        call_args.args[1] == "Nara"
    ), f"Expected upsert_fortress called with province 'Nara', got {call_args.args[1]!r}"
    assert (
        call_args.kwargs.get("fortress_level") == 1
    ), f"Expected fortress_level=1 in upsert call, got {call_args.kwargs}"
    assert (
        call_args.kwargs.get("siege_status") == ""
    ), f"Expected siege_status='' in upsert call, got {call_args.kwargs.get('siege_status')!r}"


@pytest.mark.asyncio
async def test_initial_fortress_construction_adds_fortress_to_state():
    """Building a new Fortress appends a level-1 entry to state.fortress_status."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()
    clan = {"clan_name": "Oda", "treasury_mon": 15, "fortress_points": 5}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 10}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.upsert_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    nara_fortress = next(
        (f for f in state.fortress_status if f.get("province_name") == "Nara"), None
    )
    assert (
        nara_fortress is not None
    ), "Expected fortress_status entry for Nara after construction"
    assert (
        nara_fortress["fortress_level"] == 1
    ), f"Expected fortress_level 1 in state, got {nara_fortress['fortress_level']}"


# ---------------------------------------------------------------------------
# Fortress does not occupy a building slot
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fortress_initial_build_does_not_write_to_any_building_slot():
    """Building a Fortress for the first time must NOT write 'Fortress' to any building_slot_X column."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()  # all slots empty
    clan = {"clan_name": "Oda", "treasury_mon": 15, "fortress_points": 5}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 10}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.upsert_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_prov_bulk,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # update_provinces_bulk must not have been called with a Fortress slot update
    for call in mock_prov_bulk.call_args_list:
        prov_updates = call.args[1] if call.args else call.kwargs.get("updates", [])
        for _prov_name, fields in prov_updates:
            for field_val in fields.values():
                assert (
                    field_val != "Fortress"
                ), f"Fortress was written to a building slot: {fields}"

    # In-memory province row must not have 'Fortress' in any building slot
    slot_values = [province.get(f"building_slot_{i}", "") for i in range(1, 6)]
    assert (
        "Fortress" not in slot_values
    ), f"province row has 'Fortress' in a building slot: {slot_values}"


@pytest.mark.asyncio
async def test_fortress_can_be_built_when_all_regular_building_slots_are_full():
    """Fortress construction should succeed even when all 4 regular building slots are occupied."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province(
        building_slot_1="Shrine",
        building_slot_2="Sanctuary",
        building_slot_3="Barracks",
        building_slot_4="Library",
    )
    clan = {"clan_name": "Oda", "treasury_mon": 15, "fortress_points": 5}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 10}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.upsert_fortress", new_callable=AsyncMock
        ) as mock_upsert,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # Mon should have been deducted (build succeeded)
    assert clan["treasury_mon"] == 5, (
        f"Expected treasury 5 after Fortress build, got {clan['treasury_mon']} — "
        "Fortress was probably blocked by full building slots"
    )
    # fortress_status entry should have been created
    mock_upsert.assert_called_once()


# ---------------------------------------------------------------------------
# Consumed-province tracking: tax_province, recruit_levies, administrate_province
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tax_province_adds_province_to_tax_consumed_provinces():
    """resolve_tax_province adds the province to cog._tax_consumed_provinces."""
    from bot.cogs._resolvers_econ import resolve_tax_province

    province = make_province(tax_stockpile_current=5, mon_bonus=0)
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(provinces=[province], clans=[clan])
    character = make_character(mission="tax_province")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_tax_province(cog, [character], state)

    assert "Nara" in cog._tax_consumed_provinces


async def test_tax_province_processes_and_clears_npc_mission():
    """NPCs directed by the Daimyo are processed like any character, and their
    mission is cleared afterward just like a player's."""
    from bot.cogs._resolvers_econ import resolve_tax_province

    province = make_province(tax_stockpile_current=5, mon_bonus=0)
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(provinces=[province], clans=[clan])
    npc_character = make_character(discord_id="npc:deadbeef", mission="tax_province")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        updates, _ = await resolve_tax_province(cog, [npc_character], state)

    assert "Nara" in cog._tax_consumed_provinces
    update_dict = dict(updates)
    assert update_dict["npc:deadbeef"]["mission"] == ""


@pytest.mark.asyncio
async def test_recruit_levies_adds_province_to_mp_consumed_provinces():
    """resolve_recruit_levies adds the province to cog._mp_consumed_provinces."""
    from bot.cogs._resolvers_econ import resolve_recruit_levies

    province = make_province(
        unit_produced_type="spear_levies",
        manpower_stockpile_current=3,
        levy_bonus=0,
    )
    state = make_state(provinces=[province])
    character = make_character(mission="recruit_levies")
    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", new_callable=AsyncMock
    ):
        await resolve_recruit_levies(cog, [character], state)

    assert "Nara" in cog._mp_consumed_provinces


@pytest.mark.asyncio
async def test_administrate_province_adds_province_to_both_consumed_provinces():
    """resolve_administrate_province adds the province to both _tax_consumed_provinces and _mp_consumed_provinces."""
    from bot.cogs._resolvers_econ import resolve_administrate_province

    province = make_province(
        unit_produced_type="spear_levies",
        tax_stockpile_current=4,
        mon_bonus=0,
        manpower_stockpile_current=3,
        levy_bonus=0,
    )
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(provinces=[province], clans=[clan])
    character = make_character(mission="administrate_province")
    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_administrate_province(cog, [character], state)

    assert "Nara" in cog._tax_consumed_provinces
    assert "Nara" in cog._mp_consumed_provinces


# ---------------------------------------------------------------------------
# Court building: passive mon_bonus only — no active bonus on tax / administrate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tax_province_court_does_not_add_extra_bonus_beyond_mon_bonus():
    """A Court building in a province slot must not add extra Mon during resolve_tax_province.

    The Court's contribution is captured in the pre-computed mon_bonus column
    (set passively at turn advancement). The resolver must read only mon_bonus —
    it must NOT detect the Court building and apply an additional bonus.
    """
    from bot.cogs._resolvers_econ import resolve_tax_province

    province = make_province(
        building_slot_1="Court",
        tax_stockpile_current=3,
        mon_bonus=2,  # passively stored value — Court's contribution is already here
    )
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(
        provinces=[province], clans=[clan], current_turn=4
    )  # Summer, no fall bonus
    character = make_character(mission="tax_province")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_tax_province(cog, [character], state)

    # Expected: tax_stockpile(3) + mon_bonus(2) = 5 — no extra Court bonus at resolve time
    assert clan["treasury_mon"] == 5, (
        f"Expected 5 Mon (stockpile + passive mon_bonus only), got {clan['treasury_mon']!r}. "
        "Court must not add an extra bonus during tax resolution."
    )


@pytest.mark.asyncio
async def test_administrate_province_court_does_not_add_extra_bonus_beyond_mon_bonus():
    """A Court building in a province slot must not add extra Mon during resolve_administrate_province.

    Same invariant as tax_province: the Court's passive mon_bonus is already stored in
    the province row — the resolver must not check building slots for Court and apply
    a second bonus on top of mon_bonus.
    """
    from bot.cogs._resolvers_econ import resolve_administrate_province

    province = make_province(
        building_slot_1="Court",
        tax_stockpile_current=3,
        mon_bonus=2,  # passively stored value
        unit_produced_type="spear_levies",
        manpower_stockpile_current=2,
        levy_bonus=0,
    )
    clan = {"clan_name": "Oda", "treasury_mon": 0}
    state = make_state(provinces=[province], clans=[clan], current_turn=4)  # Summer
    character = make_character(mission="administrate_province")
    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_administrate_province(cog, [character], state)

    # Expected: tax_stockpile(3) + mon_bonus(2) = 5 — no extra Court bonus at resolve time
    assert clan["treasury_mon"] == 5, (
        f"Expected 5 Mon (stockpile + passive mon_bonus only), got {clan['treasury_mon']!r}. "
        "Court must not add an extra bonus during administrate resolution."
    )


# ---------------------------------------------------------------------------
# resolve_recruit_levies — attach parsing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_resolve_recruit_levies_with_attach_passes_target_army():
    """order_meta = army_name → target_army_name passed to _add_levies_to_province_army."""
    from bot.cogs._resolvers_econ import resolve_recruit_levies

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()
    cog._mp_consumed_provinces = set()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "Oda Army 1",
        "authority": 3,
    }
    province_row = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "unit_produced_type": "spear_levies",
        "manpower_stockpile_current": 2,
        "levy_bonus": 0,
        "province_type": "rural",
    }
    state = make_state(
        provinces=[province_row],
        knowledge=[{"clan": "Oda", "piety": 0}],
        current_turn=1,
    )

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", new_callable=AsyncMock
    ):
        await resolve_recruit_levies(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] == "Oda Army 1"


@pytest.mark.asyncio
async def test_resolve_recruit_levies_no_attach_passes_none_target():
    """order_meta = '' → target_army_name=None."""
    from bot.cogs._resolvers_econ import resolve_recruit_levies

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()
    cog._mp_consumed_provinces = set()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Kyoto",
        "order_meta": "",
        "authority": 3,
    }
    province_row = {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "unit_produced_type": "spear_levies",
        "manpower_stockpile_current": 2,
        "levy_bonus": 0,
        "province_type": "rural",
    }
    state = make_state(
        provinces=[province_row],
        knowledge=[{"clan": "Oda", "piety": 0}],
        current_turn=1,
    )

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", new_callable=AsyncMock
    ):
        await resolve_recruit_levies(cog, [character], state)

    cog._add_levies_to_province_army.assert_awaited_once()
    kwargs = cog._add_levies_to_province_army.call_args.kwargs
    assert kwargs["target_army_name"] is None


# ---------------------------------------------------------------------------
# resolve_oversee_construction — Court: old court removal + capital move
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_court_construction_removes_existing_court_from_other_owned_controlled_province():
    """Building a Court clears any existing Court from the faction's other owned+controlled provinces.

    Provinces NOT owned+controlled by the builder's faction (e.g. owned but controlled by someone
    else) must NOT have their Court removed.
    """
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    # Kyoto: Oda owned+controlled, already has a Court
    kyoto = make_province(
        province_name="Kyoto",
        province_owner="Oda",
        controlled_by="Oda",
        building_slot_1="Court",
    )
    # Osaka: Oda owned+controlled, builder constructs Court here
    osaka = make_province(
        province_name="Osaka",
        province_owner="Oda",
        controlled_by="Oda",
    )
    # Nara: Oda owned but controlled by Mori — Court here must NOT be removed
    nara = make_province(
        province_name="Nara",
        province_owner="Oda",
        controlled_by="Mori",
        building_slot_1="Court",
    )

    clan = {
        "clan_name": "Oda",
        "treasury_mon": 20,
        "fortress_points": 0,
        "capital": "Kyoto",
    }
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    court_building = {"name": "Court", "cost": 5}

    state = make_state(
        provinces=[kyoto, osaka, nara],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[court_building],
        current_turn=1,
    )
    character = make_character(
        location="Osaka", current_location="Osaka", order_meta="Court"
    )
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_prov_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # In-memory: Kyoto's Court slot must be cleared
    assert (
        kyoto["building_slot_1"] == ""
    ), "Court in Kyoto (Oda owned+controlled) should be cleared when new Court is built in Osaka"
    # Nara (not controlled by Oda) must be untouched
    assert (
        nara["building_slot_1"] == "Court"
    ), "Court in Nara (not controlled by Oda) must not be removed"
    # DB: Kyoto clearing must appear in province_updates
    mock_prov_update.assert_awaited()
    prov_update_args = mock_prov_update.call_args[0][1]  # list[tuple[str, dict]]
    kyoto_updates = [fields for name, fields in prov_update_args if name == "Kyoto"]
    assert kyoto_updates, "update_provinces_bulk must include an update for Kyoto"
    assert any(
        "" in fields.values() for fields in kyoto_updates
    ), "Kyoto DB update must clear a building slot (set to empty string)"


@pytest.mark.asyncio
async def test_court_construction_moves_clan_capital_to_new_province():
    """Building a Court moves the clan's capital to the province where the Court was built."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    kyoto = make_province(
        province_name="Kyoto",
        province_owner="Oda",
        controlled_by="Oda",
        building_slot_1="Court",
    )
    osaka = make_province(
        province_name="Osaka",
        province_owner="Oda",
        controlled_by="Oda",
    )

    clan = {
        "clan_name": "Oda",
        "treasury_mon": 20,
        "fortress_points": 0,
        "capital": "Kyoto",
    }
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    court_building = {"name": "Court", "cost": 5}

    state = make_state(
        provinces=[kyoto, osaka],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[court_building],
        current_turn=1,
    )
    character = make_character(
        location="Osaka", current_location="Osaka", order_meta="Court"
    )
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock
        ) as mock_clan_update,
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # In-memory: clan capital updated to Osaka
    assert (
        clan["capital"] == "Osaka"
    ), f"Clan capital should be moved to Osaka (new Court location), got '{clan['capital']}'"
    # DB: capital update must appear in clan bulk update
    mock_clan_update.assert_awaited()
    clan_update_args = mock_clan_update.call_args[0][1]  # list[tuple[str, dict]]
    oda_updates = [fields for name, fields in clan_update_args if name == "Oda"]
    assert any(
        fields.get("capital") == "Osaka" for fields in oda_updates
    ), "update_clans_bulk must set Oda's capital to Osaka"


# ---------------------------------------------------------------------------
# Levy building exclusivity: Bowyer, Forge, Stables (only one allowed per province)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "existing,new_building",
    [
        ("Bowyer", "Forge"),
        ("Bowyer", "Stables"),
        ("Forge", "Bowyer"),
        ("Forge", "Stables"),
        ("Stables", "Bowyer"),
        ("Stables", "Forge"),
    ],
)
async def test_constructing_levy_building_removes_conflicting_levy_building_from_same_province(
    existing, new_building
):
    """Building a Forge/Bowyer/Stables removes whichever of the other two already exists in the same province."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province(building_slot_1=existing)
    clan = {"clan_name": "Oda", "treasury_mon": 20, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    new_bldg_row = {"name": new_building, "cost": 3}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[new_bldg_row],
        current_turn=1,
    )
    character = make_character(order_meta=new_building)
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_prov_update,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # In-memory: the old levy building slot must be cleared
    slots_with_existing = [
        slot
        for slot in (
            "building_slot_1",
            "building_slot_2",
            "building_slot_3",
            "building_slot_4",
            "building_slot_5",
        )
        if province.get(slot) == existing
    ]
    assert not slots_with_existing, (
        f"Old levy building '{existing}' should be removed from province when '{new_building}' is built, "
        f"but it still occupies: {slots_with_existing}"
    )

    # DB: the cleared slot must appear in province_updates
    mock_prov_update.assert_awaited()
    all_prov_updates = mock_prov_update.call_args[0][1]
    nara_updates = [fields for name, fields in all_prov_updates if name == "Nara"]
    assert any(
        "" in fields.values() for fields in nara_updates
    ), f"update_provinces_bulk must include a slot-clearing update for Nara when '{existing}' is replaced by '{new_building}'"


# ---------------------------------------------------------------------------
# resolve_oversee_construction — full-slot replacement (order_meta "New;replace:Old")
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_oversee_construction_replacement_removes_old_building_and_places_new():
    """When order_meta = 'Shrine;replace:Workshops' and all slots are full, the resolver
    clears the Workshops slot and places Shrine there instead of failing."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    # All 4 slots occupied
    province = make_province(
        building_slot_1="Workshops",
        building_slot_2="Forge",
        building_slot_3="Barracks",
        building_slot_4="Market",
    )
    clan = {"clan_name": "Oda", "treasury_mon": 20, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    # order_meta encodes "build Shrine, demolish Workshops"
    character = make_character(order_meta="Shrine;replace:Workshops")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # No error posted — construction should succeed
    error_calls = [
        call
        for call in cog._post_to_channel.call_args_list
        if "all" in str(call).lower() and "slot" in str(call).lower()
    ]
    assert (
        not error_calls
    ), f"Unexpected 'all slots occupied' error when replacement was specified: {error_calls}"

    # The demolished building must be gone from the province in-memory
    occupied_buildings = [province.get(f"building_slot_{i}") for i in range(1, 6)]
    assert "Workshops" not in occupied_buildings, (
        f"'Workshops' should have been removed from the province after replacement, "
        f"but province slots are: {occupied_buildings}"
    )

    # The new building must be in the slot that previously held the demolished building
    assert (
        "Shrine" in occupied_buildings
    ), f"'Shrine' should now be in the province slots, but got: {occupied_buildings}"


@pytest.mark.asyncio
async def test_oversee_construction_replacement_target_not_in_province_posts_error():
    """If order_meta specifies a replacement building that isn't actually in the province,
    the resolver posts an error and does not build."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    # Province has 4 buildings — none of them is "Library"
    province = make_province(
        building_slot_1="Workshops",
        building_slot_2="Forge",
        building_slot_3="Barracks",
        building_slot_4="Market",
    )
    clan = {"clan_name": "Oda", "treasury_mon": 20, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    # Asks to replace "Library" which doesn't exist in the province
    character = make_character(order_meta="Shrine;replace:Library")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # An error message must be posted
    all_messages = " ".join(str(call) for call in cog._post_to_channel.call_args_list)
    assert (
        "Library" in all_messages
        or "replace" in all_messages.lower()
        or "not found" in all_messages.lower()
    ), f"Expected an error mentioning the missing replacement building, got: {cog._post_to_channel.call_args_list}"

    # The province must be unchanged — Shrine must NOT appear
    occupied = [province.get(f"building_slot_{i}") for i in range(1, 6)]
    assert "Shrine" not in occupied, (
        f"'Shrine' should NOT have been built when the replacement target was missing, "
        f"but province slots are: {occupied}"
    )


@pytest.mark.asyncio
async def test_oversee_construction_replacement_uses_correct_slot():
    """The new building lands in the exact slot that previously held the demolished building."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    # Workshops is in slot 3; slots 1 and 2 hold other buildings
    province = make_province(
        building_slot_1="Forge",
        building_slot_2="Market",
        building_slot_3="Workshops",
        building_slot_4="Barracks",
    )
    clan = {"clan_name": "Oda", "treasury_mon": 20, "fortress_points": 0}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    character = make_character(order_meta="Shrine;replace:Workshops")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # Shrine must occupy slot 3 (where Workshops was)
    assert province.get("building_slot_3") == "Shrine", (
        f"Shrine should be in building_slot_3 (where Workshops was), "
        f"but got: {province.get('building_slot_3')}"
    )
    # Workshops must be gone
    assert province.get("building_slot_3") != "Workshops"


# ---------------------------------------------------------------------------
# resolve_oversee_construction — initial Fortress construction costs 3 FP
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_initial_fortress_costs_3_fortress_points():
    """Building a Fortress for the first time (no existing fortress_status row) deducts 3 FP."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()  # no buildings, empty slots
    clan = {"clan_name": "Oda", "treasury_mon": 10, "fortress_points": 5}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 3}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    # No fortress_status row → this is the null → level 1 case
    assert state.fortress_status == []

    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["fortress_points"] == 2
    ), f"Expected fortress_points 2 (5 - 3 for initial build), got {clan['fortress_points']}"


# ---------------------------------------------------------------------------
# Fortress upgrade cost — flat 3 FP for all levels
# ---------------------------------------------------------------------------


def _make_upgrade_state(current_level: int, fp_available: int):
    """Helper: province with an existing Fortress at current_level, clan with fp_available FP."""
    province = make_province(building_slot_1="Fortress")
    clan = {"clan_name": "Oda", "treasury_mon": 0, "fortress_points": fp_available}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 0}
    fortress_row = {
        "province_name": "Nara",
        "fortress_level": current_level,
        "siege_status": "",
    }
    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    state.fortress_status.append(fortress_row)
    return state, clan, fortress_row


@pytest.mark.asyncio
async def test_fortress_upgrade_level_1_to_2_costs_3_fp():
    """Upgrading Fortress from level 1 to 2 costs exactly 3 Fortress Points."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, fortress_row = _make_upgrade_state(current_level=1, fp_available=3)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        fortress_row["fortress_level"] == 2
    ), f"Expected fortress_level 2 after upgrade, got {fortress_row['fortress_level']}"
    assert (
        clan["fortress_points"] == 0
    ), f"Expected 0 FP remaining (3 - 3), got {clan['fortress_points']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_level_2_to_3_costs_3_fp():
    """Upgrading Fortress from level 2 to 3 costs exactly 3 Fortress Points (not 6)."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, fortress_row = _make_upgrade_state(current_level=2, fp_available=3)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        fortress_row["fortress_level"] == 3
    ), f"Expected fortress_level 3 after upgrade, got {fortress_row['fortress_level']}"
    assert (
        clan["fortress_points"] == 0
    ), f"Expected 0 FP remaining (3 - 3), got {clan['fortress_points']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_level_3_to_4_costs_3_fp():
    """Upgrading Fortress from level 3 to 4 costs exactly 3 Fortress Points (not 9)."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, fortress_row = _make_upgrade_state(current_level=3, fp_available=3)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        fortress_row["fortress_level"] == 4
    ), f"Expected fortress_level 4 after upgrade, got {fortress_row['fortress_level']}"
    assert (
        clan["fortress_points"] == 0
    ), f"Expected 0 FP remaining (3 - 3), got {clan['fortress_points']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_blocked_when_only_2_fp_available():
    """Upgrade is blocked when clan has fewer than 3 FP, even at level 1."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, fortress_row = _make_upgrade_state(current_level=1, fp_available=2)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        fortress_row["fortress_level"] == 1
    ), f"Expected upgrade blocked, fortress_level should remain 1, got {fortress_row['fortress_level']}"
    assert (
        clan["fortress_points"] == 2
    ), f"Expected FP unchanged at 2, got {clan['fortress_points']}"
    cog._post_to_channel.assert_called_once()
    msg = cog._post_to_channel.call_args.args[1]
    assert (
        "Fortress Points" in msg
    ), f"Expected error mentioning Fortress Points, got: {msg!r}"


@pytest.mark.asyncio
async def test_fortress_upgrade_at_max_level_4_is_blocked():
    """Upgrade attempt on a level-4 fortress is blocked with a max-level message."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, fortress_row = _make_upgrade_state(current_level=4, fp_available=10)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert fortress_row["fortress_level"] == 4, "Expected fortress to remain at level 4"
    assert clan["fortress_points"] == 10, "Expected FP unchanged when blocked"
    cog._post_to_channel.assert_called_once()
    msg = cog._post_to_channel.call_args.args[1]
    assert "maximum level" in msg, f"Expected max-level error message, got: {msg!r}"


# ---------------------------------------------------------------------------
# Fortress Mon cost — 10 Mon for level 1, free for upgrades
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_initial_fortress_construction_costs_10_mon():
    """Building a Fortress for the first time (null → level 1) deducts 10 Mon."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    province = make_province()
    clan = {"clan_name": "Oda", "treasury_mon": 10, "fortress_points": 3}
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    fortress_building = {"name": "Fortress", "cost": 10}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[fortress_building],
        current_turn=1,
    )
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.upsert_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 0
    ), f"Expected treasury 0 (10 - 10) after initial Fortress build, got {clan['treasury_mon']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_level_1_to_2_costs_no_mon():
    """Upgrading Fortress level 1→2 deducts no Mon."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, _ = _make_upgrade_state(current_level=1, fp_available=3)
    clan["treasury_mon"] = 0
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 0
    ), f"Expected treasury unchanged at 0 after upgrade, got {clan['treasury_mon']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_level_2_to_3_costs_no_mon():
    """Upgrading Fortress level 2→3 deducts no Mon."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, _ = _make_upgrade_state(current_level=2, fp_available=3)
    clan["treasury_mon"] = 0
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 0
    ), f"Expected treasury unchanged at 0 after upgrade, got {clan['treasury_mon']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_level_3_to_4_costs_no_mon():
    """Upgrading Fortress level 3→4 deducts no Mon."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, _ = _make_upgrade_state(current_level=3, fp_available=3)
    clan["treasury_mon"] = 0
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert (
        clan["treasury_mon"] == 0
    ), f"Expected treasury unchanged at 0 after upgrade, got {clan['treasury_mon']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_calls_update_fortress_with_new_level():
    """Upgrading a Fortress must call update_fortress (not upsert_fortress) with the incremented level."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, fortress_row = _make_upgrade_state(current_level=2, fp_available=3)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.provinces.update_fortress", new_callable=AsyncMock
        ) as mock_update,
        patch(
            "bot.services.queries.provinces.upsert_fortress", new_callable=AsyncMock
        ) as mock_upsert,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    mock_update.assert_awaited_once()
    call_args = mock_update.call_args
    assert (
        call_args.args[1] == "Nara"
    ), f"Expected update_fortress called for province 'Nara', got {call_args.args[1]!r}"
    assert (
        call_args.kwargs.get("fortress_level") == 3
    ), f"Expected fortress_level=3 in update_fortress call, got {call_args.kwargs}"
    mock_upsert.assert_not_awaited()


@pytest.mark.asyncio
async def test_fortress_upgrade_does_not_write_to_building_slot():
    """Upgrading a Fortress must not write anything to province building slots."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, _ = _make_upgrade_state(current_level=1, fp_available=3)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ) as mock_bulk,
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    # upgrade path does no province slot writes — update_provinces_bulk must not be called
    mock_bulk.assert_not_awaited()
    # confirm no slot on the province was modified
    province_row = state.provinces[0]
    for slot in (
        "building_slot_1",
        "building_slot_2",
        "building_slot_3",
        "building_slot_4",
        "building_slot_5",
    ):
        assert province_row.get(slot, "") in (
            "",
            "Fortress",
        ), f"Slot {slot} was unexpectedly modified to {province_row.get(slot)!r}"


@pytest.mark.asyncio
async def test_fortress_upgrade_grants_authority_to_character():
    """A successful Fortress upgrade increments the character's authority by 1."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, _ = _make_upgrade_state(current_level=1, fp_available=3)
    character = make_character(order_meta="Fortress", authority=5)
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        updates, _ = await resolve_oversee_construction(cog, [character], state)

    authority_updates = [fields for _, fields in updates if "authority" in fields]
    assert (
        authority_updates
    ), "Expected an authority update in the returned updates list"
    assert (
        authority_updates[0]["authority"] == 6
    ), f"Expected authority 6 (5+1) after upgrade, got {authority_updates[0]['authority']}"


@pytest.mark.asyncio
async def test_fortress_upgrade_does_not_create_new_fortress_status_entry():
    """Upgrading an existing Fortress must not append a new entry to state.fortress_status."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    state, clan, _ = _make_upgrade_state(current_level=1, fp_available=3)
    fortress_count_before = len(state.fortress_status)
    character = make_character(order_meta="Fortress")
    cog = make_cog()

    with (
        patch("bot.services.queries.provinces.update_fortress", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    assert len(state.fortress_status) == fortress_count_before, (
        f"Expected fortress_status to remain at {fortress_count_before} entries after upgrade, "
        f"got {len(state.fortress_status)}"
    )


# ---------------------------------------------------------------------------
# resolve_recruit_character — Mon cost
# ---------------------------------------------------------------------------


async def test_recruit_character_costs_4_mon():
    """resolve_recruit_character deducts 4 Mon from the clan treasury."""
    from bot.cogs._resolvers_econ import resolve_recruit_character

    clan = {"clan_name": "Oda", "treasury_mon": 10, "capital": "Nagoya"}
    knowledge = {"clan": "Oda", "expansion": 0}
    character = {
        "discord_id": "111",
        "character_name": "Recruiter",
        "faction": "Oda",
        "location": "Nagoya",
        "current_location": "Nagoya",
        "mission": "recruit_character",
        "order_meta": "",
        "status": "active",
    }

    state = make_state(clans=[clan], knowledge=[knowledge])
    state.roster = [character]
    state.shogun_clan = "Shimazu"

    cog = make_cog()

    with (
        patch(
            "bot.services.queries.characters.upsert_character", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.cogs._resolvers_econ.generate_name", return_value="Taro"),
    ):
        await resolve_recruit_character(cog, [character], state)

    assert (
        clan["treasury_mon"] == 6
    ), f"Expected treasury_mon 6 (10 - 4 for recruit), got {clan['treasury_mon']}"


async def test_recruit_character_allowed_below_base_cap_non_shogun():
    """Base member cap for a non-Shogun clan is 5 — a 5th living member is allowed."""
    from bot.cogs._resolvers_econ import resolve_recruit_character

    clan = {"clan_name": "Oda", "treasury_mon": 10, "capital": "Nagoya"}
    knowledge = {"clan": "Oda", "expansion": 0}
    recruiter = {
        "discord_id": "111",
        "character_name": "Recruiter",
        "faction": "Oda",
        "location": "Nagoya",
        "current_location": "Nagoya",
        "mission": "recruit_character",
        "order_meta": "",
        "status": "active",
    }
    others = [
        {"discord_id": str(n), "faction": "Oda", "status": "active"} for n in (2, 3, 4)
    ]

    state = make_state(clans=[clan], knowledge=[knowledge])
    state.roster = [recruiter, *others]
    state.shogun_clan = "Shimazu"

    cog = make_cog()

    with (
        patch(
            "bot.services.queries.characters.upsert_character", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.cogs._resolvers_econ.generate_name", return_value="Taro"),
    ):
        await resolve_recruit_character(cog, [recruiter], state)

    npc_ids = [
        r["discord_id"]
        for r in state.roster
        if r.get("discord_id", "").startswith("npc:")
    ]
    assert (
        len(npc_ids) == 1
    ), "4 living members (below cap of 5) should allow recruiting a 5th"


async def test_recruit_character_blocked_at_base_cap_non_shogun():
    """Base member cap for a non-Shogun clan is 5 — a 6th living member is blocked."""
    from bot.cogs._resolvers_econ import resolve_recruit_character

    clan = {"clan_name": "Oda", "treasury_mon": 10, "capital": "Nagoya"}
    knowledge = {"clan": "Oda", "expansion": 0}
    recruiter = {
        "discord_id": "111",
        "character_name": "Recruiter",
        "faction": "Oda",
        "location": "Nagoya",
        "current_location": "Nagoya",
        "mission": "recruit_character",
        "order_meta": "",
        "status": "active",
    }
    others = [
        {"discord_id": str(n), "faction": "Oda", "status": "active"}
        for n in (2, 3, 4, 5)
    ]

    state = make_state(clans=[clan], knowledge=[knowledge])
    state.roster = [recruiter, *others]
    state.shogun_clan = "Shimazu"

    cog = make_cog()
    cog._post_to_channel = AsyncMock()

    with (
        patch(
            "bot.services.queries.characters.upsert_character", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.cogs._resolvers_econ.generate_name", return_value="Taro"),
    ):
        await resolve_recruit_character(cog, [recruiter], state)

    npc_ids = [
        r["discord_id"]
        for r in state.roster
        if r.get("discord_id", "").startswith("npc:")
    ]
    assert len(npc_ids) == 0, "5 living members (at cap of 5) should block recruiting"
    cog._post_to_channel.assert_awaited_once()
    assert "member cap (5)" in cog._post_to_channel.call_args.args[1]


async def test_recruit_character_gives_npc_unique_discord_id():
    """Each recruited NPC must get a distinct, non-empty discord_id so multiple
    NPCs can coexist without colliding on the discord_id primary key."""
    from bot.cogs._resolvers_econ import resolve_recruit_character
    from bot.cogs.resolvers import is_npc_id

    clan = {"clan_name": "Oda", "treasury_mon": 100, "capital": "Nagoya"}
    knowledge = {"clan": "Oda", "expansion": 0}

    def make_recruiter(n):
        return {
            "discord_id": f"recruiter-{n}",
            "character_name": f"Recruiter {n}",
            "faction": "Oda",
            "location": "Nagoya",
            "current_location": "Nagoya",
            "mission": "recruit_character",
            "order_meta": "",
            "status": "active",
        }

    first = make_recruiter(1)
    second = make_recruiter(2)

    state = make_state(clans=[clan], knowledge=[knowledge])
    state.roster = [first]
    state.shogun_clan = "Shimazu"
    cog = make_cog()

    with (
        patch(
            "bot.services.queries.characters.upsert_character", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch("bot.cogs._resolvers_econ.generate_name", return_value="Taro"),
    ):
        await resolve_recruit_character(cog, [first], state)
        state.roster.append(second)
        await resolve_recruit_character(cog, [second], state)

    npc_ids = [
        r["discord_id"]
        for r in state.roster
        if r.get("discord_id", "").startswith("npc:")
    ]
    assert len(npc_ids) == 2
    assert npc_ids[0] != npc_ids[1]
    assert all(is_npc_id(id_) for id_ in npc_ids)


# ---------------------------------------------------------------------------
# resolve_remove_building
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_remove_building_clears_slot():
    """Resolver clears the slot containing the target building."""
    from bot.cogs._resolvers_econ import resolve_remove_building

    province = make_province(building_slot_1="Shrine", building_slot_2="Forge")
    state = make_state(provinces=[province])
    character = make_character(mission="remove_building", order_meta="Shrine")
    cog = make_cog()

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk",
        new_callable=AsyncMock,
    ) as mock_update:
        updates, messages = await resolve_remove_building(cog, [character], state)

    mock_update.assert_awaited_once()
    call_args = mock_update.call_args.args
    province_updates = call_args[1]
    assert ("Nara", {"building_slot_1": ""}) in province_updates


@pytest.mark.asyncio
async def test_remove_building_updates_in_memory_province():
    """Resolver empties the slot in-memory so subsequent resolvers see it empty."""
    from bot.cogs._resolvers_econ import resolve_remove_building

    province = make_province(building_slot_1="Shrine")
    state = make_state(provinces=[province])
    character = make_character(mission="remove_building", order_meta="Shrine")
    cog = make_cog()

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", new_callable=AsyncMock
    ):
        await resolve_remove_building(cog, [character], state)

    assert province["building_slot_1"] == ""


@pytest.mark.asyncio
async def test_remove_building_noop_when_building_not_found():
    """Resolver no-ops when the target building is not in any slot."""
    from bot.cogs._resolvers_econ import resolve_remove_building

    province = make_province(building_slot_1="Forge")
    state = make_state(provinces=[province])
    character = make_character(mission="remove_building", order_meta="Shrine")
    cog = make_cog()

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk",
        new_callable=AsyncMock,
    ) as mock_update:
        updates, messages = await resolve_remove_building(cog, [character], state)

    mock_update.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_building_noop_when_province_not_controlled():
    """Resolver no-ops when the province is not owned and controlled by the character's faction."""
    from bot.cogs._resolvers_econ import resolve_remove_building

    province = make_province(building_slot_1="Shrine", controlled_by="Shimazu")
    state = make_state(provinces=[province])
    character = make_character(mission="remove_building", order_meta="Shrine")
    cog = make_cog()

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk",
        new_callable=AsyncMock,
    ) as mock_update:
        updates, messages = await resolve_remove_building(cog, [character], state)

    mock_update.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_building_posts_to_orders_channel():
    """Resolver posts a demolition message to the orders channel."""
    from bot.cogs._resolvers_econ import resolve_remove_building

    province = make_province(building_slot_1="Shrine")
    state = make_state(provinces=[province])
    character = make_character(mission="remove_building", order_meta="Shrine")
    cog = make_cog()

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", new_callable=AsyncMock
    ):
        await resolve_remove_building(cog, [character], state)

    cog._post_to_channel.assert_awaited_once()
    msg = cog._post_to_channel.call_args.args[1]
    assert "Shrine" in msg
    assert "Nara" in msg


# ---------------------------------------------------------------------------
# resolve_lead_trade_mission — rep notification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lead_trade_mission_notifies_rep_change():
    """resolve_lead_trade_mission calls _update_rep_notify when trade incurs rep change."""
    from bot.cogs._resolvers_econ import resolve_lead_trade_mission

    cog = make_cog()
    cog._add_levies_to_province_army = AsyncMock()

    province = make_province(
        province_name="Nagoya",
        province_owner="Oda",
        controlled_by="Oda",
        building_slot_1="",
        building_slot_2="",
        building_slot_3="",
        building_slot_4="",
        building_slot_5="",
        unit_produced_type="spear_levies",
    )
    clan = {
        "clan_name": "Oda",
        "treasury_mon": 10,
        "gun_stockpile": 0,
        "reputation_score": 0,
    }
    knowledge = {"clan": "Oda", "knowledge": 0}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        current_turn=4,  # Summer — no winter
    )
    state.roster = []
    state.shogun_clan = ""
    state.clan_relations = []

    # Dutch trade: rep -2
    character = make_character(
        location="Nagoya",
        current_location="Nagoya",
        mission="lead_trade_mission",
        order_meta="0;;Dutch",  # guns_purchased=0, no army, trade_target=Dutch
    )

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_lead_trade_mission(cog, [character], state)

    mock_notify.assert_awaited_once()
    args = mock_notify.call_args
    assert args[0][1] == "Oda"
    assert args[0][2] == -2
    assert args.kwargs.get("reasons_breakdown") is not None
    assert len(args.kwargs["reasons_breakdown"]) == 1
    assert "Dutch" in args.kwargs["reasons_breakdown"][0][0]


# ---------------------------------------------------------------------------
# resolve_research — rep notification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_research_notifies_rep_change():
    """resolve_research calls _update_rep_notify for the +1 rep per character."""
    from bot.cogs._resolvers_econ import resolve_research

    cog = make_cog()

    province = make_province(
        province_name="Nara",
        province_owner="Oda",
        controlled_by="Oda",
    )
    clan = {"clan_name": "Oda", "treasury_mon": 0, "reputation_score": 0}
    knowledge = {"clan": "Oda", "knowledge": 0}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        current_turn=4,
    )

    character = make_character(
        location="Nara",
        current_location="Nara",
        mission="research",
        order_meta="",
    )

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_research(cog, [character], state)

    mock_notify.assert_awaited_once()
    args = mock_notify.call_args
    assert args[0][1] == "Oda"
    assert args[0][2] == 1
    assert args.kwargs.get("reasons_breakdown") is not None
    assert len(args.kwargs["reasons_breakdown"]) == 1
    assert "Research" in args.kwargs["reasons_breakdown"][0][0]


# ---------------------------------------------------------------------------
# resolve_oversee_construction — piety building rep notification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_oversee_construction_piety_notifies_rep():
    """Building a piety building calls _update_rep_notify with delta=+1."""
    from bot.cogs._resolvers_econ import resolve_oversee_construction

    cog = make_cog()
    province = make_province()  # empty slots
    clan = {
        "clan_name": "Oda",
        "treasury_mon": 10,
        "fortress_points": 0,
        "reputation_score": 0,
    }
    knowledge = {"clan": "Oda", "expansion": 0, "development": 0, "piety": 0}
    shrine_building = {"name": "Shrine", "cost": 4}

    state = make_state(
        provinces=[province],
        clans=[clan],
        knowledge=[knowledge],
        buildings=[shrine_building],
        current_turn=1,
    )
    character = make_character(order_meta="Shrine")

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.knowledge.update_clan_knowledge",
            new_callable=AsyncMock,
        ),
    ):
        await resolve_oversee_construction(cog, [character], state)

    mock_notify.assert_awaited_once()
    args = mock_notify.call_args
    assert args[0][2] == 1  # piety +1


# ---------------------------------------------------------------------------
# resolve_facilitate_foreign_trade — rep notification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_facilitate_foreign_trade_notifies_rep():
    """Opening ports calls _update_rep_notify with delta=+1."""
    from bot.cogs._resolvers_econ import resolve_facilitate_foreign_trade

    cog = make_cog()
    province = make_province(
        province_name="Nara", province_owner="Oda", controlled_by="Oda"
    )
    clan = {"clan_name": "Oda", "treasury_mon": 5, "reputation_score": 0}
    state = make_state(
        provinces=[province],
        clans=[clan],
        current_turn=4,
    )
    character = make_character(
        location="Nara",
        current_location="Nara",
        mission="facilitate_foreign_trade",
        order_meta="",
        authority=2,
    )

    with (
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
    ):
        await resolve_facilitate_foreign_trade(cog, [character], state)

    mock_notify.assert_awaited_once()
    args = mock_notify.call_args
    assert args[0][2] == 1
