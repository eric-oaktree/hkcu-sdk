"""Effects that techs, buildings, titles and seasons can all give."""

from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot.cogs import _resolvers_army, _resolvers_econ
from bot.cogs._resolvers_battles import _defense, _pillage_proof, _siege_turns
from bot.cogs.resolvers import GameState, vision_text
from bot.cogs.state import _compute_levy_bonus, _compute_mon_bonus
from bot.game import game, use_pack
from bot.game.pack import Building, Officer, Season, Tree

KNOW = {"clan": "Oda", "knowledge": 0, "lore": 1}


@pytest.fixture
def give():
    """The reference pack, where one effect comes from each kind of source."""

    def make(effect: str, *amounts):
        tech, building, title, season = (*amounts, 0, 0, 0, 0)[:4]
        pack = game()
        return use_pack(
            replace(
                pack,
                trees={"lore": Tree("lore", "Lore", "📘", {1: {effect: tech}})},
                buildings=pack.buildings
                | {
                    "Hall": Building(
                        "Hall", "Universal", "", 4, "", {}, "", {effect: building}
                    )
                },
                officers=[Officer("Steward", {}, {effect: title})],
                seasons=[Season("Spring", 6, {effect: season})],
            )
        )

    return make


def test_bonus_adds_up_every_source(give):
    with give("trade_income", 1, 2, 3, 4) as pack:
        every = {
            "knowledge": KNOW,
            "buildings": ["Hall", "Hall"],  # a second copy adds nothing
            "title": "Steward",
            "turn": 1,
        }
        assert pack.bonus("trade_income", **every) == 10
        assert pack.bonus_note("trade_income", **every) == (
            "Lore 1, Hall, Steward, Spring"
        )
        assert pack.bonus("trade_income") == 0
        assert pack.bonus_note("trade_income") == ""


def test_province_columns_count_the_owners_techs(give):
    with give("tax_yield", 2, 3):
        assert _compute_mon_bonus(["Hall"], KNOW) == 5
        assert _compute_mon_bonus(["Hall"]) == 3
    with give("levy_bonus", 2, 3):
        assert _compute_levy_bonus(["Hall"], KNOW) == 5


def test_battle_effects_of_buildings(give):
    row = {"controlled_by": "Oda", "building_slot_3": "Hall"}
    with give("defense", 0, 6):
        assert _defense({"Oda", "Mori"}, row) == 6
        assert _defense({"Mori"}, row) == 0
        assert _defense({"", "Mori"}, row | {"controlled_by": ""}) == 0
    with give("siege_turns", 1, 2) as pack:
        base = pack.combat["siege_turns"]
        assert _siege_turns(KNOW, row) == base + 3
        assert _siege_turns(None, {}) == base
    with give("no_pillage", 0, 1):
        assert _pillage_proof(None, row)
        assert not _pillage_proof(None, {})


def test_sight(give):
    with give("vision_range", 2) as pack:
        base = pack.combat["vision_range"]
        assert pack.vision_range(KNOW) == base + 2
        assert pack.vision_range(None) == base
        assert str(base + 2) in vision_text(KNOW)


def test_elite_price(give):
    state = GameState(knowledge=[KNOW], current_turn=1)
    steward = {"faction": "Oda", "title": "Steward"}
    with give("elite_discount", 1, 1, 1, 1):
        assert _resolvers_army._elite_price(9, state, steward, ["Hall"]) == 5
        assert _resolvers_army._elite_price(2, state, steward, ["Hall"]) == 1


def _econ(monkeypatch, title="Steward", stockpile=4):
    for path in (
        "clans.update_clan",
        "clans.update_clans_bulk",
        "provinces.update_province",
        "provinces.update_provinces_bulk",
        "knowledge.update_clan_knowledge",
    ):
        monkeypatch.setattr(f"bot.services.queries.{path}", AsyncMock())
    cog = MagicMock()
    for name in (
        "_post_to_channel",
        "_append_mission_log",
        "_append_character_log",
        "_add_levies_to_province_army",
    ):
        setattr(cog, name, AsyncMock(return_value="Army"))
    char = {
        "discord_id": "1",
        "character_name": "Nobu",
        "faction": "Oda",
        "authority": 5,
        "title": title,
        "location": "Owari",
    }
    state = GameState(
        roster=[char],
        clans=[{"clan_name": "Oda", "treasury_mon": 0, "reputation_score": 0}],
        knowledge=[dict(KNOW)],
        provinces=[
            {
                "province_name": "Owari",
                "province_owner": "Oda",
                "controlled_by": "Oda",
                "building_slot_1": "Hall",
                "tax_stockpile_current": stockpile,
                "manpower_stockpile_current": stockpile,
                "coastal": True,
                "unit_produced_type": game().default_levy,
            }
        ],
        current_turn=1,
    )
    return cog, char, state


async def test_research(give, monkeypatch):
    cog, char, state = _econ(monkeypatch)
    with give("research_knowledge", 1, 1, 1, 1) as pack:
        await _resolvers_econ.resolve_research(cog, [char], state)
        base = pack.economy["research_knowledge"] + pack.order("research", "knowledge")
    assert state.knowledge[0]["knowledge"] == base + 4


async def test_a_titles_tax_and_levies(give, monkeypatch):
    cog, char, state = _econ(monkeypatch)
    with give("tax_yield", 0, 0, 3) as pack:
        await _resolvers_econ.resolve_tax_province(cog, [char], state)
        extra = pack.order("tax_province", "mon")
    assert state.clans[0]["treasury_mon"] == 4 + 3 + extra
    cog, char, state = _econ(monkeypatch)
    with give("levy_bonus", 0, 0, 2):
        await _resolvers_econ.resolve_recruit_levies(cog, [char], state)
    call = cog._add_levies_to_province_army.await_args
    assert call.kwargs["units_recruited"] == 6
