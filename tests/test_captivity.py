"""Capture/execute/prisoner panels, transfer, escape, and recruit-or-revive."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest


@pytest.fixture(autouse=True)
def _no_assists_by_default(mocker):
    """No real escape_assists table in unit tests; tests that need assists patch it."""
    mocker.patch(
        "bot.services.queries.captivity.get_assists", new=AsyncMock(return_value=[])
    )
    mocker.patch(
        "bot.services.queries.captivity.get_all_assists",
        new=AsyncMock(return_value=[]),
    )
    mocker.patch("bot.services.queries.captivity.clear_assists", new=AsyncMock())


@pytest.fixture(autouse=True)
def _capital_under_control(mocker):
    mocker.patch(
        "bot.services.queries.provinces.get_province", new=AsyncMock(return_value=None)
    )
    mocker.patch(
        "bot.services.queries.provinces.get_fortress", new=AsyncMock(return_value=None)
    )


def _bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.config.channels = {}
    bot.db = MagicMock()
    bot.get_channel = MagicMock(return_value=None)
    return bot


def _interaction(user_id=111):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def _cog():
    from bot.cogs.status import StatusCog

    cog = StatusCog(_bot())
    cog._get_own_capital = AsyncMock(
        side_effect=lambda f: {"Hojo": "Musashi", "Satake": "Hitachi"}.get(f, "")
    )
    return cog


def _row(discord_id, name, faction, *, status="active", where="Musashi", **extra):
    return {
        "discord_id": discord_id,
        "character_name": name,
        "faction": faction,
        "status": status,
        "current_location": where,
        "authority": 3,
        "title": "",
        **extra,
    }


DAIMYO = _row("111", "Hojo Ujiyasu", "Hojo", title="Daimyo", authority=5)


def _roster_patches(mocker, roster, entries=(), armies=()):
    by_id = {r["discord_id"]: r for r in roster}
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=lambda _db, did: by_id.get(did)),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=list(roster)),
    )
    mocker.patch(
        "bot.services.queries.queues.get_murder_queue",
        new=AsyncMock(return_value=list(entries)),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies",
        new=AsyncMock(return_value=list(armies)),
    )
    return mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )


# ---------------------------------------------------------------------------
# Target candidates
# ---------------------------------------------------------------------------


async def test_capture_candidates_exclude_prisoners_targeted_and_out_of_reach(mocker):
    roster = [
        DAIMYO,
        _row("2", "Own Far", "Hojo", where="Sagami"),
        _row("3", "Foreign Here", "Satake"),
        _row("4", "Foreign Away", "Satake", where="Hitachi"),
        _row("5", "Our Prisoner", "Satake", status="captured", capturing_clan="Hojo"),
        _row("6", "Already Targeted", "Satake"),
        _row("7", "Dead", "Satake", status="dead"),
        _row("npc:1", "An NPC", "Satake"),
    ]
    _roster_patches(
        mocker,
        roster,
        entries=[
            {"discord_id": "x", "target_discord_id": "6", "entry_type": "capture_done"}
        ],
        armies=[{"leader_id": "3"}],
    )
    targets = await _cog()._target_candidates(DAIMYO, "capture")

    assert [t["name"] for t in targets] == ["Own Far", "Foreign Here"]
    foreign = targets[1]
    assert foreign["foreign"] and foreign["leads_army"]


async def test_execute_candidates_list_prisoners_then_own_queued(mocker):
    roster = [
        DAIMYO,
        _row("2", "Own Member", "Hojo"),
        _row(
            "5",
            "Our Prisoner",
            "Satake",
            status="captured",
            capturing_clan="Hojo",
            where="Odawara",
        ),
        _row("8", "Their Prisoner", "Oda", status="captured", capturing_clan="Satake"),
        _row("9", "Queued Foreigner", "Satake"),
    ]
    _roster_patches(
        mocker,
        roster,
        entries=[
            {
                "discord_id": "111",
                "target_discord_id": "9",
                "entry_type": "execute",
                "secret": True,
            }
        ],
    )
    targets = await _cog()._target_candidates(DAIMYO, "execute")

    assert [t["name"] for t in targets] == [
        "Our Prisoner",
        "Queued Foreigner",
        "Own Member",
    ]
    assert targets[1]["queued"] and targets[1]["queued_secret"]


async def test_besieging_leader_is_not_offered(mocker):
    roster = [DAIMYO, _row("3", "Besieger", "Satake")]
    _roster_patches(
        mocker,
        roster,
        armies=[
            {"leader_id": "3", "location": "Musashi", "clan": "Satake", "samurai": 5}
        ],
    )
    mocker.patch(
        "bot.services.queries.provinces.get_fortress",
        new=AsyncMock(return_value={"siege_status": "Besieged"}),
    )
    assert await _cog()._target_candidates(DAIMYO, "capture") == []


# ---------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------


async def test_capture_command_opens_panel_with_minimum_odds(mocker):
    _roster_patches(mocker, [DAIMYO, _row("3", "Foreign Here", "Satake")])
    cog = _cog()
    interaction = _interaction()

    await cog.capture.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    embed = kwargs["embed"]
    text = "\n".join(f.value for f in embed.fields)
    assert "Foreign Here" in text
    assert "≥ 50%" in text  # 18 − 5 (hidden authority) − 3 foreign = 10/20
    assert kwargs["ephemeral"] is True
    assert kwargs["view"].mode == "capture"


async def test_capture_command_refuses_non_daimyo(mocker):
    _roster_patches(mocker, [{**DAIMYO, "title": "Karo"}])
    cog = _cog()
    interaction = _interaction()
    await cog.capture.callback(cog, interaction)
    assert "Only the **Daimyo**" in interaction.followup.send.call_args.args[0]


def _panel(**overrides):
    from bot.cogs._captivity_views import TargetPanelView

    target = {
        "id": "3",
        "name": "Foreign Here",
        "faction": "Satake",
        "location": "Musashi",
        "foreign": True,
        "leads_army": False,
        "prisoner": False,
        "queued": False,
        "queued_secret": False,
    }
    target.update(overrides)
    return TargetPanelView(
        MagicMock(),
        111,
        mode="execute",
        own_authority=5,
        capital="Musashi",
        targets=[target],
        preselect="3",
    )


def _labels(view):
    return [getattr(i, "label", None) for i in view.children]


async def test_secret_toggle_lowers_shown_minimum():
    view = _panel()
    assert "≥ 50%" in view.embed().fields[1].value
    view.secret = True
    view._build()
    selected = view.embed().fields[-1].value
    assert "Chance at least" in selected and " 30%" in selected
    assert "Secret: On" in _labels(view)


async def test_breakdown_never_shows_target_authority():
    block = _panel().embed().fields[-1].value
    assert "Authority (worst case)" in block
    assert "Your Authority is **5**; theirs is hidden." in block


async def test_queued_target_offers_update_and_cancel():
    labels = _labels(_panel(queued=True))
    assert "Update order" in labels and "Cancel queued execution" in labels
    labels = _labels(_panel())
    assert "Queue execution" in labels and "Cancel queued execution" not in labels


async def test_panel_rejects_other_users():
    view = _panel()
    assert await view.interaction_check(_interaction(user_id=111))
    assert not await view.interaction_check(_interaction(user_id=222))


async def test_confirm_runs_action_and_replaces_controls():
    from bot.cogs._captivity_views import TargetPanelView

    cog = MagicMock(_queue_execution=AsyncMock(return_value="Execution order issued."))
    view = _panel()
    view.cog = cog
    interaction = _interaction()
    await view._on_confirm(interaction)

    cog._queue_execution.assert_awaited_once_with(111, "3", False)
    kwargs = interaction.edit_original_response.call_args.kwargs
    assert kwargs["content"] == "Execution order issued." and kwargs["view"] is None
    assert isinstance(view, TargetPanelView) and view.is_finished()


# ---------------------------------------------------------------------------
# /clan prisoners
# ---------------------------------------------------------------------------

PRISONER = _row(
    "5",
    "Satake Yoshishige",
    "Satake",
    status="captured",
    capturing_clan="Hojo",
    jail_thread_id=555,
)


def _clans(mocker, rows):
    mocker.patch(
        "bot.services.queries.clans.get_all_clans", new=AsyncMock(return_value=rows)
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(
            side_effect=lambda _db, n: next(
                (r for r in rows if r["clan_name"] == n), None
            )
        ),
    )


_CLAN_ROWS = [
    {"clan_name": "Hojo", "capital": "Musashi"},
    {"clan_name": "Satake", "capital": "Hitachi"},
    {"clan_name": "Oda", "capital": "Owari"},
    {"clan_name": "Takeda", "capital": "Kai", "eliminated": True},
]


async def test_prisoners_command_gives_daimyo_controls_and_jail_link(mocker):
    held_elsewhere = _row(
        "6",
        "Hojo Tsunashige",
        "Hojo",
        status="captured",
        capturing_clan="Oda",
        where="Owari",
    )
    _roster_patches(mocker, [DAIMYO, PRISONER, held_elsewhere])
    _clans(mocker, _CLAN_ROWS)
    cog = _cog()
    interaction = _interaction()

    await cog.prisoners.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    embed, view = kwargs["embed"], kwargs["view"]
    assert "<#555>" in embed.fields[0].value
    assert "held by **Oda** at Owari" in embed.fields[1].value
    assert view.clans == ["Oda", "Satake"]  # not Hojo, not eliminated Takeda

    view.selected = "5"
    view._build()
    link = next(i for i in view.children if getattr(i, "url", None))
    assert link.url == "https://discord.com/channels/999/555"
    assert link.style == discord.ButtonStyle.link


async def test_non_daimyo_gets_only_the_assist_panel(mocker):
    from bot.cogs._captivity_views import AssistView

    member = {**DAIMYO, "discord_id": "112", "title": "Karo"}
    _roster_patches(mocker, [member, PRISONER])
    _clans(mocker, _CLAN_ROWS)
    cog = _cog()
    interaction = _interaction(user_id=112)
    await cog.prisoners.callback(cog, interaction)
    view = interaction.followup.send.call_args.kwargs["view"]
    assert isinstance(view, AssistView)
    view.selected = "5"
    view._build()
    assert "Release" not in _labels(view) and "Guard…" not in _labels(view)


async def test_prisoners_command_shows_captive_view_to_prisoner(mocker):
    me = {
        **PRISONER,
        "discord_id": "5",
        "captured_resolves": 7,
        "last_escape_year": None,
    }
    _roster_patches(mocker, [me])
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_year": 1571}),
    )
    cog = _cog()
    interaction = _interaction(user_id=5)
    await cog.prisoners.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    assert kwargs["embed"].title == "You are a prisoner"
    labels = _labels(kwargs["view"])
    assert "Attempt escape (35%)" in labels and "Open jail thread" in labels


async def test_captive_view_hides_escape_after_this_years_attempt(mocker):
    me = {**PRISONER, "captured_resolves": 7, "last_escape_year": 1571}
    _roster_patches(mocker, [me])
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_year": 1571}),
    )
    cog = _cog()
    interaction = _interaction(user_id=5)
    await cog.player_escape.callback(cog, interaction)
    labels = _labels(interaction.followup.send.call_args.kwargs["view"])
    assert not any(l and l.startswith("Attempt escape") for l in labels)


# ---------------------------------------------------------------------------
# Transfer
# ---------------------------------------------------------------------------


async def test_transfer_hands_prisoner_to_new_captor_and_moves_them(mocker):
    update = _roster_patches(
        mocker,
        [DAIMYO, PRISONER],
        entries=[
            {"discord_id": "111", "target_discord_id": "5", "entry_type": "execute"}
        ],
    )
    _clans(mocker, _CLAN_ROWS)
    delete = mocker.patch(
        "bot.services.queries.queues.delete_murder_entry", new=AsyncMock()
    )
    create = mocker.patch(
        "bot.cogs.status._create_jail_thread", new=AsyncMock(return_value="Owari")
    )
    cog = _cog()
    cog.bot.get_guild = MagicMock(return_value=MagicMock())

    msg = await cog._transfer_prisoner(111, "5", "Oda")

    assert "handed to **Oda**" in msg and "Owari" in msg
    delete.assert_awaited_once_with(cog.bot.db, "111", "5")
    assert update.await_args_list[0].kwargs == {
        "capturing_clan": "Oda",
        "escape_guard_mon": 0,
        "escape_guard_paid": 0,
    }
    assert update.await_args_list[1].kwargs == {"current_location": "Owari"}
    assert create.await_args.args[2:5] == ("5", "Satake Yoshishige", "Oda")
    assert create.await_args.kwargs["held_at"] == "Owari"


@pytest.mark.parametrize(
    "clan, expected",
    [
        ("Hojo", "already held by your clan"),
        ("Satake", "use **Release** instead"),
        ("Takeda", "not an active clan"),
    ],
)
async def test_transfer_refusals(mocker, clan, expected):
    update = _roster_patches(mocker, [DAIMYO, PRISONER])
    _clans(mocker, _CLAN_ROWS)
    msg = await _cog()._transfer_prisoner(111, "5", clan)
    assert expected in msg
    update.assert_not_called()


async def test_transfer_refused_for_someone_elses_prisoner(mocker):
    _roster_patches(mocker, [DAIMYO, {**PRISONER, "capturing_clan": "Oda"}])
    msg = await _cog()._transfer_prisoner(111, "5", "Oda")
    assert "not held by your clan" in msg


# ---------------------------------------------------------------------------
# Escape
# ---------------------------------------------------------------------------


def _escape_setup(mocker, me, roll):
    update = _roster_patches(mocker, [me])
    _clans(mocker, _CLAN_ROWS)
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_year": 1571}),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[
                {"province_name": "Hitachi", "controlled_by": "Satake"},
                {"province_name": "Musashi", "controlled_by": "Hojo"},
            ]
        ),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=[]),
    )
    mocker.patch("bot.cogs.status.random.randint", return_value=roll)
    mocker.patch(
        "bot.services.queries.captivity.get_assists", new=AsyncMock(return_value=[])
    )
    mocker.patch("bot.services.queries.captivity.clear_assists", new=AsyncMock())
    cog = _cog()
    cog.bot.cogs = {"ResolversCog": MagicMock(_lift_prisoner_restrictions=AsyncMock())}
    return cog, update


async def test_escape_success_frees_prisoner_and_sends_them_home(mocker):
    me = {**PRISONER, "captured_resolves": 7, "last_escape_year": None}
    cog, update = _escape_setup(mocker, me, roll=35)

    msg = await cog._attempt_escape(5)

    assert "escaped" in msg and "Hitachi" in msg
    assert update.await_args_list[0].kwargs == {"last_escape_year": 1571}
    freed = update.await_args_list[1].kwargs
    assert freed["status"] == "active" and freed["capturing_clan"] is None
    assert freed["current_location"] == "Hitachi"
    assert freed["captured_resolves"] == 0
    cog.bot.cogs["ResolversCog"]._lift_prisoner_restrictions.assert_awaited_once()


async def test_escape_failure_uses_up_the_year(mocker):
    me = {**PRISONER, "captured_resolves": 7, "last_escape_year": None}
    cog, update = _escape_setup(mocker, me, roll=36)

    msg = await cog._attempt_escape(5)

    assert "failed" in msg
    update.assert_awaited_once_with(cog.bot.db, "5", last_escape_year=1571)


async def test_escape_only_once_per_year(mocker):
    me = {**PRISONER, "captured_resolves": 7, "last_escape_year": 1571}
    cog, update = _escape_setup(mocker, me, roll=1)
    assert "already tried" in await cog._attempt_escape(5)
    update.assert_not_called()


async def test_increment_captured_resolves_targets_captured_only():
    from bot.services.queries.characters import increment_captured_resolves
    from tests.conftest import make_mock_db

    db, conn = make_mock_db()
    await increment_captured_resolves(db)
    sql = conn.execute.await_args.args[0]
    assert "captured_resolves = captured_resolves + 1" in sql
    assert "status = 'captured'" in sql


# ---------------------------------------------------------------------------
# Recruit or revive
# ---------------------------------------------------------------------------


async def _run_recruit(mocker, roster, rep=0):
    from bot.cogs.econ_orders import EconOrdersCog

    cog = EconOrdersCog(_bot())
    invoker = _row("123", "Nobunaga", "Oda", title="Daimyo")
    cog._resolve_target = AsyncMock(return_value=invoker)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock(return_value=None)
    cog._get_own_capital = AsyncMock(return_value="Owari")
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={"learning": 4, "expansion": 0}),
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"shogun_clan": ""}),
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"reputation_score": rep}),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[invoker, *roster]),
    )
    interaction = _interaction(user_id=123)
    await cog.recruit_character.callback(cog, interaction)
    return cog, interaction


async def test_recruit_offers_revive_when_players_are_dead(mocker):
    dead = _row("77", "Kaito", "Hojo", status="dead")
    dead_npc = _row("npc:abc", "Old Retainer", "Oda", status="dead")
    cog, interaction = await _run_recruit(mocker, [dead, dead_npc])

    cog._set_character_mission.assert_not_called()  # waits for a choice
    kwargs = interaction.followup.send.call_args.kwargs
    assert "Kaito" in kwargs["embed"].fields[1].value
    assert "Old Retainer" not in kwargs["embed"].fields[1].value
    assert "**4 Mon**" in kwargs["embed"].description

    msg = await kwargs["view"].on_choice("77")
    assert "**Kaito** will be revived into **Oda**" in msg
    assert cog._set_character_mission.await_args.kwargs["order_meta"] == "revive:77"

    await kwargs["view"].on_choice(None)
    assert cog._set_character_mission.await_args.kwargs["order_meta"] == ""


async def test_recruit_without_dead_players_sets_order_immediately(mocker):
    cog, interaction = await _run_recruit(mocker, [])
    cog._set_character_mission.assert_awaited_once()
    assert "Recruit Character" in interaction.followup.send.call_args.args[0]


def _revive_state(target_status="dead"):
    from bot.cogs.resolvers import GameState

    recruiter = {
        "discord_id": "r1",
        "character_name": "Recruiter",
        "faction": "Oda",
        "location": "Owari",
        "current_location": "Owari",
        "mission": "recruit_character",
        "order_meta": "revive:77",
        "status": "active",
    }
    dead = {
        "discord_id": "77",
        "character_name": "Kaito",
        "faction": "Hojo",
        "status": target_status,
        "title": "Karo",
        "authority": 6,
    }
    state = GameState(
        clans=[
            {"clan_name": "Oda", "capital": "Owari", "treasury_mon": 10},
            {"clan_name": "Hojo", "capital": "Musashi"},
        ],
        knowledge=[{"clan": "Oda", "expansion": 0}],
        roster=[recruiter, dead],
    )
    return state, recruiter, dead


def _revive_cog(member):
    cog = MagicMock()
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    guild = MagicMock()
    hojo, oda = MagicMock(), MagicMock()
    hojo.name, oda.name = "Hojo", "Oda"
    guild.roles = [hojo, oda]
    cog.bot.get_guild = MagicMock(return_value=guild)
    cog._resolve_guild_member = AsyncMock(return_value=member)
    return cog, hojo, oda


async def test_revive_brings_dead_player_into_clan_and_swaps_roles():
    from bot.cogs._resolvers_econ import resolve_recruit_character

    state, recruiter, dead = _revive_state()
    member = MagicMock(remove_roles=AsyncMock(), add_roles=AsyncMock())
    cog, hojo, oda = _revive_cog(member)
    member.roles = [hojo]

    with (
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as upd,
        patch(
            "bot.services.queries.characters.upsert_character", new=AsyncMock()
        ) as ups,
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()) as mon,
    ):
        await resolve_recruit_character(cog, [recruiter], state)

    ups.assert_not_called()  # no NPC created
    fields = upd.await_args.kwargs
    assert fields["status"] == "active" and fields["faction"] == "Oda"
    assert fields["title"] == "" and fields["authority"] == 0
    assert fields["current_location"] == "Owari"
    assert dead["status"] == "active"
    member.remove_roles.assert_awaited_once()
    assert member.remove_roles.await_args.args == (hojo,)
    member.add_roles.assert_awaited_once()
    assert mon.await_args.args[1] == [("Oda", {"treasury_mon": 6})]


@pytest.mark.parametrize("status, member", [("active", MagicMock()), ("dead", None)])
async def test_revive_fails_without_charge(status, member):
    from bot.cogs._resolvers_econ import resolve_recruit_character

    state, recruiter, _ = _revive_state(target_status=status)
    cog, _, _ = _revive_cog(member)
    with (
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as upd,
        patch(
            "bot.services.queries.characters.upsert_character", new=AsyncMock()
        ) as ups,
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()) as mon,
    ):
        await resolve_recruit_character(cog, [recruiter], state)

    upd.assert_not_called()
    ups.assert_not_called()
    mon.assert_not_called()
    assert "No Mon was spent" in cog._post_to_channel.await_args.args[1]


async def test_high_authority_prisoner_escapes_faster(mocker):
    me = {
        **PRISONER,
        "authority": 200,
        "captured_resolves": 3,
        "last_escape_year": None,
    }
    cog, _ = _escape_setup(mocker, me, roll=75)
    assert "escaped" in await cog._attempt_escape(5)  # 3 × 25% = 75%


async def test_capture_keeps_target_authority(mocker):
    _roster_patches(mocker, [DAIMYO, _row("3", "Foreign Here", "Satake", authority=40)])
    update = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )
    mocker.patch("bot.services.queries.queues.add_murder_entry", new=AsyncMock())
    mocker.patch(
        "bot.cogs.status._create_jail_thread", new=AsyncMock(return_value="Musashi")
    )
    mocker.patch("bot.cogs.status.random.randint", return_value=1)
    assert "captured" in await _cog()._attempt_capture(111, "3", False)
    assert "authority" not in update.await_args_list[0].kwargs


# ---------------------------------------------------------------------------
# Guards
# ---------------------------------------------------------------------------


def _guard_setup(mocker, prisoner, treasury=10):
    update = _roster_patches(mocker, [DAIMYO, prisoner])
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Hojo", "treasury_mon": treasury}),
    )
    pay = mocker.patch("bot.services.queries.clans.update_clan", new=AsyncMock())
    return update, pay


async def test_guard_charges_this_turn_up_front(mocker):
    update, pay = _guard_setup(mocker, PRISONER)
    msg = await _cog()._set_escape_guard(111, "5", 6)
    assert "cut by **15%**" in msg and "−6 Mon now" in msg
    pay.assert_awaited_once_with(mocker.ANY, "Hojo", treasury_mon=4)
    assert update.await_args.kwargs == {"escape_guard_mon": 6, "escape_guard_paid": 6}


async def test_raising_guard_mid_turn_pays_only_the_difference(mocker):
    update, pay = _guard_setup(
        mocker, {**PRISONER, "escape_guard_mon": 4, "escape_guard_paid": 4}
    )
    await _cog()._set_escape_guard(111, "5", 10)
    assert pay.await_args.kwargs == {"treasury_mon": 4}  # paid 6 more


async def test_lowering_then_raising_guard_does_not_charge_twice(mocker):
    update, pay = _guard_setup(
        mocker, {**PRISONER, "escape_guard_mon": 2, "escape_guard_paid": 8}
    )
    msg = await _cog()._set_escape_guard(111, "5", 8)
    pay.assert_not_called()
    assert "already paid this turn" in msg
    assert update.await_args.kwargs == {"escape_guard_mon": 8, "escape_guard_paid": 8}


async def test_standing_guards_down_gives_no_refund(mocker):
    update, pay = _guard_setup(
        mocker, {**PRISONER, "escape_guard_mon": 6, "escape_guard_paid": 6}
    )
    msg = await _cog()._set_escape_guard(111, "5", 0)
    pay.assert_not_called()
    assert "Nothing is refunded" in msg
    assert update.await_args.kwargs == {"escape_guard_mon": 0, "escape_guard_paid": 6}


@pytest.mark.parametrize("mon, expected", [(3, "multiples of 2"), (42, "up to 40")])
async def test_guard_levels_must_be_valid(mocker, mon, expected):
    update, _ = _guard_setup(mocker, PRISONER)
    assert expected in await _cog()._set_escape_guard(111, "5", mon)
    update.assert_not_called()


async def test_guard_refused_when_clan_cannot_pay(mocker):
    update, pay = _guard_setup(mocker, PRISONER, treasury=3)
    assert "needs **4 Mon**" in await _cog()._set_escape_guard(111, "5", 4)
    pay.assert_not_called()
    update.assert_not_called()


async def test_resolve_renews_guards_and_lowers_unaffordable_ones():
    from bot.cogs.resolvers import _renew_escape_guards

    cog = MagicMock()
    cog._post_to_channel = AsyncMock()
    roster = [
        {
            **PRISONER,
            "character_name": "A",
            "discord_id": "a",
            "escape_guard_mon": 6,
            "escape_guard_paid": 6,
        },
        {
            **PRISONER,
            "character_name": "B",
            "discord_id": "b",
            "escape_guard_mon": 6,
            "escape_guard_paid": 6,
        },
        {
            **PRISONER,
            "character_name": "C",
            "discord_id": "c",
            "escape_guard_mon": 0,
            "escape_guard_paid": 4,
        },
    ]
    with (
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=roster),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            new=AsyncMock(return_value=[{"clan_name": "Hojo", "treasury_mon": 9}]),
        ),
        patch(
            "bot.services.queries.characters.update_character", new=AsyncMock()
        ) as update,
        patch("bot.services.queries.clans.update_clan", new=AsyncMock()) as pay,
    ):
        await _renew_escape_guards(cog)

    levels = {c.args[1]: c.kwargs for c in update.await_args_list}
    assert levels["a"] == {"escape_guard_mon": 6, "escape_guard_paid": 6}
    assert levels["b"] == {"escape_guard_mon": 2, "escape_guard_paid": 2}  # 3 Mon left
    assert levels["c"] == {"escape_guard_mon": 0, "escape_guard_paid": 0}
    assert pay.await_args.kwargs == {"treasury_mon": 1}
    message = cog._post_to_channel.await_args.args[1]
    assert "8 Mon" in message and "**B** (6 → 2 Mon)" in message


# ---------------------------------------------------------------------------
# Assist escape
# ---------------------------------------------------------------------------

HELD_MEMBER = _row(
    "5",
    "Hojo Tsunashige",
    "Hojo",
    status="captured",
    capturing_clan="Oda",
    where="Owari",
    captured_resolves=4,
    authority=0,
)
# A member of the captor clan (Oda), who may betray it by helping the prisoner.
MEMBER = _row("112", "Oda Nobukane", "Oda", authority=25)


async def test_member_can_assist_and_stop_assisting(mocker):
    _roster_patches(mocker, [MEMBER, HELD_MEMBER])
    add = mocker.patch("bot.services.queries.captivity.add_assist", new=AsyncMock())
    remove = mocker.patch(
        "bot.services.queries.captivity.remove_assist", new=AsyncMock()
    )
    cog = _cog()

    msg = await cog._set_escape_assist(112, "5", True)
    assert "+10%" in msg and "75%" in msg and "betrayed" in msg  # Authority 25
    add.assert_awaited_once_with(cog.bot.db, "5", "112")

    assert "no longer assisting" in await cog._set_escape_assist(112, "5", False)
    remove.assert_awaited_once_with(cog.bot.db, "5", "112")


@pytest.mark.parametrize(
    "who, expected",
    [
        ({**MEMBER, "title": "Daimyo"}, "A Daimyo cannot assist"),
        ({**MEMBER, "faction": "Hojo"}, "not held by your clan"),
        ({**MEMBER, "faction": "Satake"}, "not held by your clan"),
        ({**MEMBER, "status": "captured"}, "dead or captured"),
    ],
)
async def test_assist_refusals(mocker, who, expected):
    _roster_patches(mocker, [who, HELD_MEMBER])
    add = mocker.patch("bot.services.queries.captivity.add_assist", new=AsyncMock())
    assert expected in await _cog()._set_escape_assist(112, "5", True)
    add.assert_not_called()


async def test_prisoners_command_offers_assist_for_own_clans_prisoners(mocker):
    _roster_patches(mocker, [MEMBER, HELD_MEMBER])
    _clans(mocker, _CLAN_ROWS)
    mocker.patch(
        "bot.services.queries.captivity.get_all_assists",
        new=AsyncMock(return_value=[{"prisoner_id": "5", "assister_id": "112"}]),
    )
    cog = _cog()
    interaction = _interaction(user_id=112)
    await cog.prisoners.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    embed, view = kwargs["embed"], kwargs["view"]
    assert "you are secretly helping them" in embed.fields[0].value
    assert "betrays your clan" in embed.fields[2].value
    assert "+10%" in embed.fields[2].value and "75%" in embed.fields[2].value
    view.selected = "5"
    view._build()
    assert "Stop assisting" in _labels(view)


async def test_daimyo_never_sees_who_is_helping(mocker):
    daimyo = _row("111", "Oda Nobunaga", "Oda", title="Daimyo")
    _roster_patches(mocker, [daimyo, MEMBER, HELD_MEMBER])
    _clans(mocker, _CLAN_ROWS)
    mocker.patch(
        "bot.services.queries.captivity.get_all_assists",
        new=AsyncMock(return_value=[{"prisoner_id": "5", "assister_id": "112"}]),
    )
    cog = _cog()
    interaction = _interaction(user_id=111)
    await cog.prisoners.callback(cog, interaction)
    embed = interaction.followup.send.call_args.kwargs["embed"]
    assert "helping" not in "\n".join(f.value for f in embed.fields)


async def test_members_cannot_assist_their_own_clanmates_held_elsewhere(mocker):
    held_elsewhere = {**HELD_MEMBER, "faction": "Oda", "capturing_clan": "Hojo"}
    _roster_patches(mocker, [MEMBER, held_elsewhere])
    _clans(mocker, _CLAN_ROWS)
    cog = _cog()
    interaction = _interaction(user_id=112)
    await cog.prisoners.callback(cog, interaction)
    assert "view" not in interaction.followup.send.call_args.kwargs
    assert "not held by your clan" in await cog._set_escape_assist(112, "5", True)


def _assisted_escape(mocker, helpers, rolls):
    me = {**HELD_MEMBER, "last_escape_year": None}
    update = _roster_patches(mocker, [me, *helpers])
    _clans(mocker, _CLAN_ROWS)
    mocker.patch(
        "bot.services.queries.captivity.get_assists",
        new=AsyncMock(return_value=[h["discord_id"] for h in helpers]),
    )
    clear = mocker.patch(
        "bot.services.queries.captivity.clear_assists", new=AsyncMock()
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_year": 1571}),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(
            return_value=[{"province_name": "Musashi", "controlled_by": "Hojo"}]
        ),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=[]),
    )
    mocker.patch("bot.cogs.status.random.randint", side_effect=rolls)
    cog = _cog()
    cog.bot.cogs = {"ResolversCog": MagicMock(_lift_prisoner_restrictions=AsyncMock())}
    posts = []
    cog._post = AsyncMock(side_effect=lambda key, msg: posts.append((key, msg)))
    return cog, update, clear, posts


async def test_assisted_escape_uses_bonus_and_may_reveal_helpers(mocker):
    # Oda holds the Hojo prisoner; these Oda members betray Oda.
    weak = _row("112", "Weak Helper", "Oda", authority=10)  # +4%, 90% reveal
    strong = _row(
        "113", "Strong Helper", "Oda", authority=100
    )  # +16% (capped total 20), 0% reveal
    # base = 4 resolves × 5% = 20; assist = min(20, 4 + 20) = 20 → 40%
    cog, update, clear, posts = _assisted_escape(
        mocker, [weak, strong], rolls=[40, 90, 1]
    )

    msg = await cog._attempt_escape(5)

    assert "escaped" in msg and "needed ≤ 40" in msg
    clear.assert_awaited_once_with(cog.bot.db, "5")
    oda_posts = [m for k, m in posts if k == "oda_orders"]
    assert any("Betrayal" in m and "**Weak Helper**" in m for m in oda_posts)
    assert not any("Strong Helper" in m for m in oda_posts)


async def test_failed_escape_never_reveals_helpers(mocker):
    helper = _row("112", "Helper", "Oda", authority=0)
    cog, update, clear, posts = _assisted_escape(mocker, [helper], rolls=[100])

    assert "failed" in await cog._attempt_escape(5)
    assert not any("helped" in m for _, m in posts)
    clear.assert_not_called()


async def test_captive_view_shows_assist_and_guard_breakdown(mocker):
    me = {**HELD_MEMBER, "escape_guard_mon": 4, "last_escape_year": None}
    _roster_patches(mocker, [me, MEMBER])
    mocker.patch(
        "bot.services.queries.captivity.get_assists",
        new=AsyncMock(return_value=["112"]),
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_year": 1571}),
    )
    cog = _cog()
    interaction = _interaction(user_id=5)
    await cog.player_escape.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    escape = kwargs["embed"].fields[-1].value
    # base 20 + assist 10 − guard 10 = 20
    assert "+10%" in escape and "−10%" in escape and "(1 helper," in escape
    assert "Attempt escape (20%)" in _labels(kwargs["view"])


async def test_rescue_infiltrator_boosts_escape_and_both_go_home(mocker):
    rescuer = _row(
        "114",
        "Hojo Rescuer",
        "Hojo",
        where="Owari",
        mission="infiltrate_province",
        location="Owari",
        order_meta="",
        authority=25,
    )
    cog, update, clear, posts = _assisted_escape(mocker, [], rolls=[95])
    # _assisted_escape's roster has no rescuer; patch it in.
    me = {**HELD_MEMBER, "last_escape_year": None}
    _roster_patches(mocker, [me, rescuer])
    update = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )

    msg = await cog._attempt_escape(5)

    assert "needed ≤ 95" in msg  # base 20 + rescue 75 (Authority 25)
    moved = {c.args[1]: c.kwargs for c in update.await_args_list}
    assert moved["5"]["current_location"] == "Musashi"
    assert moved["114"] == {
        "current_location": "Musashi",
        "location": "",
        "mission": "",
        "order_meta": "",
    }
    assert any("Hojo Rescuer" in m for k, m in posts if k == "hojo_orders")


async def test_captive_view_shows_rescue_line(mocker):
    rescuer = _row(
        "114",
        "Hojo Rescuer",
        "Hojo",
        where="Owari",
        mission="infiltrate_province",
        location="Owari",
    )
    me = {**HELD_MEMBER, "last_escape_year": None}
    _roster_patches(mocker, [me, rescuer])
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"current_year": 1571}),
    )
    cog = _cog()
    interaction = _interaction(user_id=5)
    await cog.player_escape.callback(cog, interaction)
    kwargs = interaction.followup.send.call_args.kwargs
    # Authority 3 → 25 + 6 = +31%; base 20 → 51%
    assert "+31%" in kwargs["embed"].fields[-1].value
    assert "Attempt escape (51%)" in _labels(kwargs["view"])


async def test_instant_capture_mutes_prisoner_channels_at_once(mocker):
    """A /clan capture prisoner must not keep writing in clan chat until resolve."""
    _roster_patches(mocker, [DAIMYO, _row("3", "Foreign Here", "Satake")])
    mocker.patch("bot.services.queries.characters.update_character", new=AsyncMock())
    mocker.patch("bot.services.queries.queues.add_murder_entry", new=AsyncMock())
    mocker.patch(
        "bot.cogs.status._create_jail_thread", new=AsyncMock(return_value="Musashi")
    )
    mocker.patch("bot.cogs.status.random.randint", return_value=1)
    cog = _cog()
    resolvers = MagicMock(_restrict_new_prisoner=AsyncMock())
    cog.bot.cogs = {"ResolversCog": resolvers}

    assert "captured" in await cog._attempt_capture(111, "3", False)
    resolvers._restrict_new_prisoner.assert_awaited_once()
    assert resolvers._restrict_new_prisoner.await_args.args[0]["discord_id"] == "3"
