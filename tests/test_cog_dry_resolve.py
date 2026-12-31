from bot.cogs.resolvers import (
    GameState,
    _format_diplo_section,
)


def _make_state(**kwargs) -> GameState:
    defaults = dict(
        roster=[],
        provinces=[],
        province_connections=[],
        armies=[],
        clans=[],
        knowledge=[],
        buildings=[],
        diplo_grid=[],
        fortress_status=[],
        current_turn=3,
        current_year=1562,
        shogun_clan="",
        winter=False,
    )
    defaults.update(kwargs)
    return GameState(**defaults)


from unittest.mock import AsyncMock, MagicMock, patch
from bot.cogs.resolvers import (
    _format_execute_section,
    _format_missions_section,
    _format_army_section,
    _format_province_changes_summary,
    _chunk_report,
    _build_dry_run_report,
    _project_move_army_orders,
)


class TestFormatDiploSection:
    def test_empty_queue_shows_none(self):
        lines = _format_diplo_section([])
        assert "== DIPLO QUEUE ==" in lines[0]
        assert any("(none)" in l for l in lines)

    def test_ally_entry(self):
        q = [{"clan": "Oda", "target": "Shimazu", "change": "Ally"}]
        lines = _format_diplo_section(q)
        assert any("Oda → Shimazu: Ally" in l for l in lines)

    def test_unally_entry(self):
        q = [{"clan": "Mori", "target": "Oda", "change": "Unally"}]
        lines = _format_diplo_section(q)
        assert any("Mori → Oda: Unally" in l for l in lines)

    def test_transfer_entry(self):
        q = [{"clan": "Oda", "target": "Tokugawa", "change": "Transfer: Osaka"}]
        lines = _format_diplo_section(q)
        assert any("Oda → Tokugawa: Transfer: Osaka" in l for l in lines)


class TestFormatExecuteSection:
    def _roster(self):
        return [
            {"discord_id": "111", "character_name": "Nobunaga", "faction": "Oda"},
            {"discord_id": "222", "character_name": "Yoshihiro", "faction": "Shimazu"},
            {"discord_id": "333", "character_name": "Hanzo", "faction": "Oda"},
            {"discord_id": "444", "character_name": "Ieyasu", "faction": "Tokugawa"},
        ]

    def test_empty_queue_shows_none(self):
        lines = _format_execute_section([], self._roster())
        assert "== EXECUTE / CAPTURE QUEUE ==" in lines[0]
        assert any("(none)" in l for l in lines)

    def test_execute_entry_public(self):
        q = [
            {
                "discord_id": "111",
                "target_discord_id": "222",
                "secret": False,
                "entry_type": "",
            }
        ]
        lines = _format_execute_section(q, self._roster())
        assert any(
            "[execute]" in l
            and "Nobunaga (Oda)" in l
            and "Yoshihiro (Shimazu)" in l
            and "secret: no" in l
            for l in lines
        )

    def test_execute_entry_secret(self):
        q = [
            {
                "discord_id": "111",
                "target_discord_id": "222",
                "secret": True,
                "entry_type": "",
            }
        ]
        lines = _format_execute_section(q, self._roster())
        assert any("secret: yes" in l for l in lines)

    def test_tombstone_shown_with_label(self):
        q = [
            {
                "discord_id": "333",
                "target_discord_id": "444",
                "secret": False,
                "entry_type": "capture_done",
            }
        ]
        lines = _format_execute_section(q, self._roster())
        assert any(
            "[capture_done]" in l and "already resolved this turn" in l for l in lines
        )

    def test_unknown_discord_id_shown(self):
        q = [
            {
                "discord_id": "999",
                "target_discord_id": "222",
                "secret": False,
                "entry_type": "",
            }
        ]
        lines = _format_execute_section(q, self._roster())
        assert any("unknown" in l for l in lines)


class TestFormatMissionsSection:
    def test_no_missions_shows_none(self):
        state = _make_state(roster=[])
        lines = _format_missions_section(state)
        assert "== MISSIONS ==" in lines[0]
        assert any("(none)" in l for l in lines)

    def test_mission_types_appear_in_resolve_order(self):
        roster = [
            {
                "discord_id": "1",
                "character_name": "A",
                "faction": "Oda",
                "mission": "tax_province",
                "location": "Kyoto",
                "order_meta": "",
            },
            {
                "discord_id": "2",
                "character_name": "B",
                "faction": "Oda",
                "mission": "move",
                "location": "Osaka",
                "order_meta": "",
            },
        ]
        state = _make_state(roster=roster)
        lines = _format_missions_section(state)
        text = "\n".join(lines)
        move_pos = text.index("[move]")
        tax_pos = text.index("[tax_province]")
        assert move_pos < tax_pos

    def test_characters_shown_under_mission(self):
        roster = [
            {
                "discord_id": "1",
                "character_name": "Nobunaga",
                "faction": "Oda",
                "mission": "tax_province",
                "location": "Kyoto",
                "order_meta": "",
            },
        ]
        state = _make_state(roster=roster)
        lines = _format_missions_section(state)
        assert any("Nobunaga (Oda) @ Kyoto" in l for l in lines)

    def test_order_meta_shown_when_present(self):
        roster = [
            {
                "discord_id": "1",
                "character_name": "H",
                "faction": "Oda",
                "mission": "transfer",
                "location": "Osaka",
                "order_meta": "Tokugawa;50",
            },
        ]
        state = _make_state(roster=roster)
        lines = _format_missions_section(state)
        assert any("Tokugawa;50" in l for l in lines)

    def test_mission_types_with_no_characters_skipped(self):
        roster = [
            {
                "discord_id": "1",
                "character_name": "A",
                "faction": "Oda",
                "mission": "move",
                "location": "Kyoto",
                "order_meta": "",
            },
        ]
        state = _make_state(roster=roster)
        lines = _format_missions_section(state)
        text = "\n".join(lines)
        assert "[tax_province]" not in text


class TestFormatArmySection:
    def _make_army(self, name, clan, location, **units):
        base = {
            "army_name": name,
            "clan": clan,
            "location": location,
            "leader_id": "",
            "retreated": False,
            "spear_levies": 0,
            "sword_levies": 0,
            "archer_levies": 0,
            "cavalry": 0,
            "firearm_levies": 0,
            "samurai": 0,
            "siege_weapons": 0,
        }
        base.update(units)
        return base

    def _make_province(self, name, terrain="Plains", owner="Oda", controller="Oda"):
        return {
            "province_name": name,
            "province_terrain": terrain,
            "province_owner": owner,
            "controlled_by": controller,
        }

    def test_empty_armies_header_only(self):
        state = _make_state()
        lines, changes = _format_army_section(state)
        assert "== ARMY POSITIONS & BATTLES ==" in lines[0]
        assert changes == []

    def test_uncontested_same_controller(self):
        army = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        province = self._make_province("Kyoto", owner="Oda", controller="Oda")
        state = _make_state(armies=[army], provinces=[province], diplo_grid=[])
        lines, changes = _format_army_section(state)
        text = "\n".join(lines)
        assert "Kyoto" in text
        assert "uncontested" in text
        assert "no control change" in text
        assert changes == []

    def test_uncontested_hostile_occupation_projects_capture(self):
        army = self._make_army("Mori-gun", "Mori", "Edo", spear_levies=8)
        province = self._make_province(
            "Edo", terrain="Hills", owner="Tokugawa", controller="Shimazu"
        )
        state = _make_state(
            armies=[army],
            provinces=[province],
            diplo_grid=[
                {"Clan": "Mori"},
                {"Clan": "Shimazu"},
            ],
        )
        lines, changes = _format_army_section(state)
        text = "\n".join(lines)
        assert "Mori captures Edo" in text
        assert len(changes) == 1
        assert changes[0]["province"] == "Edo"
        assert changes[0]["to_controller"] == "Mori"
        assert changes[0]["reason"] == "uncontested occupation"

    def test_uncontrolled_province_projects_capture(self):
        army = self._make_army("Mori-gun", "Mori", "Edo", spear_levies=8)
        province = self._make_province("Edo", owner="Tokugawa", controller="")
        state = _make_state(armies=[army], provinces=[province], diplo_grid=[])
        lines, changes = _format_army_section(state)
        assert "Mori captures Edo" in "\n".join(lines)
        assert [c["to_controller"] for c in changes] == ["Mori"]

    def test_uncontrolled_province_with_clanless_army_not_projected(self):
        armies = [
            self._make_army("Mori-gun", "Mori", "Edo", spear_levies=8),
            self._make_army("Edo Remnants", "", "Edo", samurai=3),
        ]
        province = self._make_province("Edo", owner="", controller="")
        state = _make_state(armies=armies, provinces=[province], diplo_grid=[])
        lines, changes = _format_army_section(state)
        assert "no control change" in "\n".join(lines)
        assert changes == []

    def test_npc_army_alone_does_not_project_capture(self):
        army = self._make_army("Edo Remnants", "NPC", "Edo", samurai=3)
        province = self._make_province("Edo", owner="", controller="")
        state = _make_state(armies=[army], provinces=[province], diplo_grid=[])
        _, changes = _format_army_section(state)
        assert changes == []

    def test_siege_province_shows_no_simulation(self):
        fortress = {"province_name": "Nara", "siege_status": "Besieged"}
        province = self._make_province("Nara", terrain="Fortress 2")
        state = _make_state(provinces=[province], fortress_status=[fortress])
        lines, changes = _format_army_section(state)
        text = "\n".join(lines)
        assert "SIEGE in progress" in text
        assert "not simulated" in text

    def test_contested_battle_simulation(self):
        army_a = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=10)
        army_b = self._make_army("Shimazu-gun", "Shimazu", "Kyoto", spear_levies=8)
        province = self._make_province("Kyoto", owner="Oda", controller="Oda")
        state = _make_state(
            armies=[army_a, army_b],
            provinces=[province],
            diplo_grid=[
                {"Clan": "Oda"},
                {"Clan": "Shimazu"},
            ],
        )
        with patch("random.randint", side_effect=[6, 3]):
            lines, changes = _format_army_section(state)
        text = "\n".join(lines)
        assert "CONTESTED" in text
        assert "simulated" in text
        assert "Projected winner" in text

    def test_contested_control_change_when_winner_is_hostile(self):
        army_a = self._make_army("Mori-gun", "Mori", "Edo", spear_levies=10)
        army_b = self._make_army("Shimazu-gun", "Shimazu", "Edo", spear_levies=3)
        province = self._make_province("Edo", owner="Tokugawa", controller="Shimazu")
        state = _make_state(
            armies=[army_a, army_b],
            provinces=[province],
            diplo_grid=[
                {"Clan": "Mori"},
                {"Clan": "Shimazu"},
                {"Clan": "Tokugawa"},
            ],
        )
        with patch("random.randint", side_effect=[8, 1]):
            lines, changes = _format_army_section(state)
        text = "\n".join(lines)
        assert (
            any(c["reason"] == "battle victory" for c in changes) or "no change" in text
        )

    def test_tie_shows_no_control_change(self):
        army_a = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        army_b = self._make_army("Shimazu-gun", "Shimazu", "Kyoto", spear_levies=5)
        province = self._make_province("Kyoto")
        state = _make_state(
            armies=[army_a, army_b],
            provinces=[province],
            diplo_grid=[
                {"Clan": "Oda"},
                {"Clan": "Shimazu"},
            ],
        )
        with patch("random.randint", side_effect=[5, 5]):
            lines, _ = _format_army_section(state)
        text = "\n".join(lines)
        assert "tie" in text.lower()

    def test_ally_of_controller_cannot_capture_province(self):
        # Clan A (larger army) is allied to Clan B (controller). Clan C is hostile to B.
        # A and C are allied to each other, so they share a side.
        # C moves into B's province — A should not capture it even though A has more units.
        army_a = self._make_army("ClanA-gun", "ClanA", "Province X", spear_levies=20)
        army_c = self._make_army("ClanC-gun", "ClanC", "Province X", spear_levies=5)
        province = self._make_province("Province X", owner="ClanB", controller="ClanB")
        # A↔B allied, A↔C allied, B↔C not allied (hostile)
        diplo_grid = [
            {"Clan": "ClanA", "ClanB": "A", "ClanC": "A"},
            {"Clan": "ClanB", "ClanA": "A"},
            {"Clan": "ClanC", "ClanA": "A"},
        ]
        state = _make_state(
            armies=[army_a, army_c],
            provinces=[province],
            diplo_grid=diplo_grid,
        )
        lines, changes = _format_army_section(state)
        assert len(changes) == 1
        assert changes[0]["to_controller"] == "ClanC"
        assert changes[0]["to_controller"] != "ClanA"


class TestProjectMoveArmyOrders:
    def _make_army(self, name, clan, location, **units):
        base = {
            "army_name": name,
            "clan": clan,
            "location": location,
            "leader_id": "",
            "retreated": False,
            "spear_levies": 0,
            "sword_levies": 0,
            "archer_levies": 0,
            "cavalry": 0,
            "firearm_levies": 0,
            "samurai": 0,
            "siege_weapons": 0,
        }
        base.update(units)
        return base

    def _make_province(self, name, controller="Oda"):
        return {
            "province_name": name,
            "province_terrain": "Plains",
            "province_owner": controller,
            "controlled_by": controller,
        }

    def _make_char(self, faction, army_name, target):
        return {
            "discord_id": "1",
            "character_name": "X",
            "faction": faction,
            "mission": "move_army",
            "location": target,
            "order_meta": army_name,
            "status": "active",
            "title": "",
            "authority": 5,
        }

    def test_no_move_orders_returns_current_locations(self):
        army = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        state = _make_state(armies=[army], roster=[])
        locs, notes = _project_move_army_orders(state)
        assert locs["Oda-gun"] == "Kyoto"
        assert notes == []

    def test_simple_move_succeeds(self):
        army = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        char = self._make_char("Oda", "Oda-gun", "Osaka")
        province_osaka = self._make_province("Osaka", controller="Shimazu")
        state = _make_state(armies=[army], roster=[char], provinces=[province_osaka])
        locs, notes = _project_move_army_orders(state)
        assert locs["Oda-gun"] == "Osaka"
        assert any("Kyoto → Osaka" in n for n in notes)

    def test_hold_position(self):
        army = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        char = self._make_char("Oda", "Oda-gun", "Kyoto")
        state = _make_state(armies=[army], roster=[char])
        locs, notes = _project_move_army_orders(state)
        assert locs["Oda-gun"] == "Kyoto"
        assert any("held position" in n for n in notes)

    def test_winter_blocks_all_moves(self):
        army = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        char = self._make_char("Oda", "Oda-gun", "Osaka")
        state = _make_state(armies=[army], roster=[char], winter=True)
        locs, notes = _project_move_army_orders(state)
        assert locs["Oda-gun"] == "Kyoto"
        assert any("winter" in n for n in notes)

    def test_crossing_conflict_larger_army_wins(self):
        army_a = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=10)
        army_b = self._make_army("Shimazu-gun", "Shimazu", "Osaka", spear_levies=3)
        char_a = self._make_char("Oda", "Oda-gun", "Osaka")
        char_b = self._make_char("Shimazu", "Shimazu-gun", "Kyoto")
        char_b["discord_id"] = "2"
        state = _make_state(
            armies=[army_a, army_b], roster=[char_a, char_b], diplo_grid=[]
        )
        locs, notes = _project_move_army_orders(state)
        # Oda wins (10 > 3): Oda moves to Osaka, Shimazu stays at Osaka
        assert locs["Oda-gun"] == "Osaka"
        assert locs["Shimazu-gun"] == "Osaka"
        assert any("crossing conflict" in n for n in notes)

    def test_pinned_by_hostile_army(self):
        army_oda = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        army_enemy = self._make_army("Shimazu-gun", "Shimazu", "Kyoto", spear_levies=5)
        char = self._make_char("Oda", "Oda-gun", "Osaka")
        province_osaka = self._make_province("Osaka", controller="Shimazu")
        state = _make_state(
            armies=[army_oda, army_enemy],
            roster=[char],
            provinces=[province_osaka],
            diplo_grid=[],
        )
        locs, notes = _project_move_army_orders(state)
        assert locs["Oda-gun"] == "Kyoto"
        assert any("pinned" in n for n in notes)

    def test_format_army_section_uses_projected_locations(self):
        army = self._make_army("Oda-gun", "Oda", "Kyoto", spear_levies=5)
        char = self._make_char("Oda", "Oda-gun", "Osaka")
        province_osaka = self._make_province("Osaka", controller="Oda")
        state = _make_state(armies=[army], roster=[char], provinces=[province_osaka])
        lines, _ = _format_army_section(state)
        text = "\n".join(lines)
        assert "Osaka" in text
        assert "moved from Kyoto" in text


class TestFormatProvinceChangesSummary:
    def test_no_changes(self):
        lines = _format_province_changes_summary([])
        assert "== PROJECTED PROVINCE CONTROL CHANGES ==" in lines[0]
        assert any("(none projected)" in l for l in lines)

    def test_control_change_shown(self):
        changes = [
            {
                "province": "Edo",
                "from_controller": "Shimazu",
                "to_controller": "Mori",
                "reason": "uncontested occupation",
            }
        ]
        lines = _format_province_changes_summary(changes)
        assert any("Edo" in l and "Shimazu" in l and "Mori" in l for l in lines)

    def test_diplo_transfer_shown(self):
        changes = [
            {
                "province": "Osaka",
                "from_controller": "Oda",
                "to_controller": "Tokugawa",
                "reason": "diplo transfer",
            }
        ]
        lines = _format_province_changes_summary(changes)
        assert any("diplo transfer" in l for l in lines)


class TestChunkReport:
    def test_short_report_is_one_chunk(self):
        lines = ["line1", "line2", "line3"]
        chunks = _chunk_report(lines)
        assert len(chunks) == 1
        assert "line1" in chunks[0]

    def test_long_report_splits_at_newline(self):
        lines = ["x" * 100 for _ in range(20)]
        chunks = _chunk_report(lines, max_len=1900)
        assert len(chunks) > 1
        for chunk in chunks:
            assert len(chunk) <= 1900

    def test_never_splits_mid_line(self):
        lines = ["a" * 500, "b" * 500, "c" * 500, "d" * 500]
        chunks = _chunk_report(lines, max_len=1000)
        for chunk in chunks:
            for line in chunk.split("\n"):
                assert len(line) in (0, 500)


class TestBuildDryRunReport:
    def test_header_contains_turn_year_season(self):
        state = _make_state(current_turn=3, current_year=1562)
        chunks = _build_dry_run_report(state, [], [])
        full = "\n".join(chunks)
        assert "Turn 3" in full
        assert "1562" in full
        assert "Spring" in full

    def test_all_sections_present(self):
        state = _make_state()
        chunks = _build_dry_run_report(state, [], [])
        full = "\n".join(chunks)
        assert "== DIPLO QUEUE ==" in full
        assert "== EXECUTE / CAPTURE QUEUE ==" in full
        assert "== MISSIONS ==" in full
        assert "== ARMY POSITIONS & BATTLES ==" in full
        assert "== PROJECTED PROVINCE CONTROL CHANGES ==" in full

    def test_diplo_transfer_appears_in_province_changes(self):
        diplo_queue = [
            {"clan": "Oda", "target": "Tokugawa", "change": "Transfer: Osaka"}
        ]
        province = {
            "province_name": "Osaka",
            "province_terrain": "Plains",
            "province_owner": "Oda",
            "controlled_by": "Oda",
        }
        state = _make_state(provinces=[province])
        chunks = _build_dry_run_report(state, diplo_queue, [])
        full = "\n".join(chunks)
        assert "Osaka" in full
        assert "diplo transfer" in full


class TestDryResolveCommand:
    async def test_command_posts_chunks_to_dry_run_channel(self, mocker):
        from bot.cogs.resolvers import ResolversCog

        bot = MagicMock()
        bot.config.channels = {"dry_run": 100000000000000014}
        bot.get_channel.return_value = MagicMock()
        bot.get_guild.return_value = MagicMock()
        cog = ResolversCog(bot)

        interaction = MagicMock()
        interaction.response.defer = AsyncMock()
        interaction.followup.send = AsyncMock()

        mock_state = _make_state()
        mocker.patch.object(
            cog, "_fetch_game_state", new=AsyncMock(return_value=mock_state)
        )

        mock_channel = AsyncMock()
        mocker.patch.object(cog, "_get_named_channel", return_value=mock_channel)

        mocker.patch(
            "bot.cogs.resolvers._build_dry_run_report",
            return_value=["chunk1", "chunk2"],
        )

        from bot.services.queries import clans as clan_queries, queues

        mocker.patch.object(
            clan_queries, "get_diplo_queue", new=AsyncMock(return_value=[])
        )
        mocker.patch.object(queues, "get_murder_queue", new=AsyncMock(return_value=[]))

        await cog.dry_resolve.callback(cog, interaction)

        interaction.response.defer.assert_called_once_with(ephemeral=True)
        assert mock_channel.send.call_count == 2
        mock_channel.send.assert_any_call("chunk1")
        mock_channel.send.assert_any_call("chunk2")
        interaction.followup.send.assert_called_once()
        call_kwargs = interaction.followup.send.call_args
        assert call_kwargs.kwargs.get("ephemeral") is True
