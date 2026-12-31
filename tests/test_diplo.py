import pytest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from tests.conftest import make_mock_db

# ─── existing tests ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_clan_relations_empty():
    mock_db, mock_conn = make_mock_db(fetch=[])
    from bot.services.queries.diplomacy import get_all_relations

    result = await get_all_relations(mock_db)
    assert result == []


@pytest.mark.asyncio
async def test_set_relation_calls_upsert():
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    from bot.services.queries.diplomacy import set_relation

    await set_relation(mock_db, "Oda", "Tokugawa", "allied", established_turn=3)
    mock_conn.execute.assert_called_once()


@pytest.mark.asyncio
async def test_create_war_opportunity_calls_insert():
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    from bot.services.queries.diplomacy import create_war_opportunity

    await create_war_opportunity(
        mock_db, "Shimazu", "Oda", "Tokugawa", "allied", created_turn=5, expires_turn=6
    )
    mock_conn.execute.assert_called_once()
    args = mock_conn.execute.call_args.args
    assert "INSERT INTO pending_war_opportunities" in args[0]
    assert args[1:] == ("Shimazu", "Oda", "Tokugawa", "allied", 5, 6)


@pytest.mark.asyncio
async def test_create_war_opportunity_conflict_target_includes_enemy_clan():
    """PK is (clan, ally_clan, enemy_clan) — the ON CONFLICT target must match,
    or two opportunities sharing a clan+ally but differing by enemy would
    collide (e.g. one clan declaring war on two different targets same turn)."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    from bot.services.queries.diplomacy import create_war_opportunity

    await create_war_opportunity(
        mock_db, "Shimazu", "Oda", "Tokugawa", "allied", created_turn=5, expires_turn=6
    )
    query = mock_conn.execute.call_args.args[0]
    assert "ON CONFLICT (clan, ally_clan, enemy_clan)" in query


@pytest.mark.asyncio
async def test_get_war_opportunities_for_clan():
    mock_db, mock_conn = make_mock_db(
        fetch=[
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 5,
                "expires_turn": 6,
            }
        ]
    )
    from bot.services.queries.diplomacy import get_war_opportunities_for_clan

    result = await get_war_opportunities_for_clan(mock_db, "Shimazu")
    assert result == [
        {
            "clan": "Shimazu",
            "ally_clan": "Oda",
            "enemy_clan": "Tokugawa",
            "bond_type": "allied",
            "created_turn": 5,
            "expires_turn": 6,
        }
    ]


@pytest.mark.asyncio
async def test_get_all_war_opportunities():
    mock_db, mock_conn = make_mock_db(fetch=[{"clan": "Shimazu"}])
    from bot.services.queries.diplomacy import get_all_war_opportunities

    result = await get_all_war_opportunities(mock_db)
    assert result == [{"clan": "Shimazu"}]


@pytest.mark.asyncio
async def test_delete_war_opportunities_calls_delete():
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    from bot.services.queries.diplomacy import delete_war_opportunities

    await delete_war_opportunities(mock_db, "Shimazu", ["Oda", "Tokugawa"])
    mock_conn.execute.assert_called_once()
    args = mock_conn.execute.call_args.args
    assert "DELETE FROM pending_war_opportunities" in args[0]
    assert args[1] == "Shimazu"
    assert args[2] == ["Oda", "Tokugawa"]


@pytest.mark.asyncio
async def test_declare_war_queues_entry():
    from unittest.mock import AsyncMock, MagicMock, patch

    mock_db, mock_conn = make_mock_db(
        fetchrow={
            "discord_id": "1",
            "faction": "Oda",
            "title": "Daimyo",
            "status": "active",
            "current_location": "Kyoto",
            "character_name": "Nobunaga",
            "mission": "",
            "location": "",
        }
    )
    mock_conn.execute = AsyncMock()
    bot = MagicMock()
    bot.db = mock_db
    bot.config = MagicMock()
    bot.config.admin_user_ids = []
    bot.game_locked = False

    interaction = MagicMock()
    interaction.user.id = 1
    interaction.guild_id = 12345
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    from bot.cogs.diplo_cog import DiploCog

    cog = DiploCog(bot)
    with patch(
        "bot.services.queries.clans.get_clan",
        new_callable=AsyncMock,
        return_value={"clan_name": "Tokugawa", "capital": "Edo"},
    ):
        with patch(
            "bot.services.queries.characters.get_character",
            new_callable=AsyncMock,
            return_value={
                "discord_id": "1",
                "faction": "Oda",
                "title": "Daimyo",
                "status": "active",
            },
        ):
            with patch(
                "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
            ) as mock_add:
                await cog.declare_war.callback(cog, interaction, target_clan="Tokugawa")
                mock_add.assert_called_once()


@pytest.mark.asyncio
async def test_diplo_cancel_removes_entry():
    from unittest.mock import AsyncMock, MagicMock, patch

    mock_db, mock_conn = make_mock_db(
        fetchrow={
            "discord_id": "1",
            "faction": "Oda",
            "title": "Daimyo",
            "status": "active",
            "character_name": "Nobunaga",
        }
    )
    mock_conn.execute = AsyncMock()
    bot = MagicMock()
    bot.db = mock_db
    bot.config = MagicMock()
    bot.config.admin_user_ids = []
    bot.game_locked = False

    interaction = MagicMock()
    interaction.user.id = 1
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    from bot.cogs.diplo_cog import DiploCog

    cog = DiploCog(bot)
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value={
            "discord_id": "1",
            "faction": "Oda",
            "title": "Daimyo",
            "status": "active",
        },
    ):
        with patch(
            "bot.services.queries.clans.cancel_diplo_entry", new_callable=AsyncMock
        ) as mock_cancel:
            await cog.cancel_diplo.callback(
                cog, interaction, action_type="declare_war", target_clan="Tokugawa"
            )
            mock_cancel.assert_called_once()


# ─── helpers ──────────────────────────────────────────────────────────────────


def _daimyo_char(faction="Oda", title="Daimyo", status="active"):
    return {
        "discord_id": "1",
        "faction": faction,
        "title": title,
        "status": status,
        "character_name": "Nobunaga",
    }


def _make_diplo_cog():
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    bot = MagicMock()
    bot.db = mock_db
    bot.config.admin_user_ids = []
    bot.game_locked = False
    from bot.cogs.diplo_cog import DiploCog

    return DiploCog(bot)


def _make_interaction():
    i = MagicMock()
    i.user.id = 1
    i.guild_id = 12345
    i.response.defer = AsyncMock()
    i.followup.send = AsyncMock()
    return i


def _resolver_cog(mock_db=None):
    if mock_db is None:
        mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    return cog


def _queue_patches(
    stack,
    *,
    queue,
    all_relations=None,
    gs=None,
    get_clan_return=None,
    opportunities=None,
    roster=None,
):
    """Enter standard patches for _process_diplo_queue tests via ExitStack."""
    if all_relations is None:
        all_relations = []
    if gs is None:
        gs = {"current_turn": 5, "shogun_clan": ""}
    if get_clan_return is None:
        get_clan_return = {"reputation_score": 0}
    if opportunities is None:
        opportunities = {}
    if roster is None:
        roster = []

    async def _get_opportunities(db, clan):
        return opportunities.get(clan, [])

    return {
        "queue": stack.enter_context(
            patch(
                "bot.services.queries.clans.get_diplo_queue",
                new_callable=AsyncMock,
                return_value=queue,
            )
        ),
        "clear": stack.enter_context(
            patch(
                "bot.services.queries.clans.clear_diplo_queue", new_callable=AsyncMock
            )
        ),
        "all_rels": stack.enter_context(
            patch(
                "bot.services.queries.diplomacy.get_all_relations",
                new_callable=AsyncMock,
                return_value=all_relations,
            )
        ),
        "gs": stack.enter_context(
            patch(
                "bot.services.queries.game_state.get_game_state",
                new_callable=AsyncMock,
                return_value=gs,
            )
        ),
        "set_rel": stack.enter_context(
            patch("bot.services.queries.diplomacy.set_relation", new_callable=AsyncMock)
        ),
        "del_rel": stack.enter_context(
            patch(
                "bot.services.queries.diplomacy.delete_relation", new_callable=AsyncMock
            )
        ),
        "create_opp": stack.enter_context(
            patch(
                "bot.services.queries.diplomacy.create_war_opportunity",
                new_callable=AsyncMock,
            )
        ),
        "get_opp": stack.enter_context(
            patch(
                "bot.services.queries.diplomacy.get_war_opportunities_for_clan",
                side_effect=_get_opportunities,
            )
        ),
        "get_all_opp": stack.enter_context(
            patch(
                "bot.services.queries.diplomacy.get_all_war_opportunities",
                new_callable=AsyncMock,
                return_value=[],
            )
        ),
        "delete_opp": stack.enter_context(
            patch(
                "bot.services.queries.diplomacy.delete_war_opportunities",
                new_callable=AsyncMock,
            )
        ),
        "get_clan": stack.enter_context(
            patch(
                "bot.services.queries.clans.get_clan",
                new_callable=AsyncMock,
                return_value=get_clan_return,
            )
        ),
        "update_rep": stack.enter_context(
            patch(
                "bot.services.queries.clans.update_clan_reputation",
                new_callable=AsyncMock,
            )
        ),
        "update_clan": stack.enter_context(
            patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock)
        ),
        "get_all_characters": stack.enter_context(
            patch(
                "bot.services.queries.characters.get_all_characters",
                new_callable=AsyncMock,
                return_value=roster,
            )
        ),
    }


def _war_entry(clan="Oda", target="Tokugawa"):
    return {
        "clan": clan,
        "target": target,
        "change": "declare_war",
        "action_type": "declare_war",
        "action_meta": None,
    }


# ─── _reputation_tier ─────────────────────────────────────────────────────────


def test_reputation_tier_honorable():
    from bot.cogs.resolvers import _reputation_tier

    assert _reputation_tier(80) == "honorable"
    assert _reputation_tier(100) == "honorable"


def test_reputation_tier_respected():
    from bot.cogs.resolvers import _reputation_tier

    assert _reputation_tier(30) == "respected"
    assert _reputation_tier(79) == "respected"


def test_reputation_tier_neutral():
    from bot.cogs.resolvers import _reputation_tier

    assert _reputation_tier(-20) == "neutral"
    assert _reputation_tier(0) == "neutral"
    assert _reputation_tier(29) == "neutral"


def test_reputation_tier_dishonorable():
    from bot.cogs.resolvers import _reputation_tier

    assert _reputation_tier(-61) == "dishonorable"
    assert _reputation_tier(-21) == "dishonorable"


def test_reputation_tier_pariah():
    from bot.cogs.resolvers import _reputation_tier

    assert _reputation_tier(-62) == "pariah"
    assert _reputation_tier(-100) == "pariah"


# ─── DiploCog command guards ──────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_declare_war_self_target_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.declare_war.callback(cog, interaction, target_clan="Oda")
            mock_add.assert_not_called()
    assert "yourself" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_declare_war_target_clan_not_found():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value=None,
        ):
            with patch(
                "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
            ) as mock_add:
                await cog.declare_war.callback(cog, interaction, target_clan="Hojo")
                mock_add.assert_not_called()
    assert "not found" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_daimyo_check_non_daimyo_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda", title="Regent"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.declare_war.callback(cog, interaction, target_clan="Tokugawa")
            mock_add.assert_not_called()
    assert "daimyo" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_daimyo_check_dead_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda", status="dead"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.declare_war.callback(cog, interaction, target_clan="Tokugawa")
            mock_add.assert_not_called()
    msg = interaction.followup.send.call_args[0][0].lower()
    assert "dead" in msg or "captured" in msg


@pytest.mark.asyncio
async def test_daimyo_check_captured_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda", status="captured"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.declare_war.callback(cog, interaction, target_clan="Tokugawa")
            mock_add.assert_not_called()
    msg = interaction.followup.send.call_args[0][0].lower()
    assert "dead" in msg or "captured" in msg


@pytest.mark.asyncio
async def test_propose_defensive_pact_self_target_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.propose_defensive_pact.callback(
                cog, interaction, target_clan="Oda"
            )
            mock_add.assert_not_called()
    assert "yourself" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_transfer_province_self_target_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.transfer_province.callback(
                cog, interaction, province="Kyoto", target_clan="Oda"
            )
            mock_add.assert_not_called()
    assert "yourself" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_cancel_diplo_not_found_sends_message():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.cancel_diplo_entry",
            new_callable=AsyncMock,
            return_value=0,
        ):
            await cog.cancel_diplo.callback(
                cog, interaction, action_type="declare_war", target_clan="Tokugawa"
            )
    msg = interaction.followup.send.call_args[0][0].lower()
    assert "no pending" in msg


# ─── DiploCog command happy paths (untested commands) ─────────────────────────


@pytest.mark.asyncio
async def test_propose_alliance_queues_entry():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
            ) as mock_add:
                await cog.propose_alliance.callback(
                    cog, interaction, target_clan="Tokugawa"
                )
                mock_add.assert_called_once()
                assert (
                    mock_add.call_args.kwargs.get("action_type") == "propose_alliance"
                )


@pytest.mark.asyncio
async def test_declare_peace_queues_entry():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.declare_peace.callback(cog, interaction, target_clan="Tokugawa")
            mock_add.assert_called_once()
            assert mock_add.call_args.kwargs.get("action_type") == "declare_peace"


@pytest.mark.asyncio
async def test_break_alliance_queues_entry():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.break_alliance.callback(cog, interaction, target_clan="Tokugawa")
            mock_add.assert_called_once()
            assert mock_add.call_args.kwargs.get("action_type") == "break_alliance"


@pytest.mark.asyncio
async def test_propose_defensive_pact_queues_entry():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
            ) as mock_add:
                await cog.propose_defensive_pact.callback(
                    cog, interaction, target_clan="Tokugawa"
                )
                mock_add.assert_called_once()
                assert (
                    mock_add.call_args.kwargs.get("action_type")
                    == "propose_defensive_pact"
                )


@pytest.mark.asyncio
async def test_transfer_province_queues_entry():
    """Daimyo submitting a valid captured province queues a transfer_province entry."""
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Date",
    }
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            ):
                with patch(
                    "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
                ) as mock_add:
                    await cog.transfer_province.callback(
                        cog, interaction, province="Kyoto", target_clan="Tokugawa"
                    )
                    mock_add.assert_called_once()
                    assert (
                        mock_add.call_args.kwargs.get("action_type")
                        == "transfer_province"
                    )
                    assert mock_add.call_args.kwargs.get("action_meta") == "Kyoto"


@pytest.mark.asyncio
async def test_transfer_province_target_not_found_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value=None,
        ):
            with patch(
                "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
            ) as mock_add:
                await cog.transfer_province.callback(
                    cog, interaction, province="Kyoto", target_clan="Ghost"
                )
                mock_add.assert_not_called()
    assert "not found" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_transfer_province_province_not_found_blocked():
    """Province that does not exist is rejected before queuing."""
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=None,
            ):
                with patch(
                    "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
                ) as mock_add:
                    await cog.transfer_province.callback(
                        cog, interaction, province="Nowhere", target_clan="Tokugawa"
                    )
                    mock_add.assert_not_called()
    assert "not found" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_transfer_province_owned_province_blocked():
    """A province owned AND controlled by the submitting clan is rejected."""
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    province_row = {
        "province_name": "Owari",
        "controlled_by": "Oda",
        "province_owner": "Oda",
    }
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            ):
                with patch(
                    "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
                ) as mock_add:
                    await cog.transfer_province.callback(
                        cog, interaction, province="Owari", target_clan="Tokugawa"
                    )
                    mock_add.assert_not_called()
    assert "own" in interaction.followup.send.call_args[0][0].lower()


# ─── _process_diplo_queue: declare_war ───────────────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_declare_war_sets_relation():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_called_once_with(
        mock_db, "Oda", "Tokugawa", "at_war", established_turn=5, declared_by="Oda"
    )


@pytest.mark.asyncio
async def test_process_diplo_declare_war_rep_penalty_honorable():
    """Declaring war on an honorable clan (rep ≥ 80) records a -10 pending rate."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, get_clan_return={"reputation_score": 85})
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")] == {
        "rate": -10,
        "count": 0,
    }


@pytest.mark.asyncio
async def test_process_diplo_declare_war_rep_penalty_respected():
    """Declaring war on a respected clan (rep ≥ 30) records a -5 pending rate."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, get_clan_return={"reputation_score": 50})
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")] == {
        "rate": -5,
        "count": 0,
    }


@pytest.mark.asyncio
async def test_process_diplo_declare_war_no_rep_penalty_neutral():
    """Declaring war on a neutral clan records no pending entry at all."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, get_clan_return={"reputation_score": 0})
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    assert ("Oda", "Tokugawa") not in cog._war_declared_pending_rep


@pytest.mark.asyncio
async def test_process_diplo_declare_war_creates_opportunity_for_attacker_ally():
    """A declares war on B; A's direct ally C gets an opportunity row, not a forced war."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Shimazu",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["create_opp"].assert_any_call(
        mock_db, "Shimazu", "Oda", "Tokugawa", "allied", created_turn=5, expires_turn=6
    )
    # No forced war for Shimazu.
    for c in m["set_rel"].call_args_list:
        assert c.args[1:3] != ("Shimazu", "Tokugawa")


@pytest.mark.asyncio
async def test_process_diplo_declare_war_ally_already_at_war_gets_no_opportunity():
    """Saito declares war on Arima; Saito's ally Hojo is already at war with Arima.

    Hojo has already fulfilled any obligation the alliance would impose, so it
    should not receive an opportunity (and therefore can't lose the alliance
    with Saito for failing to act on one).
    """
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Saito", "Arima")]
    all_relations = [
        {
            "clan_a": "Hojo",
            "clan_b": "Saito",
            "state": "allied",
            "established_turn": 1,
        },
        {
            "clan_a": "Arima",
            "clan_b": "Hojo",
            "state": "at_war",
            "established_turn": 2,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    for c in m["create_opp"].call_args_list:
        assert c.args[1] != "Hojo"


@pytest.mark.asyncio
async def test_process_diplo_declare_war_creates_opportunity_for_defender_ally():
    """B has a direct ally E; E gets an opportunity to declare war on A."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Tokugawa",
            "clan_b": "Uesugi",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["create_opp"].assert_any_call(
        mock_db, "Uesugi", "Tokugawa", "Oda", "allied", created_turn=5, expires_turn=6
    )


@pytest.mark.asyncio
async def test_process_diplo_declare_war_creates_opportunity_for_defender_pact():
    """B has a defensive-pact partner D; D gets an opportunity, not a forced war."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Mori",
            "clan_b": "Tokugawa",
            "state": "defensive_pact",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["create_opp"].assert_any_call(
        mock_db,
        "Mori",
        "Tokugawa",
        "Oda",
        "defensive_pact",
        created_turn=5,
        expires_turn=6,
    )
    for c in m["set_rel"].call_args_list:
        assert c.args[1:3] != ("Mori", "Oda")


@pytest.mark.asyncio
async def test_process_diplo_declare_war_aggressor_pact_partner_gets_no_opportunity():
    """A's own defensive-pact partner is never offered an opportunity (pact is defender-only)."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Asakura",
            "state": "defensive_pact",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    for c in m["create_opp"].call_args_list:
        assert c.args[1] != "Asakura"


@pytest.mark.asyncio
async def test_process_diplo_declare_war_second_order_ally_gets_no_opportunity():
    """An ally-of-an-ally of A receives no opportunity and is unaffected."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Shimazu",
            "state": "allied",
            "established_turn": 1,
        },
        {
            "clan_a": "Shimazu",
            "clan_b": "Chosokabe",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    for c in m["create_opp"].call_args_list:
        assert c.args[1] != "Chosokabe"
    for c in m["set_rel"].call_args_list:
        assert "Chosokabe" not in c.args[1:3]


@pytest.mark.asyncio
async def test_process_diplo_declare_war_opportunity_disclosure_posted():
    """Each opportunity created posts a disclosure message to that clan's orders channel."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Shimazu",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    posted = [str(c) for c in cog._post_to_channel.call_args_list]
    assert any(
        "no reputation cost" in c and "Tokugawa" in c and "Oda" in c for c in posted
    )


@pytest.mark.asyncio
async def test_process_diplo_declare_war_mutual_this_pass_records_pending():
    """When both clans declare war on each other in the same pass, the second
    declarant's order still records its own pending penalty entry."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        _war_entry("Oda", "Tokugawa"),
        _war_entry("Tokugawa", "Oda"),
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, get_clan_return={"reputation_score": 85})
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")] == {
        "rate": -10,
        "count": 0,
    }
    assert cog._war_declared_pending_rep[("Tokugawa", "Oda")] == {
        "rate": -10,
        "count": 0,
    }


@pytest.mark.asyncio
async def test_process_diplo_exercise_opportunity_skips_tiered_penalty():
    """C has a pending opportunity to declare war on B; exercising it skips the
    tiered rep penalty and consumes the opportunity row."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Shimazu", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            get_clan_return={"reputation_score": 85},
            opportunities={
                "Shimazu": [
                    {
                        "clan": "Shimazu",
                        "ally_clan": "Oda",
                        "enemy_clan": "Tokugawa",
                        "bond_type": "allied",
                    }
                ]
            },
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert ("Shimazu", "Tokugawa") not in cog._war_declared_pending_rep
    assert ("Shimazu", "Tokugawa") in cog._opportunity_exempt_pairs
    m["delete_opp"].assert_any_call(mock_db, "Shimazu", ["Tokugawa"])


@pytest.mark.asyncio
async def test_process_diplo_exercise_opportunity_conflicting_loyalty_no_stack():
    """C is allied to both A and B and has two opportunities. Declaring war on B
    consumes both the B-opportunity and the now-moot A-opportunity — no stacking."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Shimazu", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            get_clan_return={"reputation_score": 85},
            opportunities={
                "Shimazu": [
                    {
                        "clan": "Shimazu",
                        "ally_clan": "Oda",
                        "enemy_clan": "Tokugawa",
                        "bond_type": "allied",
                    },
                    {
                        "clan": "Shimazu",
                        "ally_clan": "Tokugawa",
                        "enemy_clan": "Oda",
                        "bond_type": "allied",
                    },
                ]
            },
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["delete_opp"].assert_any_call(mock_db, "Shimazu", ["Tokugawa"])


@pytest.mark.asyncio
async def test_process_diplo_no_opportunity_unchanged_behavior():
    """When no opportunity matches, tiered rep penalty applies exactly as before."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, get_clan_return={"reputation_score": 85})
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")] == {
        "rate": -10,
        "count": 0,
    }
    assert ("Oda", "Tokugawa") not in cog._opportunity_exempt_pairs
    m["delete_opp"].assert_not_called()


# ─── _process_diplo_queue: expiry sweep ──────────────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_expiry_sweep_breaks_unused_opportunity():
    """An opportunity whose expires_turn has passed and whose bond is still intact
    auto-breaks the relation and applies the double (-20) long-standing penalty."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Shimazu",
            "clan_b": "Oda",
            "state": "allied",
            "established_turn": -4,
        }
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            get_clan_return={"reputation_score": 0},
        )
        m["get_all_opp"].return_value = [
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 4,
                "expires_turn": 5,
            }
        ]
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_any_call(mock_db, "Shimazu", "Oda")
    m["delete_opp"].assert_any_call(mock_db, "Shimazu", ["Oda"])
    m["update_rep"].assert_any_call(mock_db, "Shimazu", delta=-20)


@pytest.mark.asyncio
async def test_process_diplo_expiry_sweep_skips_break_if_already_at_war():
    """A stale/pre-existing opportunity row for a clan that is now already at
    war with the enemy_clan must not break the alliance or apply a penalty —
    the obligation was already fulfilled through some other route."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Shimazu",
            "clan_b": "Oda",
            "state": "allied",
            "established_turn": -4,
        },
        {
            "clan_a": "Shimazu",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 4,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            get_clan_return={"reputation_score": 0},
        )
        m["get_all_opp"].return_value = [
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 4,
                "expires_turn": 5,
            }
        ]
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_not_called()
    m["update_rep"].assert_not_called()
    m["delete_opp"].assert_any_call(mock_db, "Shimazu", ["Oda"])


@pytest.mark.asyncio
async def test_process_diplo_expiry_sweep_young_bond_no_penalty():
    """A bond established fewer than 9 turns ago breaks with no rep penalty."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Shimazu",
            "clan_b": "Oda",
            "state": "allied",
            "established_turn": 3,
        }
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            get_clan_return={"reputation_score": 0},
        )
        m["get_all_opp"].return_value = [
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 4,
                "expires_turn": 5,
            }
        ]
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_any_call(mock_db, "Shimazu", "Oda")
    m["update_rep"].assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_expiry_sweep_already_consumed_no_penalty():
    """If the bond is already gone (consumed via exercise, or otherwise resolved),
    the expiry sweep applies no penalty — it's already accounted for."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=[],
            get_clan_return={"reputation_score": 0},
        )
        m["get_all_opp"].return_value = [
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 4,
                "expires_turn": 5,
            }
        ]
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    m["delete_opp"].assert_any_call(mock_db, "Shimazu", ["Oda"])


@pytest.mark.asyncio
async def test_process_diplo_expiry_sweep_not_yet_expired_skipped():
    """An opportunity whose expires_turn is still in the future is left untouched."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Shimazu",
            "clan_b": "Oda",
            "state": "allied",
            "established_turn": 0,
        }
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            get_clan_return={"reputation_score": 0},
        )
        m["get_all_opp"].return_value = [
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 5,
                "expires_turn": 6,
            }
        ]
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    for c in m["del_rel"].call_args_list:
        assert c.args[1:3] != ("Shimazu", "Oda")
    m["delete_opp"].assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_exercise_opportunity_mutual_this_pass():
    """Opportunity consumption works identically in the mutual-this-pass branch."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        _war_entry("Oda", "Tokugawa"),
        _war_entry("Tokugawa", "Oda"),
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            get_clan_return={"reputation_score": 85},
            opportunities={
                "Tokugawa": [
                    {
                        "clan": "Tokugawa",
                        "ally_clan": "Uesugi",
                        "enemy_clan": "Oda",
                        "bond_type": "allied",
                    }
                ]
            },
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert ("Tokugawa", "Oda") not in cog._war_declared_pending_rep
    assert ("Tokugawa", "Oda") in cog._opportunity_exempt_pairs
    assert cog._war_declared_pending_rep[("Oda", "Tokugawa")] == {
        "rate": -10,
        "count": 0,
    }


@pytest.mark.asyncio
async def test_process_diplo_expiry_sweep_runs_with_empty_queue():
    """The expiry sweep must fire even on a turn with no diplomacy orders queued —
    pending_war_opportunities rows persist independently of the diplo queue."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=[],
            all_relations=[
                {
                    "clan_a": "Shimazu",
                    "clan_b": "Oda",
                    "state": "allied",
                    "established_turn": -4,
                }
            ],
            get_clan_return={"reputation_score": 0},
        )
        m["get_all_opp"].return_value = [
            {
                "clan": "Shimazu",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
                "created_turn": 4,
                "expires_turn": 5,
            }
        ]
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_any_call(mock_db, "Shimazu", "Oda")
    m["delete_opp"].assert_any_call(mock_db, "Shimazu", ["Oda"])
    m["update_rep"].assert_any_call(mock_db, "Shimazu", delta=-20)


@pytest.mark.asyncio
async def test_process_diplo_exercise_opportunity_does_not_recreate_opportunities():
    """Exercising an opportunity must not spawn fresh opportunities for the
    exerciser's own allies — opportunity-driven declarations don't cascade further."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Shimazu", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Shimazu",
            "clan_b": "Chosokabe",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            get_clan_return={"reputation_score": 85},
            opportunities={
                "Shimazu": [
                    {
                        "clan": "Shimazu",
                        "ally_clan": "Oda",
                        "enemy_clan": "Tokugawa",
                        "bond_type": "allied",
                    }
                ]
            },
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["create_opp"].assert_not_called()


# ─── _process_diplo_queue: propose_alliance ───────────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_propose_alliance_mutual_sets_relation():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_called_once_with(
        mock_db, "Oda", "Tokugawa", "allied", established_turn=5
    )


@pytest.mark.asyncio
async def test_process_diplo_propose_alliance_one_sided_no_effect():
    """A one-sided alliance proposal does not create an alliance."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_not_called()


# ─── _process_diplo_queue: propose_defensive_pact ────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_defensive_pact_mutual_sets_relation():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "defensive_pact",
            "action_type": "propose_defensive_pact",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "defensive_pact",
            "action_type": "propose_defensive_pact",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_called_once_with(
        mock_db, "Oda", "Tokugawa", "defensive_pact", established_turn=5
    )


@pytest.mark.asyncio
async def test_process_diplo_defensive_pact_one_sided_no_effect():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "defensive_pact",
            "action_type": "propose_defensive_pact",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_not_called()


# ─── _process_diplo_queue: break_alliance ────────────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_unilateral_long_term_rep_penalty():
    """Unilaterally breaking a long-standing alliance (≥9 turns) costs -10 rep."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_called_once_with(mock_db, "Oda", delta=-10)
    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_unilateral_recent_no_penalty():
    """Breaking a recent alliance (<9 turns) has no reputation penalty."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 8,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_mutual_no_penalty():
    """When both clans break the alliance simultaneously there is no rep penalty."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")


# ─── _process_diplo_queue: declare_peace ─────────────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_declare_peace_mutual_deletes_relation():
    """Mutual peace deletes the war relation. No blanket rep bonus — only Defender's Honour applies."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 3,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")


@pytest.mark.asyncio
async def test_process_diplo_declare_peace_one_sided_no_effect():
    """A one-sided peace declaration has no effect."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_not_called()
    m["update_rep"].assert_not_called()


# ─── _process_diplo_queue: transfer_province ─────────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_valid():
    """Both clans submit matching orders → province controlled_by updated to receiver."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Date",
    }

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            )
        )
        mock_update_prov = stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            )
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_update_prov.assert_called_once_with(mock_db, "Kyoto", controlled_by="Tokugawa")


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_one_sided_no_transfer():
    """Only one clan submits → transfer does not execute."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]

    with ExitStack() as stack:
        _queue_patches(stack, queue=queue)
        mock_update_prov = stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            )
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_update_prov.assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_invalid_not_controlled():
    """Transfer fails when neither clan in the pair controls the province."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    # Shimazu controls Kyoto — neither Oda nor Tokugawa controls it
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_owner": "Date",
    }

    with ExitStack() as stack:
        _queue_patches(stack, queue=queue)
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            )
        )
        mock_update_prov = stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            )
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_update_prov.assert_not_called()


# ─── _apply_reputation_passives ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_apply_reputation_passives_ally_pariah_penalty():
    """Being allied to a pariah clan costs -2 rep per turn."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {
                "clan_name": "Pariah",
                "reputation_score": -80,
                "consecutive_peace_turns": 0,
            },
        ],
        # Both clans at war to suppress the peace bonus on both sides
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Shimazu", "state": "at_war"},
            {"clan_a": "Pariah", "clan_b": "Shimazu", "state": "at_war"},
        ],
        current_turn=5,
        current_year=1560,
        provinces=[],
        province_connections=[],
        shogun_clan="",
    )
    all_alliances = [
        {
            "clan": "Oda",
            "target": "Pariah",
            "established_turn": 0,
            "alliance_milestone_awarded": False,
        }
    ]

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
    assert notify_calls.get("Oda", 0) == -2


@pytest.mark.asyncio
async def test_apply_reputation_passives_ally_dishonorable_penalty():
    """Being allied to a dishonorable clan costs -1 rep per turn."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {
                "clan_name": "Bully",
                "reputation_score": -30,
                "consecutive_peace_turns": 0,
            },
        ],
        # Both clans at war to suppress the peace bonus on both sides
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Shimazu", "state": "at_war"},
            {"clan_a": "Bully", "clan_b": "Shimazu", "state": "at_war"},
        ],
        current_turn=5,
        current_year=1560,
        provinces=[],
        province_connections=[],
        shogun_clan="",
    )
    all_alliances = [
        {
            "clan": "Oda",
            "target": "Bully",
            "established_turn": 0,
            "alliance_milestone_awarded": False,
        }
    ]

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
async def test_apply_reputation_passives_long_standing_alliance_bonus():
    """Both partners of an alliance lasting ≥9 turns receive +1 rep."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {"clan_name": "Date", "reputation_score": 0, "consecutive_peace_turns": 0},
        ],
        # both at war to suppress the peace bonus
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Shimazu", "state": "at_war"},
            {"clan_a": "Date", "clan_b": "Shimazu", "state": "at_war"},
        ],
        current_turn=10,
        current_year=1560,
        # Bordering provinces so the adjacency check passes
        provinces=[
            {"province_name": "Owari", "province_owner": "Oda"},
            {"province_name": "Mino", "province_owner": "Date"},
        ],
        province_connections=[
            {"province_a": "Owari", "province_b": "Mino"},
        ],
        shogun_clan="",
    )
    # milestone already awarded so only the per-turn bonus fires
    all_alliances = [
        {
            "clan": "Oda",
            "target": "Date",
            "established_turn": 1,
            "alliance_milestone_awarded": True,
        }
    ]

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
    assert notify_calls.get("Oda", 0) == 1
    assert notify_calls.get("Date", 0) == 1


@pytest.mark.asyncio
async def test_apply_reputation_passives_peace_bonus():
    """A clan with no active wars receives +1 rep per turn."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    state = SimpleNamespace(
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0}
        ],
        clan_relations=[],
        current_turn=5,
        current_year=1560,
        provinces=[],
        province_connections=[],
        shogun_clan="",
    )
    all_alliances = []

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
    assert notify_calls.get("Oda", 0) == 1


# ─── _process_diplo_queue: new guard behaviors ───────────────────────────────


@pytest.mark.asyncio
async def test_process_diplo_declare_war_already_at_war_no_effect():
    """Declaring war on a clan you are already at war with is a no-op."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 3,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_not_called()
    m["update_rep"].assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_declare_peace_not_at_war_no_effect():
    """Peace declaration when not at war gives no rep and makes no announcement."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    # No at_war relation — both clans are neutral

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=[])
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_not_called()
    m["update_rep"].assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_no_alliance_no_announcement():
    """Breaking a non-existent alliance does not post to world_decs."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=[])
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_not_called()
    # world_decs is None in the test cog; _post_to_channel should only be called
    # for the faction orders channel (no world_decs call)
    world_decs_calls = [
        c for c in cog._post_to_channel.call_args_list if "broken" in str(c)
    ]
    assert world_decs_calls == []


@pytest.mark.asyncio
async def test_process_diplo_unmatched_alliance_proposal_notifies_faction():
    """One-sided alliance proposal posts a notice to the proposing clan's orders channel."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    orders_channel = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        orders_channel if name == "oda_orders" else None
    )
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        _queue_patches(stack, queue=queue)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    notice_calls = [
        c
        for c in cog._post_to_channel.call_args_list
        if "not matched" in str(c).lower() or "diplomacy notice" in str(c).lower()
    ]
    assert len(notice_calls) == 1


# ─── DiploCog self-target guards for new commands ────────────────────────────


@pytest.mark.asyncio
async def test_propose_alliance_self_target_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.propose_alliance.callback(cog, interaction, target_clan="Oda")
            mock_add.assert_not_called()
    assert "yourself" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_break_alliance_self_target_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.break_alliance.callback(cog, interaction, target_clan="Oda")
            mock_add.assert_not_called()
    assert "yourself" in interaction.followup.send.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_declare_peace_self_target_blocked():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.declare_peace.callback(cog, interaction, target_clan="Oda")
            mock_add.assert_not_called()
    assert "yourself" in interaction.followup.send.call_args[0][0].lower()


# ─── _apply_reputation_passives: pre_diplo_relations ────────────────────────


@pytest.mark.asyncio
async def test_apply_reputation_passives_pre_diplo_relations_used_for_war_check():
    """Clans that declared war this turn still receive the peace bonus because
    pre-diplo relations are used for the at-war check."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    # Post-diplo state shows Oda at war (war was declared this turn)
    state = SimpleNamespace(
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0}
        ],
        clan_relations=[
            {"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"},
        ],
        current_turn=5,
        current_year=1560,
        provinces=[],
        province_connections=[],
        shogun_clan="",
    )
    all_alliances = []
    # Pre-diplo snapshot shows Oda was at peace
    pre_diplo_relations: list = []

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

        await _apply_reputation_passives(cog, state, all_alliances, pre_diplo_relations)

    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    assert notify_calls.get("Oda", 0) == 1


# ─── mark_alliance_milestone ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_mark_alliance_milestone_sets_flag():
    from bot.services.queries.diplomacy import mark_alliance_milestone

    mock_db, mock_conn = make_mock_db()
    await mark_alliance_milestone(mock_db, "Oda", "Date")
    call_args = mock_conn.execute.call_args
    assert "alliance_milestone_awarded" in call_args[0][0]
    assert ("Date", "Oda") == call_args[0][1:] or ("Oda", "Date") == call_args[0][1:]


# ─── get_all_alliances_with_turn includes milestone flag ──────────────────────


@pytest.mark.asyncio
async def test_get_all_alliances_with_turn_includes_milestone_col():
    from bot.services.queries.clans import get_all_alliances_with_turn

    mock_db, mock_conn = make_mock_db(
        fetch=[
            {
                "clan": "Oda",
                "target": "Date",
                "established_turn": 3,
                "alliance_milestone_awarded": False,
            }
        ]
    )
    rows = await get_all_alliances_with_turn(mock_db)
    assert "alliance_milestone_awarded" in rows[0]


# ─── alliance adjacency check ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_long_standing_alliance_bonus_requires_adjacency():
    """Clans that are NOT bordering do not get the long-standing bonus."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    all_alliances = [
        {
            "clan": "Oda",
            "target": "Date",
            "established_turn": 1,
            "alliance_milestone_awarded": False,
        }
    ]
    state = SimpleNamespace(
        current_turn=10,
        current_year=1560,
        # Oda owns Owari, Date owns Mutsu — no shared connection
        provinces=[
            {"province_name": "Owari", "province_owner": "Oda"},
            {"province_name": "Mutsu", "province_owner": "Date"},
        ],
        province_connections=[],
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {"clan_name": "Date", "reputation_score": 0, "consecutive_peace_turns": 0},
        ],
        clan_relations=[],
        shogun_clan="",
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

        await _apply_reputation_passives(cog, state, all_alliances)

    # Only the peace bonus (+1 for Oda and Date) should fire — NOT the alliance bonus
    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    assert notify_calls.get("Oda", 0) == 1
    assert notify_calls.get("Date", 0) == 1


@pytest.mark.asyncio
async def test_long_standing_alliance_bonus_fires_when_bordering():
    """Bordering clans with 9+ turn alliance get +1/turn bonus."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    all_alliances = [
        {
            "clan": "Oda",
            "target": "Date",
            "established_turn": 1,
            "alliance_milestone_awarded": True,  # already awarded, no milestone this turn
        }
    ]
    state = SimpleNamespace(
        current_turn=10,
        current_year=1560,
        provinces=[
            {"province_name": "Owari", "province_owner": "Oda"},
            {"province_name": "Mino", "province_owner": "Date"},
        ],
        province_connections=[
            {"province_a": "Owari", "province_b": "Mino"},
        ],
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {"clan_name": "Date", "reputation_score": 0, "consecutive_peace_turns": 0},
        ],
        clan_relations=[],
        shogun_clan="",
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

        await _apply_reputation_passives(cog, state, all_alliances)

    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    # peace bonus (+1) + alliance per-turn bonus (+1) = +2 for each
    assert notify_calls.get("Oda", 0) == 2
    assert notify_calls.get("Date", 0) == 2


# ─── Defender's Honour bonus ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_declare_peace_defender_gets_honour_bonus():
    """Both clans get +5 peace bonus; the defender also gets +5 Defender's Honour (total +10). Aggressor gets +5."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    queue = [
        {
            "clan": "Aggressor",
            "target": "Defender",
            "action_type": "declare_peace",
            "change": "",
            "action_meta": None,
        },
        {
            "clan": "Defender",
            "target": "Aggressor",
            "action_type": "declare_peace",
            "change": "",
            "action_meta": None,
        },
    ]
    # War must meet 4-turn + 2-combat threshold for any bonus to fire.
    # Aggressor declared this war (declared_by="Aggressor").
    # current_turn=5 → duration=4, combats_fought=2 → both thresholds met.
    all_relations = [
        {
            "clan_a": "Aggressor",
            "clan_b": "Defender",
            "state": "at_war",
            "established_turn": 1,
            "combats_fought": 2,
            "declared_by": "Aggressor",
        }
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    rep_calls_by_clan: dict[str, int] = {}
    for c in m["update_rep"].call_args_list:
        name = c.args[1]
        delta = c.kwargs.get("delta", c.args[2] if len(c.args) > 2 else 0)
        rep_calls_by_clan[name] = rep_calls_by_clan.get(name, 0) + delta

    # Aggressor: +5 peace bonus only
    assert rep_calls_by_clan.get("Aggressor", 0) == 5
    # Defender: +5 peace bonus + 5 Defender's Honour = +10
    assert rep_calls_by_clan.get("Defender", 0) == 10


@pytest.mark.asyncio
async def test_declare_peace_no_honour_bonus_when_declared_by_unknown():
    """Regression: when the war relation has no declared_by (e.g. legacy data),
    neither clan is misidentified as the aggressor — only the flat peace bonus
    applies, no Defender's Honour to either side."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "action_type": "declare_peace",
            "change": "",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "action_type": "declare_peace",
            "change": "",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 1,
            "combats_fought": 2,
            "declared_by": None,
        }
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    rep_calls_by_clan: dict[str, int] = {}
    for c in m["update_rep"].call_args_list:
        name = c.args[1]
        delta = c.kwargs.get("delta", c.args[2] if len(c.args) > 2 else 0)
        rep_calls_by_clan[name] = rep_calls_by_clan.get(name, 0) + delta

    # Both get the flat +5 peace bonus, neither gets +5 Defender's Honour.
    assert rep_calls_by_clan.get("Oda", 0) == 5
    assert rep_calls_by_clan.get("Tokugawa", 0) == 5


# ─── Alliance milestone ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_alliance_milestone_fires_once_at_9_turns():
    """Alliance hitting 9 turns awards +5 one-time bonus to both clans."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    all_alliances = [
        {
            "clan": "Oda",
            "target": "Date",
            "established_turn": 1,
            "alliance_milestone_awarded": False,
        }
    ]
    state = SimpleNamespace(
        current_turn=10,  # abs_turn(1560,10)=10; 10 - 1 = 9 turns → milestone fires
        current_year=1560,
        provinces=[
            {"province_name": "Owari", "province_owner": "Oda"},
            {"province_name": "Mino", "province_owner": "Date"},
        ],
        province_connections=[
            {"province_a": "Owari", "province_b": "Mino"},
        ],
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {"clan_name": "Date", "reputation_score": 0, "consecutive_peace_turns": 0},
        ],
        clan_relations=[],
        shogun_clan="",
    )

    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ) as mock_milestone,
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, all_alliances)

    mock_milestone.assert_called_once()
    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    # peace (+1) + alliance per-turn (+1) + milestone (+5) = +7 each
    assert notify_calls.get("Oda", 0) == 7
    assert notify_calls.get("Date", 0) == 7


@pytest.mark.asyncio
async def test_alliance_milestone_does_not_fire_when_already_awarded():
    """Alliance milestone does not fire a second time when already awarded."""
    mock_db, _ = make_mock_db()
    cog = MagicMock()
    cog.bot.db = mock_db

    all_alliances = [
        {
            "clan": "Oda",
            "target": "Date",
            "established_turn": 2,
            "alliance_milestone_awarded": True,  # already awarded
        }
    ]
    state = SimpleNamespace(
        current_turn=12,
        current_year=1560,
        provinces=[
            {"province_name": "Owari", "province_owner": "Oda"},
            {"province_name": "Mino", "province_owner": "Date"},
        ],
        province_connections=[{"province_a": "Owari", "province_b": "Mino"}],
        clans=[
            {"clan_name": "Oda", "reputation_score": 0, "consecutive_peace_turns": 0},
            {"clan_name": "Date", "reputation_score": 0, "consecutive_peace_turns": 0},
        ],
        clan_relations=[],
        shogun_clan="",
    )

    with (
        patch("bot.services.queries.clans.update_clan", new_callable=AsyncMock),
        patch(
            "bot.services.queries.diplomacy.mark_alliance_milestone",
            new_callable=AsyncMock,
        ) as mock_milestone,
        patch(
            "bot.cogs.resolvers._update_rep_notify", new_callable=AsyncMock
        ) as mock_notify,
    ):
        from bot.cogs.resolvers import _apply_reputation_passives

        await _apply_reputation_passives(cog, state, all_alliances)

    mock_milestone.assert_not_called()
    notify_calls = {c.args[1]: c.args[2] for c in mock_notify.call_args_list}
    # peace (+1) + alliance per-turn (+1) only = +2 each
    assert notify_calls.get("Oda", 0) == 2
    assert notify_calls.get("Date", 0) == 2


# ─── _process_diplo_queue: declare_peace with war duration gate ───────────────


@pytest.mark.asyncio
async def test_peace_no_rep_gain_when_war_too_short():
    """Peace declared after a war < _MIN_WAR_TURNS_FOR_PEACE_BONUS gives no rep."""

    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    # War established this same turn (current_turn=5 in _queue_patches default),
    # so war_duration = 5 - 5 = 0, which is < _MIN_WAR_TURNS_FOR_PEACE_BONUS (2).
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 5,  # same as current_turn → duration 0
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    # Relation deleted, but NO rep gain because the war was too short
    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")
    m["update_rep"].assert_not_called()


@pytest.mark.asyncio
async def test_peace_when_war_meets_minimum_duration_no_blanket_bonus():
    """Peace after a war >= _MIN_WAR_TURNS_FOR_PEACE_BONUS no longer gives both clans +5.
    Only Defender's Honour applies, and only when combats_fought also meets its
    minimum — here combats_fought=0, so no bonus of any kind fires."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    # War established at turn 3, current_turn=5 → duration=2 which meets the minimum.
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 3,  # duration = 5 - 3 = 2 < new minimum of 4
            "combats_fought": 0,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()


# ─── Peace bonus: 4-turn + 2-combat requirements ──────────────────────────────


def test_min_war_turns_for_peace_bonus_is_4():
    """Constant must be 4 to enforce the new requirement."""
    from bot.cogs.resolvers import _MIN_WAR_TURNS_FOR_PEACE_BONUS

    assert _MIN_WAR_TURNS_FOR_PEACE_BONUS == 4


@pytest.mark.asyncio
async def test_peace_no_bonus_when_enough_turns_but_too_few_combats():
    """War lasted ≥4 turns but < 2 combats_fought → no peace bonus."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    # War started turn 1, current_turn=5 → duration=4 (meets minimum)
    # combats_fought=1 → does NOT meet combat minimum
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 1,
            "combats_fought": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")
    m["update_rep"].assert_not_called()


@pytest.mark.asyncio
async def test_peace_no_bonus_when_enough_combats_but_too_short():
    """War had ≥2 combats but lasted < 4 turns → no peace bonus."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    # War started turn 4, current_turn=5 → duration=1 (too short)
    # combats_fought=3 → meets combat minimum
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 4,
            "combats_fought": 3,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")
    m["update_rep"].assert_not_called()


@pytest.mark.asyncio
async def test_peace_both_clans_get_bonus_when_meets_all_requirements():
    """War ≥4 turns AND ≥2 combats_fought → both clans each receive +5 peace bonus."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)

    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    # War started turn 1, current_turn=5 → duration=4 (meets minimum)
    # combats_fought=2 → meets combat minimum
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 1,
            "combats_fought": 2,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    rep_calls_by_clan: dict[str, int] = {}
    for c in m["update_rep"].call_args_list:
        name = c.args[1]
        delta = c.kwargs.get("delta", c.args[2] if len(c.args) > 2 else 0)
        rep_calls_by_clan[name] = rep_calls_by_clan.get(name, 0) + delta

    assert rep_calls_by_clan.get("Oda", 0) == 5
    assert rep_calls_by_clan.get("Tokugawa", 0) == 5


@pytest.mark.asyncio
async def test_increment_war_combats_query():
    """increment_war_combats increments combats_fought for the sorted clan pair."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    from bot.services.queries.diplomacy import increment_war_combats

    await increment_war_combats(mock_db, "Tokugawa", "Oda")

    mock_conn.execute.assert_called_once()
    sql, a, b = mock_conn.execute.call_args.args
    assert "combats_fought" in sql
    # args must be sorted: Oda < Tokugawa
    assert a == "Oda"
    assert b == "Tokugawa"


# ─── _process_diplo_queue: downgrade_alliance ────────────────────────────────


@pytest.mark.asyncio
async def test_break_alliance_downgrade_queues_downgrade_action():
    """break_alliance with downgrade=True queues downgrade_alliance action type."""
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
        ) as mock_add:
            await cog.break_alliance.callback(
                cog, interaction, target_clan="Tokugawa", downgrade=True
            )
            mock_add.assert_called_once()
            assert mock_add.call_args.kwargs.get("action_type") == "downgrade_alliance"


@pytest.mark.asyncio
async def test_process_diplo_downgrade_alliance_sets_defensive_pact():
    """Downgrading an alliance sets the relation state to defensive_pact."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "downgrade_alliance",
            "action_type": "downgrade_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_called_once_with(
        mock_db, "Oda", "Tokugawa", "defensive_pact", established_turn=10
    )
    m["del_rel"].assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_downgrade_alliance_long_term_rep_penalty():
    """Downgrading a long-standing alliance (≥9 turns) costs -5 rep."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "downgrade_alliance",
            "action_type": "downgrade_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_called_once_with(mock_db, "Oda", delta=-5)


@pytest.mark.asyncio
async def test_process_diplo_downgrade_alliance_recent_no_penalty():
    """Downgrading a recent alliance (<9 turns) incurs no reputation penalty."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "downgrade_alliance",
            "action_type": "downgrade_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 8,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["update_rep"].assert_not_called()
    m["set_rel"].assert_called_once()


@pytest.mark.asyncio
async def test_process_diplo_downgrade_alliance_no_alliance_no_effect():
    """Downgrading a non-existent alliance posts an error and makes no changes."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "downgrade_alliance",
            "action_type": "downgrade_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=[])
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_not_called()
    m["del_rel"].assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_defensive_pact_succeeds():
    """Breaking an alliance that is currently a defensive_pact (not full alliance) works."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "defensive_pact",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["del_rel"].assert_called_once_with(mock_db, "Oda", "Tokugawa")


@pytest.mark.asyncio
async def test_process_diplo_downgrade_alliance_defensive_pact_clear_error():
    """Downgrading a relation that is already a defensive_pact posts a clear error, not 'no alliance exists'."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    orders_channel = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        orders_channel if name == "oda_orders" else None
    )
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "downgrade_alliance",
            "action_type": "downgrade_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "defensive_pact",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            all_relations=all_relations,
            gs={"current_turn": 10, "shogun_clan": ""},
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_not_called()
    error_calls = [
        c
        for c in cog._post_to_channel.call_args_list
        if "already a defensive pact" in str(c).lower()
    ]
    assert len(error_calls) == 1


@pytest.mark.asyncio
async def test_declare_war_logs_submission():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.clans.add_diplo_entry", new_callable=AsyncMock
            ):
                with patch(
                    "bot.services.queries.game_state.get_game_state",
                    new_callable=AsyncMock,
                    return_value={"current_turn": 5, "current_year": 1562},
                ):
                    with patch(
                        "bot.services.queries.logs.append_diplo_log",
                        new_callable=AsyncMock,
                    ) as mock_log:
                        await cog.declare_war.callback(
                            cog, interaction, target_clan="Tokugawa"
                        )
                        mock_log.assert_called_once_with(
                            cog.bot.db,
                            turn=5,
                            year=1562,
                            clan="Oda",
                            target="Tokugawa",
                            action_type="declare_war",
                            action_meta="",
                            event="submitted",
                            discord_id="1",
                        )


@pytest.mark.asyncio
async def test_transfer_province_logs_submission_with_meta():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Date",
    }
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.get_clan",
            new_callable=AsyncMock,
            return_value={"clan_name": "Tokugawa"},
        ):
            with patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            ):
                with patch(
                    "bot.services.queries.clans.add_diplo_entry",
                    new_callable=AsyncMock,
                ):
                    with patch(
                        "bot.services.queries.game_state.get_game_state",
                        new_callable=AsyncMock,
                        return_value={"current_turn": 5, "current_year": 1562},
                    ):
                        with patch(
                            "bot.services.queries.logs.append_diplo_log",
                            new_callable=AsyncMock,
                        ) as mock_log:
                            await cog.transfer_province.callback(
                                cog,
                                interaction,
                                province="Kyoto",
                                target_clan="Tokugawa",
                            )
                            mock_log.assert_called_once_with(
                                cog.bot.db,
                                turn=5,
                                year=1562,
                                clan="Oda",
                                target="Tokugawa",
                                action_type="transfer_province",
                                action_meta="Kyoto",
                                event="submitted",
                                discord_id="1",
                            )


@pytest.mark.asyncio
async def test_cancel_diplo_logs_retraction_when_removed():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.cancel_diplo_entry",
            new_callable=AsyncMock,
            return_value=1,
        ):
            with patch(
                "bot.services.queries.game_state.get_game_state",
                new_callable=AsyncMock,
                return_value={"current_turn": 5, "current_year": 1562},
            ):
                with patch(
                    "bot.services.queries.logs.append_diplo_log",
                    new_callable=AsyncMock,
                ) as mock_log:
                    await cog.cancel_diplo.callback(
                        cog,
                        interaction,
                        action_type="declare_war",
                        target_clan="Tokugawa",
                    )
                    mock_log.assert_called_once_with(
                        cog.bot.db,
                        turn=5,
                        year=1562,
                        clan="Oda",
                        target="Tokugawa",
                        action_type="declare_war",
                        action_meta="",
                        event="retracted",
                        discord_id="1",
                    )


@pytest.mark.asyncio
async def test_cancel_diplo_no_log_when_nothing_removed():
    cog = _make_diplo_cog()
    interaction = _make_interaction()
    with patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value=_daimyo_char("Oda"),
    ):
        with patch(
            "bot.services.queries.clans.cancel_diplo_entry",
            new_callable=AsyncMock,
            return_value=0,
        ):
            with patch(
                "bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock
            ) as mock_log:
                await cog.cancel_diplo.callback(
                    cog,
                    interaction,
                    action_type="declare_war",
                    target_clan="Tokugawa",
                )
                mock_log.assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_declare_war_logs_applied():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_any_call(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="declare_war",
        event="applied",
    )


@pytest.mark.asyncio
async def test_process_diplo_declare_war_already_at_war_no_log():
    """A no-op declare_war (already at war) does not write an 'applied' log row."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 3,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_logs_applied():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert any(
        c.kwargs.get("event") == "applied"
        and c.kwargs.get("action_type") == "break_alliance"
        for c in mock_log.call_args_list
    )


@pytest.mark.asyncio
async def test_process_diplo_break_alliance_no_alliance_no_log():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "break_alliance",
            "action_type": "break_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=[])
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_not_called()


@pytest.mark.asyncio
async def test_process_diplo_downgrade_alliance_logs_applied():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "downgrade_alliance",
            "action_type": "downgrade_alliance",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert any(
        c.kwargs.get("event") == "applied"
        and c.kwargs.get("action_type") == "downgrade_alliance"
        for c in mock_log.call_args_list
    )


@pytest.mark.asyncio
async def test_process_diplo_propose_alliance_mutual_logs_accepted():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_any_call(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="propose_alliance",
        event="accepted",
    )


@pytest.mark.asyncio
async def test_process_diplo_propose_alliance_one_sided_logs_expired():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Ally",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_called_once_with(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="propose_alliance",
        event="expired",
    )


@pytest.mark.asyncio
async def test_process_diplo_defensive_pact_mutual_logs_accepted():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "defensive_pact",
            "action_type": "propose_defensive_pact",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "defensive_pact",
            "action_type": "propose_defensive_pact",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_any_call(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="propose_defensive_pact",
        event="accepted",
    )


@pytest.mark.asyncio
async def test_process_diplo_declare_peace_mutual_logs_accepted():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Tokugawa",
            "state": "at_war",
            "established_turn": 3,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=all_relations)
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert any(
        c.kwargs.get("event") == "accepted"
        and c.kwargs.get("action_type") == "declare_peace"
        for c in mock_log.call_args_list
    )


@pytest.mark.asyncio
async def test_process_diplo_declare_peace_not_at_war_no_accepted_log():
    """Mirror found but not at war → no state change → no 'accepted' log."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "declare_peace",
            "action_type": "declare_peace",
            "action_meta": None,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, all_relations=[])
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert not any(c.kwargs.get("event") == "accepted" for c in mock_log.call_args_list)


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_valid_logs_accepted():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Date",
    }

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            )
        )
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province",
                new_callable=AsyncMock,
            )
        )
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_any_call(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="transfer_province",
        action_meta="Kyoto",
        event="accepted",
    )


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_invalid_no_accepted_log():
    """Mirror found but province not validly controlled → no 'accepted' log."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_owner": "Date",
    }

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue)
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            )
        )
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province",
                new_callable=AsyncMock,
            )
        )
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    assert not any(c.kwargs.get("event") == "accepted" for c in mock_log.call_args_list)


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_no_mirror_logs_expired():
    """No mirror submitted → logs an 'expired' event for the submitting clan."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]

    with ExitStack() as stack:
        _queue_patches(stack, queue=queue)
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            )
        )
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_any_call(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="transfer_province",
        action_meta="Kyoto",
        event="expired",
    )


@pytest.mark.asyncio
async def test_process_diplo_transfer_province_invalid_logs_expired():
    """Mirror found but province not validly controlled → logs an 'expired' event."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "Transfer: Kyoto",
            "action_type": "transfer_province",
            "action_meta": "Kyoto",
        },
    ]
    province_row = {
        "province_name": "Kyoto",
        "controlled_by": "Shimazu",
        "province_owner": "Date",
    }

    with ExitStack() as stack:
        _queue_patches(stack, queue=queue)
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.get_province",
                new_callable=AsyncMock,
                return_value=province_row,
            )
        )
        stack.enter_context(
            patch(
                "bot.services.queries.provinces.update_province",
                new_callable=AsyncMock,
            )
        )
        mock_log = stack.enter_context(
            patch("bot.services.queries.logs.append_diplo_log", new_callable=AsyncMock)
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    mock_log.assert_any_call(
        mock_db,
        turn=5,
        year=1560,
        clan="Oda",
        target="Tokugawa",
        action_type="transfer_province",
        action_meta="Kyoto",
        event="expired",
    )


def _daimyo(faction: str, discord_id: str, authority: int) -> dict:
    return {
        "discord_id": discord_id,
        "faction": faction,
        "title": "Daimyo",
        "authority": authority,
        "status": "active",
    }


@pytest.mark.asyncio
async def test_declare_war_on_shogun_allowed_regardless_of_authority():
    """The Shogunate has no immunity — war may be declared without any
    Authority comparison, even when the declarer's Authority is lower."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Shimazu")]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}
    roster = [_daimyo("Oda", "1", 5), _daimyo("Shimazu", "2", 10)]

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, gs=gs, roster=roster)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_called_once_with(
        mock_db, "Oda", "Shimazu", "at_war", established_turn=5, declared_by="Oda"
    )


@pytest.mark.asyncio
async def test_declare_war_on_shogun_bypasses_authority_via_opportunity():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Shimazu")]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}
    roster = [_daimyo("Oda", "1", 2), _daimyo("Shimazu", "2", 20)]
    opportunities = {
        "Oda": [
            {
                "clan": "Oda",
                "ally_clan": "Oda",
                "enemy_clan": "Shimazu",
                "bond_type": "shogun_aggression",
            }
        ]
    }

    with ExitStack() as stack:
        m = _queue_patches(
            stack, queue=queue, gs=gs, roster=roster, opportunities=opportunities
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["set_rel"].assert_called_once_with(
        mock_db, "Oda", "Shimazu", "at_war", established_turn=5, declared_by="Oda"
    )
    m["delete_opp"].assert_any_call(mock_db, "Oda", ["Shimazu"])
    # No rep penalty pending — opportunity exercise is exempt.
    assert ("Oda", "Shimazu") not in cog._war_declared_pending_rep


@pytest.mark.asyncio
async def test_declare_war_on_shogun_via_opportunity_cascades_to_declarers_allies():
    """Oda (the actual victim of Shogun aggression) exercises its opportunity
    and declares war — its ally Date should now get its own opportunity
    against the Shogun. This only fires because Oda itself declared; nothing
    grants Date an opportunity before Oda acts (see the companion test)."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Shimazu")]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}
    roster = [_daimyo("Oda", "1", 2), _daimyo("Shimazu", "2", 20)]
    opportunities = {
        "Oda": [
            {
                "clan": "Oda",
                "ally_clan": "Oda",
                "enemy_clan": "Shimazu",
                "bond_type": "shogun_aggression",
            }
        ]
    }
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Date",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            gs=gs,
            roster=roster,
            opportunities=opportunities,
            all_relations=all_relations,
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["create_opp"].assert_any_call(
        mock_db, "Date", "Oda", "Shimazu", "allied", created_turn=5, expires_turn=6
    )


@pytest.mark.asyncio
async def test_declare_war_on_shogun_via_opportunity_cascades_to_shogun_allies():
    """Oda (the actual victim) exercises its opportunity and declares war on
    Shogun Shimazu. The Shogun's OWN ally Mori must also get an opportunity to
    declare war on Oda — the defender's side of the war must be able to honour
    its bond, not just the aggressor's side. Without this, a clan allied to
    both belligerents (e.g. a Shogun ally that also holds a pact with the
    aggressor) can never choose a side."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Shimazu")]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}
    roster = [_daimyo("Oda", "1", 2), _daimyo("Shimazu", "2", 20)]
    opportunities = {
        "Oda": [
            {
                "clan": "Oda",
                "ally_clan": "Oda",
                "enemy_clan": "Shimazu",
                "bond_type": "shogun_aggression",
            }
        ]
    }
    all_relations = [
        {
            "clan_a": "Shimazu",
            "clan_b": "Mori",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            gs=gs,
            roster=roster,
            opportunities=opportunities,
            all_relations=all_relations,
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["create_opp"].assert_any_call(
        mock_db, "Mori", "Shimazu", "Oda", "allied", created_turn=5, expires_turn=6
    )


@pytest.mark.asyncio
async def test_declare_war_on_shogun_without_opportunity_does_not_cascade():
    """A non-shogun-target war declaration that exercises a different
    opportunity must not trigger the shogun-specific ally cascade — only
    declaring against the Shogun itself does."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [_war_entry("Oda", "Tokugawa")]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}
    opportunities = {
        "Oda": [
            {
                "clan": "Oda",
                "ally_clan": "Oda",
                "enemy_clan": "Tokugawa",
                "bond_type": "allied",
            }
        ]
    }
    all_relations = [
        {
            "clan_a": "Oda",
            "clan_b": "Date",
            "state": "allied",
            "established_turn": 1,
        },
    ]

    with ExitStack() as stack:
        m = _queue_patches(
            stack,
            queue=queue,
            gs=gs,
            opportunities=opportunities,
            all_relations=all_relations,
        )
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    for call in m["create_opp"].call_args_list:
        assert call.args[3] != "Shimazu"


@pytest.mark.asyncio
async def test_process_diplo_propose_alliance_clears_shogun_opportunity():
    """Allying with the Shogun clears any pending war opportunity against them."""
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Shimazu",
            "change": "propose_alliance",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
        {
            "clan": "Shimazu",
            "target": "Oda",
            "change": "propose_alliance",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, gs=gs)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["delete_opp"].assert_any_call(mock_db, "Oda", ["Shimazu"])


@pytest.mark.asyncio
async def test_process_diplo_propose_alliance_non_shogun_no_opportunity_cleanup():
    mock_db, _ = make_mock_db()
    cog = _resolver_cog(mock_db)
    queue = [
        {
            "clan": "Oda",
            "target": "Tokugawa",
            "change": "propose_alliance",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
        {
            "clan": "Tokugawa",
            "target": "Oda",
            "change": "propose_alliance",
            "action_type": "propose_alliance",
            "action_meta": None,
        },
    ]
    gs = {"current_turn": 5, "shogun_clan": "Shimazu"}

    with ExitStack() as stack:
        m = _queue_patches(stack, queue=queue, gs=gs)
        from bot.cogs.resolvers import ResolversCog

        await ResolversCog._process_diplo_queue(cog)

    m["delete_opp"].assert_not_called()
