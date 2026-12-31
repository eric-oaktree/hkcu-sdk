from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_cog():
    cog = MagicMock()
    cog.bot.db = MagicMock()
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._assaulting_armies = set()
    cog._siege_weapon_orders = {}
    cog._army_previous_locations = {}
    cog._tax_consumed_provinces = set()
    cog._provinces_captured_this_cycle = set()
    return cog


def make_state(**overrides):
    from bot.cogs.resolvers import GameState

    defaults = dict(
        armies=[],
        clans=[],
        provinces=[],
        knowledge=[],
        diplo_grid=[],
        fortress_status=[],
        shogun_clan="",
    )
    defaults.update(overrides)
    return GameState(**defaults)


def make_army(name: str, clan: str, location: str, units: int = 5) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": units,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "retreated": False,
    }


def make_province(
    name: str, owner: str, controller: str, terrain: str = "Plains"
) -> dict:
    return {
        "province_name": name,
        "province_owner": owner,
        "controlled_by": controller,
        "province_terrain": terrain,
    }


def make_clan(name: str) -> dict:
    return {"clan_name": name}


def make_fortress(
    province: str, level: int, siege_status: str = "", **garrison
) -> dict:
    row = {
        "province_name": province,
        "fortress_level": level,
        "siege_status": siege_status,
        "siege_timer": 0,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    row.update(garrison)
    return row


_OPEN_BATTLE_PATCHES = [
    "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
    "bot.cogs._resolvers_battles.army_queries.update_army",
    "bot.cogs._resolvers_battles.army_queries.delete_army",
    "bot.cogs._resolvers_battles.prov_queries.update_fortress",
    "bot.cogs._resolvers_battles.prov_queries.update_province",
    "bot.cogs._resolvers_battles.clan_queries.update_clan",
]


def _open_battle_patches():
    """Context managers to mock all DB calls in _resolve_open_battle."""
    from contextlib import ExitStack

    stack = ExitStack()
    for target in _OPEN_BATTLE_PATCHES:
        stack.enter_context(patch(target, new=AsyncMock()))
    return stack


# ---------------------------------------------------------------------------
# Shogun war mark in battles — neutral province
# ---------------------------------------------------------------------------


async def test_resolve_battles_creates_opportunity_when_shogun_fights_in_neutral_province():
    """When a shogun army battles in a province NOT owned/controlled by the shogun,
    the opposing clan gets a war opportunity against the shogun."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Yamashiro")
    oda_army = make_army("Oda Army 1", "Oda", "Yamashiro")
    # Yamashiro is Date territory — not shogun-owned or shogun-controlled
    yamashiro = make_province("Yamashiro", owner="Date", controller="Date")

    state = make_state(
        armies=[shimazu_army, oda_army],
        provinces=[yamashiro],
        clans=[make_clan("Oda"), make_clan("Shimazu"), make_clan("Date")],
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "", "Date": ""},
            {"Clan": "Oda", "Shimazu": "", "Date": ""},
            {"Clan": "Date", "Shimazu": "", "Oda": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    create_opp.assert_any_call(
        cog.bot.db,
        "Oda",
        "Oda",
        "Shimazu",
        "shogun_aggression",
        created_turn=3,
        expires_turn=4,
    )


async def test_resolve_battles_no_opportunity_in_shogun_owned_province():
    """No opportunity from a battle in the shogun's own territory."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Kyoto")
    oda_army = make_army("Oda Army 1", "Oda", "Kyoto")
    kyoto = make_province("Kyoto", owner="Shimazu", controller="Shimazu")

    state = make_state(
        armies=[shimazu_army, oda_army],
        provinces=[kyoto],
        clans=[make_clan("Oda"), make_clan("Shimazu")],
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": ""},
            {"Clan": "Oda", "Shimazu": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    assert not any(c.args[4] == "shogun_aggression" for c in create_opp.call_args_list)


async def test_resolve_battles_no_opportunity_for_mutual_ally():
    """A mutual ally of the shogun does NOT get an opportunity from a neutral-province battle."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Yamashiro")
    oda_army = make_army("Oda Army 1", "Oda", "Yamashiro")
    yamashiro = make_province("Yamashiro", owner="Date", controller="Date")

    state = make_state(
        armies=[shimazu_army, oda_army],
        provinces=[yamashiro],
        clans=[make_clan("Oda"), make_clan("Shimazu"), make_clan("Date")],
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "x", "Date": ""},
            {"Clan": "Oda", "Shimazu": "x", "Date": ""},
            {"Clan": "Date", "Shimazu": "", "Oda": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    assert not any(c.args[4] == "shogun_aggression" for c in create_opp.call_args_list)


async def test_resolve_battles_no_opportunity_when_controller_not_in_battle():
    """A province controller not party to the battle is not treated as attacked."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Yamashiro")
    oda_army = make_army("Oda Army 1", "Oda", "Yamashiro")
    yamashiro = make_province("Yamashiro", owner="Date", controller="Date")

    state = make_state(
        armies=[shimazu_army, oda_army],
        provinces=[yamashiro],
        clans=[make_clan("Oda"), make_clan("Shimazu"), make_clan("Date")],
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "", "Date": ""},
            {"Clan": "Oda", "Shimazu": "", "Date": ""},
            {"Clan": "Date", "Shimazu": "", "Oda": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    # Date is the province controller but is not a combatant in this fight, so
    # Date must not receive a shogun_aggression opportunity from it.
    assert not any(
        c.args[4] == "shogun_aggression" and c.args[1] == "Date"
        for c in create_opp.call_args_list
    )


async def test_resolve_battles_opportunity_to_both_non_shogun_sides_in_three_way():
    """In a 3-way battle involving the shogun in neutral territory, both opposing
    clans get an opportunity against the shogun."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Yamashiro")
    oda_army = make_army("Oda Army 1", "Oda", "Yamashiro")
    date_army = make_army("Date Army 1", "Date", "Yamashiro")
    yamashiro = make_province("Yamashiro", owner="Mori", controller="Mori")

    state = make_state(
        armies=[shimazu_army, oda_army, date_army],
        provinces=[yamashiro],
        clans=[
            make_clan("Oda"),
            make_clan("Date"),
            make_clan("Shimazu"),
            make_clan("Mori"),
        ],
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "", "Date": "", "Mori": ""},
            {"Clan": "Oda", "Shimazu": "", "Date": "", "Mori": ""},
            {"Clan": "Date", "Shimazu": "", "Oda": "", "Mori": ""},
            {"Clan": "Mori", "Shimazu": "", "Oda": "", "Date": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    victims = {
        c.args[1] for c in create_opp.call_args_list if c.args[4] == "shogun_aggression"
    }
    assert victims == {"Oda", "Date"}


async def test_resolve_battles_no_opportunity_when_no_shogun():
    """When there is no active shogun, no opportunities are created from battles."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    oda_army = make_army("Oda Army 1", "Oda", "Yamashiro")
    date_army = make_army("Date Army 1", "Date", "Yamashiro")
    yamashiro = make_province("Yamashiro", owner="Date", controller="Date")

    state = make_state(
        armies=[oda_army, date_army],
        provinces=[yamashiro],
        clans=[make_clan("Oda"), make_clan("Date")],
        shogun_clan="",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Oda", "Date": ""},
            {"Clan": "Date", "Oda": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    assert create_opp.call_count == 0


async def test_resolve_battles_does_not_duplicate_opportunity_within_same_pass():
    """A clan opposing the shogun across multiple contested provinces in the same
    pass should only get one opportunity grant, not one per province."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    shimazu_army_1 = make_army("Shimazu Army 1", "Shimazu", "Yamashiro")
    oda_army_1 = make_army("Oda Army 1", "Oda", "Yamashiro")
    shimazu_army_2 = make_army("Shimazu Army 2", "Shimazu", "Owari")
    oda_army_2 = make_army("Oda Army 2", "Oda", "Owari")
    yamashiro = make_province("Yamashiro", owner="Date", controller="Date")
    owari = make_province("Owari", owner="Date", controller="Date")

    state = make_state(
        armies=[shimazu_army_1, oda_army_1, shimazu_army_2, oda_army_2],
        provinces=[yamashiro, owari],
        clans=[make_clan("Oda"), make_clan("Shimazu"), make_clan("Date")],
        shogun_clan="Shimazu",
        current_turn=3,
        current_year=1560,
        diplo_grid=[
            {"Clan": "Shimazu", "Oda": "", "Date": ""},
            {"Clan": "Oda", "Shimazu": "", "Date": ""},
            {"Clan": "Date", "Shimazu": "", "Oda": ""},
        ],
    )

    with (
        patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()),
        patch(
            "bot.services.queries.diplomacy.create_war_opportunity", new=AsyncMock()
        ) as create_opp,
        patch("bot.services.queries.armies.update_armies_bulk", new=AsyncMock()),
    ):
        await resolve_battles(cog, state)

    oda_calls = [
        c
        for c in create_opp.call_args_list
        if c.args[1] == "Oda" and c.args[4] == "shogun_aggression"
    ]
    assert len(oda_calls) == 1


# ---------------------------------------------------------------------------
# C9 — Auto-lift abandoned siege (no besiegers present)
# ---------------------------------------------------------------------------


async def test_abandoned_siege_is_auto_lifted_when_no_besiegers_present():
    """If a province is Besieged but no besieger armies are on the field, lift the siege."""
    from bot.cogs._resolvers_battles import resolve_battles

    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 5,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[],
        provinces=[province],
        fortress_status=[fortress],
    )
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        side_effect=fake_update_fortress,
    ):
        await resolve_battles(cog, state)

    assert (
        fortress["siege_status"] == ""
    ), "Siege should be lifted when no besiegers present"
    assert any(
        p == "Nara" and u.get("siege_status") == "" for p, u in fortress_updates
    ), "update_fortress must write siege_status=''"


# ---------------------------------------------------------------------------
# C4 — Verify _apply_siege_surrender writes siege_status and siege_timer
# ---------------------------------------------------------------------------


async def test_apply_siege_surrender_clears_siege_status_and_timer_in_db():
    """_apply_siege_surrender must write siege_status='' and siege_timer=0 to DB."""
    from bot.cogs._resolvers_battles import _apply_siege_surrender

    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    state = make_state(
        armies=[make_army("Date Army 1", "Date", "Kyoto")],
        provinces=[province_row],
        clans=[make_clan("Oda"), make_clan("Date")],
    )
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))

    besieger_armies = [make_army("Date Army 1", "Date", "Kyoto")]

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        side_effect=fake_update_fortress,
    ):
        with patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ):
            await _apply_siege_surrender(
                cog, "Kyoto", province_row, state, besieger_armies, None
            )

    assert fortress_updates, "update_fortress should be called"
    _, kwargs = fortress_updates[0]
    assert (
        kwargs.get("siege_status") == ""
    ), f"Expected siege_status='', got {kwargs.get('siege_status')!r}"
    assert (
        kwargs.get("siege_timer") == 0
    ), f"Expected siege_timer=0, got {kwargs.get('siege_timer')!r}"

    assert (
        "Kyoto" in cog._provinces_captured_this_cycle
    ), "Surrendered province must be marked captured for the current battle pass"


async def _run_surrender(province_row, state, besieger_clan="Date"):
    from bot.cogs._resolvers_battles import _apply_siege_surrender

    cog = make_cog()
    update_province = AsyncMock()
    update_clan = AsyncMock()
    rep = AsyncMock()
    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            new=update_province,
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=update_clan),
        patch("bot.cogs._resolvers_battles._update_rep_notify", new=rep),
    ):
        await _apply_siege_surrender(
            cog,
            province_row["province_name"],
            province_row,
            state,
            [make_army(f"{besieger_clan} Army 1", besieger_clan, "Kyoto")],
            None,
        )
    return cog, update_province, update_clan, rep


async def test_apply_siege_surrender_pillages_tax_stockpile():
    """Fortress capture seizes the tax stockpile for the besieger and costs the
    previous controller reputation equal to the Mon seized."""
    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    province_row["tax_stockpile_current"] = 8
    date_clan = {"clan_name": "Date", "treasury_mon": 100}
    state = make_state(
        provinces=[province_row],
        clans=[make_clan("Oda"), date_clan],
        clan_relations=[{"clan_a": "Date", "clan_b": "Oda", "state": "at_war"}],
    )

    cog, update_province, update_clan, rep = await _run_surrender(province_row, state)

    update_province.assert_awaited_once()
    kwargs = update_province.call_args.kwargs
    assert kwargs["controlled_by"] == "Date"
    assert kwargs["tax_stockpile_current"] == 0
    update_clan.assert_awaited_once()
    assert update_clan.call_args.args[1] == "Date"
    assert update_clan.call_args.kwargs["treasury_mon"] == 108
    assert date_clan["treasury_mon"] == 108
    assert province_row["tax_stockpile_current"] == 0
    assert "Kyoto" in cog._tax_consumed_provinces
    rep_calls = [(c.args[1], c.args[2]) for c in rep.await_args_list]
    assert ("Oda", -8) in rep_calls
    assert not any(clan == "Date" for clan, _ in rep_calls)  # at war: no -5


async def test_apply_siege_surrender_piety5_blocks_pillage():
    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    province_row["tax_stockpile_current"] = 8
    state = make_state(
        provinces=[province_row],
        clans=[make_clan("Oda"), {"clan_name": "Date", "treasury_mon": 100}],
        knowledge=[{"clan": "Oda", "piety": 5}],
        clan_relations=[{"clan_a": "Date", "clan_b": "Oda", "state": "at_war"}],
    )

    cog, update_province, update_clan, rep = await _run_surrender(province_row, state)

    assert "tax_stockpile_current" not in update_province.call_args.kwargs
    assert update_province.call_args.kwargs["controlled_by"] == "Date"
    update_clan.assert_not_awaited()
    rep.assert_not_awaited()
    assert province_row["tax_stockpile_current"] == 8


async def test_apply_siege_surrender_empty_stockpile_no_treasury_write():
    province_row = make_province("Kyoto", owner="Oda", controller="Oda")
    province_row["tax_stockpile_current"] = 0
    state = make_state(
        provinces=[province_row],
        clans=[make_clan("Oda"), {"clan_name": "Date", "treasury_mon": 100}],
        clan_relations=[{"clan_a": "Date", "clan_b": "Oda", "state": "at_war"}],
    )

    _, update_province, update_clan, rep = await _run_surrender(province_row, state)

    assert "tax_stockpile_current" not in update_province.call_args.kwargs
    update_clan.assert_not_awaited()
    rep.assert_not_awaited()


# ---------------------------------------------------------------------------
# C7 — Timer decrements when besieger stays in province (move was blocked)
# ---------------------------------------------------------------------------


async def test_siege_timer_decrements_when_besieger_stays_in_province():
    """When a besieger army is present with no assault ordered, timer decrements."""
    from bot.cogs._resolvers_battles import resolve_battles

    besieger_army = make_army("Date Army 1", "Date", "Nara")
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 4,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[besieger_army],
        provinces=[province],
        fortress_status=[fortress],
    )
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        side_effect=fake_update_fortress,
    ):
        await resolve_battles(cog, state)

    timer_updates = [
        u for p, u in fortress_updates if p == "Nara" and "siege_timer" in u
    ]
    assert timer_updates, "Expected a siege_timer update"
    assert (
        timer_updates[-1]["siege_timer"] == 1
    ), f"Expected timer=1, got {timer_updates[-1]['siege_timer']}"


# ---------------------------------------------------------------------------
# C6 — Inconclusive assault decrements timer
# ---------------------------------------------------------------------------


def make_full_army(
    name: str, clan: str, location: str, spear: int = 0, samurai: int = 0
) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": spear,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": samurai,
        "leader_id": "",
        "retreated": False,
        "siege_weapons": 0,
    }


async def test_inconclusive_assault_decrements_siege_timer():
    """An inconclusive assault (garrison survives, attackers not routed) decrements timer."""
    from bot.cogs._resolvers_battles import _handle_assault

    besieger_army = make_full_army("Date Army 1", "Date", "Nara", spear=20)
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 3,
        "spear_levies": 20,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(provinces=[province_row], fortress_status=[fortress])
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        side_effect=fake_update_fortress,
    ):
        with patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ):
            with patch(
                "bot.cogs._resolvers_battles._leader_death_check",
                new=AsyncMock(return_value=set()),
            ):
                # Both sides roll 10 — no one is routed, inconclusive result
                with patch(
                    "bot.cogs._resolvers_battles.random.randint", return_value=10
                ):
                    await _handle_assault(
                        cog,
                        "Nara",
                        fortress,
                        province_row,
                        [besieger_army],
                        state,
                        None,
                    )

    timer_writes = [
        u for p, u in fortress_updates if p == "Nara" and "siege_timer" in u
    ]
    assert timer_writes, "Expected a siege_timer write in the inconclusive case"
    assert (
        timer_writes[-1]["siege_timer"] == 2
    ), f"Expected timer=2, got {timer_writes[-1]['siege_timer']}"


async def test_inconclusive_assault_at_timer_1_triggers_surrender():
    """Inconclusive assault when timer=1 should trigger siege surrender."""
    from bot.cogs._resolvers_battles import _handle_assault

    besieger_army = make_full_army("Date Army 1", "Date", "Nara", spear=20)
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 1,
        "spear_levies": 20,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(provinces=[province_row], fortress_status=[fortress])
    cog = make_cog()
    surrender_called = []

    async def fake_surrender(c, p, pr, s, ba, uc):
        surrender_called.append(p)

    with patch(
        "bot.cogs._resolvers_battles._apply_siege_surrender", side_effect=fake_surrender
    ):
        with patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress", new=AsyncMock()
        ):
            with patch(
                "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
                new=AsyncMock(),
            ):
                with patch(
                    "bot.cogs._resolvers_battles._leader_death_check",
                    new=AsyncMock(return_value=set()),
                ):
                    with patch(
                        "bot.cogs._resolvers_battles.random.randint", return_value=10
                    ):
                        await _handle_assault(
                            cog,
                            "Nara",
                            fortress,
                            province_row,
                            [besieger_army],
                            state,
                            None,
                        )

    assert (
        "Nara" in surrender_called
    ), "Surrender should fire when timer expires on inconclusive assault"


# ---------------------------------------------------------------------------
# C5 — Lift siege after all assaulters rout out of province
# ---------------------------------------------------------------------------


async def test_siege_lifted_when_all_assaulters_rout():
    """After all assaulting armies retreat out of the province, siege should be lifted."""
    from bot.cogs._resolvers_battles import _handle_assault

    besieger_army = make_full_army("Date Army 1", "Date", "Nara", spear=2)
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 10,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    kyoto = make_province("Kyoto", owner="Date", controller="Date")
    province_connections = [
        {
            "province": "Nara",
            "connected_province": "Kyoto",
            "river": False,
            "ocean": False,
        }
    ]
    state = make_state(
        provinces=[province_row, kyoto],
        province_connections=province_connections,
        fortress_status=[fortress],
        armies=[besieger_army],
        diplo_grid=[],
    )
    cog = make_cog()
    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        side_effect=fake_update_fortress,
    ):
        with patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ):
            with patch(
                "bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()
            ):
                with patch(
                    "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
                    new=AsyncMock(),
                ):
                    with patch(
                        "bot.cogs._resolvers_battles._leader_death_check",
                        new=AsyncMock(return_value=set()),
                    ):
                        # Garrison rolls high (defends), attacker rolls low (routed)
                        with patch(
                            "bot.cogs._resolvers_battles.random.randint",
                            side_effect=[1, 20],
                        ):
                            await _handle_assault(
                                cog,
                                "Nara",
                                fortress,
                                province_row,
                                [besieger_army],
                                state,
                                None,
                            )

    siege_lifted = any(
        p == "Nara" and u.get("siege_status") == "" for p, u in fortress_updates
    )
    assert (
        siege_lifted
    ), "Siege should be lifted when all assaulting armies have routed out"


# ---------------------------------------------------------------------------
# C3 — Fortress destroyed by siege weapon triggers open battle
# ---------------------------------------------------------------------------


async def test_fortress_destroyed_by_siege_weapon_triggers_open_battle():
    """When fortress_level reaches 0, garrison is capped and an open-field battle fires."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    besieger_army = make_full_army("Date Army 1", "Date", "Nara", spear=10)
    besieger_army["siege_weapons"] = 1
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 16,  # above level-1 cap of 8
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[besieger_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
    )
    cog = make_cog()
    cog._army_previous_locations = {}
    fortress_updates: list[tuple] = []
    open_battle_calls: list[str] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    async def fake_open_battle(c, p, *args, **kwargs):
        open_battle_calls.append(p)

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        side_effect=fake_update_fortress,
    ):
        with patch(
            "bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()
        ):
            with patch(
                "bot.cogs._resolvers_battles._resolve_open_battle",
                side_effect=fake_open_battle,
            ):
                sides = [{"Oda"}, {"Date"}]
                await _handle_active_siege(
                    cog,
                    "Nara",
                    fortress,
                    sides,
                    [besieger_army],
                    province_row,
                    state,
                    None,
                    siege_weapon_count=1,
                )

    assert fortress.get("fortress_level") == 0
    assert (
        fortress.get("siege_status") != "Destroyed"
    ), "Should not use 'Destroyed' sentinel"
    assert (
        "Nara" in open_battle_calls
    ), "Open battle should be triggered after fortress destruction"


async def test_fortress_destroyed_caps_garrison_to_8_without_piety():
    """After fortress destruction (no piety), garrison is reduced to max 8."""
    from bot.cogs._resolvers_battles import _handle_active_siege

    besieger_army = make_full_army("Date Army 1", "Date", "Nara", spear=10)
    besieger_army["siege_weapons"] = 1
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 16,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[besieger_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
    )
    cog = make_cog()
    cog._army_previous_locations = {}

    with patch(
        "bot.cogs._resolvers_battles.prov_queries.update_fortress",
        new=AsyncMock(side_effect=lambda _db, p, **kw: fortress.update(kw)),
    ):
        with patch(
            "bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()
        ):
            with patch(
                "bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()
            ):
                sides = [{"Oda"}, {"Date"}]
                await _handle_active_siege(
                    cog,
                    "Nara",
                    fortress,
                    sides,
                    [besieger_army],
                    province_row,
                    state,
                    None,
                    siege_weapon_count=1,
                )

    garrison_total = sum(
        fortress.get(c, 0)
        for c in (
            "spear_levies",
            "sword_levies",
            "archer_levies",
            "cavalry",
            "firearm_levies",
            "samurai",
        )
    )
    assert (
        garrison_total <= 8
    ), f"Garrison should be capped at 8 after fortress destruction, got {garrison_total}"


# ---------------------------------------------------------------------------
# C8 — Assault restricted to ordering clans and mutual allies
# ---------------------------------------------------------------------------


async def test_assault_restricted_to_ordering_clan_and_allies():
    """Only the clan that ordered assault (and its mutual allies) joins the assault."""
    from bot.cogs._resolvers_battles import resolve_battles

    date_army = make_army("Date Army 1", "Date", "Nara")
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Nara")
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 4,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[date_army, shimazu_army],
        provinces=[province],
        fortress_status=[fortress],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._assaulting_armies = {"Date Army 1"}
    cog._siege_weapon_orders = {}

    assault_calls: list[list] = []

    async def fake_handle_assault(c, p, fr, pr, besieger_armies, s, uc):
        assault_calls.append([a.get("army_name") for a in besieger_armies])

    with patch(
        "bot.cogs._resolvers_battles._handle_assault", side_effect=fake_handle_assault
    ):
        with patch("bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()):
            with patch(
                "bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()
            ):
                await resolve_battles(cog, state)

    assert assault_calls, "Assault should have been called"
    armies_in_assault = assault_calls[0]
    assert (
        "Date Army 1" in armies_in_assault
    ), "Date (ordered assault) must be in assault"
    assert (
        "Shimazu Army 1" not in armies_in_assault
    ), "Shimazu (did not order) must NOT join assault"


async def test_assault_includes_mutual_ally_of_ordering_clan():
    """A mutual ally of the assaulting clan also joins the assault."""
    from bot.cogs._resolvers_battles import resolve_battles

    date_army = make_army("Date Army 1", "Date", "Nara")
    shimazu_army = make_army("Shimazu Army 1", "Shimazu", "Nara")
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 4,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province = make_province("Nara", owner="Oda", controller="Oda")
    diplo_grid = [
        {"Clan": "Date", "Shimazu": True},
        {"Clan": "Shimazu", "Date": True},
    ]
    state = make_state(
        armies=[date_army, shimazu_army],
        provinces=[province],
        fortress_status=[fortress],
        diplo_grid=diplo_grid,
    )
    cog = make_cog()
    cog._assaulting_armies = {"Date Army 1"}
    cog._siege_weapon_orders = {}

    assault_calls: list[list] = []

    async def fake_handle_assault(c, p, fr, pr, besieger_armies, s, uc):
        assault_calls.append([a.get("army_name") for a in besieger_armies])

    with patch(
        "bot.cogs._resolvers_battles._handle_assault", side_effect=fake_handle_assault
    ):
        with patch("bot.cogs._resolvers_battles._handle_active_siege", new=AsyncMock()):
            with patch(
                "bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()
            ):
                await resolve_battles(cog, state)

    assert assault_calls
    armies_in_assault = assault_calls[0]
    assert "Date Army 1" in armies_in_assault
    assert (
        "Shimazu Army 1" in armies_in_assault
    ), "Mutual ally Shimazu must join Date's assault"


# ---------------------------------------------------------------------------
# E1 — Exclude controller-allied armies from besieger set
# ---------------------------------------------------------------------------


async def test_controller_ally_excluded_from_besieger_set():
    """A mutual ally of the province controller does not count as a besieger."""
    from bot.cogs._resolvers_battles import resolve_battles

    enemy_army = make_army("Date Army 1", "Date", "Nara")
    ally_army = make_army("Shimazu Army 1", "Shimazu", "Nara")
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 4,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province = make_province("Nara", owner="Oda", controller="Oda")
    # Shimazu is a mutual ally of Oda
    diplo_grid = [
        {"Clan": "Oda", "Shimazu": True},
        {"Clan": "Shimazu", "Oda": True},
    ]
    state = make_state(
        armies=[enemy_army, ally_army],
        provinces=[province],
        fortress_status=[fortress],
        diplo_grid=diplo_grid,
    )
    cog = make_cog()
    cog._assaulting_armies = set()
    cog._siege_weapon_orders = {}

    siege_besieger_clans: list[set] = []

    async def fake_handle_siege(
        c, p, fr, sides, province_armies, pr, s, uc, siege_weapon_count=0
    ):
        # sides[1] is the besieger set passed to _handle_active_siege
        if len(sides) >= 2:
            siege_besieger_clans.append(sides[1])

    with patch(
        "bot.cogs._resolvers_battles._handle_active_siege",
        side_effect=fake_handle_siege,
    ):
        with patch("bot.cogs._resolvers_battles._resolve_open_battle", new=AsyncMock()):
            await resolve_battles(cog, state)

    assert siege_besieger_clans, "Siege should have been triggered by Date's presence"
    besiegers = siege_besieger_clans[0]
    assert "Date" in besiegers, "Date should be a besieger"
    assert (
        "Shimazu" not in besiegers
    ), "Shimazu (controller ally) must not be a besieger"


# ---------------------------------------------------------------------------
# B3 — Full garrison + attacker wins field battle → siege at timer-1
# ---------------------------------------------------------------------------


async def test_full_garrison_attacker_wins_starts_siege_at_timer_minus_1():
    """When garrison is full and attacker wins, siege starts at timer-1 instead of province capture."""
    from bot.cogs._resolvers_battles import _resolve_open_battle

    attacker_army = make_full_army("Date Army 1", "Date", "Nara", spear=20)
    defender_army = make_full_army("Oda Army 1", "Oda", "Nara", spear=1)
    # Garrison already at capacity for level 1 (8 units)
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "",
        "siege_timer": 0,
        "spear_levies": 8,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[attacker_army, defender_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    fortress_updates: list[tuple] = []
    province_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    async def fake_update_province(_db, prov_name, **kwargs):
        province_updates.append((prov_name, kwargs))
        province_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            side_effect=fake_update_province,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 1, 20, 1]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [attacker_army, defender_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    siege_initiated = any(
        p == "Nara" and u.get("siege_status") == "Besieged" for p, u in fortress_updates
    )
    assert siege_initiated, "Siege should be initiated (B3)"
    timer_val = next(
        (
            u.get("siege_timer")
            for p, u in fortress_updates
            if p == "Nara" and "siege_timer" in u
        ),
        None,
    )
    assert timer_val == 2, f"Expected siege_timer=2 (3-1), got {timer_val}"
    province_captured = any(
        p == "Nara" and "controlled_by" in u for p, u in province_updates
    )
    assert (
        not province_captured
    ), "Province should NOT be immediately captured when garrison is full"


# ---------------------------------------------------------------------------
# Step 6.5 — Pre-casualty garrison fill replaces B1 pre-battle retreat
# ---------------------------------------------------------------------------


async def test_b1_removed_loser_fills_garrison_not_returns_early():
    """Confirm the old B1 early-return path is gone: even when defender CS < attacker CS
    and all units would fit in the garrison, the battle is computed first (winner
    determined), then garrison filled pre-casualty. No early return means the
    winner-side post-message still fires (province captured or battle log posted).

    Setup:
      Date 20 spear (attacker, CS=20) vs Oda 5 spear (defender, CS=5).
      Empty level-1 fortress (capacity=8, all 5 Oda units fit).
      Roll: Date=20, Oda=20.
      Old B1: would have returned early (0 < 20), posted "retreated into fortress", no battle.
      New: garrison filled pre-casualty, battle proceeds.

    Expected:
      - garrison has 5 Oda spear (all went in)
      - Date takes 0 casualties (Oda CS=0 after garrison fill → deals 0 damage)
      - siege_status set to 'Besieged'
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    date_army = make_army("Date Army 1", "Date", "Nara", units=20)
    oda_army = make_army("Oda Army 1", "Oda", "Nara", units=5)
    fortress = make_fortress("Nara", level=1)  # empty, capacity 8
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    province_row["fortress_no_retreat"] = False
    state = make_state(
        armies=[date_army, oda_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    fortress_updates: list[tuple] = []
    province_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    async def fake_update_province(_db, prov_name, **kwargs):
        province_updates.append((prov_name, kwargs))
        province_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            side_effect=fake_update_province,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 20]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [date_army, oda_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    siege_set = any(
        p == "Nara" and u.get("siege_status") == "Besieged" for p, u in fortress_updates
    )
    assert siege_set, "Siege should be set via step 6.5 garrison fill"

    garrison_spear = fortress.get("spear_levies", 0)
    assert (
        garrison_spear == 5
    ), f"All 5 Oda units should be in garrison, got {garrison_spear}"

    # Date took 0 casualties: Oda CS after garrison fill = 0 → deals 0 damage
    assert (
        date_army["spear_levies"] == 20
    ), f"Date should be unharmed (Oda CS=0 after garrison fill), got {date_army['spear_levies']}"

    # Garrison retreated into fortress → siege active → province NOT captured.
    province_captured = any(
        p == "Nara" and "controlled_by" in u for p, u in province_updates
    )
    assert (
        not province_captured
    ), "Province should NOT be captured when garrison retreated into fortress (siege active)"


async def test_step65_siege_start_does_not_capture_province():
    """Step 6.5 garrison fill starts a siege but must NOT change province control.

    When the losing side retreats into the fortress (Step 6.5), siege_status is set
    to 'Besieged'. Step 9 must skip the province capture check in this case — the
    garrison still holds the fortress, so province control belongs to the defender
    until the siege resolves.

    Setup: Date 20 spear vs Oda 5 spear, empty level-1 fortress.
    All 5 Oda units fit into the garrison (capacity=8). Date wins (Oda field CS=0).
    Expected: siege starts, province NOT captured.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    date_army = make_army("Date Army 1", "Date", "Nara", units=20)
    oda_army = make_army("Oda Army 1", "Oda", "Nara", units=5)
    fortress = make_fortress("Nara", level=1)
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    province_row["fortress_no_retreat"] = False
    state = make_state(
        armies=[date_army, oda_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    fortress_updates: list[tuple] = []
    province_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    async def fake_update_province(_db, prov_name, **kwargs):
        province_updates.append((prov_name, kwargs))
        province_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            side_effect=fake_update_province,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 20]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [date_army, oda_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    siege_set = any(
        p == "Nara" and u.get("siege_status") == "Besieged" for p, u in fortress_updates
    )
    assert siege_set, "Siege should be set by Step 6.5"

    province_captured = any(
        p == "Nara" and "controlled_by" in u for p, u in province_updates
    )
    assert (
        not province_captured
    ), "Province must NOT be captured when Step 6.5 garrison fill starts a siege"


async def test_capturer_cannot_garrison_fortress_same_cycle():
    """FIX (Yamashiro): a side that captured a fortress earlier in the same battle
    pass cannot retreat into it.

    Assaults and field battles are simultaneous, so an assault can hand control of
    a province to a side before the field battle is evaluated. If that side then
    loses the field battle, Step 6.5 must NOT teleport it into the freshly captured
    fortress — it is routed normally and the field battle is reported.

    Setup: Date 20 spear (winner) vs Oda 5 spear (loser); the province is flagged as
    captured this cycle. Empty level-1 fortress (capacity 8).
    Expected: no garrison fill, no 'Siege begins', a field-battle report is posted,
    and the winner captures the province.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    date_army = make_army("Date Army 1", "Date", "Nara", units=20)
    oda_army = make_army("Oda Army 1", "Oda", "Nara", units=5)
    fortress = make_fortress("Nara", level=1)  # empty, capacity 8
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    province_row["fortress_no_retreat"] = False
    state = make_state(
        armies=[date_army, oda_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
        clan_relations=[],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}
    # Simulate the assault that captured Nara earlier in this same pass.
    cog._provinces_captured_this_cycle = {"Nara"}

    fortress_updates: list[tuple] = []
    province_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    async def fake_update_province(_db, prov_name, **kwargs):
        province_updates.append((prov_name, kwargs))
        province_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            side_effect=fake_update_province,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles._update_rep_notify", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 20]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [date_army, oda_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    assert (
        fortress.get("spear_levies", 0) == 0
    ), f"Garrison must not be filled from a same-cycle capture, got {fortress.get('spear_levies', 0)}"

    siege_set = any(
        p == "Nara" and u.get("siege_status") == "Besieged" for p, u in fortress_updates
    )
    assert not siege_set, "Siege must not start when the same-cycle retreat is blocked"

    posted = [c.args[1] for c in cog._post_to_channel.call_args_list if len(c.args) > 1]
    assert any(
        "Battle at Nara" in str(msg) for msg in posted
    ), f"Field battle report expected, got: {posted}"

    province_captured = any(
        p == "Nara" and u.get("controlled_by") == "Date" for p, u in province_updates
    )
    assert (
        province_captured
    ), "Winner should capture Nara after the simultaneous field battle"


async def test_field_army_with_zero_units_after_casualties_is_deleted():
    """A field army wiped out by battle casualties should be deleted, not retreated with 0 units.

    Province connections are provided so BFS WOULD succeed if run — the only reason
    the army must be deleted is that it has 0 field units remaining.

    Setup:
      Date 20 spear (attacker, CS=20) vs Oda 10 spear (defender, CS=10).
      Fortress level 1, 5 spear already in garrison (available=3).
      Step 6.5: Oda loses. 3 Oda spear go to garrison pre-casualty. Oda field=7.
      Battle: Date deals round(35/100*20)=7 to Oda field 7 → 7 casualties → Oda field=0.
      Step 8: Oda field army has 0 units → must be deleted (not retreated to Kyoto).
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    date_army = make_army("Date Army 1", "Date", "Nara", units=20)
    oda_army = make_army("Oda Army 1", "Oda", "Nara", units=10)
    fortress = make_fortress("Nara", level=1, spear_levies=5)  # available=3
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    province_row["fortress_no_retreat"] = False
    kyoto_row = make_province("Kyoto", owner="Oda", controller="Oda")
    connections = [
        {"province_a": "Nara", "province_b": "Kyoto"},
    ]
    state = make_state(
        armies=[date_army, oda_army],
        provinces=[province_row, kyoto_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
        province_connections=connections,
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    deleted: list[str] = []

    async def fake_delete_army(_db, name):
        deleted.append(name)

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.delete_army",
            side_effect=fake_delete_army,
        ),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 20]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [date_army, oda_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    assert (
        "Oda Army 1" in deleted
    ), "Oda Army 1 should be deleted (0 field units after casualties), not retreated"


# ---------------------------------------------------------------------------
# B2/B4/B5/B6 — Post-battle retreat-to-fortress logic
# ---------------------------------------------------------------------------


async def test_defender_retreats_to_fortress_when_losing_b4():
    """When defending side loses and garrison has capacity, units retreat into fortress instead of BFS.

    Uses equal-CS armies (5 vs 5) so the Step-4 pre-check doesn't fire
    (it only fires when defender_CS < attacker_CS). Defender then loses via
    rigged dice and should fill the empty garrison post-battle.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    # Date (CS=15) > Oda (CS=10), so Step-4 pre-check condition fires.
    # But with 10 defender units > capacity 8, B1 check (all fit) fails → no pre-fill.
    # Open battle: Date rolls 20, Oda rolls 1 → Oda takes 5 casualties (50%) → retreat.
    attacker_army = make_army("Date Army 1", "Date", "Nara", units=15)
    defender_army = make_army("Oda Army 1", "Oda", "Nara", units=10)
    # Empty fortress (has capacity for level 1 = 8 units)
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "",
        "siege_timer": 0,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    province_row["fortress_no_retreat"] = False
    state = make_state(
        armies=[attacker_army, defender_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    fortress_updates: list[tuple] = []
    army_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    async def fake_update_armies_bulk(_db, updates):
        army_updates.extend(updates)
        for name, u in updates:
            for a in state.armies:
                if a.get("army_name") == name:
                    a.update(u)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            side_effect=fake_update_armies_bulk,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 1, 20, 1]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [attacker_army, defender_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    # Some Oda units should have been moved to garrison
    garrison_spear = fortress.get("spear_levies", 0)
    assert garrison_spear > 0, "Some Oda units should have retreated to fortress"


async def test_partial_garrison_fill_b2_post_battle():
    """B2: garrison has partial capacity; units fill remaining spaces post-battle, overflow BFS-retreats."""
    from bot.cogs._resolvers_battles import _resolve_open_battle

    attacker_army = make_army("Date Army 1", "Date", "Nara", units=15)
    defender_army = make_army("Oda Army 1", "Oda", "Nara", units=10)
    # Garrison already has 6 units (level-1 cap = 8 → 2 spaces left)
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "",
        "siege_timer": 0,
        "spear_levies": 6,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    province_row["fortress_no_retreat"] = False
    kyoto = make_province("Kyoto", owner="Oda", controller="Oda")
    province_connections = [
        {
            "province_a": "Nara",
            "province_b": "Kyoto",
            "has_river": False,
            "has_ocean": False,
        }
    ]
    state = make_state(
        armies=[attacker_army, defender_army],
        provinces=[province_row, kyoto],
        province_connections=province_connections,
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    fortress_updates: list[tuple] = []

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_updates.append((prov_name, kwargs))
        fortress.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[20, 1, 20, 1]),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"Oda"}],
            [attacker_army, defender_army],
            fortress,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    # Garrison should have grown beyond the initial 6
    final_spear = fortress.get("spear_levies", 6)
    assert final_spear > 6, f"Garrison should have grown beyond 6, got {final_spear}"


# ---------------------------------------------------------------------------
# Step 6.5 — Pre-casualty garrison fill reduces damage dealt to winner
# ---------------------------------------------------------------------------


async def test_partial_garrison_fill_reduces_winner_casualties():
    """When the losing side partially fills the garrison pre-casualty,
    the winner takes fewer casualties (recalculated at reduced CS).

    Setup (Plains, roll=20, no leaders):
      Oda 20 spear (attacker, CS=20) vs Date 10 spear (defender, CS=10).
      Fortress: 3 units in garrison → available=5.

    Step 6.5: Date loses. 5 spear go to garrison pre-casualty (all that fit).
      Date field: 5 spear. Date CS recalculated = 5.
      Damage from Date→Oda: round(35/100*5) = 2 (was 4).
    Oda final spear = 20 - 2 = 18.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    oda_army = make_army("Oda Army 1", "Oda", "Oshi", units=20)
    date_army = make_army("Date Army 1", "Date", "Oshi", units=10)
    province_row = make_province("Oshi", "Date", "Date", terrain="Plains")
    fortress_row = make_fortress("Oshi", level=1, spear_levies=3)  # available=5

    state = make_state(
        armies=[oda_army, date_army],
        provinces=[province_row],
        fortress_status=[fortress_row],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Oda Army 1": "Kanto"}

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch("random.randint", return_value=20),
        _open_battle_patches(),
    ):
        await _resolve_open_battle(
            cog,
            province="Oshi",
            terrain="Plains",
            sides=[{"Oda"}, {"Date"}],
            province_armies=[oda_army, date_army],
            fortress_row=fortress_row,
            province_row=province_row,
            state=state,
            umpire_channel=None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    assert oda_army["spear_levies"] == 18, (
        f"Oda should have 18 spear (took 2 casualties from Date's reduced CS=5), "
        f"got {oda_army['spear_levies']}"
    )


async def test_overflow_garrison_fill_reduces_winner_casualties_proportionally():
    """When only some of the losing side's units fit in the garrison, the winner's
    casualties are recalculated using the overflow (field-remaining) units' CS only.

    Setup (Plains, roll=20, no leaders):
      Oda 60 spear (attacker, CS=60) vs Date 40 spear (defender, CS=40).
      Fortress: 5 units in garrison → available=3.

    Step 6.5: Date loses. 3 spear go to garrison. Date field: 37.
      Date CS recalculated = 37.
      Damage from Date→Oda: round(35/100*37) = 13 (was 14).
    Oda final spear = 60 - 13 = 47.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    oda_army = make_army("Oda Army 1", "Oda", "Oshi", units=60)
    date_army = make_army("Date Army 1", "Date", "Oshi", units=40)
    province_row = make_province("Oshi", "Date", "Date", terrain="Plains")
    fortress_row = make_fortress("Oshi", level=1, spear_levies=5)  # available=3

    state = make_state(
        armies=[oda_army, date_army],
        provinces=[province_row],
        fortress_status=[fortress_row],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Oda Army 1": "Kanto"}

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch("random.randint", return_value=20),
        patch("bot.cogs._resolvers_battles._bfs_retreat", return_value="Mutsu"),
        _open_battle_patches(),
    ):
        await _resolve_open_battle(
            cog,
            province="Oshi",
            terrain="Plains",
            sides=[{"Oda"}, {"Date"}],
            province_armies=[oda_army, date_army],
            fortress_row=fortress_row,
            province_row=province_row,
            state=state,
            umpire_channel=None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    assert oda_army["spear_levies"] == 47, (
        f"Oda should have 47 spear (took 13 casualties from Date's reduced CS=37), "
        f"got {oda_army['spear_levies']}"
    )


async def test_garrison_fill_respects_garrison_priority_order():
    """Garrison fill uses _GARRISON_PRIORITY (samurai first, spear last).
    When the losing side has mixed units and garrison capacity is limited,
    the highest-priority units go in first.

    Setup (Plains, roll=20, no leaders):
      Oda 4 samurai (attacker, CS=8) vs Date 5 spear (defender, CS=5).
      Fortress: 4 spear in garrison → available=4.

    Step 6.5: Date loses. _GARRISON_PRIORITY puts spear last (no samurai/firearm/etc
    in Date's army). 4 spear go to garrison. Date field: 1 spear.
      Date CS recalculated = 1.
      Damage from Date→Oda: round(35/100*1) = 0.
    Oda takes 0 casualties → stays at 4 samurai.
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    oda_army = {
        "army_name": "Oda Army 1",
        "clan": "Oda",
        "location": "Oshi",
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 4,
        "retreated": False,
    }
    date_army = make_army("Date Army 1", "Date", "Oshi", units=5)
    province_row = make_province("Oshi", "Date", "Date", terrain="Plains")
    fortress_row = make_fortress("Oshi", level=1, spear_levies=4)  # available=4

    state = make_state(
        armies=[oda_army, date_army],
        provinces=[province_row],
        fortress_status=[fortress_row],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Oda Army 1": "Kanto"}

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress_row.update(kwargs)

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch("random.randint", return_value=20),
        _open_battle_patches(),
    ):
        await _resolve_open_battle(
            cog,
            province="Oshi",
            terrain="Plains",
            sides=[{"Oda"}, {"Date"}],
            province_armies=[oda_army, date_army],
            fortress_row=fortress_row,
            province_row=province_row,
            state=state,
            umpire_channel=None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    assert (
        oda_army["samurai"] == 4
    ), f"Oda should take 0 casualties (Date CS=1 → deals 0 damage), got samurai={oda_army['samurai']}"
    assert (
        oda_army["spear_levies"] == 0
    ), f"No phantom spear should be created, got spear={oda_army['spear_levies']}"


# ---------------------------------------------------------------------------
# Pre-battle garrison overflow → field army
# ---------------------------------------------------------------------------


async def test_overfilled_garrison_trimmed_and_excess_becomes_field_army():
    """resolve_battles trims a garrison that exceeds fortress capacity before battle.

    Setup: Oshi (Oda-owned, Oda-controlled), fortress level 1 (capacity 8),
    siege_status='Besieged'. Garrison has 10 spear_levies (2 over cap).
    Date Army 1 is the besieger.

    Expected:
    - update_fortress called with spear_levies=8 (trimmed to cap)
    - create_army called with 2 spear_levies for Oda at Oshi
    - fortress_row in state updated to 8 spear_levies
    """
    from bot.cogs._resolvers_battles import resolve_battles

    oda_besieger = make_army("Date Army 1", "Date", "Oshi", units=5)
    province_row = make_province("Oshi", "Oda", "Oda")
    fortress_row = make_fortress(
        "Oshi", level=1, siege_status="Besieged", siege_timer=2, spear_levies=10
    )

    state = make_state(
        armies=[oda_besieger],
        provinces=[province_row],
        fortress_status=[fortress_row],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()

    update_fortress_calls = []

    async def fake_update_fortress(_db, prov, **kwargs):
        fortress_row.update(kwargs)
        update_fortress_calls.append((prov, kwargs))

    create_army_calls = []

    async def fake_create_army(_db, army_dict):
        # Snapshot the dict at creation time; the production code appends to state.armies itself.
        create_army_calls.append(dict(army_dict))

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.create_army",
            side_effect=fake_create_army,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_army",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.clan_queries.update_clan",
            new=AsyncMock(),
        ),
        patch("random.randint", return_value=5),
    ):
        await resolve_battles(cog, state)

    # Garrison in state should be trimmed to capacity (8)
    assert (
        fortress_row["spear_levies"] == 8
    ), f"Garrison should be trimmed to 8, got {fortress_row['spear_levies']}"

    # A field army should have been created with the 2 excess units
    overflow_armies = [a for a in create_army_calls if a.get("clan") == "Oda"]
    assert (
        len(overflow_armies) == 1
    ), f"Expected 1 overflow field army created for Oda, got {len(overflow_armies)}"
    overflow_army = overflow_armies[0]
    assert (
        overflow_army["spear_levies"] == 2
    ), f"Overflow army should have 2 spear_levies, got {overflow_army['spear_levies']}"
    assert (
        overflow_army["location"] == "Oshi"
    ), f"Overflow army should be in Oshi, got {overflow_army['location']}"


async def test_piety4_garrison_not_trimmed_by_pre_battle_pass():
    """The pre-battle overfilled-garrison trim must respect Piety 4's uncapped garrison.

    Same setup as test_overfilled_garrison_trimmed_and_excess_becomes_field_army,
    except the controlling clan (Oda) has Piety 4. Garrison should NOT be trimmed
    and no overflow field army should be created.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    oda_besieger = make_army("Date Army 1", "Date", "Oshi", units=5)
    province_row = make_province("Oshi", "Oda", "Oda")
    fortress_row = make_fortress(
        "Oshi", level=1, siege_status="Besieged", siege_timer=2, spear_levies=10
    )

    state = make_state(
        armies=[oda_besieger],
        provinces=[province_row],
        fortress_status=[fortress_row],
        province_connections=[],
        diplo_grid=[],
        knowledge=[{"clan": "Oda", "piety": 4}],
    )
    cog = make_cog()

    create_army_calls = []

    async def fake_create_army(_db, army_dict):
        create_army_calls.append(dict(army_dict))

    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.create_army",
            side_effect=fake_create_army,
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_army",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.clan_queries.update_clan",
            new=AsyncMock(),
        ),
        patch("random.randint", return_value=5),
    ):
        await resolve_battles(cog, state)

    assert (
        fortress_row["spear_levies"] == 10
    ), f"Piety 4 garrison should not be trimmed, got {fortress_row['spear_levies']}"
    overflow_armies = [a for a in create_army_calls if a.get("clan") == "Oda"]
    assert (
        overflow_armies == []
    ), f"No overflow army should be created for a Piety 4 clan, got {overflow_armies}"


# ---------------------------------------------------------------------------
# Observer clan logic — mutual ally of all parties sits out
# ---------------------------------------------------------------------------


async def test_observer_clan_sits_out_battle():
    """A clan mutually allied with all sides in a province is excluded from battle.

    Setup: Miyoshi (already in Wasaka) is mutually allied with both Asakura and Saito.
    Asakura and Saito are NOT allied with each other. Miyoshi should sit out;
    Asakura vs Saito battle should proceed with Miyoshi's army untouched.
    """
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._army_previous_locations = {
        "asakura-army": "Kaga",
        "saito-army": "Mino",
    }

    # Miyoshi↔Asakura and Miyoshi↔Saito both mutual; Asakura↔Saito not mutual
    diplo_grid = [
        {"Clan": "Asakura", "Miyoshi": "A"},
        {"Clan": "Miyoshi", "Asakura": "A", "Saito": "A"},
        {"Clan": "Saito", "Miyoshi": "A"},
    ]

    miyoshi_army = make_army("miyoshi-army", "Miyoshi", "Wasaka", units=10)
    asakura_army = make_army("asakura-army", "Asakura", "Wasaka", units=2)
    saito_army = make_army("saito-army", "Saito", "Wasaka", units=20)

    state = make_state(
        armies=[miyoshi_army, asakura_army, saito_army],
        provinces=[make_province("Wasaka", "Asakura", "Asakura")],
        diplo_grid=diplo_grid,
        knowledge=[
            {"clan": "Asakura", "warfare": 0, "piety": 0},
            {"clan": "Saito", "warfare": 0, "piety": 0},
            {"clan": "Miyoshi", "warfare": 0, "piety": 0},
        ],
        fortress_status=[],
    )

    update_calls: list = []

    async def fake_update_armies_bulk(_db, updates):
        update_calls.extend(updates)

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            side_effect=fake_update_armies_bulk,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress", new=AsyncMock()
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_character", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch("random.randint", return_value=5),
    ):
        await resolve_battles(cog, state)

    # Miyoshi army should be completely untouched (10 spear_levies unchanged)
    assert (
        miyoshi_army["spear_levies"] == 10
    ), f"Miyoshi observer army should not take casualties, got {miyoshi_army['spear_levies']}"

    # Asakura (2 units) vs Saito (20 units): Asakura should suffer casualties
    asakura_total = sum(
        asakura_army.get(col, 0)
        for col in (
            "spear_levies",
            "sword_levies",
            "archer_levies",
            "cavalry",
            "firearm_levies",
            "samurai",
        )
    )
    assert (
        asakura_total < 2
    ), f"Asakura should have taken casualties from Saito, got {asakura_total} units remaining"

    # Observer notification should have been posted to Miyoshi orders channel
    all_post_calls = [str(call) for call in cog._post_to_channel.call_args_list]
    observer_notified = any("stand aside" in c for c in all_post_calls)
    assert observer_notified, "Miyoshi should have received an observer notification"


async def test_no_battle_when_all_clans_are_observers():
    """When all clans in a province are mutually allied with each other, no battle occurs."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._army_previous_locations = {"a-army": "Kaga", "b-army": "Mino"}

    # Full three-way mutual alliance
    diplo_grid = [
        {"Clan": "Alpha", "Beta": "A", "Gamma": "A"},
        {"Clan": "Beta", "Alpha": "A", "Gamma": "A"},
        {"Clan": "Gamma", "Alpha": "A", "Beta": "A"},
    ]

    alpha_army = make_army("a-army", "Alpha", "Center", units=5)
    beta_army = make_army("b-army", "Beta", "Center", units=5)
    gamma_army = make_army("c-army", "Gamma", "Center", units=5)

    state = make_state(
        armies=[alpha_army, beta_army, gamma_army],
        provinces=[make_province("Center", "Alpha", "Alpha")],
        diplo_grid=diplo_grid,
        knowledge=[
            {"clan": "Alpha", "warfare": 0, "piety": 0},
            {"clan": "Beta", "warfare": 0, "piety": 0},
            {"clan": "Gamma", "warfare": 0, "piety": 0},
        ],
        fortress_status=[],
    )

    with _open_battle_patches():
        await resolve_battles(cog, state)

    # No casualties to any army — no battle happened
    for army in (alpha_army, beta_army, gamma_army):
        total = sum(
            army.get(col, 0)
            for col in (
                "spear_levies",
                "sword_levies",
                "archer_levies",
                "cavalry",
                "firearm_levies",
                "samurai",
            )
        )
        assert (
            total == 5
        ), f"{army['army_name']} should have 5 units (no battle), got {total}"


def test_group_battle_sides_does_not_bridge_hostile_blocs():
    """A clan allied to both belligerents must not merge the two hostile blocs
    into one cooperating side — that would silently suppress the battle.

    Alpha/Bravo are allied; Alpha and Charlie are hostile; Delta is allied to
    both Alpha and Charlie (a bridge) but NOT to Bravo. The old transitive
    flood collapsed all four clans into a single side. The partition must
    instead produce at least two sides, and no side may contain two clans that
    do not cooperate (the friendly-fire guard)."""
    from bot.cogs._resolvers_battles import _group_battle_sides

    diplo_grid = [
        {"Clan": "Alpha", "Bravo": "A", "Delta": "A"},
        {"Clan": "Bravo", "Alpha": "A"},
        {"Clan": "Charlie", "Delta": "A"},
        {"Clan": "Delta", "Alpha": "A", "Charlie": "A"},
    ]
    sides = _group_battle_sides({"Alpha", "Bravo", "Charlie", "Delta"}, "", diplo_grid)

    assert len(sides) >= 2, f"hostile blocs were merged into one side: {sides}"

    rows = {r["Clan"]: r for r in diplo_grid}
    for side in sides:
        members = sorted(side)
        for i, a in enumerate(members):
            for b in members[i + 1 :]:
                assert rows[a].get(b) and rows[b].get(
                    a
                ), f"{a} and {b} are hostile but were placed on the same side"


def _rel(a, b, turn, state="allied"):
    return {"clan_a": a, "clan_b": b, "state": state, "established_turn": turn}


def test_group_battle_sides_prefers_older_alliance_over_alphabetical():
    """Saito/Satake allied long ago; Satake/Miyoshi allied recently; Saito and
    Miyoshi hostile. Satake must side with its older ally Saito, even though
    "Miyoshi" sorts first alphabetically."""
    from bot.cogs._resolvers_battles import _group_battle_sides

    diplo_grid = [
        {"Clan": "Miyoshi", "Satake": "A"},
        {"Clan": "Saito", "Satake": "A"},
        {"Clan": "Satake", "Miyoshi": "A", "Saito": "A"},
    ]
    relations = [_rel("Saito", "Satake", 54), _rel("Miyoshi", "Satake", 70)]
    sides = _group_battle_sides(
        {"Miyoshi", "Saito", "Satake"}, "", diplo_grid, relations
    )

    assert {"Saito", "Satake"} in sides
    assert {"Miyoshi"} in sides


def test_group_battle_sides_seed_tie_broken_by_older_alliance():
    """Miyoshi/Yamana allied at turn 0; Miyoshi/Satake at turn 70; Satake and
    Yamana hostile. Miyoshi seeds the side and must keep its older ally Yamana
    rather than the alphabetically-first Satake."""
    from bot.cogs._resolvers_battles import _group_battle_sides

    diplo_grid = [
        {"Clan": "Miyoshi", "Satake": "A", "Yamana": "A"},
        {"Clan": "Satake", "Miyoshi": "A"},
        {"Clan": "Yamana", "Miyoshi": "A"},
    ]
    relations = [_rel("Miyoshi", "Yamana", 0), _rel("Miyoshi", "Satake", 70)]
    sides = _group_battle_sides(
        {"Miyoshi", "Satake", "Yamana"}, "", diplo_grid, relations
    )

    assert {"Miyoshi", "Yamana"} in sides
    assert {"Satake"} in sides


def test_group_battle_sides_equal_degree_seed_uses_oldest_bond():
    """Four clans in an alliance ring (A-B, B-C, C-D, D-A), all degree 2. The
    oldest bond (B-C) must be formed first, giving {B, C} vs {A, D} — the
    alphabetical rule would have produced {A, B} vs {C, D}."""
    from bot.cogs._resolvers_battles import _group_battle_sides

    diplo_grid = [
        {"Clan": "A", "B": "A", "D": "A"},
        {"Clan": "B", "A": "A", "C": "A"},
        {"Clan": "C", "B": "A", "D": "A"},
        {"Clan": "D", "C": "A", "A": "A"},
    ]
    relations = [
        _rel("B", "C", 5),
        _rel("A", "B", 30),
        _rel("C", "D", 40),
        _rel("A", "D", 50),
    ]
    sides = _group_battle_sides({"A", "B", "C", "D"}, "", diplo_grid, relations)

    assert {"B", "C"} in sides
    assert {"A", "D"} in sides


def test_group_battle_sides_seven_clan_omi_scenario():
    """Live-relations regression: the five-clan bloc plus a new Satake–Miyoshi
    alliance still yields bloc vs Miyoshi+Yamana."""
    from bot.cogs._resolvers_battles import _group_battle_sides

    bloc = ["Hojo", "Imagawa", "Nanbu", "Saito", "Satake"]
    relations = [_rel(a, b, 54) for i, a in enumerate(bloc) for b in bloc[i + 1 :]]
    relations += [_rel("Miyoshi", "Yamana", 0), _rel("Miyoshi", "Satake", 70)]
    grid: dict[str, dict] = {}
    for r in relations:
        grid.setdefault(r["clan_a"], {"Clan": r["clan_a"]})[r["clan_b"]] = "A"
        grid.setdefault(r["clan_b"], {"Clan": r["clan_b"]})[r["clan_a"]] = "A"
    sides = _group_battle_sides(
        set(bloc) | {"Miyoshi", "Yamana"}, "", list(grid.values()), relations
    )

    assert set(bloc) in sides
    assert {"Miyoshi", "Yamana"} in sides


async def test_bridge_ally_no_longer_suppresses_battle():
    """Integration guard: the Yamashiro failure mode. A bridge clan allied to
    both hostile blocs must not stop the field battle from firing.

    Alpha (10) + Bravo (10) allied; Charlie (10) hostile to Alpha; Delta (10)
    allied to Alpha and Charlie but not Bravo. The old transitive grouping saw
    a single side and quietly skipped the battle (no casualties)."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._army_previous_locations = {
        "alpha-army": "Kaga",
        "bravo-army": "Mino",
        "charlie-army": "Omi",
        "delta-army": "Ise",
    }

    diplo_grid = [
        {"Clan": "Alpha", "Bravo": "A", "Delta": "A"},
        {"Clan": "Bravo", "Alpha": "A"},
        {"Clan": "Charlie", "Delta": "A"},
        {"Clan": "Delta", "Alpha": "A", "Charlie": "A"},
    ]

    alpha = make_army("alpha-army", "Alpha", "Center", units=10)
    bravo = make_army("bravo-army", "Bravo", "Center", units=10)
    charlie = make_army("charlie-army", "Charlie", "Center", units=10)
    delta = make_army("delta-army", "Delta", "Center", units=10)

    state = make_state(
        armies=[alpha, bravo, charlie, delta],
        provinces=[make_province("Center", "Alpha", "Alpha")],
        diplo_grid=diplo_grid,
        knowledge=[
            {"clan": "Alpha", "warfare": 0, "piety": 0},
            {"clan": "Bravo", "warfare": 0, "piety": 0},
            {"clan": "Charlie", "warfare": 0, "piety": 0},
            {"clan": "Delta", "warfare": 0, "piety": 0},
        ],
        fortress_status=[],
    )

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress", new=AsyncMock()
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_character", new=AsyncMock()
        ),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch("random.randint", return_value=5),
    ):
        await resolve_battles(cog, state)

    units_before = 40
    units_after = sum(
        army.get(col, 0)
        for army in (alpha, bravo, charlie, delta)
        for col in (
            "spear_levies",
            "sword_levies",
            "archer_levies",
            "cavalry",
            "firearm_levies",
            "samurai",
        )
    )
    assert units_after < units_before, (
        "no casualties — the bridge ally suppressed the battle "
        f"(units before={units_before}, after={units_after})"
    )


# ---------------------------------------------------------------------------
# _side_river_mod — majority-based river crossing penalty
# ---------------------------------------------------------------------------


def _conn(
    a: str, b: str, *, has_river: bool = False, has_crossing: bool = False
) -> dict:
    return {
        "province_a": a,
        "province_b": b,
        "has_river": has_river,
        "has_crossing": has_crossing,
    }


def _army_with_units(name: str, clan: str, location: str, units: int) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "spear_levies": units,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "retreated": False,
    }


class TestSideRiverMod:
    """Tests for _side_river_mod — majority troop rule for river crossing penalty."""

    def test_no_armies_moved_returns_zero(self):
        from bot.cogs._resolvers_battles import _side_river_mod

        armies = [_army_with_units("A", "Oda", "Kyoto", 100)]
        result = _side_river_mod(armies, "Kyoto", {}, [])
        assert result == 0

    def test_all_armies_crossed_river_returns_penalty(self):
        from bot.cogs._resolvers_battles import _side_river_mod

        armies = [_army_with_units("A", "Oda", "Kyoto", 100)]
        prev = {"A": "Osaka"}
        connections = [_conn("Osaka", "Kyoto", has_river=True)]
        result = _side_river_mod(armies, "Kyoto", prev, connections)
        assert result == -10

    def test_all_armies_crossed_ocean_returns_ocean_penalty(self):
        from bot.cogs._resolvers_battles import _side_river_mod

        armies = [_army_with_units("A", "Oda", "Kyoto", 100)]
        prev = {"A": "Osaka"}
        connections = [_conn("Osaka", "Kyoto", has_crossing=True)]
        result = _side_river_mod(armies, "Kyoto", prev, connections)
        assert result == -15

    def test_minority_crossed_river_returns_zero(self):
        """40 troops crossed river, 100 did not — minority, no penalty."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 40)  # crossed river
        army_b = _army_with_units("B", "Oda", "Kyoto", 100)  # already there
        connections = [_conn("Osaka", "Kyoto", has_river=True)]
        prev = {"A": "Osaka"}  # B has no entry → did not cross
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == 0

    def test_majority_crossed_river_returns_penalty(self):
        """60 troops crossed river, 40 did not — majority, apply -10."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 60)  # crossed
        army_b = _army_with_units("B", "Oda", "Kyoto", 40)  # already there
        connections = [_conn("Osaka", "Kyoto", has_river=True)]
        prev = {"A": "Osaka"}
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == -10

    def test_exactly_half_crossed_returns_zero(self):
        """Exactly 50%: not a majority — no penalty."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 50)
        army_b = _army_with_units("B", "Oda", "Kyoto", 50)
        connections = [_conn("Osaka", "Kyoto", has_river=True)]
        prev = {"A": "Osaka"}
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == 0

    def test_multiple_armies_different_routes_majority_river(self):
        """100 troops crossed river, 60 crossed ocean, 0 no crossing.
        Crossing troops = 160 > 80 (total/2). River majority among crossing → -10."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 100)  # from river province
        army_b = _army_with_units("B", "Oda", "Kyoto", 60)  # from ocean province
        connections = [
            _conn("RiverLand", "Kyoto", has_river=True),
            _conn("OceanPort", "Kyoto", has_crossing=True),
        ]
        prev = {"A": "RiverLand", "B": "OceanPort"}
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == -10

    def test_multiple_armies_different_routes_majority_ocean(self):
        """60 troops crossed river, 100 crossed ocean, 0 no crossing.
        Crossing majority crossed ocean → -15."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 60)  # river
        army_b = _army_with_units("B", "Oda", "Kyoto", 100)  # ocean
        connections = [
            _conn("RiverLand", "Kyoto", has_river=True),
            _conn("OceanPort", "Kyoto", has_crossing=True),
        ]
        prev = {"A": "RiverLand", "B": "OceanPort"}
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == -15

    def test_army_moved_no_crossing_and_minority_crossed_returns_zero(self):
        """Army A (100) moved with no crossing, Army B (40) crossed river. Minority crossed."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 100)  # moved, no crossing
        army_b = _army_with_units("B", "Oda", "Kyoto", 40)  # crossed river
        connections = [
            _conn("Plains", "Kyoto"),  # no river
            _conn("Osaka", "Kyoto", has_river=True),
        ]
        prev = {"A": "Plains", "B": "Osaka"}
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == 0

    def test_zero_unit_armies_excluded_from_count(self):
        """Armies with 0 troops do not affect the majority calculation."""
        from bot.cogs._resolvers_battles import _side_river_mod

        army_a = _army_with_units("A", "Oda", "Kyoto", 0)  # 0 units — crossed
        army_b = _army_with_units("B", "Oda", "Kyoto", 100)  # 100 units — no crossing
        connections = [_conn("Osaka", "Kyoto", has_river=True)]
        prev = {"A": "Osaka"}
        result = _side_river_mod([army_a, army_b], "Kyoto", prev, connections)
        assert result == 0


# ---------------------------------------------------------------------------
# Firearm capture channel message
# ---------------------------------------------------------------------------


async def test_gun_capture_message_when_npc_fully_wiped_in_casualties():
    """Firearms from an NPC army completely wiped out during the casualty step are
    captured and reported in the winning clan's orders channel message.

    This tests the edge case where all NPC units are killed in step 7 (unit count
    reaches 0), which formerly hit an early-exit path that skipped the NPC firearm
    spoils logic entirely.

    Setup: Date Army 1 (20 spear) vs NPC Army 1 (3 firearm_levies only) in Plains.
    Date moved in (attacker). Rigged rolls: Date=10, NPC=1.
      Date deals: round(25/100 * 20) = 5 → all 3 NPC units killed (capped at 3).
    NPC is fully wiped in casualties → firearm spoils must still reach the winner.
    Expected: date_orders channel receives a message containing "capturing 3 firearms".
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    date_army = {
        "army_name": "Date Army 1",
        "clan": "Date",
        "location": "Nara",
        "spear_levies": 20,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "leader_id": "",
        "retreated": False,
        "siege_weapons": 0,
    }
    npc_army = {
        "army_name": "NPC Army 1",
        "clan": "NPC",
        "location": "Nara",
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 3,
        "samurai": 0,
        "leader_id": "",
        "retreated": False,
        "siege_weapons": 0,
    }
    province_row = make_province("Nara", owner="NPC", controller="NPC")
    state = make_state(
        armies=[date_army, npc_army],
        provinces=[province_row],
        clans=[{"clan_name": "Date", "gun_stockpile": 0}],
        knowledge=[{"clan": "Date", "learning": 5}],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    date_orders_channel = object()
    cog._get_named_channel.side_effect = lambda name: (
        date_orders_channel if name == "date_orders" else None
    )

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[10, 1]),
        patch(
            "bot.cogs._resolvers_battles.random.gauss",
            side_effect=lambda mu, sigma: mu,
        ),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"NPC"}],
            [date_army, npc_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    posted_to_date_orders = [
        msg
        for ch, msg in (call.args for call in cog._post_to_channel.call_args_list)
        if ch is date_orders_channel
    ]
    # 3 guns available, Date learning=5 → mean=0.15*5*3=2.25 → round(2.25)=2
    assert any(
        "capturing 2 firearms" in msg for msg in posted_to_date_orders
    ), f"Expected 'capturing 2 firearms' on date_orders. Messages: {posted_to_date_orders}"


async def test_gun_capture_message_appears_in_orders_channel():
    """When the winning clan captures firearms from a routed NPC army, a message
    containing the captured count is posted to that clan's orders channel.

    Setup: Date Army 1 (20 spear) vs NPC Army 1 (4 spear + 3 firearm = 7 units) in Plains.
    Date moved in (attacker), NPC defends. Rigged rolls: Date=10, NPC=1.
      Date deals: round(25/100 * 20) = 5 casualties on NPC (7 total → 2 survive).
      NPC deals: round(16/100 * 14) = 2 casualties on Date.
    NPC side takes 5/7 = 71% casualties → rout → deleted as NPC. All 3 original
    firearms (2 casualties + 1 surviving) become spoils.
    Expected: cog._post_to_channel called on date_orders channel with text containing
    "capturing 2 firearms" (Date learning=5, mean=0.15*5*3=2.25 → round=2).
    """
    from bot.cogs._resolvers_battles import _resolve_open_battle

    date_army = {
        "army_name": "Date Army 1",
        "clan": "Date",
        "location": "Nara",
        "spear_levies": 20,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "leader_id": "",
        "retreated": False,
        "siege_weapons": 0,
    }
    npc_army = {
        "army_name": "NPC Army 1",
        "clan": "NPC",
        "location": "Nara",
        "spear_levies": 4,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 3,
        "samurai": 0,
        "leader_id": "",
        "retreated": False,
        "siege_weapons": 0,
    }
    province_row = make_province("Nara", owner="NPC", controller="NPC")
    state = make_state(
        armies=[date_army, npc_army],
        provinces=[province_row],
        clans=[{"clan_name": "Date", "gun_stockpile": 0}],
        knowledge=[{"clan": "Date", "learning": 5}],
        province_connections=[],
        diplo_grid=[],
    )
    cog = make_cog()
    cog._army_previous_locations = {"Date Army 1": "Kyoto"}

    date_orders_channel = object()
    cog._get_named_channel.side_effect = lambda name: (
        date_orders_channel if name == "date_orders" else None
    )

    with (
        patch(
            "bot.cogs._resolvers_battles.army_queries.update_armies_bulk",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.army_queries.delete_army", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_province",
            new=AsyncMock(),
        ),
        patch("bot.cogs._resolvers_battles.clan_queries.update_clan", new=AsyncMock()),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_characters_bulk",
            new=AsyncMock(),
        ),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ),
        patch("bot.cogs._resolvers_battles.random.randint", side_effect=[10, 1]),
        patch(
            "bot.cogs._resolvers_battles.random.gauss",
            side_effect=lambda mu, sigma: mu,
        ),
    ):
        await _resolve_open_battle(
            cog,
            "Nara",
            "Plains",
            [{"Date"}, {"NPC"}],
            [date_army, npc_army],
            None,
            province_row,
            state,
            None,
            previously_retreated=set(),
            disbanded_this_turn=set(),
        )

    posted_to_date_orders = [
        msg
        for ch, msg in (call.args for call in cog._post_to_channel.call_args_list)
        if ch is date_orders_channel
    ]
    # 3 guns available, Date learning=5 → mean=0.15*5*3=2.25 → round(2.25)=2
    assert any(
        "capturing 2 firearms" in msg for msg in posted_to_date_orders
    ), f"Expected a message with 'capturing 2 firearms' on date_orders channel. Messages: {posted_to_date_orders}"


async def test_uncontested_occupation_applies_minus5_rep_when_no_war_declared():
    """Province capture without war declaration costs captor -5 rep."""
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    state = make_state(
        armies=[make_army("Oda-1", "Oda", "Kyoto", units=5)],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20},
            {"clan_name": "Tokugawa", "reputation_score": 30},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[],
    )
    province_row = make_province("Kyoto", "Tokugawa", "Tokugawa")
    province_row["tax_stockpile_current"] = 0

    update_rep = AsyncMock()
    update_prov = AsyncMock()
    with patch("bot.services.queries.clans.update_clan_reputation", update_rep):
        with patch("bot.services.queries.provinces.update_province", update_prov):
            await _handle_uncontested_occupation(
                cog,
                "Kyoto",
                province_row,
                [make_army("Oda-1", "Oda", "Kyoto", units=5)],
                {"Oda"},
                state,
                None,
            )

    update_rep.assert_awaited_once_with(cog.bot.db, "Oda", delta=-5)


async def test_uncontested_occupation_no_rep_penalty_when_at_war():
    """Province capture with active war declaration does not apply -5 rep."""
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    state = make_state(
        armies=[make_army("Oda-1", "Oda", "Kyoto", units=5)],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20},
            {"clan_name": "Tokugawa", "reputation_score": 30},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
    )
    province_row = make_province("Kyoto", "Tokugawa", "Tokugawa")
    province_row["tax_stockpile_current"] = 0

    update_rep = AsyncMock()
    update_prov = AsyncMock()
    with patch("bot.services.queries.clans.update_clan_reputation", update_rep):
        with patch("bot.services.queries.provinces.update_province", update_prov):
            await _handle_uncontested_occupation(
                cog,
                "Kyoto",
                province_row,
                [make_army("Oda-1", "Oda", "Kyoto", units=5)],
                {"Oda"},
                state,
                None,
            )

    update_rep.assert_not_awaited()


async def test_uncontested_occupation_increments_pending_war_rep_count():
    """Capturing a province from a clan you're at war with (declared this turn)
    increments the pending war-declaration rep counter instead of a flat -5."""
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    cog._war_declared_pending_rep = {
        ("Oda", "Tokugawa"): {"rate": -10, "count": 0},
    }
    state = make_state(
        armies=[make_army("Oda-1", "Oda", "Kyoto", units=5)],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20},
            {"clan_name": "Tokugawa", "reputation_score": 30},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
    )
    province_row = make_province("Kyoto", "Tokugawa", "Tokugawa")
    province_row["tax_stockpile_current"] = 0

    update_rep = AsyncMock()
    update_prov = AsyncMock()
    with patch("bot.services.queries.clans.update_clan_reputation", update_rep):
        with patch("bot.services.queries.provinces.update_province", update_prov):
            await _handle_uncontested_occupation(
                cog,
                "Kyoto",
                province_row,
                [make_army("Oda-1", "Oda", "Kyoto", units=5)],
                {"Oda"},
                state,
                None,
            )

    update_rep.assert_not_awaited()
    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")]["count"] == 1


async def test_undeclared_war_battle_applies_minus5_to_attacker():
    """Attacker in a battle with no war declaration gets -5 rep."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._army_previous_locations = {}

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20, "last_war_declared_turn": 0},
            {
                "clan_name": "Tokugawa",
                "reputation_score": 20,
                "last_war_declared_turn": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[],
        province_connections=[],
        current_turn=5,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    undeclared_penalties = [(c, d) for c, d in rep_calls if d == -5]
    assert any(
        c == "Oda" for c, d in undeclared_penalties
    ), f"Expected Oda to get -5 undeclared war penalty; got {rep_calls}"


async def test_declared_war_battle_no_undeclared_penalty():
    """Battle with active war declaration does not trigger undeclared war penalty."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._army_previous_locations = {}

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20, "last_war_declared_turn": 0},
            {
                "clan_name": "Tokugawa",
                "reputation_score": 20,
                "last_war_declared_turn": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
        province_connections=[],
        current_turn=5,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    undeclared_penalties = [(c, d) for c, d in rep_calls if d == -5]
    assert (
        not undeclared_penalties
    ), f"Expected no -5 undeclared war penalty when at war; got {rep_calls}"


async def test_declared_war_battle_increments_pending_war_rep_count():
    """A battle between two clans that are at war (declared this turn) increments
    the pending war-declaration rep counter instead of applying the flat -5."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._army_previous_locations = {}
    cog._war_declared_pending_rep = {
        ("Oda", "Tokugawa"): {"rate": -5, "count": 0},
    }

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20, "last_war_declared_turn": 5},
            {
                "clan_name": "Tokugawa",
                "reputation_score": 20,
                "last_war_declared_turn": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
        province_connections=[],
        current_turn=5,
    )

    with patch("bot.services.queries.clans.update_clan_reputation", AsyncMock()):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")]["count"] == 1


async def test_capture_from_war_declarer_does_not_count_against_declarer():
    """Losing a province to the clan you declared war on adds nothing to your
    war-declaration penalty."""
    from bot.cogs._resolvers_battles import _apply_capture_reputation

    cog = make_cog()
    cog._war_declared_pending_rep = {
        ("Tokugawa", "Oda"): {"rate": -10, "count": 0},
    }
    state = make_state(
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
    )

    await _apply_capture_reputation(cog, state, "Kyoto", "Oda", "Tokugawa", 0)

    assert cog._war_declared_pending_rep[("Tokugawa", "Oda")]["count"] == 0


async def test_attacked_war_declarer_pays_nothing_but_attacker_pays_flat():
    """Tokugawa declares war on Oda and Oda attacks the same turn: Tokugawa's
    declaration costs nothing, and Oda pays only the undeclared-attack rate."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._army_previous_locations = {"Oda-1": "Omi"}
    cog._war_declared_pending_rep = {
        ("Tokugawa", "Oda"): {"rate": -10, "count": 0},
    }

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 90},
            {"clan_name": "Tokugawa", "reputation_score": 40},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[
            {
                "clan_a": "Oda",
                "clan_b": "Tokugawa",
                "state": "at_war",
                "established_turn": 5,
                "declared_by": "Tokugawa",
            }
        ],
        province_connections=[],
        current_turn=5,
        current_year=1560,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    assert cog._war_declared_pending_rep[("Tokugawa", "Oda")]["count"] == 0
    assert not [c for c in rep_calls if c[0] == "Tokugawa"], rep_calls
    assert [d for c, d in rep_calls if c == "Oda"] == [-5], rep_calls


async def test_mutual_declaration_keeps_full_surprise_penalty():
    """Tokugawa declared first, but Oda declared too: Oda's attack still costs the
    full surprise-attack penalty."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._mutual_war_declarers = {("Oda", "Tokugawa")}
    cog._army_previous_locations = {"Oda-1": "Omi"}
    cog._war_declared_pending_rep = {
        ("Tokugawa", "Oda"): {"rate": -10, "count": 0},
    }

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 90},
            {"clan_name": "Tokugawa", "reputation_score": 40},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[
            {
                "clan_a": "Oda",
                "clan_b": "Tokugawa",
                "state": "at_war",
                "established_turn": 5,
                "declared_by": "Tokugawa",
            }
        ],
        province_connections=[],
        current_turn=5,
        current_year=1560,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    assert cog._war_declared_pending_rep[("Tokugawa", "Oda")]["count"] == 0
    assert not [c for c in rep_calls if c[0] == "Tokugawa"], rep_calls
    assert [d for c, d in rep_calls if c == "Oda"] == [-25], rep_calls


async def test_surprise_attack_exempt_when_opportunity_exercised():
    """Attacker just declared war (same turn) but did so via an exercised war
    opportunity — surprise-attack penalty must not apply."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._undeclared_war_applied = set()
    cog._opportunity_exempt_pairs = {("Oda", "Tokugawa")}
    cog._army_previous_locations = {}

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 90, "last_war_declared_turn": 5},
            {
                "clan_name": "Tokugawa",
                "reputation_score": 90,
                "last_war_declared_turn": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
        province_connections=[],
        current_turn=5,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    surprise_penalties = [(c, d) for c, d in rep_calls if d in (-35, -25, -15)]
    assert (
        not surprise_penalties
    ), f"Expected no surprise-attack penalty; got {rep_calls}"


async def test_surprise_attack_applies_without_opportunity_exemption():
    """Same setup as above but without the exemption — surprise-attack penalty fires
    as a control, confirming the exemption (not some other factor) is what's tested."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._undeclared_war_applied = set()
    cog._opportunity_exempt_pairs = set()
    cog._army_previous_locations = {}

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 90, "last_war_declared_turn": 5},
            {
                "clan_name": "Tokugawa",
                "reputation_score": 90,
                "last_war_declared_turn": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[
            {
                "clan_a": "Oda",
                "clan_b": "Tokugawa",
                "state": "at_war",
                "established_turn": 5,
            }
        ],
        province_connections=[],
        current_turn=5,
        current_year=1560,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    surprise_penalties = [(c, d) for c, d in rep_calls if d == -35]
    assert any(
        c == "Oda" for c, d in surprise_penalties
    ), f"Expected Oda to get -35 surprise-attack penalty; got {rep_calls}"


async def test_surprise_attack_not_applied_for_preexisting_war():
    """Attacker's clan-wide last_war_declared_turn happens to equal the current
    season-turn (e.g. from declaring war on a different clan this turn, or from
    turn-number aliasing across years), but the war against THIS defender is old.
    No surprise-attack penalty should fire — regression test for a bug where the
    check used the clan-wide flag instead of the pair-specific war established_turn."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._undeclared_war_applied = set()
    cog._opportunity_exempt_pairs = set()
    cog._army_previous_locations = {}

    state = make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=10),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=5),
        ],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            # Clan-wide flag matches current_turn even though the war with
            # Tokugawa specifically was declared many turns ago.
            {"clan_name": "Oda", "reputation_score": 90, "last_war_declared_turn": 5},
            {
                "clan_name": "Tokugawa",
                "reputation_score": 90,
                "last_war_declared_turn": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[
            {
                "clan_a": "Oda",
                "clan_b": "Tokugawa",
                "state": "at_war",
                "established_turn": 1,
            }
        ],
        province_connections=[],
        current_turn=5,
        current_year=1560,
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()):
                await resolve_battles(cog, state)

    surprise_penalties = [(c, d) for c, d in rep_calls if d in (-35, -25, -15)]
    assert (
        not surprise_penalties
    ), f"Expected no surprise-attack penalty for pre-existing war; got {rep_calls}"


# ---------------------------------------------------------------------------
# _update_rep_notify integration — battles module
# ---------------------------------------------------------------------------


async def test_uncontested_capture_without_war_calls_update_rep_notify():
    """Capturing without a war declaration calls _update_rep_notify with delta=-5."""
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    state = make_state(
        armies=[make_army("Oda-1", "Oda", "Kyoto", units=5)],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20},
            {"clan_name": "Tokugawa", "reputation_score": 30},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[],
    )
    province_row = make_province("Kyoto", "Tokugawa", "Tokugawa")
    province_row["tax_stockpile_current"] = 0

    with patch(
        "bot.cogs._resolvers_battles._update_rep_notify", new_callable=AsyncMock
    ) as mock_notify:
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            await _handle_uncontested_occupation(
                cog,
                "Kyoto",
                province_row,
                [make_army("Oda-1", "Oda", "Kyoto", units=5)],
                {"Oda"},
                state,
                None,
            )

    mock_notify.assert_awaited_once()
    call_args = mock_notify.call_args
    assert call_args.args[1] == "Oda"
    assert call_args.args[2] == -5
    assert call_args.kwargs.get("state") is state


async def test_ally_rep_bonus_patch_path_is_accessible():
    """_update_rep_notify is patchable at the battles module level."""
    with patch(
        "bot.cogs._resolvers_battles._update_rep_notify", new_callable=AsyncMock
    ) as mock_notify:
        pass
    # Reaching here confirms the patch path resolves without ImportError
    assert mock_notify is not None


async def test_resolve_battles_applies_proportional_war_declaration_penalty():
    """3 battle instances against a 'respected' declared-war target apply
    -5 x 3 = -15 total, once, at the end of resolve_battles."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._army_previous_locations = {}
    cog._war_declared_pending_rep = {
        ("Oda", "Tokugawa"): {"rate": -5, "count": 3},
    }

    state = make_state(
        armies=[],
        provinces=[],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20},
            {"clan_name": "Tokugawa", "reputation_score": 50},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
        province_connections=[],
        fortress_status=[],
    )

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        await resolve_battles(cog, state)

    assert ("Oda", -15) in rep_calls


async def test_resolve_battles_skips_zero_count_pending_war_penalty():
    """A declared-war pair with zero battle/capture instances that turn gets
    no reputation change at all."""
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._army_previous_locations = {}
    cog._war_declared_pending_rep = {
        ("Oda", "Tokugawa"): {"rate": -10, "count": 0},
    }

    state = make_state(
        armies=[],
        provinces=[],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20},
            {"clan_name": "Tokugawa", "reputation_score": 85},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
        province_connections=[],
        fortress_status=[],
    )

    update_rep = AsyncMock()
    with patch("bot.services.queries.clans.update_clan_reputation", update_rep):
        await resolve_battles(cog, state)

    update_rep.assert_not_awaited()


def test_are_cooperating_mutual_allies_true():
    from bot.cogs._resolvers_battles import _are_cooperating

    grid = [
        {"Clan": "Oda", "Tokugawa": "A"},
        {"Clan": "Tokugawa", "Oda": "A"},
    ]
    assert _are_cooperating("Oda", "Tokugawa", grid) is True


def test_are_cooperating_no_relation_is_hostile():
    from bot.cogs._resolvers_battles import _are_cooperating

    assert _are_cooperating("Oda", "Tokugawa", []) is False


# ---------------------------------------------------------------------------
# _plan_retreat_recovery — reinforcements are a finite pool, spent once
# ---------------------------------------------------------------------------


def _retreat_army(name, units, added=0, clan="Oda", loc="Owari", retreated=True):
    return {
        "army_name": name,
        "clan": clan,
        "location": loc,
        "spear_levies": units,
        "retreated": retreated,
        "_retreat_reinforcements": added,
    }


_ODA_TAKEDA_ALLIED = [
    {"Clan": "Oda", "Takeda": True},
    {"Clan": "Takeda", "Oda": True},
]


def test_retreat_recovery_single_army_needs_30_percent():
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    # 20 pre-reinforcement units need 6; 5 is not enough.
    assert _plan_retreat_recovery([_retreat_army("A", 25, added=5)], []) == []
    assert _plan_retreat_recovery([_retreat_army("A", 26, added=6)], []) == ["A"]


def test_retreat_recovery_retreated_armies_do_not_support_each_other():
    """Two retreated 10-stacks, no reinforcements — neither recovers."""
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    armies = [_retreat_army("A", 10), _retreat_army("B", 10)]
    assert _plan_retreat_recovery(armies, []) == []


def test_retreat_recovery_split_reinforcements_not_double_counted():
    """Reported bug: 5 reinforcements into one of two 10-stacks cleared both.

    A needs 3, gets 5 → recovers with 2 surplus. B needs 3, only 2 available.
    """
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    armies = [_retreat_army("A", 15, added=5), _retreat_army("B", 10)]
    assert _plan_retreat_recovery(armies, []) == ["A"]


def test_retreat_recovery_surplus_covers_ally():
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    # A: pre 10, needs 3, gets 6 → surplus 3 covers Takeda B's need of 3.
    armies = [
        _retreat_army("A", 16, added=6),
        _retreat_army("B", 10, clan="Takeda"),
    ]
    assert sorted(_plan_retreat_recovery(armies, _ODA_TAKEDA_ALLIED)) == ["A", "B"]


def test_retreat_recovery_surplus_not_shared_with_non_ally():
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    armies = [
        _retreat_army("A", 16, added=6),
        _retreat_army("B", 10, clan="Takeda"),
    ]
    assert _plan_retreat_recovery(armies, []) == ["A"]


def test_retreat_recovery_surplus_only_in_same_province():
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    armies = [
        _retreat_army("A", 16, added=6),
        _retreat_army("B", 10, loc="Mino"),
    ]
    assert _plan_retreat_recovery(armies, []) == ["A"]


def test_retreat_recovery_fresh_army_support_is_consumed():
    """A non-retreated 5-stack can cover one 10-stack's need of 3, not two."""
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    armies = [
        _retreat_army("A", 10),
        _retreat_army("B", 10),
        _retreat_army("Fresh", 5, retreated=False),
    ]
    assert _plan_retreat_recovery(armies, []) == ["A"]

    armies.append(_retreat_army("Fresh2", 1, retreated=False))
    assert sorted(_plan_retreat_recovery(armies, [])) == ["A", "B"]


def test_retreat_recovery_partial_support_not_consumed():
    """An army that cannot be fully covered doesn't drain the pool for others."""
    from bot.cogs._resolvers_battles import _plan_retreat_recovery

    # Big needs 30, Small needs 3; pool is 4 → only Small recovers.
    armies = [
        _retreat_army("Big", 100),
        _retreat_army("Small", 10),
        _retreat_army("Fresh", 4, retreated=False),
    ]
    assert _plan_retreat_recovery(armies, []) == ["Small"]


# ---------------------------------------------------------------------------
# Capture reputation: battle captures, pillage penalty, per-battle undeclared war
# ---------------------------------------------------------------------------


def _capture_rep_state(clan_relations=None, kyoto_tax=0, extra_armies=None):
    kyoto = make_province("Kyoto", "Tokugawa", "Tokugawa")
    kyoto["tax_stockpile_current"] = kyoto_tax
    return make_state(
        armies=[
            make_army("Oda-1", "Oda", "Kyoto", units=30),
            make_army("Tokugawa-1", "Tokugawa", "Kyoto", units=2),
        ]
        + (extra_armies or []),
        provinces=[kyoto, make_province("Owari", "Tokugawa", "Tokugawa")],
        clans=[
            {
                "clan_name": "Oda",
                "reputation_score": 20,
                "last_war_declared_turn": 0,
                "treasury_mon": 0,
            },
            {
                "clan_name": "Tokugawa",
                "reputation_score": 20,
                "last_war_declared_turn": 0,
                "treasury_mon": 0,
            },
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=clan_relations or [],
        province_connections=[],
        current_turn=5,
    )


async def _run_battles_collect_rep(cog, state):
    from bot.cogs._resolvers_battles import resolve_battles

    rep_calls = []

    async def mock_update_rep(db, clan, delta):
        rep_calls.append((clan, delta))

    with patch("bot.services.queries.clans.update_clan_reputation", mock_update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.clans.update_clan", AsyncMock()):
                with patch(
                    "bot.services.queries.armies.update_armies_bulk", AsyncMock()
                ):
                    await resolve_battles(cog, state)
    return rep_calls


def _fresh_battle_cog():
    cog = make_cog()
    cog._surprise_attack_applied = set()
    cog._undeclared_war_applied = set()
    cog._army_previous_locations = {}
    return cog


async def test_battle_capture_without_war_applies_capture_penalty():
    """Winning a battle and capturing the province without war costs −5 for the
    undeclared battle AND −5 for the capture."""
    cog = _fresh_battle_cog()
    state = _capture_rep_state()

    rep_calls = await _run_battles_collect_rep(cog, state)

    oda_penalties = [d for c, d in rep_calls if c == "Oda" and d == -5]
    assert len(oda_penalties) == 2, f"Expected two −5 hits on Oda; got {rep_calls}"


async def test_battle_capture_at_war_no_capture_penalty():
    cog = _fresh_battle_cog()
    state = _capture_rep_state(
        clan_relations=[
            {
                "clan_a": "Oda",
                "clan_b": "Tokugawa",
                "state": "at_war",
                "established_turn": 0,
            }
        ]
    )

    rep_calls = await _run_battles_collect_rep(cog, state)

    assert not [
        (c, d) for c, d in rep_calls if c == "Oda" and d == -5
    ], f"Expected no −5 on Oda while at war; got {rep_calls}"


async def test_battle_capture_pillage_penalises_previous_controller():
    """Seizing the tax stockpile in a battle capture costs the previous
    controller −[Mon seized] reputation."""
    cog = _fresh_battle_cog()
    state = _capture_rep_state(
        clan_relations=[
            {
                "clan_a": "Oda",
                "clan_b": "Tokugawa",
                "state": "at_war",
                "established_turn": 0,
            }
        ],
        kyoto_tax=7,
    )

    rep_calls = await _run_battles_collect_rep(cog, state)

    assert ("Tokugawa", -7) in rep_calls, rep_calls


async def test_undeclared_war_penalty_applies_per_battle():
    """Two battles against the same undeclared enemy in one turn cost −5 each."""
    cog = _fresh_battle_cog()
    state = _capture_rep_state(
        extra_armies=[
            make_army("Oda-2", "Oda", "Owari", units=30),
            make_army("Tokugawa-2", "Tokugawa", "Owari", units=2),
        ]
    )

    rep_calls = await _run_battles_collect_rep(cog, state)

    undeclared = [c for c, d in rep_calls if c == "Oda" and d == -5]
    # 2 battles × (undeclared −5 + capture −5)
    assert len(undeclared) == 4, rep_calls


async def test_uncontested_capture_pillage_penalises_previous_controller():
    from bot.cogs._resolvers_battles import _handle_uncontested_occupation

    cog = make_cog()
    cog._tax_consumed_provinces = set()
    state = make_state(
        armies=[make_army("Oda-1", "Oda", "Kyoto", units=5)],
        provinces=[make_province("Kyoto", "Tokugawa", "Tokugawa")],
        clans=[
            {"clan_name": "Oda", "reputation_score": 20, "treasury_mon": 0},
            {"clan_name": "Tokugawa", "reputation_score": 30},
        ],
        knowledge=[],
        diplo_grid=[{"Clan": "Oda"}, {"Clan": "Tokugawa"}],
        clan_relations=[{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}],
    )
    province_row = make_province("Kyoto", "Tokugawa", "Tokugawa")
    province_row["tax_stockpile_current"] = 5

    update_rep = AsyncMock()
    with patch("bot.services.queries.clans.update_clan_reputation", update_rep):
        with patch("bot.services.queries.provinces.update_province", AsyncMock()):
            with patch("bot.services.queries.clans.update_clan", AsyncMock()):
                await _handle_uncontested_occupation(
                    cog,
                    "Kyoto",
                    province_row,
                    [make_army("Oda-1", "Oda", "Kyoto", units=5)],
                    {"Oda"},
                    state,
                    None,
                )

    update_rep.assert_awaited_once_with(cog.bot.db, "Tokugawa", delta=-5)


# ---------------------------------------------------------------------------
# Undefended siege trains (siege-weapon-only armies)
# ---------------------------------------------------------------------------


def _siege_train(name: str, clan: str, location: str, weapons: int = 3) -> dict:
    army = make_army(name, clan, location, units=0)
    army["siege_weapons"] = weapons
    army["leader_id"] = ""
    return army


def _allied_grid(a: str, b: str) -> list[dict]:
    return [{"Clan": a, b: True}, {"Clan": b, a: True}]


async def _run_siege_train_battles(state):
    cog = make_cog()
    with (
        _open_battle_patches(),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(return_value=set()),
        ) as death_check,
    ):
        from bot.cogs._resolvers_battles import army_queries, resolve_battles

        await resolve_battles(cog, state)
        mocks = MagicMock()
        mocks.delete_army = army_queries.delete_army
        mocks.update_army = army_queries.update_army
        return cog, mocks, death_check


async def test_siege_only_army_captured_by_hostile_army():
    train = _siege_train("Train", "Oda", "Owari", weapons=3)
    enemy = make_army("Enemy", "Takeda", "Owari", units=5)
    enemy["siege_weapons"] = 1
    state = make_state(
        armies=[train, enemy],
        provinces=[make_province("Owari", "Takeda", "Takeda")],
    )

    cog, army_queries, death_check = await _run_siege_train_battles(state)

    army_queries.delete_army.assert_any_await(cog.bot.db, "Train")
    army_queries.update_army.assert_any_await(cog.bot.db, "Enemy", siege_weapons=4)
    assert enemy["siege_weapons"] == 4
    assert train["siege_weapons"] == 0
    # Leader check runs at 100% casualties as a routed (capturable) army
    death_check.assert_awaited_once()
    args = death_check.await_args.args
    assert args[3] == {"Train": 3} and args[4] == {"Train": 3}
    assert train["retreated"] is True


async def test_siege_only_army_protected_by_own_combat_army_not_captured():
    train = _siege_train("Train", "Oda", "Owari")
    escort = make_army("Escort", "Oda", "Owari", units=5)
    state = make_state(
        armies=[train, escort],
        provinces=[make_province("Owari", "Oda", "Oda")],
    )

    cog, army_queries, death_check = await _run_siege_train_battles(state)

    assert call(cog.bot.db, "Train") not in army_queries.delete_army.await_args_list
    death_check.assert_not_awaited()
    assert train["siege_weapons"] == 3


async def test_siege_only_army_not_captured_by_ally():
    train = _siege_train("Train", "Oda", "Owari")
    ally = make_army("Ally", "Tokugawa", "Owari", units=5)
    state = make_state(
        armies=[train, ally],
        provinces=[make_province("Owari", "Oda", "Oda")],
        diplo_grid=_allied_grid("Oda", "Tokugawa"),
    )

    cog, army_queries, _ = await _run_siege_train_battles(state)

    assert call(cog.bot.db, "Train") not in army_queries.delete_army.await_args_list
    assert train["siege_weapons"] == 3


async def test_siege_only_army_alone_not_captured():
    train = _siege_train("Train", "Oda", "Owari")
    state = make_state(
        armies=[train],
        provinces=[make_province("Owari", "Takeda", "Takeda")],
    )

    cog, army_queries, _ = await _run_siege_train_battles(state)

    army_queries.delete_army.assert_not_awaited()
    assert train["siege_weapons"] == 3


async def test_capture_leader_check_uses_real_100pct_casualties():
    """Real _leader_death_check: leader of a captured siege train can be taken."""
    from bot.cogs._resolvers_battles import _capture_undefended_siege_trains

    train = _siege_train("Train", "Oda", "Owari", weapons=2)
    train["leader_id"] = "111"
    enemy = make_army("Enemy", "Takeda", "Owari", units=5)
    leader = {
        "discord_id": "111",
        "character_name": "Nobu",
        "faction": "Oda",
        "status": "active",
    }
    state = make_state(
        armies=[train, enemy],
        provinces=[make_province("Owari", "Takeda", "Takeda")],
    )
    state.roster = [leader]
    cog = make_cog()
    cog._append_character_log = AsyncMock()
    cog.bot.get_guild.return_value = None

    with (
        _open_battle_patches(),
        patch(
            "bot.cogs._resolvers_battles.char_queries.update_character", new=AsyncMock()
        ) as upd_char,
        patch(
            "bot.cogs._resolvers_battles._create_jail_thread",
            new=AsyncMock(return_value="Kai"),
        ),
        patch("bot.cogs._resolvers_battles.random.random", return_value=0.45),
    ):
        await _capture_undefended_siege_trains(cog, state)

    # 100% casualties → p=0.5; r=0.45 is in the capture zone [0.4, 0.6)
    upd_char.assert_any_await(
        cog.bot.db, "111", status="captured", capturing_clan="Takeda"
    )


async def test_army_wiped_in_battle_has_siege_weapons_captured_same_pass():
    """An army destroyed in battle loses its siege weapons to the victor at once,
    and its leader is not rolled a second time by the capture pass."""
    from bot.cogs import _resolvers_battles as rb

    oda = make_army("Oda Army", "Oda", "Owari", units=1)
    oda["siege_weapons"] = 2
    oda["leader_id"] = ""
    takeda = make_army("Takeda Army", "Takeda", "Owari", units=50)
    takeda["siege_weapons"] = 0
    takeda["leader_id"] = ""
    state = make_state(
        armies=[oda, takeda],
        provinces=[make_province("Owari", "Takeda", "Takeda")],
    )
    cog = make_cog()
    cog._append_character_log = AsyncMock()

    real_check = rb._leader_death_check
    with (
        _open_battle_patches(),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check",
            new=AsyncMock(side_effect=real_check),
        ) as death_check,
        patch("bot.cogs._resolvers_battles.random.randint", return_value=10),
    ):
        await rb.resolve_battles(cog, state)
        update_army = rb.army_queries.update_army

    assert _army_total(oda) == 0
    assert oda["siege_weapons"] == 0
    assert takeda["siege_weapons"] == 2
    update_army.assert_any_await(cog.bot.db, "Takeda Army", siege_weapons=2)
    # Only the battle's own leader roll for Oda Army — none from the capture pass.
    capture_pass_calls = [
        c for c in death_check.await_args_list if c.args[3] == {"Oda Army": 2}
    ]
    assert capture_pass_calls == []
    assert "Oda Army" in cog._leader_checked_army_names


async def test_capture_pass_skips_leader_roll_already_taken_in_battle():
    from bot.cogs._resolvers_battles import _capture_undefended_siege_trains

    train = _siege_train("Train", "Oda", "Owari", weapons=2)
    train["leader_id"] = "111"
    enemy = make_army("Enemy", "Takeda", "Owari", units=5)
    enemy["siege_weapons"] = 0
    state = make_state(
        armies=[train, enemy],
        provinces=[make_province("Owari", "Takeda", "Takeda")],
    )
    cog = make_cog()
    cog._leader_checked_army_names = {"Train"}

    with (
        _open_battle_patches(),
        patch(
            "bot.cogs._resolvers_battles._leader_death_check", new=AsyncMock()
        ) as death_check,
    ):
        await _capture_undefended_siege_trains(cog, state)

    death_check.assert_not_awaited()
    assert enemy["siege_weapons"] == 2


def _army_total(army: dict) -> int:
    from bot.cogs._resolvers_battles import _army_unit_total

    return _army_unit_total(army)


# ---------------------------------------------------------------------------
# Virtual garrison outcome is written back after a fortress is destroyed
# ---------------------------------------------------------------------------


def _destroyed_fortress_setup():
    besieger_army = make_full_army("Date Army 1", "Date", "Nara", spear=10)
    besieger_army["siege_weapons"] = 1
    fortress = {
        "province_name": "Nara",
        "fortress_level": 1,
        "siege_status": "Besieged",
        "siege_timer": 2,
        "spear_levies": 6,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
    }
    province_row = make_province("Nara", owner="Oda", controller="Oda")
    state = make_state(
        armies=[besieger_army],
        provinces=[province_row],
        fortress_status=[fortress],
        knowledge=[{"clan": "Oda", "piety": 0}],
    )
    return besieger_army, fortress, province_row, state


async def _run_destroyed_siege(fortress, besieger_army, province_row, state, battle):
    from bot.cogs._resolvers_battles import _handle_active_siege

    cog = make_cog()

    async def fake_update_fortress(_db, prov_name, **kwargs):
        fortress.update(kwargs)

    create_army = AsyncMock()
    with (
        patch(
            "bot.cogs._resolvers_battles.prov_queries.update_fortress",
            side_effect=fake_update_fortress,
        ),
        patch("bot.cogs._resolvers_battles.army_queries.update_army", new=AsyncMock()),
        patch("bot.cogs._resolvers_battles.army_queries.create_army", new=create_army),
        patch("bot.cogs._resolvers_battles._resolve_open_battle", side_effect=battle),
    ):
        await _handle_active_siege(
            cog,
            "Nara",
            fortress,
            [{"Oda"}, {"Date"}],
            [besieger_army],
            province_row,
            state,
            None,
            siege_weapon_count=1,
        )
    return create_army


def _garrison_of(field_armies):
    return next(a for a in field_armies if a["army_name"] == "Oda Garrison")


async def test_destroyed_garrison_wiped_out_is_zeroed_in_fortress():
    besieger_army, fortress, province_row, state = _destroyed_fortress_setup()

    async def battle(cog, prov, terrain, sides, field_armies, *a, **k):
        _garrison_of(field_armies).update(spear_levies=0)

    create_army = await _run_destroyed_siege(
        fortress, besieger_army, province_row, state, battle
    )
    assert fortress["spear_levies"] == 0
    create_army.assert_not_awaited()


async def test_destroyed_garrison_survivors_holding_stay_in_fortress():
    besieger_army, fortress, province_row, state = _destroyed_fortress_setup()

    async def battle(cog, prov, terrain, sides, field_armies, *a, **k):
        _garrison_of(field_armies).update(spear_levies=4)

    create_army = await _run_destroyed_siege(
        fortress, besieger_army, province_row, state, battle
    )
    assert fortress["spear_levies"] == 4
    create_army.assert_not_awaited()


async def test_destroyed_garrison_survivors_retreating_become_field_army():
    besieger_army, fortress, province_row, state = _destroyed_fortress_setup()

    async def battle(cog, prov, terrain, sides, field_armies, *a, **k):
        _garrison_of(field_armies).update(
            spear_levies=2, location="Yamashiro", retreated=True
        )

    create_army = await _run_destroyed_siege(
        fortress, besieger_army, province_row, state, battle
    )
    assert fortress["spear_levies"] == 0
    create_army.assert_awaited_once()
    created = create_army.await_args.args[1]
    assert created["clan"] == "Oda"
    assert created["location"] == "Yamashiro"
    assert created["spear_levies"] == 2
    assert created["retreated"] is True
    assert created in state.armies


# ---------------------------------------------------------------------------
# Uncontested occupation of a province with no controller
# ---------------------------------------------------------------------------


async def _resolve_uncontrolled(controller, extra_armies=(), attacker_units=5):
    from bot.cogs._resolvers_battles import resolve_battles

    cog = make_cog()
    province = make_province("Aomori", "Nanbu", controller)
    province["tax_stockpile_current"] = 3
    state = make_state(
        armies=[
            *(
                [make_army("Asakura-1", "Asakura", "Aomori", attacker_units)]
                if attacker_units
                else []
            ),
            *extra_armies,
        ],
        provinces=[province],
        clans=[{"clan_name": "Asakura", "treasury_mon": 50, "reputation_score": 20}],
    )
    with (
        patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()),
        patch("bot.services.queries.armies.delete_army", AsyncMock()),
        patch(
            "bot.services.queries.provinces.update_province", AsyncMock()
        ) as update_prov,
        patch("bot.services.queries.clans.update_clan", AsyncMock()) as update_clan,
        patch(
            "bot.services.queries.clans.update_clan_reputation", AsyncMock()
        ) as update_rep,
    ):
        await resolve_battles(cog, state)
    return cog, province, update_prov, update_clan, update_rep


@pytest.mark.parametrize("controller", ["", None])
async def test_undefended_uncontrolled_province_is_captured(controller):
    cog, province, update_prov, update_clan, update_rep = await _resolve_uncontrolled(
        controller
    )

    update_prov.assert_awaited_once_with(
        cog.bot.db, "Aomori", controlled_by="Asakura", tax_stockpile_current=0
    )
    update_clan.assert_awaited_once_with(cog.bot.db, "Asakura", treasury_mon=53)
    update_rep.assert_not_awaited()  # nobody was wronged
    assert province["controlled_by"] == "Asakura"


async def test_clanless_army_blocks_uncontrolled_province_capture():
    _, province, update_prov, _, _ = await _resolve_uncontrolled(
        "", [make_army("Aomori Remnants", "", "Aomori")]
    )

    update_prov.assert_not_awaited()
    assert province["controlled_by"] == ""


async def test_npc_army_alone_does_not_claim_uncontrolled_province():
    _, _, update_prov, _, _ = await _resolve_uncontrolled(
        "", [make_army("Remnants", "NPC", "Aomori", units=20)], attacker_units=0
    )

    update_prov.assert_not_awaited()


async def test_npc_army_defending_uncontrolled_province_does_not_claim_it():
    _, _, update_prov, _, _ = await _resolve_uncontrolled(
        "", [make_army("Remnants", "NPC", "Aomori", units=60)], attacker_units=1
    )

    update_prov.assert_not_awaited()


async def test_beating_npc_army_captures_uncontrolled_province():
    cog, _, update_prov, _, update_rep = await _resolve_uncontrolled(
        "", [make_army("Remnants", "NPC", "Aomori", units=5)], attacker_units=200
    )

    update_prov.assert_awaited_once_with(
        cog.bot.db, "Aomori", controlled_by="Asakura", tax_stockpile_current=0
    )
    update_rep.assert_not_awaited()  # NPC armies cost no reputation to attack
