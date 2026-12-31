# tests/test_reputation.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from tests.conftest import make_mock_db
from bot.cogs.resolvers import _reputation_tier


@pytest.mark.asyncio
async def test_update_clan_reputation_adds_delta():
    mock_db, mock_conn = make_mock_db()
    from bot.services.queries.clans import update_clan_reputation

    await update_clan_reputation(mock_db, "Oda", delta=5)
    mock_conn.execute.assert_called_once()
    call_args = mock_conn.execute.call_args
    assert "reputation_score" in call_args[0][0]
    assert "Oda" in call_args[0]
    assert 5 in call_args[0]


@pytest.mark.asyncio
async def test_get_all_alliances_with_turn_returns_dicts():
    fake_rows = [{"clan": "Oda", "target": "Tokugawa", "established_turn": 3}]
    mock_db, mock_conn = make_mock_db(fetch=fake_rows)
    from bot.services.queries.clans import get_all_alliances_with_turn

    result = await get_all_alliances_with_turn(mock_db)
    mock_conn.fetch.assert_called_once()
    assert result == fake_rows


@pytest.mark.parametrize(
    "score,expected",
    [
        (100, "honorable"),
        (80, "honorable"),
        (79, "respected"),
        (30, "respected"),
        (29, "neutral"),
        (-20, "neutral"),
        (-21, "dishonorable"),
        (-61, "dishonorable"),
        (-62, "pariah"),
        (-100, "pariah"),
    ],
)
def test_reputation_tier(score, expected):
    assert _reputation_tier(score) == expected


def _make_army(samurai=2, sword=3, archer=2, firearm=1, clan="Oda"):
    return {
        "army_name": "Test Army",
        "clan": clan,
        "spear_levies": 0,
        "sword_levies": sword,
        "archer_levies": archer,
        "cavalry": 0,
        "firearm_levies": firearm,
        "samurai": samurai,
        "leader_id": "",
    }


def test_honorable_adds_samurai_and_levy_cs():
    from bot.cogs._resolvers_battles import _calculate_army_cs

    clans = [{"clan_name": "Oda", "reputation_score": 80}]
    knowledge = [{"clan": "Oda", "piety": 0}]
    base = _calculate_army_cs(_make_army(), "Plains", [], knowledge)
    honorable = _calculate_army_cs(_make_army(), "Plains", [], knowledge, clans=clans)
    # +2 samurai (2 * 1) + round((3+2+1)*0.25)=2 levy bonus
    assert honorable == base + 2 + 2


def test_respected_adds_samurai_only():
    from bot.cogs._resolvers_battles import _calculate_army_cs

    clans = [{"clan_name": "Oda", "reputation_score": 50}]
    knowledge = [{"clan": "Oda", "piety": 0}]
    base = _calculate_army_cs(_make_army(), "Plains", [], knowledge)
    respected = _calculate_army_cs(_make_army(), "Plains", [], knowledge, clans=clans)
    assert respected == base + 2  # +1 per samurai, 2 samurai


def test_dishonorable_subtracts_samurai():
    from bot.cogs._resolvers_battles import _calculate_army_cs

    clans = [{"clan_name": "Oda", "reputation_score": -30}]
    knowledge = [{"clan": "Oda", "piety": 0}]
    base = _calculate_army_cs(_make_army(), "Plains", [], knowledge)
    dishon = _calculate_army_cs(_make_army(), "Plains", [], knowledge, clans=clans)
    assert dishon == base - 2


@pytest.mark.asyncio
async def test_slander_no_rep_penalty():
    """Slander no longer applies a reputation penalty to the slanderer's clan."""
    from unittest.mock import patch, AsyncMock

    mock_db, mock_conn = make_mock_db(fetchrow=None)
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ) as mock_rep:
        char = {
            "discord_id": "100",
            "character_name": "Test",
            "faction": "Oda",
            "location": "Kyoto",
            "current_location": "Kyoto",
            "mission": "slander_opponent",
            "order_meta": "200",
            "status": "active",
        }
        target = {
            "discord_id": "200",
            "character_name": "EnemyChar",
            "faction": "Tokugawa",
            "location": "Kyoto",
            "current_location": "Kyoto",
            "mission": "idle",
            "order_meta": "",
            "status": "active",
            "authority": 10,
        }
        state = MagicMock()
        state.roster = [char, target]
        state.clans = [{"clan_name": "Oda", "reputation_score": 0}]
        cog = MagicMock()
        cog.bot.db = mock_db
        cog._get_named_channel.return_value = None
        cog._append_mission_log = AsyncMock()
        cog._post_to_channel = AsyncMock()
        from bot.cogs._resolvers_social import resolve_slander_opponent

        await resolve_slander_opponent(cog, [char], state)
        mock_rep.assert_not_called()


@pytest.mark.asyncio
async def test_promote_clan_applies_rep_bonus():
    from unittest.mock import patch, AsyncMock

    mock_db, _ = make_mock_db()
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ) as mock_rep:
        char = {
            "discord_id": "102",
            "character_name": "Test",
            "faction": "Oda",
            "location": "Kyoto",
            "current_location": "Kyoto",
            "mission": "promote_clan",
            "order_meta": "",
            "status": "active",
        }
        state = MagicMock()
        state.roster = [char]
        state.clans = [{"clan_name": "Oda", "reputation_score": 0}]
        cog = MagicMock()
        cog.bot.db = mock_db
        cog._get_named_channel.return_value = None
        cog._append_mission_log = AsyncMock()
        cog._post_to_channel = AsyncMock()
        from bot.cogs._resolvers_social import resolve_promote_clan

        await resolve_promote_clan(cog, [char], state)
        mock_rep.assert_any_call(mock_db, "Oda", delta=3)


@pytest.mark.asyncio
async def test_reputation_passives_ally_dishonorable_penalty():
    from unittest.mock import patch, AsyncMock

    mock_db, _ = make_mock_db()
    state = MagicMock()
    state.current_turn = 5
    state.current_year = 1560
    state.clans = [
        {"clan_name": "Oda", "reputation_score": 0},
        {"clan_name": "Tokugawa", "reputation_score": -30},  # dishonorable
    ]
    state.diplo_grid = []
    # Oda is at war (to suppress years-at-peace +1), so ally penalty stands alone
    state.clan_relations = [{"clan_a": "Oda", "clan_b": "Shimazu", "state": "at_war"}]
    cog = MagicMock()
    cog.bot.db = mock_db
    # Oda is allied with Tokugawa (dishonorable)
    all_alliances = [{"clan": "Oda", "target": "Tokugawa", "established_turn": 1}]
    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, all_alliances)

    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    assert notify_calls.get("Oda", 0) == -1


@pytest.mark.asyncio
async def test_pariah_cannot_hire_samurai():
    from unittest.mock import AsyncMock

    mock_db, _ = make_mock_db()
    char = {
        "discord_id": "200",
        "character_name": "Test",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "hire_samurai",
        "order_meta": "1",
        "status": "active",
    }
    state = MagicMock()
    state.clans = [{"clan_name": "Oda", "treasury_mon": 20, "reputation_score": -80}]
    state.provinces = [
        {
            "province_name": "Kyoto",
            "province_owner": "Oda",
            "controlled_by": "Oda",
            "building_slot_1": "",
            "building_slot_2": "",
            "building_slot_3": "",
            "building_slot_4": "",
            "building_slot_5": "",
        }
    ]
    state.armies = []
    state.knowledge = [{"clan": "Oda"}]
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._add_levies_to_province_army = AsyncMock(return_value="Oda Army")
    from bot.cogs._resolvers_army import resolve_hire_samurai

    updates, _ = await resolve_hire_samurai(cog, [char], state)
    # Should not recruit — no army update with samurai > 0
    assert not any(
        "samurai" in str(u[1]) and int(u[1].get("samurai", 0)) > 0 for u in updates
    )
    # Should post Pariah message
    cog._post_to_channel.assert_called_once()
    call_msg = cog._post_to_channel.call_args[0][1]
    assert "Pariah" in call_msg


# ─── pillage rep penalty = mon seized ────────────────────────────────────────


@pytest.mark.asyncio
async def test_pillage_rep_penalty_hits_province_owner():
    """Pillaging 5 Mon costs -5 reputation to the province owner, not the pillager."""
    from unittest.mock import patch, AsyncMock

    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._tax_consumed_provinces = set()
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()

    state = MagicMock()
    state.clans = [
        {"clan_name": "Oda", "treasury_mon": 0, "reputation_score": 0},
        {"clan_name": "Shimazu", "treasury_mon": 0, "reputation_score": 0},
    ]
    state.provinces = [
        {
            "province_name": "Mino",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
            "tax_stockpile_current": 5,
        }
    ]
    state.armies = [
        {
            "army_name": "OdaForce",
            "clan": "Oda",
            "location": "Mino",
            "spear_levies": 3,
            "sword_levies": 0,
            "archer_levies": 0,
            "cavalry": 0,
            "firearm_levies": 0,
            "samurai": 0,
        }
    ]
    state.diplo_grid = []
    state.knowledge = []

    with (
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ) as mock_rep,
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            new_callable=AsyncMock,
        ),
        patch("bot.services.queries.clans.update_clans_bulk", new_callable=AsyncMock),
    ):
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._check_pillage(cog, state)

    mock_rep.assert_called_once()
    call = mock_rep.call_args
    assert call.args[1] == "Shimazu"
    delta = call.kwargs.get("delta", call.args[2] if len(call.args) > 2 else None)
    assert delta == -5


# ─── shogunate passive ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_shogunate_passive_awards_plus1_per_turn():
    """The clan holding the Shogunate earns +1 extra rep per turn."""
    from unittest.mock import patch, AsyncMock
    from types import SimpleNamespace

    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        current_turn=5,
        current_year=1560,
        clans=[
            {"clan_name": "Oda", "reputation_score": 50, "consecutive_peace_turns": 0},
            {"clan_name": "Date", "reputation_score": 0, "consecutive_peace_turns": 0},
        ],
        shogun_clan="Oda",
        clan_relations=[],
        provinces=[],
        province_connections=[],
    )

    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, [])

    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    # Oda: +1 peace bonus + +1 shogunate = +2
    assert notify_calls.get("Oda", 0) == 2
    # Date: +1 peace only
    assert notify_calls.get("Date", 0) == 1


# ─── peace streak milestone ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_peace_streak_milestone_fires_at_9():
    """A clan hitting 9 consecutive peace turns gets +3 milestone bonus."""
    from unittest.mock import patch, AsyncMock
    from types import SimpleNamespace

    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        current_turn=15,
        current_year=1560,
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 8}
        ],
        shogun_clan="",
        clan_relations=[],
        provinces=[],
        province_connections=[],
    )

    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, [])

    # +1 peace + +3 milestone = +4
    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    assert notify_calls.get("Oda", 0) == 4


@pytest.mark.asyncio
async def test_peace_streak_no_milestone_at_non_multiple():
    """A clan at 5 consecutive peace turns gets only +1 (no milestone)."""
    from unittest.mock import patch, AsyncMock
    from types import SimpleNamespace

    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        current_turn=10,
        current_year=1560,
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 5}
        ],
        shogun_clan="",
        clan_relations=[],
        provinces=[],
        province_connections=[],
    )

    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ),
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, [])

    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    assert notify_calls.get("Oda", 0) == 1


@pytest.mark.asyncio
async def test_peace_streak_resets_on_war():
    """A clan at war has its consecutive_peace_turns reset to 0."""
    from unittest.mock import patch, AsyncMock
    from types import SimpleNamespace

    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        current_turn=10,
        current_year=1560,
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 7}
        ],
        shogun_clan="",
        clan_relations=[{"clan_a": "Oda", "clan_b": "Date", "state": "at_war"}],
        provinces=[],
        province_connections=[],
    )

    with (
        patch(
            "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
        ),
        patch(
            "bot.services.queries.clans.update_clan", new_callable=AsyncMock
        ) as mock_update,
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ),
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, [])

    # consecutive_peace_turns should be reset to 0 in-memory
    assert state.clans[0]["consecutive_peace_turns"] == 0
    # and written to DB
    reset_calls = [
        c for c in mock_update.call_args_list if "consecutive_peace_turns" in str(c)
    ]
    assert len(reset_calls) >= 1


import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_cog_for_notify():
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.db = MagicMock()
    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    mock_channel = AsyncMock()
    cog._get_named_channel = MagicMock(return_value=mock_channel)
    cog._post_to_channel = AsyncMock()
    return cog, mock_channel


def _make_state_with_clan(clan_name="Oda", rep_score=40):
    from bot.cogs.resolvers import GameState

    clan = {"clan_name": clan_name, "reputation_score": rep_score}
    return (
        GameState(
            roster=[],
            provinces=[],
            province_connections=[],
            armies=[],
            clans=[clan],
            knowledge=[],
            buildings=[],
            diplo_grid=[],
            fortress_status=[],
            current_turn=1,
            current_year=1560,
            shogun_clan="",
        ),
        clan,
    )


@pytest.mark.asyncio
async def test_update_rep_notify_zero_delta_no_op():
    from bot.cogs.resolvers import _update_rep_notify

    cog, _ = _make_cog_for_notify()
    state, clan = _make_state_with_clan(rep_score=40)
    with patch("bot.services.queries.clans.update_clan_reputation") as mock_upd:
        await _update_rep_notify(cog, "Oda", 0, state=state, reason="test")
    mock_upd.assert_not_called()
    cog._post_to_channel.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_rep_notify_writes_db_and_updates_memory():
    from bot.cogs.resolvers import _update_rep_notify

    cog, _ = _make_cog_for_notify()
    state, clan = _make_state_with_clan(rep_score=40)
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ) as mock_upd:
        await _update_rep_notify(cog, "Oda", 5, state=state, reason="test bonus")
    mock_upd.assert_awaited_once_with(cog.bot.db, "Oda", delta=5)
    assert clan["reputation_score"] == 45


@pytest.mark.asyncio
async def test_update_rep_notify_posts_to_orders_channel():
    from bot.cogs.resolvers import _update_rep_notify

    cog, _ = _make_cog_for_notify()
    state, _ = _make_state_with_clan(rep_score=40)
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ):
        await _update_rep_notify(cog, "Oda", -3, state=state, reason="shame")
    cog._get_named_channel.assert_called_with("oda_orders")
    cog._post_to_channel.assert_awaited_once()
    msg = cog._post_to_channel.call_args[0][1]
    assert "shame" in msg
    assert "−3" in msg or "-3" in msg
    assert "37" in msg  # new score


@pytest.mark.asyncio
async def test_update_rep_notify_breakdown_shows_bullets():
    from bot.cogs.resolvers import _update_rep_notify

    cog, _ = _make_cog_for_notify()
    state, _ = _make_state_with_clan(rep_score=40)
    breakdown = [("Peace bonus", 1), ("Shogunate", 1)]
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ):
        await _update_rep_notify(
            cog, "Oda", 2, state=state, reasons_breakdown=breakdown
        )
    msg = cog._post_to_channel.call_args[0][1]
    assert "Peace bonus" in msg
    assert "Shogunate" in msg
    assert "42" in msg  # new score


@pytest.mark.asyncio
async def test_update_rep_notify_no_state_skips_memory_update():
    from bot.cogs.resolvers import _update_rep_notify

    cog, _ = _make_cog_for_notify()
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ) as mock_upd:
        await _update_rep_notify(cog, "Oda", -10, reason="execution")
    mock_upd.assert_awaited_once()
    cog._post_to_channel.assert_awaited_once()
    msg = cog._post_to_channel.call_args[0][1]
    assert "execution" in msg
    assert "−10" in msg or "-10" in msg


@pytest.mark.asyncio
async def test_update_rep_notify_clamps_memory_at_bounds():
    from bot.cogs.resolvers import _update_rep_notify

    cog, _ = _make_cog_for_notify()
    state, clan = _make_state_with_clan(rep_score=98)
    with patch(
        "bot.services.queries.clans.update_clan_reputation", new_callable=AsyncMock
    ):
        await _update_rep_notify(cog, "Oda", 10, state=state, reason="big bonus")
    assert clan["reputation_score"] == 100
