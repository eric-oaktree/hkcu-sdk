"""Clan membership: invite panel, accepting/declining, leaving to become Ronin."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import discord
import pytest


def _bot():
    bot = MagicMock()
    bot.config.guild_id = 999
    bot.config.channels = {}
    bot.db = MagicMock()
    bot.get_channel = MagicMock(return_value=None)
    bot.get_guild = MagicMock(return_value=None)
    return bot


def _interaction(user_id=111):
    interaction = AsyncMock()
    interaction.user.id = user_id
    return interaction


def _row(discord_id, name, faction, *, status="active", where="Musashi", **extra):
    return {
        "discord_id": discord_id,
        "character_name": name,
        "faction": faction,
        "status": status,
        "current_location": where,
        "title": "",
        "authority": 3,
        **extra,
    }


DAIMYO = _row("111", "Hojo Ujiyasu", "Hojo", title="Daimyo")
RONIN = _row("201", "Wandering Kenji", "")
DEFECTOR = _row("202", "Satake Retainer", "Satake", title="Karo")


def _cog():
    from bot.cogs.status import StatusCog

    cog = StatusCog(_bot())
    cog._get_own_capital = AsyncMock(return_value="Musashi")
    cog._post = AsyncMock()
    return cog


@pytest.fixture
def db(mocker):
    """Patch the queries this flow touches; returns handy mocks."""
    state = {"roster": [], "invites": {}}  # invites: {(clan, target): by}

    def by_id(_db, did):
        return next((r for r in state["roster"] if r["discord_id"] == did), None)

    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=by_id),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(side_effect=lambda _db: list(state["roster"])),
    )
    update = mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )

    async def add(_db, clan, target, by):
        state["invites"][(clan, target)] = by

    async def remove(_db, clan, target):
        state["invites"].pop((clan, target), None)

    async def clear_for(_db, target):
        for key in [k for k in state["invites"] if k[1] == target]:
            del state["invites"][key]

    mocker.patch(
        "bot.services.queries.invites.add_invite", new=AsyncMock(side_effect=add)
    )
    mocker.patch(
        "bot.services.queries.invites.remove_invite", new=AsyncMock(side_effect=remove)
    )
    mocker.patch(
        "bot.services.queries.invites.clear_invites_for",
        new=AsyncMock(side_effect=clear_for),
    )
    mocker.patch(
        "bot.services.queries.invites.get_invites_for",
        new=AsyncMock(
            side_effect=lambda _db, t: sorted(
                c for c, tt in state["invites"] if tt == t
            )
        ),
    )
    mocker.patch(
        "bot.services.queries.invites.get_invites_from",
        new=AsyncMock(
            side_effect=lambda _db, clan: [t for c, t in state["invites"] if c == clan]
        ),
    )
    mocker.patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(
            side_effect=lambda _db, n: {
                "Hojo": {"clan_name": "Hojo", "capital": "Musashi"},
                "Satake": {"clan_name": "Satake", "capital": "Hitachi"},
                "Gone": {"clan_name": "Gone", "capital": "X", "eliminated": True},
            }.get(n)
        ),
    )
    mocker.patch(
        "bot.services.queries.clans.get_all_clans",
        new=AsyncMock(return_value=[{"clan_name": "Hojo"}, {"clan_name": "Satake"}]),
    )
    mocker.patch(
        "bot.services.queries.reference.get_all_titles",
        new=AsyncMock(return_value=["Karo", "Bugyo"]),
    )
    armies = [{"army_name": "Satake 1st", "leader_id": "202"}]
    mocker.patch(
        "bot.services.queries.armies.get_all_armies", new=AsyncMock(return_value=armies)
    )
    army_update = mocker.patch(
        "bot.services.queries.armies.update_army", new=AsyncMock()
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={"expansion": 0}),
    )
    mocker.patch(
        "bot.services.queries.game_state.get_game_state",
        new=AsyncMock(return_value={"shogun_clan": ""}),
    )
    state["update"] = update
    state["army_update"] = army_update
    return state


# ---------------------------------------------------------------------------
# Character slots
# ---------------------------------------------------------------------------


async def test_character_slots_counts_living_free_members(db):
    from bot.cogs._membership import character_slots

    db["roster"] = [
        DAIMYO,
        _row("2", "A", "Hojo"),
        _row("3", "B", "Hojo", status="captured"),
        _row("4", "C", "Hojo", status="dead"),
        _row("5", "D", "Satake"),
    ]
    assert await character_slots(MagicMock(), "Hojo") == (2, 5)


# ---------------------------------------------------------------------------
# Invite panel
# ---------------------------------------------------------------------------


async def test_invite_panel_lists_ronin_and_other_clans_at_capital(db):
    db["roster"] = [
        DAIMYO,
        RONIN,
        DEFECTOR,
        _row("203", "Elsewhere", "", where="Sagami"),
        _row("204", "Own Member", "Hojo"),
        _row("205", "Other Daimyo", "Satake", title="Daimyo"),
        _row("206", "Prisoner", "", status="captured"),
        _row("npc:7", "An NPC", ""),
    ]
    cog = _cog()
    interaction = _interaction()
    await cog.clan_invite.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    view = kwargs["view"]
    assert [c["name"] for c in view.candidates] == [
        "Wandering Kenji",
        "Satake Retainer",
    ]
    text = kwargs["embed"].fields[0].value
    assert "(Ronin)" in text and "(member of Satake)" in text
    assert "**2 / 5**" in kwargs["embed"].description


async def test_invite_panel_refuses_non_daimyo(db):
    db["roster"] = [{**DAIMYO, "title": "Karo"}]
    cog = _cog()
    interaction = _interaction()
    await cog.clan_invite.callback(cog, interaction)
    assert "Only the **Daimyo**" in interaction.followup.send.call_args.args[0]


async def test_send_and_withdraw_invite(db):
    db["roster"] = [DAIMYO, RONIN]
    cog = _cog()
    user = MagicMock(send=AsyncMock())
    cog.bot.get_user = MagicMock(return_value=user)

    msg = await cog._send_invite(111, "201")
    assert "has been invited" in msg
    assert db["invites"] == {("Hojo", "201"): "111"}
    assert "/player clan" in user.send.await_args.args[0]

    assert "withdrawn" in await cog._withdraw_invite(111, "201")
    assert db["invites"] == {}


async def test_invite_reports_when_dm_fails(db):
    db["roster"] = [DAIMYO, RONIN]
    cog = _cog()
    cog.bot.get_user = MagicMock(
        return_value=MagicMock(
            send=AsyncMock(side_effect=discord.Forbidden(MagicMock(), "no"))
        )
    )
    assert "couldn't be sent a DM" in await cog._send_invite(111, "201")


async def test_cannot_invite_someone_not_at_the_capital(db):
    db["roster"] = [DAIMYO, {**RONIN, "current_location": "Sagami"}]
    msg = await _cog()._send_invite(111, "201")
    assert "can't be invited" in msg and db["invites"] == {}


# ---------------------------------------------------------------------------
# Accept / decline / leave
# ---------------------------------------------------------------------------


async def test_ronin_accepts_invite_and_joins(db):
    db["roster"] = [DAIMYO, RONIN]
    db["invites"] = {("Hojo", "201"): "111", ("Satake", "201"): "x"}
    cog = _cog()

    msg = await cog._accept_invite(201, "Hojo")

    assert "now a member of **Hojo**" in msg
    assert db["update"].await_args.kwargs == {
        "faction": "Hojo",
        "title": "",
        "mission": "",
        "location": "",
        "order_meta": "",
    }
    assert db["invites"] == {}  # every other invitation is dropped
    posted = [c.args[0] for c in cog._post.await_args_list]
    assert "hojo_orders" in posted


async def test_defector_leaves_old_clan_gives_up_army_and_swaps_roles(db):
    db["roster"] = [DAIMYO, DEFECTOR]
    db["invites"] = {("Hojo", "202"): "111"}
    cog = _cog()
    hojo, satake, karo, other = (MagicMock() for _ in range(4))
    hojo.name, satake.name, karo.name, other.name = "Hojo", "Satake", "Karo", "Fan"
    member = MagicMock(remove_roles=AsyncMock(), add_roles=AsyncMock())
    member.roles = [satake, karo, other]
    guild = MagicMock(roles=[hojo, satake, karo, other])
    guild.get_member = MagicMock(return_value=member)
    cog.bot.get_guild = MagicMock(return_value=guild)
    resolvers = MagicMock(_sync_clan_change_access=AsyncMock())
    cog.bot.cogs = {"ResolversCog": resolvers}

    msg = await cog._accept_invite(202, "Hojo")

    assert "now a member of **Hojo**" in msg
    assert "next resolve" not in msg
    # Letter/jail threads and stale overwrites move with the clan at once.
    resolvers._sync_clan_change_access.assert_awaited_once_with(
        member, "Satake", "Hojo"
    )
    db["army_update"].assert_awaited_once_with(cog.bot.db, "Satake 1st", leader_id="")
    assert set(member.remove_roles.await_args.args) == {satake, karo}
    member.add_roles.assert_awaited_once()
    assert member.add_roles.await_args.args == (hojo,)
    posted = {c.args[0] for c in cog._post.await_args_list}
    assert {"hojo_orders", "satake_orders"} <= posted


@pytest.mark.parametrize(
    "who, clan, invites, expected",
    [
        ({**RONIN}, "Hojo", {}, "no invitation"),
        ({**RONIN, "title": "Daimyo"}, "Hojo", {("Hojo", "201"): "x"}, "A Daimyo"),
        (
            {**RONIN, "current_location": "Sagami"},
            "Hojo",
            {("Hojo", "201"): "x"},
            "must be at **Hojo**'s capital",
        ),
        (
            {**RONIN, "status": "captured"},
            "Hojo",
            {("Hojo", "201"): "x"},
            "dead or captured",
        ),
        ({**RONIN}, "Gone", {("Gone", "201"): "x"}, "no longer exists"),
    ],
)
async def test_accept_refusals(db, who, clan, invites, expected):
    db["roster"] = [DAIMYO, who]
    db["invites"] = dict(invites)
    assert expected in await _cog()._accept_invite(201, clan)
    db["update"].assert_not_called()


async def test_accept_refused_when_clan_is_full(db):
    db["roster"] = [DAIMYO, RONIN] + [_row(str(i), f"M{i}", "Hojo") for i in range(4)]
    db["invites"] = {("Hojo", "201"): "111"}
    assert "no free character slot (5 / 5)" in await _cog()._accept_invite(201, "Hojo")


async def test_decline_tells_the_inviting_clan(db):
    db["roster"] = [RONIN]
    db["invites"] = {("Hojo", "201"): "111"}
    cog = _cog()
    assert "declined" in await cog._decline_invite(201, "Hojo")
    assert db["invites"] == {}
    assert cog._post.await_args.args[0] == "hojo_orders"


async def test_member_leaves_to_become_ronin(db):
    db["roster"] = [DEFECTOR]
    cog = _cog()
    msg = await cog._leave_clan(202)
    assert "now a Ronin" in msg
    assert db["update"].await_args.kwargs["faction"] == ""
    assert cog._post.await_args_list[0].args[0] == "satake_orders"


@pytest.mark.parametrize(
    "who, expected",
    [
        ({**DEFECTOR, "title": "Daimyo"}, "A Daimyo can't leave"),
        (RONIN, "already a Ronin"),
    ],
)
async def test_leave_refusals(db, who, expected):
    db["roster"] = [who]
    assert expected in await _cog()._leave_clan(int(who["discord_id"]))
    db["update"].assert_not_called()


# ---------------------------------------------------------------------------
# Membership panel
# ---------------------------------------------------------------------------


def _labels(view):
    return [getattr(i, "label", None) for i in view.children]


async def test_membership_panel_shows_invites_and_leave(db):
    db["roster"] = [DEFECTOR]
    db["invites"] = {("Hojo", "202"): "111"}
    cog = _cog()
    interaction = _interaction(user_id=202)
    await cog.player_clan.callback(cog, interaction)

    kwargs = interaction.followup.send.call_args.kwargs
    assert "member of **Satake** (**Karo**)" in kwargs["embed"].description
    assert "Hojo" in kwargs["embed"].fields[0].value
    view = kwargs["view"]
    assert {"Accept", "Decline", "Leave clan…"} <= set(_labels(view))

    view.confirming_leave = True
    view._build()
    assert "Leave Satake and become Ronin" in _labels(view)


async def test_daimyo_cannot_leave_from_panel():
    from bot.cogs._membership import MembershipView

    view = MembershipView(MagicMock(), 1, character={**DAIMYO}, invites=["Satake"])
    buttons = {b.label: b for b in view.children if hasattr(b, "label")}
    assert buttons["Leave clan…"].disabled and buttons["Accept"].disabled


async def test_invite_queries_sql():
    from bot.services.queries import invites
    from tests.conftest import make_mock_db

    mdb, conn = make_mock_db(fetch=[{"clan": "Hojo"}])
    assert await invites.get_invites_for(mdb, "201") == ["Hojo"]
    await invites.add_invite(mdb, "Hojo", "201", "111")
    assert "ON CONFLICT (clan, target_id)" in conn.execute.await_args.args[0]
    await invites.clear_all_invites(mdb)
    assert conn.execute.await_args.args[0] == "DELETE FROM clan_invites"


# ---------------------------------------------------------------------------
# Court titles
# ---------------------------------------------------------------------------

ODA_DAIMYO = _row("111", "Oda Nobunaga", "Oda", title="Daimyo")
KATSUIE = _row("301", "Shibata Katsuie", "Oda", title="Okura Kyo")
NAGAHIDE = _row("302", "Niwa Nagahide", "Oda", title="Hyobu Kyo", status="captured")
RETAINER = _row("npc:1", "Oda Retainer", "Oda")


@pytest.fixture
def court(mocker):
    roster = [
        ODA_DAIMYO,
        KATSUIE,
        NAGAHIDE,
        RETAINER,
        _row("9", "Dead", "Oda", status="dead"),
    ]
    by_id = {r["discord_id"]: r for r in roster}
    mocker.patch(
        "bot.services.queries.characters.get_character",
        new=AsyncMock(side_effect=lambda _db, did: by_id.get(did)),
    )
    mocker.patch(
        "bot.services.queries.characters.get_all_characters",
        new=AsyncMock(return_value=roster),
    )
    mocker.patch(
        "bot.services.queries.reference.get_all_titles",
        new=AsyncMock(
            return_value=["Daimyo", "Hyobu Kyo", "Okura Kyo", "Shikibu Kyo", "Bugyo"]
        ),
    )
    mocker.patch(
        "bot.services.queries.knowledge.get_clan_knowledge",
        new=AsyncMock(return_value={"warfare": 1, "expansion": 2, "learning": 1}),
    )
    return mocker.patch(
        "bot.services.queries.characters.update_character", new=AsyncMock()
    )


async def test_court_lists_holders_including_prisoners_and_locks(court):
    data = await _cog()._court("Oda")
    by_title = {t["title"]: t for t in data["titles"]}
    assert "Daimyo" not in by_title and data["daimyo"] == "Oda Nobunaga"
    assert by_title["Hyobu Kyo"]["holder"] == "Niwa Nagahide"
    assert by_title["Hyobu Kyo"]["holder_captured"] is True
    assert by_title["Shikibu Kyo"]["locked"] == "needs Learning 3 (you have 1)"
    assert by_title["Bugyo"]["holder"] == ""
    # Prisoners can hold titles but can't be granted new ones.
    assert [m["name"] for m in data["members"]] == ["Oda Retainer", "Shibata Katsuie"]


async def test_titles_command_gives_daimyo_the_panel_and_others_the_list(court):
    cog = _cog()
    interaction = _interaction(user_id=111)
    await cog.clan_titles.callback(cog, interaction)
    kwargs = interaction.followup.send.call_args.kwargs
    text = kwargs["embed"].fields[0].value
    assert "👑 **Daimyo**: Oda Nobunaga" in text
    assert "Niwa Nagahide (⛓ captured)" in text and "🔒 needs Learning 3" in text
    assert kwargs["view"].clan == "Oda"

    interaction = _interaction(user_id=301)
    await cog.clan_titles.callback(cog, interaction)
    assert "view" not in interaction.followup.send.call_args.kwargs


async def test_titles_panel_explains_the_swap_before_granting(court):
    from bot.cogs._membership import TitlesView

    data = await _cog()._court("Oda")
    view = TitlesView(MagicMock(), 111, clan="Oda", court=data)
    view.title, view.member = "Hyobu Kyo", "301"
    view._build()
    text = view.embed().fields[-1].value
    assert "taking it from **Niwa Nagahide**" in text
    assert "Shibata Katsuie gives up **Okura Kyo**" in text
    buttons = {b.label: b for b in view.children if hasattr(b, "label")}
    assert not buttons["Grant title"].disabled and not buttons["Revoke title"].disabled

    view.title, view.member = "Shikibu Kyo", None
    view._build()
    assert "🔒" in view.embed().fields[-1].value
    buttons = {b.label: b for b in view.children if hasattr(b, "label")}
    assert buttons["Grant title"].disabled


async def test_grant_takes_title_from_a_captured_holder(court):
    cog = _cog()
    msg = await cog._grant_title(111, "301", "Hyobu Kyo")
    assert "Niwa Nagahide** no longer holds it" in msg
    assert "gave up **Okura Kyo**" in msg
    calls = [(c.args[1], c.kwargs) for c in court.await_args_list]
    assert calls == [("302", {"title": ""}), ("301", {"title": "Hyobu Kyo"})]
    assert cog._post.await_args.args[0] == "oda_orders"


async def test_revoke_title(court):
    cog = _cog()
    assert "revoked from **Shibata Katsuie**" in await cog._revoke_title(
        111, "Okura Kyo"
    )
    court.assert_awaited_once_with(cog.bot.db, "301", title="")
    assert "Nobody in **Oda** holds **Bugyo**" in await cog._revoke_title(111, "Bugyo")
    assert "can't be revoked" in await cog._revoke_title(111, "Daimyo")


async def test_only_daimyo_can_revoke(court):
    msg = await _cog()._revoke_title(301, "Okura Kyo")
    assert "Only the **Daimyo**" in msg
    court.assert_not_called()


# ---------------------------------------------------------------------------
# Abdication
# ---------------------------------------------------------------------------


async def test_abdicate_passes_daimyo_to_heir(court):
    cog = _cog()
    msg = await cog._abdicate(111, "301")
    assert "**Shibata Katsuie** is now Daimyo of **Oda**" in msg
    assert "gives up **Okura Kyo**" in msg
    calls = [(c.args[1], c.kwargs) for c in court.await_args_list]
    assert calls == [("111", {"title": ""}), ("301", {"title": "Daimyo"})]
    assert [c.args[0] for c in cog._post.await_args_list] == [
        "oda_orders",
        "world_decs",
    ]


@pytest.mark.parametrize(
    "invoker, heir, expected",
    [
        (301, "111", "Only the **Daimyo**"),
        (111, "111", "abdicate to yourself"),
        (111, "npc:1", "must be a player"),
        (111, "302", "dead or captured"),
        (111, "nobody", "not found"),
    ],
)
async def test_abdicate_refusals(court, invoker, heir, expected):
    msg = await _cog()._abdicate(invoker, heir)
    assert expected in msg
    court.assert_not_called()


async def test_titles_panel_abdication_needs_confirmation(court):
    from bot.cogs._membership import ABDICATE, TitlesView

    data = await _cog()._court("Oda")
    view = TitlesView(MagicMock(), 111, clan="Oda", court=data)
    # NPCs can't inherit.
    assert [m["name"] for m in view.heirs] == ["Shibata Katsuie"]
    view.title, view.member = ABDICATE, "301"
    view._build()
    buttons = {b.label: b for b in view.children if hasattr(b, "label")}
    assert "Grant title" not in buttons and not buttons["Abdicate"].disabled
    assert "gives up **Okura Kyo**" in view.embed().fields[-1].value

    view.confirming = True
    view._build()
    labels = [b.label for b in view.children if hasattr(b, "label")]
    assert labels == ["Confirm abdication", "Back"]
    assert "can't be undone" in view.embed().fields[-1].value
