"""``python -m bot.game preview``: a pack as one web page, without a server.

Shows the map, how the factions start, and the guides players will read.
"""

from __future__ import annotations

import html
import re

from markdown_it import MarkdownIt

from bot.game import guide
from bot.game.pack import GamePack

# The size of the map the bot posts: see bot/map_template.html, whose look this follows.
WIDTH, HEIGHT, RADIUS = 1580, 620, 18
NEUTRAL = "#a9b8c8"
LINES = {  # colour, dashes, icon
    "mountain": ("#8a7060", "6,3", "🏔"),
    "crossing": ("#1a8aaa", "6,3", "⚓"),
    "river": ("#4a90d4", "", "〰"),
}

STYLE = """
:root { color-scheme: light dark; --line: #8884; --accent: #2f6f9f; }
* { box-sizing: border-box; }
body { margin: 0 auto; max-width: 1200px; padding: 1.5rem;
  font: 16px/1.55 system-ui, sans-serif; }
nav { position: sticky; top: 0; background: Canvas; padding: .6rem 0; z-index: 1;
  border-bottom: 1px solid var(--line); display: flex; flex-wrap: wrap; gap: 1.2rem; }
a { color: var(--accent); }
h1 { margin: 0 0 .25rem; } h2, h3 { scroll-margin-top: 4rem; }
.map { overflow-x: auto; background: #0d1f2d; border-radius: 8px; }
.map svg { display: block; width: 100%; min-width: 900px; height: auto; }
.table { overflow-x: auto; }
table { border-collapse: collapse; margin: 1rem 0; }
th, td { border: 1px solid var(--line); padding: .35rem .7rem; text-align: left;
  vertical-align: top; }
.swatch { display: inline-block; width: .9em; height: .9em; border-radius: 50%;
  margin-right: .45em; vertical-align: -.1em; }
.problems { border: 2px solid #c0392b; border-radius: 8px; padding: .25rem 1rem; }
pre { overflow-x: auto; }
section { max-width: 100%; } .guide { max-width: 75ch; }
@media (prefers-color-scheme: dark) { :root { --accent: #7db8e0; } }
"""


def _map(pack: GamePack) -> str:
    def text(x, y, size, words, fill="#cdd6f4") -> str:
        return (
            f'<text x="{x:.0f}" y="{y:.0f}" font-size="{size}" fill="{fill}" '
            f'text-anchor="middle">{html.escape(words)}</text>'
        )

    spots = {p.name: (p.x * WIDTH, p.y * HEIGHT) for p in pack.provinces.values()}
    parts = []
    for c in pack.connections:
        if c.a not in spots or c.b not in spots:
            continue  # reported as a problem
        (ax, ay), (bx, by) = spots[c.a], spots[c.b]
        kind = next((k for k in LINES if getattr(c, k)), "")
        color, dashes, icon = LINES.get(kind, ("#7f93a6", "", ""))
        parts.append(
            f'<line x1="{ax:.0f}" y1="{ay:.0f}" x2="{bx:.0f}" y2="{by:.0f}" '
            f'stroke="{color}" stroke-width="2.5" stroke-dasharray="{dashes}"/>'
        )
        if icon:
            parts.append(text((ax + bx) / 2, (ay + by) / 2 + 4, 12, icon))
    for p in pack.provinces.values():
        x, y = spots[p.name]
        color = pack.faction_color(p.owner) if p.owner else NEUTRAL
        units = pack.start_units.get(p.type) or {}
        told = [
            p.name,
            f"{p.type}, {p.terrain}" + (f", {p.resource}" if p.resource else ""),
            p.owner or "neutral",
            pack.unit_list(units) if units.keys() <= pack.units.keys() else "",
            ", ".join(p.buildings),
        ]
        ground = pack.terrain.get(p.terrain)
        parts.append(
            f"<g><title>{html.escape(chr(10).join(filter(None, told)))}</title>"
            f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{RADIUS}" '
            f'fill="{html.escape(color)}" stroke="#fff5"/>'
            + text(x, y + 4, 13, ground.emoji if ground else "?")
            + (text(x + 16, y - 14, 11, f"🏯{p.fortress}") if p.fortress else "")
            + text(x, y + RADIUS + 13, 11, p.name)
            + "</g>"
        )
    return (
        f'<div class="map"><svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" '
        f'aria-label="Map of {html.escape(pack.name)}">{"".join(parts)}</svg></div>'
        "<p>Point at a province for its type, owner and units.</p>"
    )


def _factions(pack: GamePack) -> str:
    neighbours: dict[str, set[str]] = {}
    for c in pack.connections:
        neighbours.setdefault(c.a, set()).add(c.b)
        neighbours.setdefault(c.b, set()).add(c.a)
    rows = []
    for f in pack.factions.values():
        held = [p for p in pack.provinces.values() if p.owner == f.name]
        around = set().union(*(neighbours.get(p.name, set()) for p in held))
        around = {
            n: pack.provinces[n].owner
            for n in around
            if n in pack.provinces and pack.provinces[n].owner != f.name
        }
        army: dict[str, int] = {}
        for p in held:
            for unit, count in (pack.start_units.get(p.type) or {}).items():
                if unit in pack.units:
                    army[unit] = army.get(unit, 0) + count
        cells = [
            f'<span class="swatch" style="background:{html.escape(f.color)}"></span>'
            + html.escape(f.name),
            html.escape(f.capital),
            html.escape(", ".join(p.name for p in held if p.name != f.capital)),
            str(f.treasury),
            html.escape(pack.unit_list(army)),
            str(sum(not owner for owner in around.values())),
            html.escape(", ".join(sorted({o for o in around.values() if o}))) or "none",
        ]
        rows.append("<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    head = [
        *("Faction", "Capital", "Other provinces", "Money", "Units"),
        *("Neutral provinces next door", "Neighbouring factions"),
    ]
    return (
        '<div class="table"><table><tr>'
        + "".join(f"<th>{h}</th>" for h in head)
        + f"</tr>{''.join(rows)}</table></div>"
    )


def _guide(name: str, prefix: str, pack: GamePack) -> str:
    """A guide as HTML. Links between the guides work within the page."""
    tokens = (md := MarkdownIt("commonmark", {"html": False}).enable("table")).parse(
        guide.render(name, pack)
    )
    for i, token in enumerate(tokens):
        if token.type == "heading_open":
            token.attrSet("id", prefix + guide.heading_id(tokens[i + 1].content))
            token.tag = tokens[i + 2].tag = f"h{min(6, int(token.tag[1]) + 1)}"
        for child in token.children or []:
            if child.type == "link_open":
                to = str(child.attrGet("href"))
                m = re.fullmatch(r"(/bot|/)?(?:#(.*))?", to)
                if m:
                    page = {"/bot": "bot-", "/": "rules-"}.get(m[1], prefix)
                    child.attrSet("href", f"#{page}{m[2]}" if m[2] else f"#{page}guide")
    body = md.renderer.render(tokens, md.options, {})
    body = body.replace("<table>", '<div class="table"><table>')
    body = body.replace("</table>", "</table></div>")
    return f'<section class="guide" id="{prefix}guide">{body}</section>'


def page(pack: GamePack, errors: list[str], warnings: list[str]) -> str:
    """The whole page. Guides need a pack without errors, the map does not."""
    title = html.escape(pack.name)
    parts = [f"<h1>{title}</h1><p>{html.escape(pack.setting)}</p>"]
    links = [("map", "Map"), ("factions", "Factions")]
    if errors or warnings:
        items = "".join(
            f"<li>{html.escape(kind)}: {html.escape(line)}</li>"
            for kind, lines in (("error", errors), ("warning", warnings))
            for line in lines
        )
        parts.append(f'<div class="problems"><h2>To fix</h2><ul>{items}</ul></div>')
    parts.append(f'<h2 id="map">Map</h2>{_map(pack)}')
    parts.append(f'<h2 id="factions">Factions at the start</h2>{_factions(pack)}')
    if errors:
        parts.append("<p>The player guides appear here once the errors are fixed.</p>")
    else:
        links += [("rules-guide", "Rules guide"), ("bot-guide", "Command guide")]
        parts.append(_guide("rules_guide.md", "rules-", pack))
        parts.append(_guide("user_guide.md", "bot-", pack))
    nav = "".join(f'<a href="#{to}">{text}</a>' for to, text in links)
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}: preview</title><style>{STYLE}</style></head>"
        f"<body><nav>{nav}</nav>{''.join(parts)}</body></html>\n"
    )
