"""A pack's own orders and per-turn effects, in a real database."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from bot.cogs.custom_orders import CustomOrdersCog
from bot.cogs.resolvers import ResolversCog
from bot.cogs.state import StateCog
from bot.game import game, use_pack
from bot.game.custom import build

pytestmark = pytest.mark.integration

COURT = 1  # what Red's Court pays each turn

AKIRA, BOTAN, CHIYO, DAICHI, EMI = (f"20000000000000000{i}" for i in range(1, 6))


@pytest.fixture
def bot(db):
    bot = SimpleNamespace(
        db=db,
        cogs={},
        guilds=[],
        config=SimpleNamespace(channels={}, guild_id=1),
        get_channel=lambda _id: None,
        get_guild=lambda _id: None,
        get_cog=lambda _name: None,
        game_locked=False,
    )
    bot.cogs["StateCog"] = StateCog(bot)
    return bot


@pytest.fixture
def play(bot, db_pool, make_interaction, monkeypatch):
    """Give orders with their commands, resolve the turn, and return what was said."""
    said: list[str] = []

    async def post(_cog, _channel, text, *_args, **_kwargs):
        said.append(str(text))

    monkeypatch.setattr(ResolversCog, "_post_to_channel", post)

    async def go(custom_orders: dict, *given: tuple[str, str, dict], **pack) -> str:
        changed = replace(game(), custom_orders=build(custom_orders), **pack)
        with use_pack(changed):
            cog = CustomOrdersCog(bot)
            for who, key, options in given:
                interaction = make_interaction(who, bot)
                command = cog.group.get_command(key)
                await command.callback(interaction, **options)
                said.extend(c.args[0] for c in interaction.followup.send.call_args_list)
            await ResolversCog(bot).run_resolution()
        return "\n".join(said)

    return go


@pytest.fixture
def row(db_pool):
    async def fetch(table: str, column: str, value: str) -> dict:
        return dict(
            await db_pool.fetchrow(f"SELECT * FROM {table} WHERE {column} = $1", value)
        )

    return fetch


async def test_costs_and_gains_reach_the_database(play, row, db_pool):
    await db_pool.execute("UPDATE clans SET treasury_mon = 10, fortress_points = 0")
    order = {
        "name": "Great Feast",
        "cost": {"mon": 4},
        "gains": {"authority": 7, "knowledge": 1, "fortress_points": 3, "levies": 2},
    }
    from_tech = game().tech({"learning": 3}, "fortress_points")
    armies = await db_pool.fetchval("SELECT count(*) FROM armies WHERE clan = 'Red'")
    before = await row("characters", "discord_id", BOTAN)
    plain = await row("clan_knowledge", "clan", "Red")
    said = await play({"feast": order}, (BOTAN, "feast", {"province": "redfield"}))

    assert "Action set: **Great Feast** in **Redfield**." in said
    assert "carried out **Great Feast** in **Redfield**: +7 Authority" in said
    clan = await row("clans", "clan_name", "Red")
    assert (clan["treasury_mon"], clan["fortress_points"]) == (6 + COURT, 3 + from_tech)
    know = await row("clan_knowledge", "clan", "Red")
    assert know["knowledge"] == plain["knowledge"] + 1
    char = await row("characters", "discord_id", BOTAN)
    decay = game().authority["decay"]
    assert char["authority"] == before["authority"] + 7 - decay
    assert (char["mission"], char["current_location"]) == ("", "Redfield")
    raised = await db_pool.fetch(
        "SELECT * FROM armies WHERE clan = 'Red' AND leader_id = $1", BOTAN
    )
    assert [a["location"] for a in raised] == ["Redfield"]
    after = await db_pool.fetchval("SELECT count(*) FROM armies WHERE clan = 'Red'")
    assert after == armies + 1


async def test_failure_costs_and_target(play, row, db_pool, monkeypatch):
    await db_pool.execute("UPDATE clans SET treasury_mon = 10, reputation_score = 0")
    orders = {
        "curse": {
            "name": "Curse",
            "where": "any",
            "target": "character",
            "gains": {"target_authority": -3},
        },
        "raid": {
            "name": "Raid Coffers",
            "where": "foreign",
            "target": "faction",
            "chance": 1,
            "cost": {"mon": 2},
            "gains": {"mon": 5},
            "failure": {"target_mon": 4},
        },
    }
    monkeypatch.setattr("bot.cogs._resolvers_custom.random.randint", lambda a, b: b)
    monkeypatch.setitem(orders["curse"], "chance", 100)
    before = await row("characters", "discord_id", EMI)
    said = await play(
        orders,
        (BOTAN, "curse", {"target": EMI}),
        (CHIYO, "raid", {"target": "Blue", "province": "Bluehaven"}),
    )
    assert "on **Emi**" in said
    assert "tried but failed at **Raid Coffers** against **Blue**" in said
    emi = await row("characters", "discord_id", EMI)
    assert emi["authority"] == before["authority"] - 3 - game().authority["decay"]
    assert (await row("clans", "clan_name", "Red"))["treasury_mon"] == 8 + COURT
    assert (await row("clans", "clan_name", "Blue"))["treasury_mon"] >= 14


async def test_limits_hold_when_ordering_and_when_resolving(play, row, db_pool):
    await db_pool.execute("UPDATE clans SET treasury_mon = 5")
    orders = {
        "feast": {"name": "Feast", "cost": {"mon": 3}, "gains": {"authority": 1}},
        "vigil": {"name": "Vigil", "per_turn": 1, "gains": {"authority": 1}},
    }
    said = await play(
        orders,
        (AKIRA, "feast", {}),
        (BOTAN, "feast", {}),  # a clanmate is doing it there
        (BOTAN, "feast", {"province": "Redfield"}),  # affordable now, not later
        (DAICHI, "vigil", {}),
        (EMI, "vigil", {}),
    )
    assert "already doing **Feast** in **Redcastle**" in said
    assert "can only do **Vigil** 1 time(s) a turn" in said
    assert "could not carry out **Feast**" in said
    assert "more than there is" in said
    assert (await row("clans", "clan_name", "Red"))["treasury_mon"] == 2 + COURT


async def test_an_order_the_pack_no_longer_has_is_cleared(play, row, db_pool):
    await db_pool.execute(
        "UPDATE characters SET mission = 'feast', location = 'Redcastle' "
        "WHERE discord_id = $1",
        BOTAN,
    )
    said = await play({})
    assert "feast" not in said.lower()
    assert (await row("characters", "discord_id", BOTAN))["mission"] == ""


async def test_per_turn_effects_pay_where_the_owner_is_in_control(play, row, db_pool):
    await db_pool.execute("UPDATE clans SET treasury_mon = 0, fortress_points = 0")
    await db_pool.execute(
        "UPDATE provinces SET building_slot_1 = 'Shrine of Plenty' "
        "WHERE province_name IN ('Redcastle', 'Redfield')"
    )
    await db_pool.execute(
        "UPDATE provinces SET controlled_by = 'Blue' WHERE province_name = 'Redfield'"
    )
    await db_pool.execute("DELETE FROM armies")  # or Red's would take it back
    template = next(iter(game().buildings.values()))
    shrine = replace(
        template,
        name="Shrine of Plenty",
        effects={"income": 3, "knowledge_per_turn": 1, "fortress_points": 2},
    )
    buildings = game().buildings | {shrine.name: shrine}
    know = await row("clan_knowledge", "clan", "Red")
    fortress_points = game().tech({"learning": 3}, "fortress_points")
    said = await play({}, buildings=buildings)
    clan = await row("clans", "clan_name", "Red")
    assert clan["treasury_mon"] == 3  # the shrine replaced the Court
    assert clan["fortress_points"] == 2 + fortress_points
    assert (await row("clan_knowledge", "clan", "Red"))["knowledge"] == (
        know["knowledge"] + 1
    )
    assert "**+3 Mon and +1 Knowledge** this turn" in said


async def test_winter_shelter_and_a_titles_authority(play, row, db_pool):
    """A sheltered province keeps its levies; a free holder of a title gains Authority."""
    turn = next(t for t in range(1, 20) if game().is_winter(t))
    levy = game().default_levy
    await db_pool.execute("UPDATE game_state SET current_turn = $1", turn)
    await db_pool.execute("DELETE FROM armies")
    for name, place in (("Snug", "Redcastle"), ("Cold", "Redfield")):
        await db_pool.execute(
            "INSERT INTO armies (army_name, location, clan, units) "
            "VALUES ($1, $2, 'Red', jsonb_build_object($3::text, 10))",
            name,
            place,
            levy,
        )
    await db_pool.execute(
        "UPDATE provinces SET building_slot_1 = 'Hearth' "
        "WHERE province_name = 'Redcastle'"
    )
    officer = game().officers[0]
    await db_pool.execute(
        "UPDATE characters SET title = $1, authority = 5 WHERE discord_id = ANY($2)",
        officer.name,
        [BOTAN, EMI],
    )
    await db_pool.execute(
        "UPDATE characters SET status = 'captured', capturing_clan = 'Red' "
        "WHERE discord_id = $1",
        EMI,
    )
    hearth = replace(
        next(iter(game().buildings.values())),
        name="Hearth",
        effects={"winter_loss_reduction": 1},
    )
    await play(
        {},
        buildings=game().buildings | {"Hearth": hearth},
        officers=[replace(officer, effects={"authority_per_turn": 3})],
    )
    units = {
        r["army_name"]: json.loads(r["units"])[levy]
        for r in await db_pool.fetch("SELECT * FROM armies")
    }
    assert units["Snug"] == 10
    assert units["Cold"] < 10
    decay = game().authority["decay"]
    assert (await row("characters", "discord_id", BOTAN))["authority"] == 8 - decay
    assert (await row("characters", "discord_id", EMI))["authority"] == 5 - decay


@pytest.mark.parametrize("watch, survives", [(0, True), (100, False)])
async def test_spy_defense(play, row, db_pool, monkeypatch, watch, survives):
    """A roll that is safe without guards is not with them."""
    monkeypatch.setattr("bot.cogs._resolvers_social.random.randint", lambda a, b: b)
    await db_pool.execute("DELETE FROM armies")
    await db_pool.execute(
        "UPDATE provinces SET building_slot_1 = 'Watch' "
        "WHERE province_name = 'Bluehaven'"
    )
    await db_pool.execute(
        "UPDATE characters SET mission = 'infiltrate_province', "
        "location = 'Bluehaven' WHERE discord_id = $1",
        BOTAN,
    )
    guards = replace(
        next(iter(game().buildings.values())),
        name="Watch",
        effects={"spy_defense": watch},
    )
    await play({}, buildings=game().buildings | {"Watch": guards})
    status = (await row("characters", "discord_id", BOTAN))["status"]
    assert (status == "active") == survives
