from __future__ import annotations

import discord
from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_cog():
    cog = MagicMock()
    cog.bot.db = MagicMock()
    cog.bot.get_guild.return_value = None
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._counterspy_checked_spy_ids = set()
    cog._counterspy_caught_spy_ids = set()
    return cog


def make_state(
    roster=None,
    provinces=None,
    armies=None,
):
    from bot.cogs.resolvers import GameState

    return GameState(
        roster=[dict(r) for r in (roster or [])],  # copy to prevent cross-test mutation
        provinces=[
            dict(p) for p in (provinces or [])
        ],  # copy to prevent cross-test mutation
        armies=armies or [],
        clans=[],
    )


def _iter_update_dicts(updates):
    """Iterate updates as (row_index_or_None, fields_dict) pairs.

    Handles both the old tuple format (row_index, dict) and the new dict-only
    format returned by _movement_update after Task 15 migration.
    """
    for u in updates:
        if isinstance(u, dict):
            yield (None, u)
        else:
            yield u


PROVINCE = {
    "province_name": "Kyoto",
    "province_owner": "Oda",
    "controlled_by": "Oda",
    "province_terrain": "Plains",
    "rgo_type": "Rice",
    "province_type": "Core",
    "coastal": "No",
    "unit_produced_type": "spear_levies",
    "tax_stockpile_current": 5,
    "tax_stockpile_cap": 10,
    "tax_regen_per_turn": 2,
    "mon_bonus": "",
    "manpower_stockpile_current": 4,
    "manpower_stockpile_cap": 8,
    "manpower_regen_per_turn": 1,
    "levy_bonus": "",
    "building_cost_reduction": "",
    "building_slot_1": "",
    "building_slot_2": "",
    "building_slot_3": "",
    "building_slot_4": "",
    "building_slot_5": "",
}


def make_spy(**overrides):
    return {
        "discord_id": "111",
        "character_name": "Shadow",
        "faction": "Imagawa",
        "location": "Kyoto",
        "mission": "infiltrate_province",
        "authority": 10,
        "title": "",
        "status": "",
        **overrides,
    }


SPY_CHARACTER = make_spy()


# ---------------------------------------------------------------------------
# resolve_infiltrate_province tests
# ---------------------------------------------------------------------------


async def test_infiltrate_reduces_stockpiles():
    """Both Tax and Manpower stockpiles drop by 1."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),  # escapes
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    update_provinces_bulk.assert_awaited_once()
    prov_updates = update_provinces_bulk.call_args.args[1]
    assert len(prov_updates) == 1
    prov_name, fields = prov_updates[0]
    assert prov_name == "Kyoto"
    assert fields["tax_stockpile_current"] == 4
    assert fields["manpower_stockpile_current"] == 3


async def test_infiltrate_stockpiles_floor_at_zero():
    """Stockpiles do not go below 0."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    province_empty = {
        **PROVINCE,
        "tax_stockpile_current": 0,
        "manpower_stockpile_current": 0,
    }
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[province_empty],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    prov_updates = update_provinces_bulk.call_args.args[1]
    _, fields = prov_updates[0]
    assert fields["tax_stockpile_current"] == 0
    assert fields["manpower_stockpile_current"] == 0


async def test_infiltrate_two_spies_same_province_stacks():
    """Two spies at the same province drain 2 from each stockpile."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    spy2 = make_spy(discord_id="222", character_name="Ghost")
    cog = make_cog()
    state = make_state(
        roster=[spy, spy2],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy, spy2], state)

    prov_updates = update_provinces_bulk.call_args.args[1]
    assert len(prov_updates) == 1
    _, fields = prov_updates[0]
    assert fields["tax_stockpile_current"] == 3  # 5 - 2
    assert fields["manpower_stockpile_current"] == 2  # 4 - 2


async def test_infiltrate_escape_reduces_authority_by_2():
    """On escape, infiltrator loses 2 Authority. Authority -2 is always applied."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),  # escapes
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    # Find the update dict for the spy that sets authority.
    all_update_dicts = [u for _, u in _iter_update_dicts(updates)]
    assert any(u.get("authority") == 8 for u in all_update_dicts)  # 10 - 2


async def test_infiltrate_capture_keeps_authority_minus_two():
    """On capture, Authority takes only the usual −2: prisoners keep Authority (escape odds)."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch(
            "random.randint", return_value=3
        ),  # roll=3, base capture_chance=3 → captured
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    all_update_dicts = [u for _, u in _iter_update_dicts(updates)]
    expected = 8  # make_spy() starts at Authority 10
    assert [u["authority"] for u in all_update_dicts if "authority" in u] == [
        expected
    ], "captured spy only takes the usual −2 Authority"
    assert any(
        u.get("status") == "captured" for u in all_update_dicts
    ), "status must be captured"


async def test_infiltrate_capture_posts_to_world_decs():
    """On capture, an announcement is posted to world_decs."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    world_decs = AsyncMock()
    cog._get_named_channel.side_effect = lambda name: (
        world_decs if name == "world_decs" else None
    )
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=3),  # roll=3, base capture_chance=3
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    # world_decs channel received a message (via _post_to_channel)
    cog._post_to_channel.assert_awaited()


async def test_infiltrate_kill_sets_status_dead():
    """Roll in kill zone → status=dead, title and faction cleared."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=6),  # roll=6, kill zone = 6..10
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    dead_update = next(
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "dead"
    )
    assert dead_update["title"] == ""
    assert dead_update["faction"] == ""


async def test_infiltrate_general_increases_risk():
    """General with authority=10 at province → capture_chance=15, kill_chance=15."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    general = {
        "discord_id": "999",
        "character_name": "General",
        "faction": "Oda",
        "authority": 10,
        "status": "",
    }
    army = {
        "army_name": "Oda Army",
        "location": "Kyoto",
        "leader_id": "999",
        "clan": "Oda",
        "spear_levies": 100,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }
    cog = make_cog()
    state = make_state(
        roster=[spy, general],
        provinces=[PROVINCE],
        armies=[army],
    )

    # Without general: base capture=3, kill=3; roll=13 → escape.
    # With general (authority=10): capture_chance=13, kill_chance=13; roll=13 → captured (≤13).
    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=13),
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    assert any(u.get("status") == "captured" for _, u in _iter_update_dicts(updates))


async def test_infiltrate_posts_intel_to_orders_channel():
    """Intel embed is sent to the faction orders channel."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    orders_channel = AsyncMock()
    cog = make_cog()
    cog._get_named_channel.side_effect = lambda name: (
        orders_channel if "orders" in name else None
    )

    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    # Should send an embed (channel.send called with embed= kwarg)
    embed_calls = [c for c in orders_channel.send.call_args_list if "embed" in c.kwargs]
    assert len(embed_calls) == 1


async def test_infiltrate_unknown_province_skips_gracefully():
    """If province not in state.provinces, skip without crashing."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy_elsewhere = {**SPY_CHARACTER, "location": "Nonexistent Province"}
    cog = make_cog()
    state = make_state(
        roster=[spy_elsewhere],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", update_provinces_bulk
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy_elsewhere], state)

    update_provinces_bulk.assert_not_awaited()
    # Movement update still applied (lowercase "mission")
    assert any(u.get("mission") == "" for _, u in _iter_update_dicts(updates))
    cog._append_mission_log.assert_awaited_once_with(spy_elsewhere, state)


async def test_infiltrate_mission_log_always_called():
    """_append_mission_log is called for every character."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    cog._append_mission_log.assert_awaited_once_with(spy, state)


async def test_infiltrate_embed_includes_army_units():
    """Embed includes army unit counts when an army is present at the province."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    orders_channel = AsyncMock()
    cog = make_cog()
    cog._get_named_channel.side_effect = lambda name: (
        orders_channel if "orders" in name else None
    )

    army = {
        "army_name": "Oda Army",
        "location": "Kyoto",
        "leader_id": "",
        "clan": "Oda",
        "spear_levies": 100,
        "sword_levies": 0,
        "archer_levies": 50,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 10,
        "siege_weapons": 0,
    }

    spy = make_spy()
    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
        armies=[army],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    embed_calls = [c for c in orders_channel.send.call_args_list if "embed" in c.kwargs]
    assert len(embed_calls) == 1
    embed = embed_calls[0].kwargs["embed"]
    # Verify army field is present
    field_names = [f.name for f in embed.fields]
    assert any("Oda Army" in n for n in field_names)
    # Verify non-zero units are in the field value
    army_field = next(f for f in embed.fields if "Oda Army" in f.name)
    assert "spear_levies: 100" in army_field.value
    assert "archer_levies: 50" in army_field.value
    assert "samurai: 10" in army_field.value


# ---------------------------------------------------------------------------
# resolve_infiltrate_province: notification-path tests
#
# These tests verify WHICH channels receive messages in each outcome:
#   - Province not found  → only mission log, no channel posts
#   - Success (escape)    → only spy's orders channel; nothing public
#   - Capture             → spy's orders (descriptive) + world_decs (brief, no province)
#                           + owner's orders (spy captured at province)
#   - Kill                → spy's orders (descriptive) + graveyard
#                           + owner's orders (spy killed at province); NOT world_decs
# ---------------------------------------------------------------------------


def _make_channel_tracker():
    """Return a (channel_map, get_named_channel_side_effect) pair.

    channel_map keys: 'imagawa_orders', 'oda_orders', 'world_decs', 'graveyard'.
    Each value is a fresh AsyncMock so .send() / call counts can be inspected.
    """
    channels = {
        "imagawa_orders": AsyncMock(name="imagawa_orders"),
        "oda_orders": AsyncMock(name="oda_orders"),
        "world_decs": AsyncMock(name="world_decs"),
        "graveyard": AsyncMock(name="graveyard"),
    }

    def _get(name):
        return channels.get(name)

    return channels, _get


# Province whose owner AND controller is Oda; the spy belongs to Imagawa.
PROV_ODA = {
    **PROVINCE,
    "province_name": "Kyoto",
    "province_owner": "Oda",
    "controlled_by": "Oda",
}


async def test_infiltrate_success_no_public_announcement():
    """On a clean escape, world_decs and graveyard receive no messages."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()  # faction=Imagawa, location=Kyoto, authority=10
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=99),  # high roll → escape
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    # _post_to_channel was never called with the world_decs or graveyard channel
    for call in cog._post_to_channel.call_args_list:
        channel_arg = call.args[0]
        assert (
            channel_arg is not channels["world_decs"]
        ), "world_decs must not receive a message on success"
        assert (
            channel_arg is not channels["graveyard"]
        ), "graveyard must not receive a message on success"

    # Neither channel received a direct .send() call
    channels["world_decs"].send.assert_not_called()
    channels["graveyard"].send.assert_not_called()


async def test_infiltrate_success_does_not_notify_province_owner():
    """On escape, the province owner/controller's orders channel is not notified."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()  # faction=Imagawa, province controlled by Oda
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    # oda_orders must not have been passed to _post_to_channel
    for call in cog._post_to_channel.call_args_list:
        channel_arg = call.args[0]
        assert (
            channel_arg is not channels["oda_orders"]
        ), "Province owner's orders channel must not be notified on a successful infiltration"

    channels["oda_orders"].send.assert_not_called()


async def test_infiltrate_success_only_notifies_spy_faction_orders():
    """On escape, only the spy's own faction orders channel is posted to."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()  # faction=Imagawa
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    # The spy's orders channel received the completion message
    spy_orders_calls = [
        call
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["imagawa_orders"]
    ]
    assert (
        len(spy_orders_calls) >= 1
    ), "spy faction orders channel must receive a message"

    # The intel embed also goes to imagawa_orders via .send(embed=...)
    embed_calls = [
        c for c in channels["imagawa_orders"].send.call_args_list if "embed" in c.kwargs
    ]
    assert (
        len(embed_calls) == 1
    ), "intel embed must be sent to spy faction orders channel"


async def test_infiltrate_capture_announces_to_world_decs():
    """On capture, world_decs receives a brief announcement naming the spy only — no province or faction."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)  # authority=0 → base capture_chance=5, kill=5
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value=None),
        ),
        patch("random.randint", return_value=3),  # roll=3, capture_chance=3 → captured
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    world_decs_calls = [
        call
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["world_decs"]
    ]
    assert (
        len(world_decs_calls) == 1
    ), "world_decs must receive exactly one capture announcement"
    msg = world_decs_calls[0].args[1]
    assert "Shadow" in msg, "announcement must name the spy"
    assert "captured" in msg.lower(), "announcement must say 'captured'"
    # Province and faction must NOT be revealed in the public announcement
    assert (
        "Kyoto" not in msg
    ), "world_decs must not reveal which province was infiltrated"
    assert "Imagawa" not in msg, "world_decs must not reveal the spy's faction"


async def test_infiltrate_capture_spy_orders_descriptive():
    """On capture, spy's orders channel gets a descriptive message naming the province and outcome."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value=None),
        ),
        patch("random.randint", return_value=3),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    spy_orders_msgs = [
        call.args[1]
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["imagawa_orders"]
    ]
    # At least one message must mention both the capture outcome and the province
    assert any(
        "captured" in m.lower() and "Kyoto" in m for m in spy_orders_msgs
    ), f"spy's orders must get a capture+province message; got: {spy_orders_msgs}"


async def test_infiltrate_capture_owner_orders_notified():
    """On capture, the province controller's orders channel is notified about the spy."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value=None),
        ),
        patch("random.randint", return_value=3),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    owner_calls = [
        call
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["oda_orders"]
    ]
    assert (
        len(owner_calls) >= 1
    ), "province controller's orders channel must be notified on capture"
    msg = owner_calls[0].args[1]
    assert "Kyoto" in msg, "owner notification must name the province"
    assert (
        "spy" in msg.lower() or "captured" in msg.lower()
    ), "owner notification must mention spy or capture"


async def test_infiltrate_kill_announces_to_graveyard():
    """On kill, an announcement is posted to the graveyard channel."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)  # base capture=5, kill=5
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=6),  # roll=6, kill zone = 6..10
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    graveyard_calls = [
        call
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["graveyard"]
    ]
    assert (
        len(graveyard_calls) == 1
    ), "graveyard must receive exactly one death announcement"
    assert "Shadow" in graveyard_calls[0].args[1], "announcement must name the spy"
    assert "Kyoto" in graveyard_calls[0].args[1], "announcement must name the province"


async def test_infiltrate_kill_does_not_post_to_world_decs():
    """On kill, world_decs is NOT posted to (graveyard only)."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=6),  # kill zone
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    for call in cog._post_to_channel.call_args_list:
        assert (
            call.args[0] is not channels["world_decs"]
        ), "world_decs must not receive a message on kill (only graveyard)"


async def test_infiltrate_kill_spy_orders_descriptive():
    """On kill, spy's orders channel gets a descriptive message naming the province and outcome."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=6),  # kill zone
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    spy_orders_msgs = [
        call.args[1]
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["imagawa_orders"]
    ]
    assert any(
        "killed" in m.lower() and "Kyoto" in m for m in spy_orders_msgs
    ), f"spy's orders must get a kill+province message; got: {spy_orders_msgs}"


async def test_infiltrate_kill_owner_orders_notified():
    """On kill, the province controller's orders channel is notified about the spy."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=6),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    owner_calls = [
        call
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["oda_orders"]
    ]
    assert (
        len(owner_calls) >= 1
    ), "province controller's orders channel must be notified on kill"
    msg = owner_calls[0].args[1]
    assert "Kyoto" in msg, "owner notification must name the province"
    assert (
        "spy" in msg.lower() or "killed" in msg.lower()
    ), "owner notification must mention spy or kill"


async def test_infiltrate_base_chances_halved():
    """Base capture and kill are each 3% (halved from 5).
    roll=7 with no army leader must escape (old base-5 kill zone was 6-10; new kill zone is 4-6).
    """
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=7),  # old kill zone; must now escape
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    all_dicts = [u for _, u in _iter_update_dicts(updates)]
    assert not any(
        u.get("status") in ("captured", "dead") for u in all_dicts
    ), "roll=7 with no leader must escape with halved base chances"


async def test_infiltrate_province_not_found_no_channel_posts():
    """When province is not in state, no channel posts occur at all."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(location="Nonexistent")
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],  # "Kyoto" is present, but spy is at "Nonexistent"
    )

    with patch(
        "bot.services.queries.provinces.update_provinces_bulk", AsyncMock()
    ) as mock_bulk:
        await resolve_infiltrate_province(cog, [spy], state)

    # No channel posts of any kind
    cog._post_to_channel.assert_not_awaited()
    # No province DB writes
    mock_bulk.assert_not_awaited()


# ---------------------------------------------------------------------------
# resolve_counterspy tests
# ---------------------------------------------------------------------------

COUNTERSPY_CHARACTER = {
    "discord_id": "222",
    "character_name": "Watcher",
    "faction": "Oda",
    "location": "Owari",  # capital placeholder
    "mission": "counterspy",
    "authority": 5,
    "title": "",
    "status": "",
}

INFILTRATOR = {
    "discord_id": "333",
    "character_name": "ShadowNinja",
    "faction": "Imagawa",
    "location": "Kyoto",  # target province (controlled by Oda)
    "mission": "infiltrate_province",
    "authority": 3,
    "title": "",
    "status": "",
}

PROVINCE_ODA_CONTROLLED = {
    **PROVINCE,
    "province_name": "Kyoto",
    "controlled_by": "Oda",
}


async def test_counterspy_catches_infiltrator():
    """Counterspy catches a spy in controlled territory (100% chance via 20-point advantage)."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = {**COUNTERSPY_CHARACTER, "authority": 30}
    spy = {**INFILTRATOR, "authority": 10}
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=100):
        updates, _ = await resolve_counterspy(cog, [cs], state)

    captured = next(
        (u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"),
        None,
    )
    assert captured is not None
    assert "authority" not in captured  # prisoners keep their Authority


async def test_counterspy_posts_to_orders_channel():
    """Catch announcement goes to the counterspy's faction orders channel only."""
    from bot.cogs._resolvers_social import resolve_counterspy

    orders_channel = AsyncMock()
    world_decs = AsyncMock()
    cog = make_cog()
    cog._get_named_channel.side_effect = lambda name: (
        orders_channel
        if "oda_orders" in name
        else (world_decs if "world_decs" in name else None)
    )

    state = make_state(
        roster=[COUNTERSPY_CHARACTER, INFILTRATOR],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    # Orders channel gets the catch message
    cog._post_to_channel.assert_awaited()
    # world_decs is never posted to
    world_decs.send.assert_not_called()


async def test_counterspy_no_infiltrators_in_territory():
    """No infiltrators → counterspy completes quietly, no capture update."""
    from bot.cogs._resolvers_social import resolve_counterspy

    # Infiltrator is in a province NOT controlled by Oda
    infiltrator_elsewhere = {
        **INFILTRATOR,
        "location": "Imagawa Province",
    }
    province_not_oda = {
        **PROVINCE,
        "province_name": "Imagawa Province",
        "controlled_by": "Imagawa",
    }

    cog = make_cog()
    state = make_state(
        roster=[COUNTERSPY_CHARACTER, infiltrator_elsewhere],
        provinces=[PROVINCE_ODA_CONTROLLED, province_not_oda],
    )

    updates, _ = await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    captured = next(
        (u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"),
        None,
    )
    assert captured is None
    # movement update still applied (lowercase "mission")
    assert any(u.get("mission") == "" for _, u in _iter_update_dicts(updates))


async def test_counterspy_no_infiltrators_message_wording():
    """No infiltrators → message says 'completed a counter spy mission but found none.'"""
    from bot.cogs._resolvers_social import resolve_counterspy

    cog = make_cog()
    orders_ch = AsyncMock()
    cog._get_named_channel.side_effect = lambda name: (
        orders_ch if "oda_orders" in name else None
    )
    # No infiltrators at all in the roster
    state = make_state(
        roster=[COUNTERSPY_CHARACTER],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    messages = [call.args[1] for call in cog._post_to_channel.call_args_list]
    assert any(
        "completed a counter spy mission but found none" in m for m in messages
    ), f"empty-territory message must say 'completed a counter spy mission but found none'; got: {messages}"


async def test_counterspy_two_spies_one_counterspy_catches_one():
    """With 2 infiltrators and 1 counterspy (100% catch chance), exactly 1 is caught."""
    from bot.cogs._resolvers_social import resolve_counterspy

    # Use 20-point authority advantage so catch is guaranteed (chance=100%)
    cs = {**COUNTERSPY_CHARACTER, "authority": 30}
    spy1 = {**INFILTRATOR, "discord_id": "333", "authority": 10}
    spy2 = {
        **INFILTRATOR,
        "discord_id": "444",
        "character_name": "ShadowNinja2",
        "authority": 10,
    }
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy1, spy2],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=100):
        updates, _ = await resolve_counterspy(cog, [cs], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 1


async def test_counterspy_two_counterspies_two_spies_both_caught():
    """With 2 infiltrators and 2 counterspies (100% catch chance), both are caught."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs1 = {**COUNTERSPY_CHARACTER, "discord_id": "222", "authority": 30}
    cs2 = {
        **COUNTERSPY_CHARACTER,
        "discord_id": "555",
        "character_name": "Watcher2",
        "authority": 30,
    }
    spy1 = {**INFILTRATOR, "discord_id": "333", "authority": 10}
    spy2 = {
        **INFILTRATOR,
        "discord_id": "444",
        "character_name": "ShadowNinja2",
        "authority": 10,
    }
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs1, cs2, spy1, spy2],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=100):
        updates, _ = await resolve_counterspy(cog, [cs1, cs2], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 2


async def test_counterspy_skips_already_dead_infiltrators():
    """Infiltrators already dead in pre-resolution state are not caught."""
    from bot.cogs._resolvers_social import resolve_counterspy

    dead_infiltrator = {**INFILTRATOR, "status": "dead"}
    cog = make_cog()
    state = make_state(
        roster=[COUNTERSPY_CHARACTER, dead_infiltrator],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    updates, _ = await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 0


async def test_counterspy_empty_controlled_by_does_not_match():
    """Province with empty controlled_by does not qualify as counterspy territory."""
    from bot.cogs._resolvers_social import resolve_counterspy

    province_uncontrolled = {**PROVINCE_ODA_CONTROLLED, "controlled_by": ""}
    cog = make_cog()
    state = make_state(
        roster=[COUNTERSPY_CHARACTER, INFILTRATOR],
        provinces=[province_uncontrolled],
    )

    updates, _ = await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 0


async def test_counterspy_mission_log_called():
    """_append_mission_log is called for every counterspy."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cog = make_cog()
    state = make_state(
        roster=[COUNTERSPY_CHARACTER],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    cog._append_mission_log.assert_awaited_once_with(COUNTERSPY_CHARACTER, state)


async def test_counterspy_does_not_catch_own_faction():
    """Counterspy does not catch members of their own faction."""
    from bot.cogs._resolvers_social import resolve_counterspy

    friendly_spy = {
        **INFILTRATOR,
        "discord_id": "777",
        "faction": "Oda",
        "character_name": "FriendlySpy",
    }
    cog = make_cog()
    state = make_state(
        roster=[COUNTERSPY_CHARACTER, friendly_spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    updates, _ = await resolve_counterspy(cog, [COUNTERSPY_CHARACTER], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 0


# ---------------------------------------------------------------------------
# resolve_counterspy: reworked authority-roll mechanic tests
#
# Formula: chance = clamp(50 + (cs_auth - spy_auth) * 2.5, 0, 100)
# Roll: random.randint(1, 100) <= chance → caught
# Resolution order: counterspy runs BEFORE infiltrate_province.
# Spies targeted (caught or not) are marked in cog._counterspy_checked_spy_ids;
# infiltrate_province skips the risk roll for any spy in that set.
# ---------------------------------------------------------------------------


def _make_cs_char(auth=10, discord_id="222", faction="Oda") -> dict:
    return {
        "discord_id": discord_id,
        "character_name": "Watcher",
        "faction": faction,
        "location": "Owari",
        "mission": "counterspy",
        "authority": auth,
        "title": "",
        "status": "",
    }


def _make_infiltrator(
    auth=10, discord_id="333", faction="Imagawa", location="Kyoto"
) -> dict:
    return {
        "discord_id": discord_id,
        "character_name": "Shadow",
        "faction": faction,
        "location": location,
        "mission": "infiltrate_province",
        "authority": auth,
        "title": "",
        "status": "",
    }


async def test_counterspy_resolves_before_infiltrate_in_order():
    """counterspy is in MISSION_RESOLVE_ORDER; infiltrate_province runs post-battles in _post_resolution_checks."""
    from bot.cogs.resolvers import MISSION_RESOLVE_ORDER

    # counterspy must still be in the per-turn pass so the cog attributes it sets
    # (_counterspy_checked_spy_ids, _counterspy_caught_spy_ids) are ready before
    # infiltrate_province runs in _post_resolution_checks.
    assert (
        "counterspy" in MISSION_RESOLVE_ORDER
    ), "counterspy must be in the per-turn mission order"
    assert (
        "infiltrate_province" not in MISSION_RESOLVE_ORDER
    ), "infiltrate_province must run post-battles, not in the per-turn mission order"


async def test_counterspy_equal_authority_roll_at_threshold_catches():
    """Equal authority → 50% chance; roll=50 (at threshold) → caught."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy = _make_infiltrator(auth=10)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=50):
        updates, _ = await resolve_counterspy(cog, [cs], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 1, "roll=50 at 50% chance must catch the spy"


async def test_counterspy_equal_authority_roll_above_threshold_misses():
    """Equal authority → 50% chance; roll=51 (above threshold) → not caught."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy = _make_infiltrator(auth=10)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=51):
        updates, _ = await resolve_counterspy(cog, [cs], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 0, "roll=51 at 50% chance must miss"


async def test_counterspy_twenty_point_advantage_always_catches():
    """cs_auth - spy_auth = 20 → chance=100%; roll=100 still catches."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=30)
    spy = _make_infiltrator(auth=10)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=100):
        updates, _ = await resolve_counterspy(cog, [cs], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 1, "20-point advantage must guarantee capture"


async def test_counterspy_twenty_point_disadvantage_never_catches():
    """cs_auth - spy_auth = -20 → chance=0%; roll=1 still misses."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy = _make_infiltrator(auth=30)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=1):
        updates, _ = await resolve_counterspy(cog, [cs], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert len(captured) == 0, "20-point disadvantage must mean zero chance of capture"


async def test_counterspy_miss_reveals_province_not_faction():
    """When counterspy misses, the orders channel reveals the province but NOT the spy's faction."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy = _make_infiltrator(auth=10)
    orders_ch = AsyncMock()
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    cog._get_named_channel.side_effect = lambda name: (
        orders_ch if "oda_orders" in name else None
    )
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=51):  # miss
        await resolve_counterspy(cog, [cs], state)

    # Only check messages sent to the orders channel — umpire channel intentionally reveals faction
    orders_messages = [
        call.args[1]
        for call in cog._post_to_channel.call_args_list
        if call.args and call.args[0] is orders_ch
    ]
    assert any(
        "Kyoto" in m for m in orders_messages
    ), f"miss must reveal the province in orders channel; got: {orders_messages}"
    assert not any(
        "Imagawa" in m for m in orders_messages
    ), f"miss must NOT reveal the spy's faction in orders channel; got: {orders_messages}"


async def test_counterspy_miss_message_wording():
    """Miss message matches the expected template (province named, counterspy named, no faction)."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy = _make_infiltrator(auth=10)
    orders_ch = AsyncMock()
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    cog._get_named_channel.side_effect = lambda name: (
        orders_ch if "oda_orders" in name else None
    )
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with patch("random.randint", return_value=51):  # miss
        await resolve_counterspy(cog, [cs], state)

    messages = [call.args[1] for call in cog._post_to_channel.call_args_list]
    assert any(
        "Kyoto" in m and "Watcher" in m and "could not apprehend" in m for m in messages
    ), f"miss message must name province and counterspy and say 'could not apprehend'; got: {messages}"


async def test_counterspy_catch_reveals_spy_faction_and_province():
    """When counterspy catches the spy, the orders channel names spy, faction, province, and dungeon."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=30)
    spy = _make_infiltrator(auth=10)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with (
        patch("random.randint", return_value=100),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value="Owari"),
        ),
    ):
        await resolve_counterspy(cog, [cs], state)

    messages = [call.args[1] for call in cog._post_to_channel.call_args_list]
    catch_msg = next((m for m in messages if "Imagawa" in m and "Kyoto" in m), None)
    assert (
        catch_msg is not None
    ), f"catch message must name spy faction and province; got: {messages}"
    assert "Shadow" in catch_msg, "catch message must include the spy's name"
    assert "dungeon" in catch_msg.lower(), "catch message must mention the dungeon"
    assert (
        "Owari" in catch_msg
    ), "catch message must name the capital where they are jailed"


async def test_counterspy_marks_targeted_spy_in_checked_set():
    """Any spy selected for a counterspy check is added to _counterspy_checked_spy_ids."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy = _make_infiltrator(auth=10, discord_id="333")
    cog = make_cog()
    cog._counterspy_checked_spy_ids = set()
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    # Regardless of catch or miss, spy must be in the set
    with patch("random.randint", return_value=99):  # likely miss at equal auth
        await resolve_counterspy(cog, [cs], state)

    assert (
        "333" in cog._counterspy_checked_spy_ids
    ), "targeted spy must be in _counterspy_checked_spy_ids"


async def test_infiltrate_risk_roll_skipped_if_counterspy_targeted():
    """Spy already checked by counterspy (but not caught) auto-escapes the risk roll."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)  # base chance 3%; roll=1 would capture normally
    cog = make_cog()
    # Simulate counterspy having already run and checked this spy
    cog._counterspy_checked_spy_ids = {"111"}
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=1),  # would capture without the exemption
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    all_dicts = [u for _, u in _iter_update_dicts(updates)]
    assert not any(
        u.get("status") in ("captured", "dead") for u in all_dicts
    ), "spy targeted by counterspy must auto-escape the risk roll"


async def test_infiltrate_counterspy_targeted_still_sends_intel_embed():
    """Intel embed is sent to orders channel even when spy was already targeted by counterspy."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    orders_ch = AsyncMock()
    cog = make_cog()
    cog._counterspy_checked_spy_ids = {"111"}
    cog._get_named_channel.side_effect = lambda name: (
        orders_ch if "orders" in name else None
    )
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=1),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    embed_calls = [c for c in orders_ch.send.call_args_list if "embed" in c.kwargs]
    assert (
        len(embed_calls) == 1
    ), "intel embed must still be sent when spy was targeted by counterspy"


async def test_infiltrate_counterspy_targeted_still_reduces_authority():
    """Authority is still reduced by 2 even when the spy was targeted by a counterspy."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=6)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = {"111"}
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=1),
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    all_dicts = [u for _, u in _iter_update_dicts(updates)]
    assert any(
        u.get("authority") == 4 for u in all_dicts
    ), "authority must drop from 6 to 4 even for counterspy-targeted spy"


async def test_infiltrate_counterspy_targeted_still_drains_province():
    """Province stockpile is still drained even when spy was targeted by a counterspy."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    cog = make_cog()
    cog._counterspy_checked_spy_ids = {"111"}
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=1),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    update_provinces_bulk.assert_awaited_once()
    prov_updates = update_provinces_bulk.call_args.args[1]
    _, fields = prov_updates[0]
    assert (
        fields["tax_stockpile_current"] == 4
    ), "province tax must be drained even for counterspy-targeted spy"
    assert (
        fields["manpower_stockpile_current"] == 3
    ), "province manpower must be drained even for counterspy-targeted spy"


async def test_infiltrate_success_message_says_spy_mission():
    """On a clean escape, the spy's orders channel message says 'completed a spy mission in'."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    channels, get_ch = _make_channel_tracker()

    cog = make_cog()
    cog._get_named_channel.side_effect = get_ch
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=99),
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    spy_orders_msgs = [
        call.args[1]
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is channels["imagawa_orders"]
    ]
    assert any(
        "completed a spy mission in" in m and "Kyoto" in m for m in spy_orders_msgs
    ), f"escape message must say 'completed a spy mission in Kyoto'; got: {spy_orders_msgs}"


# ---------------------------------------------------------------------------
# Bug-fix coverage: counterspy / infiltrate interaction
# ---------------------------------------------------------------------------


async def test_counterspy_catch_notifies_spy_orders_channel():
    """When a counterspy catches a spy, the spy's own faction orders channel is notified."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=30)
    spy = _make_infiltrator(auth=10)
    imagawa_orders = AsyncMock()
    oda_orders = AsyncMock()
    cog = make_cog()

    def _get_ch(name):
        if "imagawa_orders" in name:
            return imagawa_orders
        if "oda_orders" in name:
            return oda_orders
        return None

    cog._get_named_channel.side_effect = _get_ch
    state = make_state(
        roster=[cs, spy],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    with (
        patch("random.randint", return_value=100),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value="Owari"),
        ),
    ):
        await resolve_counterspy(cog, [cs], state)

    # Spy's faction orders channel must receive a capture notification
    spy_msgs = [
        call.args[1]
        for call in cog._post_to_channel.call_args_list
        if call.args[0] is imagawa_orders
    ]
    assert any(
        "captured" in m.lower() and "Kyoto" in m for m in spy_msgs
    ), f"spy's orders channel must receive a capture notification; got: {spy_msgs}"


async def test_counterspy_cross_faction_no_double_capture():
    """A spy caught by faction A's counterspy cannot be caught again by faction B's counterspy."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs_oda = _make_cs_char(auth=30, discord_id="222", faction="Oda")
    cs_tokugawa = _make_cs_char(auth=30, discord_id="555", faction="Tokugawa")
    spy = _make_infiltrator(auth=10, discord_id="333")

    province_oda = {
        **PROVINCE_ODA_CONTROLLED,
        "province_name": "Kyoto",
        "controlled_by": "Oda",
    }
    province_tok = {**PROVINCE, "province_name": "Mikawa", "controlled_by": "Tokugawa"}

    # Spy is in Kyoto (Oda-controlled) — Tokugawa also has territory
    cog = make_cog()
    state = make_state(
        roster=[cs_oda, cs_tokugawa, spy],
        provinces=[province_oda, province_tok],
    )

    with (
        patch("random.randint", return_value=100),  # both would catch at 100%
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value="Owari"),
        ),
    ):
        updates, _ = await resolve_counterspy(cog, [cs_oda, cs_tokugawa], state)

    captured = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "captured"
    ]
    assert (
        len(captured) == 1
    ), f"spy must be captured exactly once even with two factions' counterspies; got {len(captured)}"


async def test_counterspy_status_none_does_not_crash():
    """Roster entries with status=None must not crash the counterspy catchable filter."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cs = _make_cs_char(auth=10)
    spy_null_status = {**INFILTRATOR, "status": None}
    cog = make_cog()
    state = make_state(
        roster=[cs, spy_null_status],
        provinces=[PROVINCE_ODA_CONTROLLED],
    )

    # Must not raise; spy with status=None is treated as active (not captured/dead)
    updates, _ = await resolve_counterspy(cog, [cs], state)
    # If no crash, at least a movement update exists for the counterspy
    assert any(u.get("mission") == "" for _, u in _iter_update_dicts(updates))


async def test_infiltrate_counterspy_caught_preserves_jail_location():
    """current_location set by counterspy resolver is not overwritten by infiltrate movement_update."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    # Simulate counterspy having caught this spy and set jail location
    cog = make_cog()
    cog._counterspy_checked_spy_ids = {"111"}
    cog._counterspy_caught_spy_ids = {"111"}

    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=1),
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    # The infiltrate movement update must NOT include current_location
    all_dicts = [u for _, u in _iter_update_dicts(updates)]
    mission_clear_updates = [u for u in all_dicts if u.get("mission") == ""]
    assert all(
        "current_location" not in u for u in mission_clear_updates
    ), "mission-clear update for a counterspy-caught spy must not set current_location"


async def test_infiltrate_capture_no_controlling_faction_uses_premission_location():
    """Spy captured in a province with no controlling_by stays at their pre-mission location."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    # Province with no controller
    province_uncontrolled = {**PROVINCE, "province_name": "Kyoto", "controlled_by": ""}
    # Spy's pre-mission location (where they were before the mission)
    spy = make_spy(authority=0)
    spy["current_location"] = "Suruga"  # pre-mission home

    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[province_uncontrolled],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value=None),
        ),
        patch("random.randint", return_value=3),  # captured (roll ≤ capture_chance=3)
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    # current_location must be the pre-mission home, not the enemy province "Kyoto"
    all_dicts = [u for _, u in _iter_update_dicts(updates)]
    location_updates = [
        u["current_location"] for u in all_dicts if "current_location" in u
    ]
    assert any(
        loc == "Suruga" for loc in location_updates
    ), f"captured spy with no controlling faction must stay at pre-mission location; got: {location_updates}"
    assert not any(
        loc == "Kyoto" for loc in location_updates
    ), f"current_location must not be set to the enemy province; got: {location_updates}"


async def test_infiltrate_capture_single_authority_update():
    """Captured spy produces exactly one authority update (the usual −2), not two."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=10)
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social._create_jail_thread",
            AsyncMock(return_value=None),
        ),
        patch("random.randint", return_value=3),  # captured
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    authority_updates = [
        u["authority"] for _, u in _iter_update_dicts(updates) if "authority" in u
    ]
    assert authority_updates == [
        8
    ], f"captured spy must have exactly one authority update (−2); got: {authority_updates}"


async def test_infiltrate_kill_no_guild_logs_warning(caplog):
    """When guild is None, a warning is logged instead of silently skipping role removal."""
    import logging
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy(authority=0)
    cog = make_cog()
    cog.bot.get_guild.return_value = None  # guild unavailable

    state = make_state(
        roster=[spy],
        provinces=[PROV_ODA],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=6),  # kill zone
        caplog.at_level(logging.WARNING, logger="bot.cogs._resolvers_social"),
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    dead_updates = [
        u for _, u in _iter_update_dicts(updates) if u.get("status") == "dead"
    ]
    assert (
        len(dead_updates) == 1
    ), "spy must still be marked dead even when guild is None"
    assert any(
        "guild not found" in r.message for r in caplog.records
    ), "a warning must be logged when guild is None during kill role removal"


# ---------------------------------------------------------------------------
# _create_jail_thread tests
# ---------------------------------------------------------------------------


async def test_create_jail_thread_clan_not_found_returns_none():
    """Returns None when capturing clan is not found."""
    from bot.cogs.resolvers import _create_jail_thread

    bot = MagicMock()
    guild = MagicMock()
    mock_get_clan = AsyncMock(return_value=None)

    with patch("bot.services.queries.clans.get_clan", mock_get_clan):
        result = await _create_jail_thread(bot, guild, "123", "Spy", "UnknownClan")

    assert result is None


async def test_create_jail_thread_discord_failure_returns_none():
    """Returns None (does not raise) when Discord channel creation fails."""
    from bot.cogs.resolvers import _create_jail_thread

    bot = MagicMock()
    bot.config.channels = {
        "colocation_north": 111,
        "colocation_central": 222,
        "colocation_south": 333,
    }
    guild = MagicMock(spec=discord.Guild)
    guild.default_role = MagicMock()

    clan_row = {"capital": "Mutsu"}
    province_row = {"province_name": "Mutsu", "region": "North"}
    mock_get_clan = AsyncMock(return_value=clan_row)
    mock_get_province = AsyncMock(return_value=province_row)

    north_cat = MagicMock()
    north_cat.text_channels = []
    bot.get_channel = MagicMock(side_effect={111: north_cat}.get)
    guild.create_text_channel = AsyncMock(
        side_effect=discord.HTTPException(MagicMock(), "fail")
    )

    with (
        patch("bot.services.queries.clans.get_clan", mock_get_clan),
        patch("bot.services.queries.provinces.get_province", mock_get_province),
    ):
        result = await _create_jail_thread(bot, guild, "123", "Spy", "Oda")

    assert result is None


async def test_infiltrate_capture_calls_jail_thread(mocker):
    """When infiltrate roll results in capture, _create_jail_thread is called
    and a location update is appended AFTER _movement_update."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    mock_jail = mocker.patch(
        "bot.cogs._resolvers_social._create_jail_thread",
        new_callable=AsyncMock,
        return_value="Edo",
    )

    cog = make_cog()
    guild = MagicMock()
    cog.bot.get_guild.return_value = guild
    cog.bot.config.guild_id = 999

    spy = {
        "discord_id": "spy1",
        "character_name": "Spy Taro",
        "faction": "Takeda",
        "mission": "infiltrate_province",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 2,
        "status": "active",
    }
    province = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Oda",
        "province_terrain": "Plains",
        "tax_stockpile_current": 5,
        "manpower_stockpile_current": 5,
    }
    state = make_state(roster=[spy], provinces=[province])

    # Force capture roll (roll <= capture_chance of 5)
    mocker.patch("random.randint", return_value=1)
    mocker.patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock())

    updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    mock_jail.assert_called_once_with(
        cog.bot, guild, "spy1", "Spy Taro", "Oda", cog._absent_member_ids
    )

    # Jail capital must be merged into the movement update dict (not a separate update)
    spy_updates = [d for uid, d in updates if uid == "spy1"]
    movement_dicts = [d for d in spy_updates if "mission" in d]
    assert len(movement_dicts) == 1, "must have exactly one movement update"
    assert (
        movement_dicts[0].get("current_location") == "Edo"
    ), f"jail capital must be in the movement dict; got {movement_dicts[0]}"


async def test_claim_daimyo_loser_captured_calls_jail_thread(mocker):
    """When claim_daimyo results in loser captured, _create_jail_thread is called
    and the umpire message includes the jail location."""
    from bot.cogs._resolvers_social import resolve_claim_daimyo

    mock_jail = mocker.patch(
        "bot.cogs._resolvers_social._create_jail_thread",
        new_callable=AsyncMock,
        return_value="Nara",
    )

    cog = make_cog()
    guild = MagicMock()
    cog.bot.get_guild.return_value = guild
    cog.bot.config.guild_id = 999

    usurper = {
        "discord_id": "100001",
        "character_name": "Bold Usurper",
        "faction": "Oda",
        "mission": "claim_daimyo",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "title": "",
        "authority": 8,
        "status": "active",
    }
    daimyo = {
        "discord_id": "100002",
        "character_name": "Old Daimyo",
        "faction": "Oda",
        "title": "Daimyo",
        "authority": 3,
        "status": "active",
        "current_location": "Kyoto",
        "location": "Kyoto",
    }
    state = make_state(roster=[usurper, daimyo])

    # usurper authority=8 > daimyo authority=3 → usurper wins (no coin flip needed)
    # loser = daimyo; authority_gap = winner.authority - loser.authority = 8 - 3 = 5
    # threshold = _flee_threshold(5, False, False) = 10 - 5 = 5
    # loser_flees: flee_roll <= 3
    # loser_captured: 4 <= flee_roll <= 7  → flee_roll=5 hits captured zone
    mocker.patch("random.randint", return_value=5)

    updates, _ = await resolve_claim_daimyo(cog, [usurper], state)

    mock_jail.assert_called_once_with(
        cog.bot, guild, "100002", "Old Daimyo", "Oda", cog._absent_member_ids
    )

    # Location update for jail capital must be in updates for the loser
    loser_updates = [d for uid, d in updates if uid == "100002"]
    assert any(d == {"current_location": "Nara"} for d in loser_updates)

    # Umpire message should contain jail location
    all_messages = " ".join(
        str(call.args[1])
        for call in cog._post_to_channel.call_args_list
        if call.args and len(call.args) > 1
    )
    assert "Nara" in all_messages


# ---------------------------------------------------------------------------
# Umpire channel messages: resolve_infiltrate_province
# ---------------------------------------------------------------------------


async def test_infiltrate_escape_posts_roll_to_umpire():
    """On escape, umpire channel receives a message with spy name, faction, province, roll, and 'escaped'."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()  # Shadow, Imagawa, Kyoto
    cog = make_cog()
    umpire_ch = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        umpire_ch if name == "umpire" else None
    )

    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=99),  # roll=99, escaped (>6)
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    umpire_posts = [
        c.args[1]
        for c in cog._post_to_channel.call_args_list
        if c.args and c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Shadow" in msg
    assert "Imagawa" in msg
    assert "Kyoto" in msg
    assert "99" in msg
    assert "escaped" in msg.lower()


async def test_infiltrate_captured_posts_roll_to_umpire():
    """On capture, umpire channel receives a message with 'captured' outcome."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    umpire_ch = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        umpire_ch if name == "umpire" else None
    )

    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=2),  # roll=2, captured (<=3)
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    umpire_posts = [
        c.args[1]
        for c in cog._post_to_channel.call_args_list
        if c.args and c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Shadow" in msg
    assert "Imagawa" in msg
    assert "Kyoto" in msg
    assert "2" in msg
    assert "captured" in msg.lower()


async def test_infiltrate_killed_posts_roll_to_umpire():
    """On kill, umpire channel receives a message with 'killed' outcome."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    cog = make_cog()
    umpire_ch = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        umpire_ch if name == "umpire" else None
    )

    state = make_state(
        roster=[spy],
        provinces=[PROVINCE],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=5),  # roll=5, kill zone (4<=5<=6)
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    umpire_posts = [
        c.args[1]
        for c in cog._post_to_channel.call_args_list
        if c.args and c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Shadow" in msg
    assert "Imagawa" in msg
    assert "Kyoto" in msg
    assert "5" in msg
    assert "killed" in msg.lower()


async def test_infiltrate_killed_npc_does_not_crash_on_role_removal():
    """An NPC spy has no real Discord account — killing them must not try to
    int() their synthetic discord_id when removing Discord roles."""
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    npc_spy = make_spy(discord_id="npc:deadbeef")
    cog = make_cog()
    guild = MagicMock()
    cog.bot.get_guild.return_value = guild
    cog.bot.config.guild_id = 999

    state = make_state(
        roster=[npc_spy],
        provinces=[PROVINCE],
    )

    with (
        patch("bot.services.queries.provinces.update_provinces_bulk", AsyncMock()),
        patch("random.randint", return_value=5),  # roll=5, kill zone (4<=5<=6)
    ):
        await resolve_infiltrate_province(cog, [npc_spy], state)

    guild.get_member.assert_not_called()


# ---------------------------------------------------------------------------
# Umpire channel messages: resolve_counterspy
# ---------------------------------------------------------------------------


async def test_counterspy_catch_posts_roll_to_umpire(mocker):
    """On catch, umpire channel receives message with both characters' names, factions, province, roll, threshold, and 'caught'."""
    from bot.cogs._resolvers_social import resolve_counterspy

    mocker.patch(
        "bot.cogs._resolvers_social._create_jail_thread",
        new_callable=AsyncMock,
        return_value=None,
    )

    cog = make_cog()
    umpire_ch = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        umpire_ch if name == "umpire" else None
    )
    cog.bot.get_guild.return_value = None

    counterspy_char = {
        "discord_id": "counter1",
        "character_name": "Hunter",
        "faction": "Oda",
        "mission": "counterspy",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 5,
        "status": "active",
    }
    spy = {
        "discord_id": "spy1",
        "character_name": "Shadow",
        "faction": "Imagawa",
        "mission": "infiltrate_province",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 5,
        "status": "active",
    }
    province = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Oda",
    }
    state = make_state(roster=[counterspy_char, spy], provinces=[province])

    # cs_auth=5, spy_auth=5 → chance=50; roll=25 ≤ 50 → caught
    mocker.patch("random.randint", return_value=25)
    mocker.patch("random.choice", return_value=spy)

    await resolve_counterspy(cog, [counterspy_char], state)

    umpire_posts = [
        c.args[1]
        for c in cog._post_to_channel.call_args_list
        if c.args and c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Hunter" in msg  # counterspy name
    assert "Shadow" in msg  # spy name
    assert "Imagawa" in msg  # spy faction
    assert "Kyoto" in msg  # spy province
    assert "25" in msg  # roll
    assert "50" in msg  # threshold (chance)
    assert "caught" in msg.lower()


async def test_counterspy_miss_posts_roll_to_umpire(mocker):
    """On miss, umpire channel receives message with spy's full identity (name + faction) and 'missed' outcome."""
    from bot.cogs._resolvers_social import resolve_counterspy

    cog = make_cog()
    umpire_ch = MagicMock()
    cog._get_named_channel.side_effect = lambda name: (
        umpire_ch if name == "umpire" else None
    )
    cog.bot.get_guild.return_value = None

    counterspy_char = {
        "discord_id": "counter1",
        "character_name": "Hunter",
        "faction": "Oda",
        "mission": "counterspy",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 5,
        "status": "active",
    }
    spy = {
        "discord_id": "spy1",
        "character_name": "Shadow",
        "faction": "Imagawa",
        "mission": "infiltrate_province",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 5,
        "status": "active",
    }
    province = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Oda",
    }
    state = make_state(roster=[counterspy_char, spy], provinces=[province])

    # cs_auth=5, spy_auth=5 → chance=50; roll=99 > 50 → missed
    mocker.patch("random.randint", return_value=99)
    mocker.patch("random.choice", return_value=spy)

    await resolve_counterspy(cog, [counterspy_char], state)

    umpire_posts = [
        c.args[1]
        for c in cog._post_to_channel.call_args_list
        if c.args and c.args[0] is umpire_ch
    ]
    assert len(umpire_posts) == 1
    msg = umpire_posts[0]
    assert "Hunter" in msg  # counterspy name
    assert "Shadow" in msg  # spy name — revealed even on miss
    assert "Imagawa" in msg  # spy faction — revealed even on miss
    assert "Kyoto" in msg  # spy province
    assert "99" in msg  # roll
    assert "50" in msg  # threshold
    assert "missed" in msg.lower()


async def test_counterspy_capture_calls_jail_thread(mocker):
    """When counterspy catches a spy, _create_jail_thread is called for the spy."""
    from bot.cogs._resolvers_social import resolve_counterspy

    mock_jail = mocker.patch(
        "bot.cogs._resolvers_social._create_jail_thread",
        new_callable=AsyncMock,
        return_value="Osaka",
    )

    cog = make_cog()
    guild = MagicMock()
    cog.bot.get_guild.return_value = guild
    cog.bot.config.guild_id = 999

    counterspy_char = {
        "discord_id": "counter1",
        "character_name": "Counter Hanako",
        "faction": "Oda",
        "mission": "counterspy",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 30,  # must be set before make_state copies the roster
        "status": "active",
    }
    spy = {
        "discord_id": "spy1",
        "character_name": "Spy Taro",
        "faction": "Takeda",
        "mission": "infiltrate_province",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "authority": 10,  # must be set before make_state copies the roster
        "status": "active",
    }
    province = {
        "province_name": "Kyoto",
        "controlled_by": "Oda",
        "province_owner": "Oda",
    }
    state = make_state(roster=[counterspy_char, spy], provinces=[province])

    # Force catch: cs_auth=30, spy_auth=10 → chance=100%; roll=100 → caught
    # Only one spy in catchable pool so no need to patch random.choice
    mocker.patch("random.randint", return_value=100)

    updates, _ = await resolve_counterspy(cog, [counterspy_char], state)

    mock_jail.assert_called_once_with(
        cog.bot, guild, "spy1", "Spy Taro", "Oda", cog._absent_member_ids
    )

    # Location update for spy should be present
    spy_updates = [d for uid, d in updates if uid == "spy1"]
    assert any(d == {"current_location": "Osaka"} for d in spy_updates)


async def test_infiltrate_two_armies_uses_highest_authority_leader():
    """When two armies are in the province, the leader with the higher authority
    is used for the capture chance calculation (not the lower-authority leader).

    Setup:
      - low_general:  authority=5  → capture_chance = 3 + 5 = 8
      - high_general: authority=15 → capture_chance = 3 + 15 = 18
      - roll=10: escapes if only low_general counted (10 > 8),
                 captured if high_general is used (10 <= 18).
    If the spy is captured, we know the higher authority was selected.
    """
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    low_general = {
        "discord_id": "low1",
        "character_name": "Low General",
        "faction": "Oda",
        "authority": 5,
        "status": "",
    }
    high_general = {
        "discord_id": "high1",
        "character_name": "High General",
        "faction": "Oda",
        "authority": 15,
        "status": "",
    }
    army_low = {
        "army_name": "Oda Army A",
        "location": "Kyoto",
        "leader_id": "low1",
        "clan": "Oda",
        "spear_levies": 50,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }
    army_high = {
        "army_name": "Oda Army B",
        "location": "Kyoto",
        "leader_id": "high1",
        "clan": "Oda",
        "spear_levies": 50,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    }
    cog = make_cog()
    state = make_state(
        roster=[spy, low_general, high_general],
        provinces=[PROVINCE],
        armies=[army_low, army_high],
    )

    update_provinces_bulk = AsyncMock()
    # roll=10: above base+low (8) but within base+high (18) → captured only if high is used
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=10),
    ):
        updates, _ = await resolve_infiltrate_province(cog, [spy], state)

    assert any(
        u.get("status") == "captured" for _, u in _iter_update_dicts(updates)
    ), "spy should be captured because the higher-authority leader (15) raises capture_chance to 18"


# ---------------------------------------------------------------------------
# Post-battle infiltrate scheduling tests
# ---------------------------------------------------------------------------


async def test_infiltrate_province_not_in_mission_resolve_order():
    """infiltrate_province must be removed from the per-turn mission resolver loop."""
    from bot.cogs.resolvers import MISSION_RESOLVE_ORDER

    assert "infiltrate_province" not in MISSION_RESOLVE_ORDER


def _make_post_checks_cog():
    """Return a real ResolversCog instance with all post-resolution helpers mocked out."""
    from bot.cogs.resolvers import ResolversCog

    bot = MagicMock()
    bot.config.guild_id = 999
    bot.db = MagicMock()
    bot.get_guild.return_value = None  # avoid awaiting MagicMock.chunk()

    cog = ResolversCog.__new__(ResolversCog)
    cog.bot = bot
    cog._get_named_channel = MagicMock(return_value=None)
    cog._post_to_channel = AsyncMock()
    cog._post_resolution_message = AsyncMock()
    cog._apply_winter_attrition = AsyncMock()
    cog._check_player_colocation = AsyncMock()
    cog._sync_player_roles = AsyncMock()
    cog._sync_prisoner_channels = AsyncMock()
    cog._sync_jail_threads = AsyncMock()
    cog._check_pillage = AsyncMock()
    return cog


def _make_full_state(**kwargs):
    from bot.cogs.resolvers import GameState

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
        current_turn=1,
        current_year=1560,
        shogun_clan="",
    )
    defaults.update(kwargs)
    return GameState(**defaults)


async def test_post_resolution_checks_runs_infiltrate_after_battle_refetch():
    """_post_resolution_checks calls resolve_infiltrate_province with the post-battle re-fetched state."""
    spy_char = {
        "discord_id": "111",
        "character_name": "Shadow",
        "faction": "Imagawa",
        "location": "Kyoto",
        "mission": "infiltrate_province",
        "authority": 10,
        "status": "",
    }

    pre_battle_state = _make_full_state()  # no spies — would produce empty call
    post_battle_state = _make_full_state(
        roster=[spy_char]
    )  # spy present after battle re-fetch

    cog = _make_post_checks_cog()
    sync_state = _make_full_state()
    cog._fetch_game_state = AsyncMock(
        side_effect=[pre_battle_state, post_battle_state, sync_state]
    )

    mock_infiltrate = AsyncMock(return_value=([], []))

    with (
        patch("bot.cogs._resolvers_battles.resolve_battles", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social.resolve_infiltrate_province", mock_infiltrate
        ),
        patch("bot.services.queries.characters.update_characters_bulk", AsyncMock()),
    ):
        await cog._post_resolution_checks()

    mock_infiltrate.assert_awaited_once()
    # Third positional arg is state — must be the post-battle re-fetch
    called_state = mock_infiltrate.call_args.args[2]
    assert called_state is post_battle_state


async def test_post_resolution_checks_persists_infiltrate_character_updates():
    """Character updates returned by resolve_infiltrate_province are written to the database."""
    spy_char = {
        "discord_id": "111",
        "character_name": "Shadow",
        "faction": "Imagawa",
        "location": "Kyoto",
        "mission": "infiltrate_province",
        "authority": 10,
        "status": "",
    }
    post_battle_state = _make_full_state(roster=[spy_char])

    cog = _make_post_checks_cog()
    cog._fetch_game_state = AsyncMock(
        side_effect=[_make_full_state(), post_battle_state, _make_full_state()]
    )

    spy_update = ("111", {"authority": 8, "mission": None})
    mock_infiltrate = AsyncMock(return_value=([spy_update], []))
    mock_bulk_update = AsyncMock()

    with (
        patch("bot.cogs._resolvers_battles.resolve_battles", AsyncMock()),
        patch(
            "bot.cogs._resolvers_social.resolve_infiltrate_province", mock_infiltrate
        ),
        patch(
            "bot.services.queries.characters.update_characters_bulk", mock_bulk_update
        ),
    ):
        await cog._post_resolution_checks()

    mock_bulk_update.assert_awaited_once_with(cog.bot.db, [spy_update])


# ---------------------------------------------------------------------------
# F1 coverage: infiltrate_province is NOT blocked by fortress presence
# ---------------------------------------------------------------------------


async def test_infiltrate_proceeds_in_fortress_province():
    """infiltrate_province succeeds normally even when the target province has a fortress.

    F1 was a spec documentation error — no fortress block exists in the
    resolver. This test is a coverage guard to confirm the behaviour.
    """
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    spy = make_spy()
    # Province has a level-2 fortress (fortress_level present in province row)
    fortress_province = {**PROVINCE, "fortress_level": 2}
    cog = make_cog()
    state = make_state(
        roster=[spy],
        provinces=[fortress_province],
    )

    update_provinces_bulk = AsyncMock()
    with (
        patch(
            "bot.services.queries.provinces.update_provinces_bulk",
            update_provinces_bulk,
        ),
        patch("random.randint", return_value=99),  # spy escapes detection
    ):
        await resolve_infiltrate_province(cog, [spy], state)

    # Mission completed — stockpiles were reduced
    update_provinces_bulk.assert_awaited_once()
    prov_updates = update_provinces_bulk.call_args.args[1]
    assert len(prov_updates) == 1
    prov_name, fields = prov_updates[0]
    assert prov_name == "Kyoto"
    assert fields["tax_stockpile_current"] == 4
    assert fields["manpower_stockpile_current"] == 3
