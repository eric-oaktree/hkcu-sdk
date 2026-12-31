from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock, patch
from bot.cogs.resolvers import GameState, ResolversCog

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.db = MagicMock()
    bot.webhooks = AsyncMock()
    # _resolvers_battles.py is not yet migrated; it still calls bot.sheets.update_row
    bot.sheets = AsyncMock()
    bot.get_cog.return_value = None  # skip map post in unit tests
    bot.get_guild.return_value = None  # avoid awaiting MagicMock.chunk()
    return bot


def make_cog():
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = make_bot()
    cog._tax_consumed_provinces = set()
    cog._mp_consumed_provinces = set()
    cog._army_previous_locations = {}
    cog._post_to_channel = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=MagicMock())
    cog._append_character_log = AsyncMock()
    return cog


def make_state(**kwargs) -> GameState:
    defaults = dict(
        roster=[],
        provinces=[],
        armies=[],
        clans=[],
        knowledge=[],
        buildings=[],
        current_turn=1,
        current_year=1560,
        shogun_clan="",
        diplo_grid=[],
        fortress_status=[],
        winter=False,
    )
    defaults.update(kwargs)
    return GameState(**defaults)


def _army(name: str, clan: str, location: str, units: int = 3) -> dict:
    return {
        "army_name": name,
        "clan": clan,
        "location": location,
        "leader": "",
        "spear_levies": units,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }


def _province(
    name: str,
    owner: str = "",
    controlled_by: str = "",
    tax: int = 5,
    terrain: str = "Plains",
) -> dict:
    return {
        "province_name": name,
        "province_owner": owner,
        "controlled_by": controlled_by,
        "tax_stockpile_current": tax,
        "province_terrain": terrain,
    }


def _clan(name: str, treasury: int = 0) -> dict:
    return {"clan_name": name, "treasury_mon": treasury}


def _diplo(clan: str, allies: list[str]) -> dict:
    row: dict = {"Clan": clan}
    for ally in allies:
        row[ally] = "1"
    return row


# ---------------------------------------------------------------------------
# Task 1: battle-capture regen suppression
# ---------------------------------------------------------------------------


async def test_battle_capture_adds_province_to_tax_consumed():
    """Province captured in battle must be added to _tax_consumed_provinces.

    Setup: Oda (100 units) vs Tokugawa (1 unit). With random.randint capped at 20,
    Oda deals ~35 damage to Tokugawa (100% casualties -> forced retreat).
    Tokugawa deals ~0 damage to Oda (too few units). Oda holds the field -> capture.
    """
    from bot.cogs._resolvers_battles import resolve_battles
    from unittest.mock import patch

    cog = make_cog()

    oda_army = {
        "army_name": "Oda-1",
        "clan": "Oda",
        "location": "Kyoto",
        "leader_id": "",
        "spear_levies": 100,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }
    tok_army = {
        "army_name": "Tok-1",
        "clan": "Tokugawa",
        "location": "Kyoto",
        "leader_id": "",
        "spear_levies": 1,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }

    state = make_state(
        armies=[oda_army, tok_army],
        provinces=[
            {
                "province_name": "Kyoto",
                "province_owner": "Tokugawa",
                "controlled_by": "Tokugawa",
                "tax_stockpile_current": 5,
                "province_terrain": "Plains",
            }
        ],
        clans=[_clan("Oda", treasury=0)],
        knowledge=[
            {"clan": "Oda", "piety": "0", "warfare": "0"},
            {"clan": "Tokugawa", "piety": "0", "warfare": "0"},
        ],
        diplo_grid=[],
        fortress_status=[],
    )

    with (
        patch("bot.services.queries.armies.update_armies_bulk", AsyncMock()),
        patch("bot.services.queries.armies.update_army", AsyncMock()),
        patch("bot.services.queries.provinces.update_province", AsyncMock()),
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("bot.cogs._resolvers_battles.random") as mock_random,
    ):
        mock_random.randint.return_value = 20  # max d20 roll for all sides
        mock_random.random.return_value = 0.0
        await resolve_battles(cog, state)

    assert "Kyoto" in cog._tax_consumed_provinces


# ---------------------------------------------------------------------------
# Task 2: _check_pillage core cases
# ---------------------------------------------------------------------------


async def test_pillage_single_army_takes_full_stockpile():
    """Single army on unowned, uncontrolled province takes the full tax stockpile."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=5)
        ],
        clans=[_clan("Oda", treasury=10)],
        diplo_grid=[_diplo("Oda", [])],
    )

    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()

    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)

    # Province in consumed set (regen suppressed)
    assert "Kyoto" in cog._tax_consumed_provinces
    # Province stockpile zeroed
    update_provinces_bulk.assert_awaited_once()
    prov_updates = update_provinces_bulk.call_args.args[1]
    assert any(
        name == "Kyoto" and fields.get("tax_stockpile_current") == 0
        for name, fields in prov_updates
    )
    # Oda treasury increased by 5 (10 + 5 = 15)
    update_clans_bulk.assert_awaited_once()
    clan_updates = update_clans_bulk.call_args.args[1]
    assert any(
        name == "Oda" and fields.get("treasury_mon") == 15
        for name, fields in clan_updates
    )


async def test_pillage_skips_own_province():
    """Army on a province it owns does not pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[_province("Kyoto", owner="Oda", controlled_by="Oda", tax=5)],
        clans=[_clan("Oda", treasury=10)],
        diplo_grid=[],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()
    assert "Kyoto" not in cog._tax_consumed_provinces


async def test_pillage_skips_controlled_province():
    """Army on a province it controls (but doesn't own) does not pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[_province("Kyoto", owner="Tokugawa", controlled_by="Oda", tax=5)],
        clans=[_clan("Oda", treasury=10)],
        diplo_grid=[],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()


async def test_pillage_skips_zero_stockpile():
    """Province with tax_stockpile_current = 0 produces no pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=0)
        ],
        clans=[_clan("Oda")],
        diplo_grid=[],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()


async def test_pillage_skips_contested_province():
    """Two hostile armies at same province -> contested -> no pillage."""
    cog = make_cog()
    state = make_state(
        armies=[
            _army("Oda-1", "Oda", "Kyoto", units=3),
            _army("Tok-1", "Tokugawa", "Kyoto", units=3),
        ],
        provinces=[_province("Kyoto", owner="Shimazu", controlled_by="Shimazu", tax=5)],
        clans=[_clan("Oda"), _clan("Tokugawa")],
        diplo_grid=[_diplo("Oda", []), _diplo("Tokugawa", [])],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()


async def test_pillage_skips_siege_weapons_only_army():
    """Army with only siege_weapons (zero combat units) does not pillage."""
    cog = make_cog()
    army = _army("Oda-1", "Oda", "Kyoto", units=0)
    army["siege_weapons"] = 2
    state = make_state(
        armies=[army],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=5)
        ],
        clans=[_clan("Oda")],
        diplo_grid=[],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()


async def test_pillage_neutral_province():
    """Army on a neutral province (empty owner) can pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[_province("Kyoto", owner="", controlled_by="", tax=3)],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", [])],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    assert "Kyoto" in cog._tax_consumed_provinces


# ---------------------------------------------------------------------------
# Task 3: alliance filtering and split-pillage
# ---------------------------------------------------------------------------


async def test_pillage_one_way_declaration_does_not_suppress():
    """One-sided ally declaration does not suppress pillage — mutual alliance required."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=5)
        ],
        clans=[_clan("Oda", treasury=0)],
        # Oda declared Tokugawa as ally one-way — not mutual
        diplo_grid=[_diplo("Oda", ["Tokugawa"]), _diplo("Tokugawa", [])],
    )
    update_provinces_bulk = AsyncMock()
    with patch(
        "bot.services.queries.provinces.update_provinces_bulk",
        update_provinces_bulk,
    ):
        with patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()):
            await cog._check_pillage(state)
    # Pillage should proceed — one-way declaration is not mutual alliance
    assert "Kyoto" in cog._tax_consumed_provinces


async def test_pillage_skips_mutual_allies():
    """Army on a province whose owner is a mutual ally does not pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=5)
        ],
        clans=[_clan("Oda")],
        # Both clans have declared each other as ally (mutual)
        diplo_grid=[_diplo("Oda", ["Tokugawa"]), _diplo("Tokugawa", ["Oda"])],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()
    assert "Kyoto" not in cog._tax_consumed_provinces


async def test_pillage_proceeds_when_only_owner_declared_pillager_as_ally():
    """Owner declared pillager as ally but not vice versa -> pillage still proceeds."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=4)
        ],
        clans=[_clan("Oda", treasury=0)],
        # Tokugawa declared Oda as ally; Oda has not declared Tokugawa
        diplo_grid=[_diplo("Tokugawa", ["Oda"]), _diplo("Oda", [])],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    assert "Kyoto" in cog._tax_consumed_provinces


async def test_pillage_two_allied_clans_split_evenly():
    """Two allied armies on enemy province split the stockpile (floor division)."""
    cog = make_cog()
    state = make_state(
        armies=[
            _army("Oda-1", "Oda", "Kyoto", units=3),
            _army("Date-1", "Date", "Kyoto", units=2),
        ],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=7)
        ],
        clans=[_clan("Oda", treasury=0), _clan("Date", treasury=0)],
        # Oda and Date are mutually allied
        diplo_grid=[_diplo("Oda", ["Date"]), _diplo("Date", ["Oda"])],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    # 7 // 2 = 3 per clan
    update_clans_bulk.assert_awaited_once()
    clan_updates = update_clans_bulk.call_args.args[1]
    treasuries = {fields.get("treasury_mon") for _, fields in clan_updates}
    assert 3 in treasuries  # both get 3


async def test_pillage_stockpile_too_small_to_split():
    """Stockpile = 2, three clans -> 2 // 3 = 0 -> no pillage."""
    cog = make_cog()
    state = make_state(
        armies=[
            _army("Oda-1", "Oda", "Kyoto", units=2),
            _army("Date-1", "Date", "Kyoto", units=2),
            _army("Mori-1", "Mori", "Kyoto", units=2),
        ],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=2)
        ],
        clans=[_clan("Oda"), _clan("Date"), _clan("Mori")],
        diplo_grid=[
            _diplo("Oda", ["Date", "Mori"]),
            _diplo("Date", ["Oda", "Mori"]),
            _diplo("Mori", ["Oda", "Date"]),
        ],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()
    assert "Kyoto" not in cog._tax_consumed_provinces


async def test_pillage_province_added_to_tax_consumed():
    """Pillaged province is added to _tax_consumed_provinces."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=5)
        ],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", [])],
    )
    assert "Kyoto" not in cog._tax_consumed_provinces
    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()),
    ):
        await cog._check_pillage(state)
    assert "Kyoto" in cog._tax_consumed_provinces


# ---------------------------------------------------------------------------
# Task 4: _post_resolution_checks wires in _check_pillage
# ---------------------------------------------------------------------------


async def test_post_resolution_checks_calls_check_pillage():
    """_post_resolution_checks calls _check_pillage after battles resolve."""

    cog = make_cog()
    cog._check_player_colocation = AsyncMock()
    cog._sync_prisoner_channels = AsyncMock()
    cog._sync_player_roles = AsyncMock()
    cog._sync_jail_threads = AsyncMock()
    cog._check_pillage = AsyncMock()
    cog._fetch_game_state = AsyncMock(return_value=make_state())

    # Patch resolve_battles at the import site (where it's used in the method)
    with patch("bot.cogs._resolvers_battles.resolve_battles", new_callable=AsyncMock):
        await cog._post_resolution_checks()

    cog._check_pillage.assert_called_once()


# ---------------------------------------------------------------------------
# Task 5: Piety 5 protects province from pillage
# ---------------------------------------------------------------------------


async def test_pillage_skips_province_when_owner_has_piety_5():
    """Province owner with piety 5 cannot have their province pillaged."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=10)
        ],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", [])],
        knowledge=[{"clan": "Tokugawa", "piety": "5"}],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()
    assert "Kyoto" not in cog._tax_consumed_provinces


async def test_pillage_skips_province_when_controller_has_piety_5():
    """Province controller (not owner) with piety 5 also blocks pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Shimazu", controlled_by="Tokugawa", tax=8)
        ],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", [])],
        knowledge=[
            {"clan": "Tokugawa", "piety": "5"},
            {"clan": "Shimazu", "piety": "0"},
        ],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    update_provinces_bulk.assert_not_awaited()
    update_clans_bulk.assert_not_awaited()
    assert "Kyoto" not in cog._tax_consumed_provinces


async def test_pillage_proceeds_when_owner_has_piety_4():
    """Piety 4 (below threshold) does not block pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=6)
        ],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", [])],
        knowledge=[{"clan": "Tokugawa", "piety": "4"}],
    )
    update_provinces_bulk = AsyncMock()
    update_clans_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", update_clans_bulk),
    ):
        await cog._check_pillage(state)
    assert "Kyoto" in cog._tax_consumed_provinces


async def test_pillage_proceeds_for_non_allied_clan():
    """Non-allied clan pillages the province."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=6)
        ],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", []), _diplo("Tokugawa", [])],
    )
    update_provinces_bulk = AsyncMock()
    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", update_provinces_bulk
    ):
        with patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()):
            await cog._check_pillage(state)
    assert "Kyoto" in cog._tax_consumed_provinces


async def test_pillage_suppressed_for_allied_clan():
    """Allied clan does not pillage."""
    cog = make_cog()
    state = make_state(
        armies=[_army("Oda-1", "Oda", "Kyoto", units=3)],
        provinces=[
            _province("Kyoto", owner="Tokugawa", controlled_by="Tokugawa", tax=6)
        ],
        clans=[_clan("Oda", treasury=0)],
        diplo_grid=[_diplo("Oda", ["Tokugawa"]), _diplo("Tokugawa", ["Oda"])],
    )
    update_provinces_bulk = AsyncMock()
    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", update_provinces_bulk
    ):
        with patch("bot.services.queries.clans.update_clans_bulk", AsyncMock()):
            await cog._check_pillage(state)
    assert "Kyoto" not in cog._tax_consumed_provinces
