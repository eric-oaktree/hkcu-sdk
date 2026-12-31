import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def _make_bot(provinces=None, clans=None, knowledge=None):
    bot = MagicMock()
    bot.db = MagicMock()
    bot.config = MagicMock()
    bot.config.admin_user_ids = []
    bot.game_locked = False
    return bot


def _make_interaction(user_id="123", faction="Oda"):
    interaction = MagicMock()
    interaction.user.id = int(user_id)
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_lead_trade_mission_rejects_target_with_no_coastal_province():
    """Domestic trade target must own at least one coastal province."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = _make_bot()
    cog = EconOrdersCog(bot)
    interaction = _make_interaction()

    character = {"discord_id": "123", "faction": "Oda", "current_location": "Osaka"}

    all_provinces = [
        # Tokugawa owns only an inland province
        {"province_name": "Edo", "province_owner": "Tokugawa", "coastal": False},
        # Oda has a coastal province (the trader's home)
        {"province_name": "Osaka", "province_owner": "Oda", "coastal": True},
    ]
    target_clan_row = {"clan_name": "Tokugawa"}

    with (
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._canonical_province_name",
            new=AsyncMock(return_value="Osaka"),
        ),
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._resolve_target",
            new=AsyncMock(return_value=character),
        ),
        patch(
            "bot.services.queries.clans.get_clan",
            new=AsyncMock(return_value=target_clan_row),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=all_provinces),
        ),
        patch(
            "bot.services.queries.diplomacy.get_all_relations",
            new=AsyncMock(return_value=[]),
        ),
    ):
        await cog.lead_trade_mission.callback(
            cog, interaction, province="Osaka", trade_target="Tokugawa"
        )

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "coastal" in msg.lower() or "no coastal" in msg.lower()


@pytest.mark.asyncio
async def test_lead_trade_mission_rejects_war_target():
    """Cannot trade with a clan you are at war with."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = _make_bot()
    cog = EconOrdersCog(bot)
    interaction = _make_interaction()

    character = {"discord_id": "123", "faction": "Oda", "current_location": "Osaka"}
    all_provinces = [
        {"province_name": "Osaka", "province_owner": "Oda", "coastal": True},
        {"province_name": "Nagasaki", "province_owner": "Tokugawa", "coastal": True},
    ]
    target_clan_row = {"clan_name": "Tokugawa"}
    war_relations = [{"clan_a": "Oda", "clan_b": "Tokugawa", "state": "at_war"}]

    with (
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._canonical_province_name",
            new=AsyncMock(return_value="Osaka"),
        ),
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._resolve_target",
            new=AsyncMock(return_value=character),
        ),
        patch(
            "bot.services.queries.clans.get_clan",
            new=AsyncMock(return_value=target_clan_row),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=all_provinces),
        ),
        patch(
            "bot.services.queries.diplomacy.get_all_relations",
            new=AsyncMock(return_value=war_relations),
        ),
    ):
        await cog.lead_trade_mission.callback(
            cog, interaction, province="Osaka", trade_target="Tokugawa"
        )

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "war" in msg.lower()


@pytest.mark.asyncio
async def test_lead_trade_mission_rejects_duplicate_partner():
    """Only one trade per partner per turn — a second character in the same faction
    cannot also queue a trade mission to the same target."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = _make_bot()
    cog = EconOrdersCog(bot)
    interaction = _make_interaction()

    character = {"discord_id": "456", "faction": "Oda", "current_location": "Kobe"}
    all_provinces = [
        {"province_name": "Kobe", "province_owner": "Oda", "coastal": True},
        {"province_name": "Nagasaki", "province_owner": "Tokugawa", "coastal": True},
    ]
    target_clan_row = {"clan_name": "Tokugawa"}
    existing_missions = [
        {
            "discord_id": "111",
            "faction": "Oda",
            "mission": "lead_trade_mission",
            "order_meta": "0;;Tokugawa",
        }
    ]

    with (
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._canonical_province_name",
            new=AsyncMock(return_value="Kobe"),
        ),
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._resolve_target",
            new=AsyncMock(return_value=character),
        ),
        patch(
            "bot.services.queries.clans.get_clan",
            new=AsyncMock(return_value=target_clan_row),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=all_provinces),
        ),
        patch(
            "bot.services.queries.diplomacy.get_all_relations",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=existing_missions),
        ),
    ):
        await cog.lead_trade_mission.callback(
            cog, interaction, province="Kobe", trade_target="Tokugawa"
        )

    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "already" in msg.lower() or "tokugawa" in msg.lower()


@pytest.mark.asyncio
async def test_facilitate_foreign_trade_sets_mission():
    """facilitate-foreign-trade stores the mission and responds with confirmation."""
    from bot.cogs.econ_orders import EconOrdersCog

    bot = _make_bot()
    cog = EconOrdersCog(bot)
    interaction = _make_interaction()

    character = {"discord_id": "123", "faction": "Oda", "current_location": "Osaka"}
    all_provinces = [
        {
            "province_name": "Osaka",
            "province_owner": "Oda",
            "controlled_by": "Oda",
            "coastal": True,
        }
    ]

    with (
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._canonical_province_name",
            new=AsyncMock(return_value="Osaka"),
        ),
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._resolve_target",
            new=AsyncMock(return_value=character),
        ),
        patch(
            "bot.services.queries.provinces.get_all_provinces",
            new=AsyncMock(return_value=all_provinces),
        ),
        patch(
            "bot.services.queries.characters.get_all_characters",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "bot.cogs.econ_orders.EconOrdersCog._set_character_mission",
            new=AsyncMock(),
        ) as mock_set,
    ):
        await cog.facilitate_foreign_trade.callback(cog, interaction, province="Osaka")

    mock_set.assert_called_once_with(
        "123",
        "facilitate_foreign_trade",
        "Osaka",
        submitted_by="123",
        character=character,
    )
    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "facilitate" in msg.lower() or "osaka" in msg.lower()


@pytest.mark.asyncio
async def test_resolve_facilitate_foreign_trade_grants_rep_costs_authority():
    """Facilitate resolver: character loses 1 authority, clan gains 1 rep."""
    from bot.cogs._resolvers_econ import resolve_facilitate_foreign_trade
    from bot.cogs.resolvers import GameState
    from tests.conftest import make_mock_db

    mock_db, mock_conn = make_mock_db(execute=None)

    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    character = {
        "discord_id": "123",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Osaka",
        "current_location": "Osaka",
        "mission": "facilitate_foreign_trade",
        "order_meta": "",
        "authority": 3,
    }
    state = GameState(
        clans=[{"clan_name": "Oda", "reputation_score": 10}],
    )

    with patch("bot.services.queries.clans.update_clan_reputation", new=AsyncMock()):
        updates, messages = await resolve_facilitate_foreign_trade(
            cog, [character], state
        )

    auth_update = next((u for k, u in updates if k == "123" and "authority" in u), None)
    assert auth_update is not None
    assert auth_update["authority"] == 2


@pytest.mark.asyncio
async def test_domestic_trade_partner_benefit_requires_facilitate():
    """Partner clan only receives +1 Mon / +1 Knowledge if they have a
    facilitate_foreign_trade character active this turn."""
    from bot.cogs._resolvers_econ import resolve_lead_trade_mission
    from bot.cogs.resolvers import GameState
    from tests.conftest import make_mock_db

    mock_db, mock_conn = make_mock_db(execute=None)
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._add_levies_to_province_army = AsyncMock()
    cog._tax_consumed_provinces = set()

    trader = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Osaka",
        "current_location": "Osaka",
        "mission": "lead_trade_mission",
        "order_meta": "0;;Tokugawa",
        "authority": 3,
    }
    state = GameState(
        roster=[trader],
        provinces=[
            {
                "province_name": "Osaka",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "coastal": True,
                "building_slot_1": "",
                "building_slot_2": "",
                "building_slot_3": "",
                "building_slot_4": "",
                "building_slot_5": "",
                "unit_produced_type": "",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": 10},
            {"clan_name": "Tokugawa", "treasury_mon": 5, "eliminated": False},
        ],
        knowledge=[
            {"clan": "Oda", "knowledge": 2},
            {"clan": "Tokugawa", "knowledge": 1},
        ],
    )

    with (
        patch("bot.services.queries.clans.update_clan", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
        patch("bot.services.queries.knowledge.update_clan_knowledge", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clan_reputation", new=AsyncMock()),
    ):
        updates, _ = await resolve_lead_trade_mission(cog, [trader], state)

    tok_row = next(c for c in state.clans if c["clan_name"] == "Tokugawa")
    assert tok_row["treasury_mon"] == 5


@pytest.mark.asyncio
async def test_domestic_trade_partner_benefit_paid_when_facilitate_active():
    """Partner clan receives +1 Mon / +1 Knowledge when they have a
    facilitate_foreign_trade character active."""
    from bot.cogs._resolvers_econ import resolve_lead_trade_mission
    from bot.cogs.resolvers import GameState
    from tests.conftest import make_mock_db

    mock_db, mock_conn = make_mock_db(execute=None)
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._add_levies_to_province_army = AsyncMock()
    cog._tax_consumed_provinces = set()

    trader = {
        "discord_id": "111",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "location": "Osaka",
        "current_location": "Osaka",
        "mission": "lead_trade_mission",
        "order_meta": "0;;Tokugawa",
        "authority": 3,
    }
    facilitator = {
        "discord_id": "222",
        "character_name": "Ieyasu",
        "faction": "Tokugawa",
        "location": "Nagasaki",
        "current_location": "Nagasaki",
        "mission": "facilitate_foreign_trade",
        "order_meta": "",
        "authority": 2,
    }
    state = GameState(
        roster=[trader, facilitator],
        provinces=[
            {
                "province_name": "Osaka",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "coastal": True,
                "building_slot_1": "",
                "building_slot_2": "",
                "building_slot_3": "",
                "building_slot_4": "",
                "building_slot_5": "",
                "unit_produced_type": "",
            }
        ],
        clans=[
            {"clan_name": "Oda", "treasury_mon": 10},
            {"clan_name": "Tokugawa", "treasury_mon": 5, "eliminated": False},
        ],
        knowledge=[
            {"clan": "Oda", "knowledge": 2},
            {"clan": "Tokugawa", "knowledge": 1},
        ],
    )

    with (
        patch("bot.services.queries.clans.update_clan", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clans_bulk", new=AsyncMock()),
        patch("bot.services.queries.knowledge.update_clan_knowledge", new=AsyncMock()),
        patch("bot.services.queries.clans.update_clan_reputation", new=AsyncMock()),
    ):
        updates, _ = await resolve_lead_trade_mission(cog, [trader], state)

    tok_row = next(c for c in state.clans if c["clan_name"] == "Tokugawa")
    assert tok_row["treasury_mon"] == 6


def _make_relations(pairs):
    """Build a clan_relations list. pairs = [(clan_a, clan_b, state_str)]"""
    return [{"clan_a": a, "clan_b": b, "state": s} for a, b, s in pairs]


def test_shogun_tribute_basic():
    """10% of eligible trade Mon (floored) goes to the Shogun."""
    from bot.cogs._resolvers_econ import _compute_shogun_tribute

    earned = {"Oda": 5, "Tokugawa": 5, "Shimazu": 5}
    relations = []
    shogun_clan = "Date"

    tribute, payers = _compute_shogun_tribute(earned, shogun_clan, relations)
    assert tribute == 1  # floor(15 * 0.10) = 1
    assert set(payers) == {"Oda", "Tokugawa", "Shimazu"}


def test_shogun_tribute_excludes_war_clans():
    """Clans at war with the Shogun are excluded from the tribute pool."""
    from bot.cogs._resolvers_econ import _compute_shogun_tribute

    earned = {"Oda": 10, "Tokugawa": 10}
    relations = _make_relations([("Date", "Oda", "at_war")])
    shogun_clan = "Date"

    tribute, payers = _compute_shogun_tribute(earned, shogun_clan, relations)
    assert tribute == 1  # floor(10 * 0.10) = 1 (only Tokugawa pays)
    assert "Oda" not in payers
    assert "Tokugawa" in payers


def test_shogun_tribute_excludes_clans_at_war_with_shogun_allies():
    """Clans at war with a Shogun ally are also excluded."""
    from bot.cogs._resolvers_econ import _compute_shogun_tribute

    earned = {"Oda": 10, "Tokugawa": 10, "Shimazu": 10}
    relations = _make_relations(
        [
            ("Date", "Tokugawa", "allied"),
            ("Oda", "Tokugawa", "at_war"),
        ]
    )
    shogun_clan = "Date"

    tribute, payers = _compute_shogun_tribute(earned, shogun_clan, relations)
    assert "Oda" not in payers
    assert "Tokugawa" in payers
    assert "Shimazu" in payers
    assert tribute == 2  # floor(20 * 0.10) = 2


def test_shogun_tribute_excludes_shogun_own_trades():
    """The Shogun clan's own trade Mon is not included in the tribute pool."""
    from bot.cogs._resolvers_econ import _compute_shogun_tribute

    earned = {"Date": 10, "Oda": 10}
    relations = []
    shogun_clan = "Date"

    tribute, payers = _compute_shogun_tribute(earned, shogun_clan, relations)
    assert "Date" not in payers
    assert tribute == 1  # floor(10 * 0.10) = 1 (only Oda)
