from __future__ import annotations

import pytest
from unittest.mock import AsyncMock
from unittest.mock import AsyncMock, MagicMock
from bot.cogs._mapping import (
    fetch_map_data,
    build_map_data,
    render_map_png,
    build_army_map_data,
    render_army_map_png,
)

_ARMY_UNIT_COLS = (
    "spear_levies",
    "sword_levies",
    "archer_levies",
    "cavalry",
    "firearm_levies",
    "samurai",
    "siege_weapons",
)

_VISIBLE = {"Owari", "Mino", "Iga"}

_PROVINCES_ARMY = [
    {"province_name": "Owari", "province_owner": "Oda", "province_terrain": "Plains"},
    {"province_name": "Mino", "province_owner": "Saito", "province_terrain": "Hills"},
    {"province_name": "Iga", "province_owner": None, "province_terrain": "Forest"},
    {
        "province_name": "Kyushu",
        "province_owner": "Shimazu",
        "province_terrain": "Plains",
    },
]

_CONNECTIONS_ARMY = [
    {
        "province_a": "Owari",
        "province_b": "Mino",
        "has_river": False,
        "has_crossing": False,
        "mountain": False,
    },
    {
        "province_a": "Mino",
        "province_b": "Iga",
        "has_river": True,
        "has_crossing": False,
        "mountain": False,
    },
    {
        "province_a": "Owari",
        "province_b": "Kyushu",
        "has_river": False,
        "has_crossing": False,
        "mountain": False,
    },
]

_OWN_ARMIES = [
    {
        "army_name": "Oda 1st",
        "location": "Owari",
        "clan": "Oda",
        "spear_levies": 20,
        "sword_levies": 10,
        "archer_levies": 5,
        "cavalry": 5,
        "firearm_levies": 0,
        "samurai": 2,
        "siege_weapons": 0,
    },
    {
        "army_name": "Oda 2nd",
        "location": "Owari",
        "clan": "Oda",
        "spear_levies": 8,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    },
]

_FOREIGN_ARMIES = [
    {
        "army_name": "Saito Main",
        "location": "Mino",
        "clan": "Saito",
        "spear_levies": 15,
        "sword_levies": 3,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "samurai": 0,
        "siege_weapons": 0,
    },
]


def test_build_army_map_data_nodes_filtered_to_visible():
    data = build_army_map_data(
        _PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, _OWN_ARMIES, _FOREIGN_ARMIES
    )
    node_ids = {n["id"] for n in data["nodes"]}
    assert node_ids == _VISIBLE
    assert "Kyushu" not in node_ids


def test_build_army_map_data_links_filtered_to_visible_endpoints():
    data = build_army_map_data(
        _PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, _OWN_ARMIES, _FOREIGN_ARMIES
    )
    for link in data["links"]:
        assert link["source"] in _VISIBLE
        assert link["target"] in _VISIBLE
    pairs = {(l["source"], l["target"]) for l in data["links"]}
    assert ("Owari", "Kyushu") not in pairs and ("Kyushu", "Owari") not in pairs


def test_build_army_map_data_own_labels_total():
    data = build_army_map_data(
        _PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, _OWN_ARMIES, _FOREIGN_ARMIES
    )
    owari_labels = data["own_labels"].get("Owari", [])
    assert len(owari_labels) == 2
    oda_1st = next(l for l in owari_labels if l["name"] == "Oda 1st")
    assert oda_1st["total"] == 42
    oda_2nd = next(l for l in owari_labels if l["name"] == "Oda 2nd")
    assert oda_2nd["total"] == 8


def test_build_army_map_data_foreign_labels_total():
    data = build_army_map_data(
        _PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, _OWN_ARMIES, _FOREIGN_ARMIES
    )
    mino_labels = data["foreign_labels"].get("Mino", [])
    assert len(mino_labels) == 1
    assert mino_labels[0]["name"] == "Saito Main"
    assert mino_labels[0]["total"] == 18


def test_build_army_map_data_clan_colors_present():
    data = build_army_map_data(
        _PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, _OWN_ARMIES, _FOREIGN_ARMIES
    )
    assert data["clan_colors"]["Red"] == "#b84040"


def test_build_army_map_data_no_own_labels_for_invisible_province():
    invisible_army = [
        {
            "army_name": "Ghost",
            "location": "Kyushu",
            "clan": "Shimazu",
            **{col: 0 for col in _ARMY_UNIT_COLS},
        }
    ]
    data = build_army_map_data(
        _PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, invisible_army, []
    )
    assert "Kyushu" not in data["own_labels"]


def test_build_army_map_data_node_has_owner_and_terrain():
    data = build_army_map_data(_PROVINCES_ARMY, _CONNECTIONS_ARMY, _VISIBLE, [], [])
    owari = next(n for n in data["nodes"] if n["id"] == "Owari")
    assert owari["owner"] == "Oda"
    assert owari["terrain"] == "Plains"


PROVINCES = [
    {
        "province_name": "Kyoto",
        "province_owner": "Oda",
        "controlled_by": "Oda",
        "province_terrain": "Plains",
    },
    {
        "province_name": "Osaka",
        "province_owner": "Tokugawa",
        "controlled_by": "Oda",
        "province_terrain": "Mountains",
    },
    {
        "province_name": "Nara",
        "province_owner": "Shimazu",
        "controlled_by": "Shimazu",
        "province_terrain": "Hills",
    },
]

CONNECTIONS = [
    {
        "province_a": "Kyoto",
        "province_b": "Osaka",
        "has_river": True,
        "has_crossing": False,
        "mountain": False,
    },
    {
        "province_a": "Osaka",
        "province_b": "Nara",
        "has_river": False,
        "has_crossing": False,
        "mountain": True,
    },
]

FORTRESS_STATUS = [
    {"province_name": "Kyoto", "fortress_level": 2, "siege_status": None},
    {"province_name": "Osaka", "fortress_level": 0, "siege_status": None},
]


# --- fetch_map_data ---


async def test_fetch_map_data_returns_provinces(mocker):
    mock_db = AsyncMock()
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=PROVINCES),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=CONNECTIONS),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_fortress_status",
        new=AsyncMock(return_value=FORTRESS_STATUS),
    )

    provinces, connections, fortress_status = await fetch_map_data(mock_db)

    assert provinces == PROVINCES


async def test_fetch_map_data_returns_connections(mocker):
    mock_db = AsyncMock()
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=PROVINCES),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=CONNECTIONS),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_fortress_status",
        new=AsyncMock(return_value=FORTRESS_STATUS),
    )

    provinces, connections, fortress_status = await fetch_map_data(mock_db)

    assert connections == CONNECTIONS


async def test_fetch_map_data_returns_fortress_status(mocker):
    mock_db = AsyncMock()
    mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=PROVINCES),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=CONNECTIONS),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_fortress_status",
        new=AsyncMock(return_value=FORTRESS_STATUS),
    )

    provinces, connections, fortress_status = await fetch_map_data(mock_db)

    assert fortress_status == FORTRESS_STATUS


async def test_fetch_map_data_passes_db_to_queries(mocker):
    mock_db = AsyncMock()
    mock_get_provinces = mocker.patch(
        "bot.services.queries.provinces.get_all_provinces",
        new=AsyncMock(return_value=[]),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_connections",
        new=AsyncMock(return_value=[]),
    )
    mocker.patch(
        "bot.services.queries.provinces.get_all_fortress_status",
        new=AsyncMock(return_value=[]),
    )

    await fetch_map_data(mock_db)

    mock_get_provinces.assert_awaited_once_with(mock_db)


# --- build_map_data ---


def test_build_map_data_nodes():
    result = build_map_data(PROVINCES, CONNECTIONS)
    assert result["nodes"] == [
        {
            "id": "Kyoto",
            "owner": "Oda",
            "controller": "Oda",
            "terrain": "Plains",
            "fortress": 0,
        },
        {
            "id": "Osaka",
            "owner": "Tokugawa",
            "controller": "Oda",
            "terrain": "Mountains",
            "fortress": 0,
        },
        {
            "id": "Nara",
            "owner": "Shimazu",
            "controller": "Shimazu",
            "terrain": "Hills",
            "fortress": 0,
        },
    ]


def test_build_map_data_links():
    result = build_map_data(PROVINCES, CONNECTIONS)
    assert result["links"] == [
        {
            "source": "Kyoto",
            "target": "Osaka",
            "has_river": True,
            "has_crossing": False,
            "has_mountain": False,
        },
        {
            "source": "Osaka",
            "target": "Nara",
            "has_river": False,
            "has_crossing": False,
            "has_mountain": True,
        },
    ]


def test_build_map_data_clan_colors_present():
    result = build_map_data(PROVINCES, CONNECTIONS)
    assert result["clan_colors"]["Red"] == "#b84040"
    assert result["clan_colors"]["Blue"] == "#4a7dd4"


def test_build_map_data_skips_links_with_missing_province():
    result = build_map_data(
        PROVINCES,
        [
            {
                "province_a": None,
                "province_b": "Kyoto",
                "has_river": False,
                "has_crossing": False,
                "mountain": False,
            }
        ],
    )
    assert result["links"] == []


def test_every_pack_faction_has_its_color():
    from bot.game import game

    colors = build_map_data(PROVINCES, CONNECTIONS)["clan_colors"]
    assert set(game().factions) <= set(colors)


# --- render_map_png ---


async def test_render_map_png_returns_bytes(mocker, tmp_path):
    template = tmp_path / "map_template.html"
    template.write_text("<html><script>window.mapReady=true;</script></html>")

    mocker.patch(
        "bot.cogs._mapping.fetch_map_data",
        new=AsyncMock(return_value=(PROVINCES, CONNECTIONS, FORTRESS_STATUS)),
    )

    mock_page = AsyncMock()
    mock_page.screenshot.return_value = b"fake_png"
    mock_page.wait_for_function = AsyncMock()
    mock_browser = AsyncMock()
    mock_browser.new_page.return_value = mock_page

    mock_pw = MagicMock()
    mock_pw.chromium.launch = AsyncMock(return_value=mock_browser)

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_pw)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mocker.patch("bot.cogs._mapping.async_playwright", return_value=mock_ctx)

    result = await render_map_png(AsyncMock(), _template_path=template)
    assert result == b"fake_png"


async def test_render_map_png_raises_on_playwright_failure(mocker, tmp_path):
    template = tmp_path / "map_template.html"
    template.write_text("<html></html>")

    mocker.patch(
        "bot.cogs._mapping.fetch_map_data",
        new=AsyncMock(return_value=(PROVINCES, CONNECTIONS, FORTRESS_STATUS)),
    )

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(side_effect=RuntimeError("chromium not found"))
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mocker.patch("bot.cogs._mapping.async_playwright", return_value=mock_ctx)

    import pytest

    with pytest.raises(RuntimeError, match="chromium not found"):
        await render_map_png(AsyncMock(), _template_path=template)


# --- render_army_map_png ---


async def test_render_army_map_png_returns_bytes(mocker, tmp_path):
    template = tmp_path / "army_map_template.html"
    template.write_text("<html><script>window.mapReady=true;</script></html>")

    mock_page = AsyncMock()
    mock_page.screenshot.return_value = b"army_fake_png"
    mock_page.wait_for_function = AsyncMock()
    mock_browser = AsyncMock()
    mock_browser.new_page.return_value = mock_page

    mock_pw = MagicMock()
    mock_pw.chromium.launch = AsyncMock(return_value=mock_browser)

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_pw)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mocker.patch("bot.cogs._mapping.async_playwright", return_value=mock_ctx)

    result = await render_army_map_png(
        provinces=_PROVINCES_ARMY,
        connections=_CONNECTIONS_ARMY,
        visible=_VISIBLE,
        clan_armies=_OWN_ARMIES,
        foreign_armies=_FOREIGN_ARMIES,
        _template_path=template,
    )
    assert result == b"army_fake_png"


async def test_render_army_map_png_raises_on_playwright_failure(mocker, tmp_path):
    template = tmp_path / "army_map_template.html"
    template.write_text("<html></html>")

    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(side_effect=RuntimeError("chromium not found"))
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mocker.patch("bot.cogs._mapping.async_playwright", return_value=mock_ctx)

    with pytest.raises(RuntimeError, match="chromium not found"):
        await render_army_map_png(
            provinces=_PROVINCES_ARMY,
            connections=_CONNECTIONS_ARMY,
            visible=_VISIBLE,
            clan_armies=_OWN_ARMIES,
            foreign_armies=_FOREIGN_ARMIES,
            _template_path=template,
        )
