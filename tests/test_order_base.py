from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def make_bot(db=None):
    bot = MagicMock()
    bot.db = db or MagicMock()
    return bot


def make_interaction(user_id: int = 123456789, bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.client = bot or make_bot()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


def make_cog(db=None):
    from bot.cogs._order_base import OrderBase

    bot = make_bot(db=db)
    cog = OrderBase.__new__(OrderBase)
    cog.bot = bot
    return cog


INVOKER_ROW = {
    "discord_id": "123456789",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "title": "Daimyo",
    "mission": "",
    "status": "active",
}
TARGET_ROW = {
    "discord_id": "987654321",
    "character_name": "Hideyoshi",
    "faction": "Oda",
    "title": "Retainer",
    "mission": "",
    "status": "active",
}
OTHER_CLAN_ROW = {
    "discord_id": "111111111",
    "character_name": "Kenshin",
    "faction": "Uesugi",
    "title": "Daimyo",
    "mission": "",
    "status": "active",
}
ALL_ROWS = [INVOKER_ROW, TARGET_ROW, OTHER_CLAN_ROW]


# --- _resolve_target ---


async def test_resolve_target_none_returns_invoker_row(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    result = await cog._resolve_target(interaction, None)
    assert result == INVOKER_ROW


async def test_resolve_target_none_returns_none_when_invoker_not_on_roster(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    result = await cog._resolve_target(interaction, None)
    assert result is None


async def test_resolve_target_set_for_returns_target_row(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    result = await cog._resolve_target(interaction, "987654321")
    assert result == TARGET_ROW


async def test_resolve_target_returns_none_when_invoker_not_on_roster_with_set_for(
    mocker,
):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    result = await cog._resolve_target(interaction, "987654321")
    assert result is None


async def test_resolve_target_raises_on_self_targeting(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="Use the command directly"):
        await cog._resolve_target(interaction, "123456789")


async def test_resolve_target_raises_when_invoker_not_daimyo(mocker):
    non_daimyo_invoker = {**INVOKER_ROW, "title": "Retainer"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[non_daimyo_invoker, TARGET_ROW]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="Daimyo"):
        await cog._resolve_target(interaction, "987654321")


async def test_resolve_target_raises_when_target_not_found(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="not found"):
        await cog._resolve_target(interaction, "987654321")


async def test_resolve_target_raises_when_target_in_different_clan(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, OTHER_CLAN_ROW]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="not a member of your clan"):
        await cog._resolve_target(interaction, "111111111")


async def test_resolve_target_raises_when_target_already_has_mission(mocker):
    target_with_mission = {**TARGET_ROW, "mission": "move"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, target_with_mission]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="already has a mission"):
        await cog._resolve_target(interaction, "987654321")


async def test_resolve_target_accepts_typed_character_name(mocker):
    """Free text (no autocomplete pick) must still resolve to the target, not the invoker."""
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    result = await cog._resolve_target(interaction, "  hideyoshi ")
    assert result == TARGET_ROW


async def test_resolve_target_typed_name_ignores_other_clans(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="not found"):
        await cog._resolve_target(interaction, "Kenshin")


async def test_resolve_target_raises_on_ambiguous_typed_name(mocker):
    twin = {**TARGET_ROW, "discord_id": "222222222"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, TARGET_ROW, twin]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="More than one"):
        await cog._resolve_target(interaction, "Hideyoshi")


async def test_resolve_target_raises_on_self_targeting_by_name(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="Use the command directly"):
        await cog._resolve_target(interaction, "Nobunaga")


async def test_resolve_target_blank_set_for_returns_invoker_row(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    assert await cog._resolve_target(interaction, "   ") == INVOKER_ROW


# --- set_for coverage guard ---

# Commands that set a mission but deliberately have no Daimyo proxy.
_SET_FOR_EXEMPT = {"rally-peasants"}  # ronin only — no Daimyo to proxy for them


def _order_cog_commands():
    from bot.cogs.army_orders import ArmyOrdersCog
    from bot.cogs.econ_orders import EconOrdersCog
    from bot.cogs.social_orders import SocialOrdersCog

    for cog_cls in (ArmyOrdersCog, EconOrdersCog, SocialOrdersCog):
        cog = cog_cls(MagicMock())
        for cmd in cog.walk_app_commands():
            if hasattr(cmd, "callback"):
                yield cmd


def test_every_mission_command_supports_set_for():
    """Any command that writes a mission must expose set_for and route it through
    _resolve_target, so a Daimyo's proxy order can never silently land on the
    invoker's own character."""
    import inspect

    checked = []
    for cmd in _order_cog_commands():
        src = inspect.getsource(cmd.callback)
        sets_mission = "_set_character_mission(" in src or "View(" in src
        if not sets_mission or cmd.name in _SET_FOR_EXEMPT:
            continue
        checked.append(cmd.name)
        params = {p.name: p for p in cmd.parameters}
        assert "set_for" in params, f"/{cmd.qualified_name} is missing set_for"
        assert params[
            "set_for"
        ].autocomplete, f"/{cmd.qualified_name} set_for has no autocomplete"
        assert (
            "_resolve_target(interaction, set_for)" in src
        ), f"/{cmd.qualified_name} does not pass set_for to _resolve_target"
        assert "interaction.user.id" not in src.replace(
            "submitted_by=str(interaction.user.id)", ""
        ), f"/{cmd.qualified_name} reads interaction.user.id outside submitted_by"
    assert checked, "guard found no mission commands — detection is broken"


async def test_resolve_target_raises_when_target_dead(mocker):
    dead_target = {**TARGET_ROW, "status": "dead"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, dead_target]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="dead or captured"):
        await cog._resolve_target(interaction, "987654321")


async def test_resolve_target_raises_when_target_captured(mocker):
    captured_target = {**TARGET_ROW, "status": "captured"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, captured_target]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    with pytest.raises(RuntimeError, match="dead or captured"):
        await cog._resolve_target(interaction, "987654321")


async def test_resolve_target_allows_daimyo_to_target_npc(mocker):
    """Daimyos direct NPC orders too — NPCs have no player to submit one themselves."""
    npc_row = {**TARGET_ROW, "discord_id": "npc:deadbeef"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, npc_row]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    result = await cog._resolve_target(interaction, "npc:deadbeef")
    assert result == npc_row


# --- _clan_members_without_mission_autocomplete ---


async def test_autocomplete_returns_clan_members_without_mission(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    choices = await cog._clan_members_without_mission_autocomplete(interaction, "")
    names = [c.name for c in choices]
    values = [c.value for c in choices]
    assert "Hideyoshi" in names
    assert "987654321" in values
    assert "Nobunaga" not in names
    assert "Kenshin" not in names


async def test_autocomplete_excludes_members_with_mission(mocker):
    target_with_mission = {**TARGET_ROW, "mission": "move"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, target_with_mission]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    choices = await cog._clan_members_without_mission_autocomplete(interaction, "")
    assert choices == []


async def test_autocomplete_excludes_dead_and_captured_members(mocker):
    dead_row = {**TARGET_ROW, "discord_id": "111", "status": "dead"}
    captured_row = {**TARGET_ROW, "discord_id": "222", "status": "captured"}
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[INVOKER_ROW, dead_row, captured_row]),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    choices = await cog._clan_members_without_mission_autocomplete(interaction, "")
    assert choices == []


async def test_autocomplete_filters_by_current(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=ALL_ROWS),
    )
    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    choices = await cog._clan_members_without_mission_autocomplete(interaction, "xyz")
    assert choices == []


async def test_autocomplete_returns_empty_when_invoker_not_on_roster(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(
            return_value=[
                {
                    "discord_id": "999",
                    "character_name": "Other",
                    "faction": "Oda",
                    "title": "Retainer",
                    "mission": "",
                },
            ]
        ),
    )
    cog = make_cog()
    interaction = make_interaction()
    result = await cog._clan_members_without_mission_autocomplete(interaction, "")
    assert result == []


async def test_autocomplete_returns_empty_when_invoker_has_no_faction(mocker):
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(
            return_value=[
                {
                    "discord_id": "123456789",
                    "character_name": "Nobunaga",
                    "faction": "",
                    "title": "Daimyo",
                    "mission": "",
                },
            ]
        ),
    )
    cog = make_cog()
    interaction = make_interaction()
    result = await cog._clan_members_without_mission_autocomplete(interaction, "")
    assert result == []


async def test_autocomplete_filter_is_case_insensitive(mocker):
    from discord import app_commands

    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(
            return_value=[
                {
                    "discord_id": "123456789",
                    "character_name": "Nobunaga",
                    "faction": "Oda",
                    "title": "Daimyo",
                    "mission": "",
                },
                {
                    "discord_id": "456",
                    "character_name": "Hideyoshi",
                    "faction": "Oda",
                    "title": "Retainer",
                    "mission": "",
                },
            ]
        ),
    )
    cog = make_cog()
    interaction = make_interaction()
    result = await cog._clan_members_without_mission_autocomplete(interaction, "hide")
    assert len(result) == 1
    assert isinstance(result[0], app_commands.Choice)
    assert result[0].name == "Hideyoshi"


async def test_autocomplete_caps_at_25_results(mocker):
    members = [
        {
            "discord_id": str(i),
            "character_name": f"Member{i}",
            "faction": "Oda",
            "title": "Retainer",
            "mission": "",
        }
        for i in range(1, 28)
    ]
    invoker_row = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "title": "Daimyo",
        "mission": "",
    }
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=[invoker_row] + members),
    )
    cog = make_cog()
    interaction = make_interaction()
    result = await cog._clan_members_without_mission_autocomplete(interaction, "")
    assert len(result) == 25


# --- _army_connected_provinces_autocomplete (Expansion 4) ---


async def test_base_range_reaches_two_hops_unconditionally(mocker):
    """Base range: the first two hops are reachable regardless of ownership."""
    # Yamashiro (army location) → Yamato (Shimazu, not allied) — 2 hops total.
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": "Yamashiro", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Omi", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Yamato",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 0, "warfare": 0}]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=[]),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert (
        "Yamato" in province_names
    ), "Base range should reach 2 hops with no ownership requirement"


async def test_expansion_4_includes_third_hop_through_mutual_ally_territory(mocker):
    """Expansion 4+: hops beyond the base 2 through mutual ally-controlled territory are reachable."""
    # Map: Yamashiro (army location) → Omi (Oda, hop1) → Yamato (Shimazu, hop2) → Iga (Shimazu, hop3)
    # Oda and Shimazu are mutual allies, so Yamato and Iga are friendly.
    # With Expansion 4, Iga should be reachable as a third hop through Yamato.
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": "Yamashiro", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Omi", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Yamato",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
        {
            "province_name": "Iga",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
        {"province_a": "Yamato", "province_b": "Iga", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    alliances = [
        {"clan": "Oda", "target": "Shimazu"},
        {"clan": "Shimazu", "target": "Oda"},
    ]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=alliances),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert "Iga" in province_names


async def test_expansion_4_reaches_fourth_hop_but_not_fifth(mocker):
    """Expansion 4+: the range caps at exactly 4 hops — a 4th-hop province is
    reachable through friendly territory, a 5th-hop province is not."""
    # Yamashiro (Oda) -> Omi (Oda, hop1) -> Yamato (Oda, hop2) -> Iga (Oda, hop3)
    #   -> Ise (Oda, hop4) -> Owari (Oda, hop5)
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": n, "province_owner": "Oda", "controlled_by": "Oda"}
        for n in ("Yamashiro", "Omi", "Yamato", "Iga", "Ise", "Owari")
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
        {"province_a": "Yamato", "province_b": "Iga", "mountain": False},
        {"province_a": "Iga", "province_b": "Ise", "mountain": False},
        {"province_a": "Ise", "province_b": "Owari", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 4, "warfare": 0}]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=[]),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert "Ise" in province_names, "4th-hop province should be reachable"
    assert "Owari" not in province_names, "5th-hop province should not be reachable"


async def test_expansion_4_does_not_include_third_hop_through_non_allied_territory(
    mocker,
):
    """Expansion 4+: a third hop through enemy-controlled territory is not reachable."""
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": "Yamashiro", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Omi", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Yamato",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
        {
            "province_name": "Iga",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
        {"province_a": "Yamato", "province_b": "Iga", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 4, "warfare": 0}]
    # No mutual alliance
    alliances = []

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=alliances),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert "Iga" not in province_names


async def test_expansion_4_requires_transit_province_friendly_even_if_destination_is(
    mocker,
):
    """Expansion 4+: the transit province (hop 2) must itself be friendly — a
    friendly destination behind an unfriendly transit province is not reachable."""
    # Yamashiro (Oda) → Omi (hop1) → Yamato (Shimazu, unfriendly, hop2) → Iga (Oda, friendly, hop3)
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": "Yamashiro", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Omi", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Yamato",
            "province_owner": "Shimazu",
            "controlled_by": "Shimazu",
        },
        {"province_name": "Iga", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
        {"province_a": "Yamato", "province_b": "Iga", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 4, "warfare": 0}]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=[]),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert (
        "Iga" not in province_names
    ), "A friendly destination behind an unfriendly transit province must not be reachable"


async def test_expansion_4_treats_conquered_province_as_own_territory(mocker):
    """Expansion 4: a province controlled_by the clan but owned by another counts as friendly transit."""
    # Yamashiro (Oda) → Omi (hop1) → Yamato (controlled_by=Oda, province_owner=Shimazu, hop2) → Iga (Oda, hop3)
    # Yamato is a conquered province — Oda controls it but doesn't feudally own it.
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": "Yamashiro", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Omi", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Yamato",
            "province_owner": "Shimazu",
            "controlled_by": "Oda",
        },
        {"province_name": "Iga", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
        {"province_a": "Yamato", "province_b": "Iga", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 4, "warfare": 0}]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=[]),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert (
        "Iga" in province_names
    ), "A province controlled_by Oda should be treated as own territory for third-hop movement"


async def test_expansion_4_does_not_treat_enemy_controlled_own_province_as_friendly(
    mocker,
):
    """Expansion 4: a province owned by the clan but controlled by an enemy is not friendly transit."""
    # Yamashiro (Oda) → Omi (hop1) → Yamato (province_owner=Oda, controlled_by=Shimazu, hop2) → Iga (Oda, hop3)
    # Yamato is an Oda province currently occupied by Shimazu — should not be passable.
    character = {"discord_id": "123456789", "faction": "Oda"}
    army = {"army_name": "Oda Army 1", "location": "Yamashiro", "clan": "Oda"}
    provinces = [
        {"province_name": "Yamashiro", "province_owner": "Oda", "controlled_by": "Oda"},
        {"province_name": "Omi", "province_owner": "Oda", "controlled_by": "Oda"},
        {
            "province_name": "Yamato",
            "province_owner": "Oda",
            "controlled_by": "Shimazu",
        },
        {"province_name": "Iga", "province_owner": "Oda", "controlled_by": "Oda"},
    ]
    connections = [
        {"province_a": "Yamashiro", "province_b": "Omi", "mountain": False},
        {"province_a": "Omi", "province_b": "Yamato", "mountain": False},
        {"province_a": "Yamato", "province_b": "Iga", "mountain": False},
    ]
    knowledge = [{"clan": "Oda", "expansion": 4, "warfare": 0}]

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(return_value=character),
    )
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=[army])
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=provinces),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=connections),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_all_knowledge",
        new=AsyncMock(return_value=knowledge),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_allied_and_pacts",
        new=AsyncMock(return_value=[]),
    )

    cog = make_cog()
    interaction = make_interaction(user_id=123456789)
    interaction.namespace.army = "Oda Army 1"

    result = await cog._army_connected_provinces_autocomplete(interaction, "")
    province_names = [c.value for c in result]

    assert (
        "Iga" not in province_names
    ), "A province owned by Oda but controlled by Shimazu should not be passable own territory"


# --- _set_character_mission audit log ---


async def test_set_character_mission_logs_order_when_params_provided():
    """append_order_log is called when submitted_by and character are passed."""
    from bot.cogs._order_base import OrderBase

    cog = OrderBase.__new__(OrderBase)
    mock_db = MagicMock()

    mock_bot = MagicMock()
    mock_bot.db = mock_db
    cog.bot = mock_bot

    character = {
        "discord_id": "222",
        "character_name": "Nobunaga",
        "faction": "Oda",
    }

    with (
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_update,
        patch(
            "bot.services.queries.game_state.get_game_state", new_callable=AsyncMock
        ) as mock_gs,
        patch(
            "bot.services.queries.logs.append_order_log", new_callable=AsyncMock
        ) as mock_log,
    ):

        mock_gs.return_value = {"current_turn": 2, "current_year": 1561}

        await cog._set_character_mission(
            "222",
            "move_army",
            "Kyoto",
            order_meta="Army A",
            submitted_by="111",
            character=character,
        )

        mock_update.assert_called_once()
        mock_log.assert_called_once_with(
            mock_db,
            turn=2,
            year=1561,
            submitter_discord_id="111",
            target_discord_id="222",
            target_character_name="Nobunaga",
            target_faction="Oda",
            is_proxy=True,
            order_data={
                "mission": "move_army",
                "location": "Kyoto",
                "order_meta": "Army A",
            },
        )


async def test_set_character_mission_no_log_when_params_omitted():
    """append_order_log is NOT called when submitted_by/character are not passed."""
    from bot.cogs._order_base import OrderBase

    cog = OrderBase.__new__(OrderBase)
    mock_bot = MagicMock()
    mock_bot.db = MagicMock()
    cog.bot = mock_bot

    with (
        patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ),
        patch(
            "bot.services.queries.logs.append_order_log", new_callable=AsyncMock
        ) as mock_log,
    ):

        await cog._set_character_mission("222", "tax_province", "Owari")

        mock_log.assert_not_called()
