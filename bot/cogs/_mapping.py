from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

from bot.game import game
from bot.services.queries import provinces as prov_queries

logger = logging.getLogger(__name__)


def _theme(provinces: list[dict]) -> dict:
    """Layout, colours and icons for the map templates, from the game pack."""
    pack = game()
    factions = set(pack.factions)
    for p in provinces:
        factions |= {p.get("province_owner") or "", p.get("controlled_by") or ""}
    return {
        "clan_colors": {f: pack.faction_color(f) for f in sorted(factions - {""})},
        "coords": {p.name: [p.x, p.y] for p in pack.provinces.values()},
        "terrain_emoji": {t.name: t.emoji for t in pack.terrain.values()},
    }


_ARMY_UNIT_COLS = (
    "spear_levies",
    "sword_levies",
    "archer_levies",
    "cavalry",
    "firearm_levies",
    "samurai",
    "siege_weapons",
)


def build_army_map_data(
    provinces: list[dict],
    connections: list[dict],
    visible: set[str],
    clan_armies: list[dict],
    foreign_armies: list[dict],
    fortress_status: list[dict] | None = None,
) -> dict:
    fortress_by_province = {f["province_name"]: f for f in (fortress_status or [])}
    nodes = [
        {
            "id": p["province_name"],
            "owner": p.get("province_owner") or "",
            "controller": p.get("controlled_by") or "",
            "terrain": p.get("province_terrain") or "Plains",
            "fortress": int(
                fortress_by_province.get(p["province_name"], {}).get("fortress_level")
                or 0
            ),
        }
        for p in provinces
        if p.get("province_name") in visible
    ]
    visible_node_ids = {n["id"] for n in nodes}
    links = [
        {
            "source": c["province_a"],
            "target": c["province_b"],
            "has_river": bool(c.get("has_river")),
            "has_crossing": bool(c.get("has_crossing")),
            "has_mountain": bool(c.get("mountain")),
        }
        for c in connections
        if c.get("province_a") in visible_node_ids
        and c.get("province_b") in visible_node_ids
    ]

    own_labels: dict[str, list[dict]] = {}
    for a in clan_armies:
        loc = a.get("location", "")
        if loc in visible_node_ids:
            total = sum(int(a.get(col, 0) or 0) for col in _ARMY_UNIT_COLS)
            own_labels.setdefault(loc, []).append(
                {"name": a.get("army_name", ""), "total": total}
            )

    foreign_labels: dict[str, list[dict]] = {}
    for a in foreign_armies:
        loc = a.get("location", "")
        if loc in visible_node_ids:
            total = sum(int(a.get(col, 0) or 0) for col in _ARMY_UNIT_COLS)
            foreign_labels.setdefault(loc, []).append(
                {"name": a.get("army_name", ""), "total": total}
            )

    return {
        "nodes": nodes,
        "links": links,
        **_theme(provinces),
        "own_labels": own_labels,
        "foreign_labels": foreign_labels,
    }


def build_map_data(
    provinces: list[dict],
    connections: list[dict],
    fortress_status: list[dict] | None = None,
) -> dict:
    fortress_by_province = {f["province_name"]: f for f in (fortress_status or [])}
    nodes = [
        {
            "id": p["province_name"],
            "owner": p.get("province_owner") or "",
            "controller": p.get("controlled_by") or "",
            "terrain": p.get("province_terrain") or "Plains",
            "fortress": int(
                fortress_by_province.get(p["province_name"], {}).get("fortress_level")
                or 0
            ),
        }
        for p in provinces
    ]
    links = [
        {
            "source": c["province_a"],
            "target": c["province_b"],
            "has_river": bool(c.get("has_river")),
            "has_crossing": bool(c.get("has_crossing")),
            "has_mountain": bool(c.get("mountain")),
        }
        for c in connections
        if c.get("province_a") and c.get("province_b")
    ]
    return {"nodes": nodes, "links": links, **_theme(provinces)}


async def fetch_map_data(db) -> tuple[list[dict], list[dict], list[dict]]:
    provinces, connections, fortress_status = await asyncio.gather(
        prov_queries.get_all_provinces(db),
        prov_queries.get_all_connections(db),
        prov_queries.get_all_fortress_status(db),
    )
    return provinces, connections, fortress_status


_DEFAULT_TEMPLATE = Path(__file__).parent.parent / "map_template.html"


async def render_map_png(db, *, _template_path: Path = _DEFAULT_TEMPLATE) -> bytes:
    provinces, connections, fortress_status = await fetch_map_data(db)
    map_data = build_map_data(provinces, connections, fortress_status)

    html = _template_path.read_text(encoding="utf-8").replace(
        "__MAP_DATA__", json.dumps(map_data)
    )

    tmp = tempfile.NamedTemporaryFile(
        suffix=".html", delete=False, mode="w", encoding="utf-8"
    )
    try:
        tmp.write(html)
        tmp.close()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page(viewport={"width": 1580, "height": 620})
            await page.goto(f"file://{tmp.name}")
            await page.wait_for_function(
                "() => window.mapReady === true", timeout=15000
            )
            png_bytes = await page.screenshot()
            await browser.close()
        return png_bytes
    finally:
        Path(tmp.name).unlink(missing_ok=True)


_ARMY_TEMPLATE = Path(__file__).parent.parent / "army_map_template.html"


async def render_army_map_png(
    provinces: list[dict],
    connections: list[dict],
    visible: set[str],
    clan_armies: list[dict],
    foreign_armies: list[dict],
    fortress_status: list[dict] | None = None,
    *,
    _template_path: Path = _ARMY_TEMPLATE,
) -> bytes:
    map_data = build_army_map_data(
        provinces, connections, visible, clan_armies, foreign_armies, fortress_status
    )
    html = _template_path.read_text(encoding="utf-8").replace(
        "__MAP_DATA__", json.dumps(map_data)
    )
    tmp = tempfile.NamedTemporaryFile(
        suffix=".html", delete=False, mode="w", encoding="utf-8"
    )
    try:
        tmp.write(html)
        tmp.close()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page(viewport={"width": 1580, "height": 620})
            await page.goto(f"file://{tmp.name}")
            await page.wait_for_function(
                "() => window.mapReady === true", timeout=15000
            )
            png_bytes = await page.screenshot()
            await browser.close()
        return png_bytes
    finally:
        Path(tmp.name).unlink(missing_ok=True)
