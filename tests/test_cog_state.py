import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from bot.cogs.state import (
    _season_for_turn,
    _compute_unit_type,
    _compute_mon_bonus,
    _compute_tax_regen,
    _compute_tax_cap,
    _compute_levy_bonus,
    _compute_mp_regen,
    _compute_mp_cap,
    _compute_building_cost_reduction,
)


def make_bot(admin_ids=None):
    bot = MagicMock()
    bot.config.admin_user_ids = admin_ids or [111111111111111111]
    bot.config.channels = {}
    bot.db = MagicMock()
    return bot


def make_interaction(user_id: int, bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.client = bot or make_bot()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


# ---------------------------------------------------------------------------
# _season_for_turn
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "turn,expected",
    [
        (1, "Spring"),
        (2, "Spring"),
        (3, "Spring"),
        (4, "Summer"),
        (5, "Summer"),
        (6, "Fall"),
        (7, "Fall"),
        (8, "Fall"),
        (9, "Winter"),
        (10, "Winter"),
        (0, "Winter"),
    ],
)
def test_season_for_turn(turn, expected):
    assert _season_for_turn(turn) == expected


# ---------------------------------------------------------------------------
# _compute_unit_type
# ---------------------------------------------------------------------------


def test_unit_type_default_is_spear():
    assert _compute_unit_type(["", "", "", "", ""]) == "spear_levies"


def test_unit_type_forge_gives_sword():
    assert _compute_unit_type(["Forge", "", "", "", ""]) == "sword_levies"


def test_unit_type_bowyer_gives_archer():
    assert _compute_unit_type(["Bowyer", "", "", "", ""]) == "archer_levies"


def test_unit_type_stables_gives_cavalry():
    assert _compute_unit_type(["Stables", "", "", "", ""]) == "cavalry"


def test_unit_type_forge_has_priority_over_bowyer():
    assert _compute_unit_type(["Forge", "Bowyer", "", "", ""]) == "sword_levies"


def test_unit_type_bowyer_has_priority_over_stables():
    assert _compute_unit_type(["Bowyer", "Stables", "", "", ""]) == "archer_levies"


# ---------------------------------------------------------------------------
# _compute_mon_bonus
# ---------------------------------------------------------------------------


def test_mon_bonus_no_buildings():
    assert _compute_mon_bonus(["", "", "", "", ""]) == 0


def test_mon_bonus_gold_mine():
    assert _compute_mon_bonus(["Gold Mine", "", "", "", ""]) == 2


def test_mon_bonus_silk_weavers():
    assert _compute_mon_bonus(["Silk Weavers", "", "", "", ""]) == 3


def test_mon_bonus_mining_village():
    assert _compute_mon_bonus(["Mining Village", "", "", "", ""]) == 1


def test_mon_bonus_court_no_bonus():
    # Court no longer adds to per-administration mon_bonus; passive income only
    assert _compute_mon_bonus(["Court", "", "", "", ""]) == 0


def test_mon_bonus_all_buildings_stack():
    buildings = ["Gold Mine", "Silk Weavers", "Mining Village", "Court", ""]
    # 2 + 3 + 1 = 6 (Court no longer contributes here)
    assert _compute_mon_bonus(buildings) == 6


# ---------------------------------------------------------------------------
# _compute_tax_regen
# ---------------------------------------------------------------------------


def test_tax_regen_village_base():
    assert _compute_tax_regen("Village", {"development": 0}, False, []) == 1


def test_tax_regen_city_base():
    assert _compute_tax_regen("City", {"development": 0}, False, []) == 2


def test_tax_regen_development_4_adds_1_in_city():
    assert _compute_tax_regen("City", {"development": 4}, False, []) == 3


def test_tax_regen_development_4_does_not_add_in_village():
    assert _compute_tax_regen("Village", {"development": 4}, False, []) == 1


def test_tax_regen_development_6_adds_1_in_capital():
    assert (
        _compute_tax_regen("City", {"development": 6}, True, []) == 4
    )  # base 2 + dev4 +1 + dev6 +1


def test_tax_regen_development_6_does_not_add_for_non_capital():
    assert (
        _compute_tax_regen("City", {"development": 6}, False, []) == 3
    )  # only dev>=4 applies


def test_tax_regen_large_fields_adds_1():
    assert (
        _compute_tax_regen("Village", {"development": 0}, False, ["Large Fields"]) == 2
    )


def test_tax_regen_all_bonuses_stack():
    # City + dev6 capital + Large Fields: 2 + 1 + 1 + 1 = 5
    assert _compute_tax_regen("City", {"development": 6}, True, ["Large Fields"]) == 5


# ---------------------------------------------------------------------------
# _compute_tax_cap
# ---------------------------------------------------------------------------


def test_tax_cap_village_base():
    assert (
        _compute_tax_cap("Village", {"expansion": 0, "development": 0}, False, []) == 3
    )


def test_tax_cap_city_base():
    assert _compute_tax_cap("City", {"expansion": 0, "development": 0}, False, []) == 4


def test_tax_cap_expansion_5_adds_1():
    assert (
        _compute_tax_cap("Village", {"expansion": 5, "development": 0}, False, []) == 4
    )


def test_tax_cap_development_5_capital_adds_5():
    assert _compute_tax_cap("City", {"expansion": 0, "development": 5}, True, []) == 9


def test_tax_cap_development_5_non_capital_no_bonus():
    assert _compute_tax_cap("City", {"expansion": 0, "development": 5}, False, []) == 4


def test_tax_cap_fishing_village():
    assert (
        _compute_tax_cap(
            "Village", {"expansion": 0, "development": 0}, False, ["Fishing Village"]
        )
        == 5
    )


def test_tax_cap_treasury():
    assert (
        _compute_tax_cap(
            "Village", {"expansion": 0, "development": 0}, False, ["Treasury"]
        )
        == 5
    )


def test_tax_cap_storehouse():
    assert (
        _compute_tax_cap(
            "Village", {"expansion": 0, "development": 0}, False, ["Storehouse"]
        )
        == 4
    )


def test_tax_cap_all_bonuses_stack():
    # City(4) + exp5(+1) + dev5+capital(+5) + FishingVillage(+2) + Treasury(+2) + Storehouse(+1) = 15
    buildings = ["Fishing Village", "Treasury", "Storehouse", "", ""]
    assert (
        _compute_tax_cap("City", {"expansion": 5, "development": 5}, True, buildings)
        == 15
    )


# ---------------------------------------------------------------------------
# _compute_levy_bonus
# ---------------------------------------------------------------------------


def test_levy_bonus_no_buildings():
    assert _compute_levy_bonus([]) == 0


def test_levy_bonus_fields():
    assert _compute_levy_bonus(["Fields"]) == 1


def test_levy_bonus_barracks():
    assert _compute_levy_bonus(["Barracks"]) == 2


def test_levy_bonus_both():
    assert _compute_levy_bonus(["Fields", "Barracks"]) == 3


def test_levy_bonus_large_fields_does_not_match_fields():
    # "Large Fields" is a different building — should not trigger "Fields" bonus
    assert _compute_levy_bonus(["Large Fields"]) == 0


# ---------------------------------------------------------------------------
# _compute_mp_regen
# ---------------------------------------------------------------------------


def test_mp_regen_mirrors_tax_regen_for_village():
    assert _compute_mp_regen("Village", {"development": 0}, False, []) == 1


def test_mp_regen_mirrors_tax_regen_for_city():
    assert _compute_mp_regen("City", {"development": 0}, False, []) == 2


def test_mp_regen_development_4_city():
    assert _compute_mp_regen("City", {"development": 4}, False, []) == 3


def test_mp_regen_development_6_capital():
    assert _compute_mp_regen("City", {"development": 6}, True, []) == 4


def test_mp_regen_large_fields():
    assert (
        _compute_mp_regen("Village", {"development": 0}, False, ["Large Fields"]) == 2
    )


# ---------------------------------------------------------------------------
# _compute_mp_cap
# ---------------------------------------------------------------------------


def test_mp_cap_village_base():
    assert (
        _compute_mp_cap("Village", {"expansion": 0, "development": 0}, False, []) == 3
    )


def test_mp_cap_city_base():
    assert _compute_mp_cap("City", {"expansion": 0, "development": 0}, False, []) == 4


def test_mp_cap_expansion_5():
    assert (
        _compute_mp_cap("Village", {"expansion": 5, "development": 0}, False, []) == 4
    )


def test_mp_cap_development_5_capital():
    assert _compute_mp_cap("City", {"expansion": 0, "development": 5}, True, []) == 9


def test_mp_cap_development_5_non_capital():
    assert _compute_mp_cap("City", {"expansion": 0, "development": 5}, False, []) == 4


def test_mp_cap_storehouse_adds_1():
    assert (
        _compute_mp_cap(
            "Village", {"expansion": 0, "development": 0}, False, ["Storehouse"]
        )
        == 4
    )


def test_mp_cap_pastures():
    assert (
        _compute_mp_cap(
            "Village", {"expansion": 0, "development": 0}, False, ["Pastures"]
        )
        == 5
    )


def test_mp_cap_granary():
    assert (
        _compute_mp_cap("City", {"expansion": 0, "development": 0}, False, ["Granary"])
        == 6
    )


def test_mp_cap_all_bonuses_stack():
    # City(4) + exp5(+1) + dev5+capital(+5) + Storehouse(+1) + Pastures(+2) + Granary(+2) = 15
    buildings = ["Storehouse", "Pastures", "Granary", "", ""]
    assert (
        _compute_mp_cap("City", {"expansion": 5, "development": 5}, True, buildings)
        == 15
    )


# ---------------------------------------------------------------------------
# _compute_building_cost_reduction
# ---------------------------------------------------------------------------


def test_bcr_no_knowledge_no_workshops():
    assert _compute_building_cost_reduction({"expansion": 0}, []) == 0


def test_bcr_expansion_1_adds_1():
    assert _compute_building_cost_reduction({"expansion": 1}, []) == 1


def test_bcr_expansion_0_no_bonus():
    assert _compute_building_cost_reduction({"expansion": 0}, ["Workshops"]) == 2


def test_bcr_workshops_adds_2():
    assert _compute_building_cost_reduction({"expansion": 3}, ["Workshops"]) == 3


def test_bcr_both_stack():
    assert _compute_building_cost_reduction({"expansion": 1}, ["Workshops"]) == 3


# ---------------------------------------------------------------------------
# StateCog.set_province_stats
# ---------------------------------------------------------------------------


def _make_province(
    name="Kyoto",
    owner="Oda",
    ptype="City",
    buildings=None,
):
    b = (buildings or []) + [""] * 5
    return {
        "province_name": name,
        "province_owner": owner,
        "province_type": ptype,
        "building_slot_1": b[0],
        "building_slot_2": b[1],
        "building_slot_3": b[2],
        "building_slot_4": b[3],
        "building_slot_5": b[4],
    }


async def test_set_province_stats_calls_update_provinces_bulk():
    from bot.cogs.state import StateCog

    bot = make_bot()
    province = _make_province(
        name="Kyoto", owner="Oda", ptype="City", buildings=["Forge"]
    )
    clans = [{"clan_name": "Oda", "capital": "Kyoto"}]
    knowledge = [{"clan": "Oda", "expansion": "2", "development": "5"}]

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            new=AsyncMock(return_value=clans),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge),
        ),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk", new=AsyncMock()
        ) as mock_bulk,
    ):
        cog = StateCog(bot)
        await cog.set_province_stats()

        mock_bulk.assert_called_once()
        updates = mock_bulk.call_args.args[1]
        assert len(updates) == 1
        province_name, values = updates[0]
        assert province_name == "Kyoto"
        assert values["unit_produced_type"] == "sword_levies"  # Forge
        assert values["building_cost_reduction"] == 1  # expansion=2 >=1


async def test_set_province_stats_capital_gets_knowledge_bonuses():
    from bot.cogs.state import StateCog

    bot = make_bot()
    province = _make_province(name="Edo", owner="Hojo", ptype="City")
    clans = [{"clan_name": "Hojo", "capital": "Edo"}]
    knowledge = [{"clan": "Hojo", "expansion": "5", "development": "6"}]

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=[province]),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            new=AsyncMock(return_value=clans),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(return_value=knowledge),
        ),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk", new=AsyncMock()
        ) as mock_bulk,
    ):
        cog = StateCog(bot)
        await cog.set_province_stats()

        updates = mock_bulk.call_args.args[1]
        _, values = updates[0]

        # City(4) + exp5(+1) + dev5+capital(+5) = 10
        assert values["tax_stockpile_cap"] == 10
        # City(4) + exp5(+1) + dev5+capital(+5) = 10
        assert values["manpower_stockpile_cap"] == 10
        # City(2) + dev>=4(+1) + dev>=6+capital(+1) = 4
        assert values["tax_regen_per_turn"] == 4
        assert values["manpower_regen_per_turn"] == 4


async def test_set_province_stats_skips_empty_rows():
    from bot.cogs.state import StateCog

    bot = make_bot()
    provinces = [
        _make_province("Kyoto", "Oda", "City"),
        {
            "province_name": "",
            "province_owner": "",
            "province_type": "",
            "building_slot_1": "",
            "building_slot_2": "",
            "building_slot_3": "",
            "building_slot_4": "",
            "building_slot_5": "",
        },
        _make_province("Osaka", "Oda", "Village"),
    ]

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=provinces),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            new=AsyncMock(return_value=[{"clan_name": "Oda", "capital": "Kyoto"}]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(
                return_value=[{"clan": "Oda", "expansion": "0", "development": "0"}]
            ),
        ),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk", new=AsyncMock()
        ) as mock_bulk,
    ):
        cog = StateCog(bot)
        await cog.set_province_stats()

        updates = mock_bulk.call_args.args[1]
        # empty row is skipped; only 2 provinces get updates
        assert len(updates) == 2
        assert updates[0][0] == "Kyoto"
        assert updates[1][0] == "Osaka"


async def test_set_province_stats_court_no_mon_bonus():
    from bot.cogs.state import StateCog

    bot = make_bot()
    provinces = [
        _make_province("A", "Clan", "Village", buildings=["Court"]),
        _make_province("B", "Clan", "Village"),
        _make_province("C", "Clan", "Village"),
    ]

    with (
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=provinces),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            new=AsyncMock(return_value=[{"clan_name": "Clan", "capital": ""}]),
        ),
        patch(
            "bot.services.queries.knowledge.get_all_knowledge",
            new=AsyncMock(
                return_value=[{"clan": "Clan", "expansion": "0", "development": "0"}]
            ),
        ),
        patch(
            "bot.services.queries.provinces.update_provinces_bulk", new=AsyncMock()
        ) as mock_bulk,
    ):
        cog = StateCog(bot)
        await cog.set_province_stats()

        updates = mock_bulk.call_args.args[1]
        # Court no longer adds to mon_bonus; passive income via _apply_passive_court_mon only
        _, row_a_values = updates[0]
        assert row_a_values["mon_bonus"] == 0
        _, row_b_values = updates[1]
        assert row_b_values["mon_bonus"] == 0


# ---------------------------------------------------------------------------
# StateCog.recalculate command
# ---------------------------------------------------------------------------


async def test_recalculate_defers_and_responds():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    cog = StateCog(bot)
    cog.run_all_setters = AsyncMock()
    interaction = make_interaction(111111111111111111, bot)

    await cog.recalculate.callback(cog, interaction)

    interaction.response.defer.assert_called_once_with(ephemeral=True)
    cog.run_all_setters.assert_called_once()
    interaction.followup.send.assert_called_once()
    assert interaction.followup.send.call_args.kwargs.get("ephemeral") is True


async def test_recalculate_sends_error_on_exception():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    cog = StateCog(bot)
    cog.run_all_setters = AsyncMock(side_effect=RuntimeError("db exploded"))
    interaction = make_interaction(111111111111111111, bot)

    await cog.recalculate.callback(cog, interaction)

    text = interaction.followup.send.call_args.args[0]
    assert "db exploded" in text


# ---------------------------------------------------------------------------
# StateCog.lock command
# ---------------------------------------------------------------------------


async def test_lock_command_sets_game_locked_true():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    bot.game_locked = False
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with patch(
        "bot.services.queries.game_state.set_locked", new=AsyncMock()
    ) as mock_set_locked:
        await cog.lock.callback(cog, interaction, locked=True)

        mock_set_locked.assert_called_once_with(bot.db, True)
        assert bot.game_locked is True
        text = interaction.followup.send.call_args.args[0]
        assert "locked" in text.lower()


async def test_lock_command_sets_game_locked_false():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    bot.game_locked = True
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with patch(
        "bot.services.queries.game_state.set_locked", new=AsyncMock()
    ) as mock_set_locked:
        await cog.lock.callback(cog, interaction, locked=False)

        mock_set_locked.assert_called_once_with(bot.db, False)
        assert bot.game_locked is False
        text = interaction.followup.send.call_args.args[0]
        assert "unlocked" in text.lower()


async def test_lock_command_unlock_clears_res_scheduled_ts():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with (
        patch("bot.services.queries.game_state.set_locked", new=AsyncMock()),
        patch(
            "bot.services.queries.game_state.clear_res_scheduled_ts", new=AsyncMock()
        ) as mock_clear,
    ):
        await cog.lock.callback(cog, interaction, locked=False)
        mock_clear.assert_awaited_once_with(bot.db)


async def test_lock_command_lock_keeps_res_scheduled_ts():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with (
        patch("bot.services.queries.game_state.set_locked", new=AsyncMock()),
        patch(
            "bot.services.queries.game_state.clear_res_scheduled_ts", new=AsyncMock()
        ) as mock_clear,
    ):
        await cog.lock.callback(cog, interaction, locked=True)
        mock_clear.assert_not_called()


async def test_lock_command_sends_error_on_exception():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    bot.game_locked = False
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with patch(
        "bot.services.queries.game_state.set_locked",
        new=AsyncMock(side_effect=RuntimeError("db error")),
    ):
        await cog.lock.callback(cog, interaction, locked=True)

        text = interaction.followup.send.call_args.args[0]
        assert "db error" in text
        # game_locked should not be updated if the db write failed
        assert bot.game_locked is False


# ---------------------------------------------------------------------------
# StateCog.lock — announcement to deadlines channel
# ---------------------------------------------------------------------------


def _bot_with_deadlines_channel():
    bot = make_bot(admin_ids=[111111111111111111])
    bot.config.channels = {"deadlines": 999}
    channel = MagicMock()
    channel.send = AsyncMock()
    bot.get_channel = MagicMock(return_value=channel)
    return bot, channel


@pytest.mark.parametrize(
    "locked,expected",
    [
        (True, "Turn 4 orders are now closed — Game Locked"),
        (False, "Turn 4 orders are now open — Game Unlocked"),
    ],
)
async def test_lock_command_posts_announcement(locked, expected):
    from bot.cogs.state import StateCog

    bot, channel = _bot_with_deadlines_channel()
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with (
        patch("bot.services.queries.game_state.set_locked", new=AsyncMock()),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"current_turn": 4}),
        ),
    ):
        await cog.lock.callback(cog, interaction, locked=locked)

    bot.get_channel.assert_called_once_with(999)
    channel.send.assert_awaited_once_with(expected)


async def test_lock_command_no_announcement_without_channel():
    from bot.cogs.state import StateCog

    bot = make_bot(admin_ids=[111111111111111111])
    bot.config.channels = {}
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with patch("bot.services.queries.game_state.set_locked", new=AsyncMock()):
        await cog.lock.callback(cog, interaction, locked=True)

    bot.get_channel.assert_not_called()
    assert bot.game_locked is True


async def test_lock_command_no_announcement_when_db_fails():
    from bot.cogs.state import StateCog

    bot, channel = _bot_with_deadlines_channel()
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with patch(
        "bot.services.queries.game_state.set_locked",
        new=AsyncMock(side_effect=RuntimeError("db error")),
    ):
        await cog.lock.callback(cog, interaction, locked=True)

    channel.send.assert_not_awaited()


async def test_lock_command_announcement_failure_does_not_error():
    from bot.cogs.state import StateCog

    bot, channel = _bot_with_deadlines_channel()
    channel.send = AsyncMock(side_effect=RuntimeError("discord down"))
    cog = StateCog(bot)
    interaction = make_interaction(111111111111111111, bot)

    with (
        patch("bot.services.queries.game_state.set_locked", new=AsyncMock()),
        patch(
            "bot.services.queries.game_state.get_game_state",
            new=AsyncMock(return_value={"current_turn": 4}),
        ),
    ):
        await cog.lock.callback(cog, interaction, locked=True)

    assert interaction.followup.send.await_count == 1
    assert interaction.followup.send.call_args.args[0] == "Game locked."
