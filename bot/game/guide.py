"""Player guides, written from a game pack.

``bot/game/guides/`` holds one Jinja template per guide, in the engine's own words.
Rendering fills in the pack's numbers and tables, leaves out rules the pack doesn't
use, then swaps in its vocabulary, command names included, so the guides say what the
bot says. ``python -m bot.game guides [pack]`` writes them to the admin site, and
Umpire Assist reads the rules guide.
"""

from __future__ import annotations

import re

from jinja2 import Environment, StrictUndefined

from bot.game import vocab
from bot.game.orders import COMMON, LETTER, ORDERS, signed
from bot.game.pack import REPO_ROOT, GamePack

TEMPLATES = REPO_ROOT / "bot" / "game" / "guides"
OUTPUT = REPO_ROOT / "admin" / "content"
GUIDES = ("rules_guide.md", "user_guide.md")

# What players read for each effect. {n} is signed (+2), {v} plain, {pct} a percentage.
TECH_TEXT = {
    "building_discount": "−{v} Mon on every building",
    "character_slots": "{n} character slot(s)",
    "friendly_move_range": "{n} province(s) per move order, through friendly territory",
    "stockpile_cap": "{n} tax and manpower stockpile cap in every province",
    "urban_regen": "{n} tax and manpower regen in urban provinces",
    "capital_regen": "{n} tax and manpower regen in the capital",
    "capital_stockpile_cap": "{n} tax and manpower stockpile cap in the capital",
    "capital_free_levies": "{v} free levies in the capital each turn",
    "urban_building_slots": "{n} building slot(s) in urban provinces",
    "administrate_province": "Unlocks Administrate Province",
    "recruit_character": "Unlocks Recruit Character",
    "unlimited_letters": "No limit on letters sent per turn",
    "bribe_army": "Unlocks Bribe Hostile Army",
    "bribe_immunity": "Your led armies can't be bribed",
    "buy_guns": "Guns can be bought on trade missions",
    "cross_mountains": "Armies can cross mountain borders",
    "winter_loss_reduction": "−{pct} Winter losses",
    "leader_strength": "{n} CS from a battle leader",
    "elite_support_rate": "{n} CS per 3 basic units supporting Samurai",
    "elite_support_cap": "{n} to the most support each Samurai unit can get",
    "free_elite_on_recruit": "A large enough levy also raises one Samurai unit",
    "unlimited_garrison": "No limit on Fortress garrisons",
    "siege_turns": "{n} turn(s) before a besieged Fortress surrenders",
    "no_pillage": "Your provinces can't be pillaged",
    "fortress_points": "{n} Fortress Point(s) per turn",
    "gun_recovery": "{npct} average share of guns recovered after battle",
    "construction_knowledge": "{n} Knowledge per building constructed",
}
BUILDING_TEXT = {
    "tax_yield": "{n} Mon each time the province is taxed",
    "regen": "{n} tax and manpower regen",
    "tax_cap": "{n} tax stockpile cap",
    "manpower_cap": "{n} manpower stockpile cap",
    "levy_bonus": "{n} unit(s) each time levies are raised",
    "building_discount": "−{v} Mon on other buildings in the province",
    "trade_income": "{n} Mon from trade missions here",
    "trade_knowledge": "{n} Knowledge from trade missions here",
    "trade_levies": "Trade missions here also raise one levy",
    "research_knowledge": "{n} Knowledge when researching here",
    "research_income": "{n} Mon when researching here",
    "elite_discount": "−{v} Mon per Samurai unit hired here",
    "guns_per_turn": "{n} gun(s) per turn",
    "construction_reputation": "+1 Reputation when built",
    "siege_works": "Allows Produce Siege Weapons here",
    "laboratory": "Allows Conduct Experiments here",
    "seat": "Moves your capital here (one per clan). Pays Mon each turn equal to half "
    "the provinces you own, rounded down. Blocks bribery and Rally Peasants here",
    "fortress": "Garrison and defence. Has its own slot and also costs Fortress Points",
}
OFFICER_TEXT = {
    "leader_strength": "{n} CS when leading an army, and first choice as battle leader",
    "tax_knowledge": "{n} Knowledge when taxing or administrating a province",
    "research_income": "{n} Mon when researching",
    "choose_tech": "May choose tech advances, like the Daimyo",
}
SEASON_TEXT = {
    "tax_yield": "{n} Mon each time a province is taxed",
    "levy_bonus": "{n} unit(s) each time levies are raised",
    "building_discount": "−{v} Mon on every building",
    "winter": "Army attrition and Samurai upkeep. No army movement, recruiting or retreat",
    "consolidate": "When it ends, provinces you control become yours",
}


def _signed(value) -> str:
    return f"{'−' if value < 0 else '+'}{abs(value):g}"


def _count(n: float, noun: str) -> str:
    return f"{n:g} {noun}" + ("" if n == 1 else "s")


def _describe(effects: dict, text: dict[str, str]) -> list[str]:
    out = []
    for name, value in effects.items():
        if not value:
            continue
        pct = f"{abs(value):.0%}"
        line = text[name].format(
            n=_signed(value), v=f"{value:g}", pct=pct, npct=_signed(value)[0] + pct
        )
        many = "(s)" in line and value != 1
        out.append(line.replace("(s)", "s" if many else ""))
    return out


def _table(header: list[str], rows: list[list]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(c) for c in row) + " |" for row in lines)


def _join(items: list[str], word: str = "and") -> str:
    *head, last = items or [""]
    comma = "," if word == "then" else ""
    return f"{', '.join(head)}{comma} {word} {last}" if head else last


class _Facts:
    """What a template can ask about a pack. Pack names are shielded from translation."""

    def __init__(self, pack: GamePack):
        self.pack = pack
        self.names: list[str] = []

    def name(self, text: str) -> str:
        self.names.append(text)
        return f"\ue000{len(self.names) - 1}\ue001"

    def restore(self, text: str) -> str:
        return re.sub("\ue000(\\d+)\ue001", lambda m: self.names[int(m[1])], text)

    # -- orders ---------------------------------------------------------------

    def order(self, name: str, key: str):
        """An order's setting as a plain number: 5 for −5. None is unlimited."""
        value = self.pack.order(name, key)
        return None if value is None else f"{abs(value):g}"

    def change(self, name: str, key: str = "authority") -> str:
        """An order's setting with its sign: +1, −2 or 0."""
        return signed(self.pack.order(name, key))

    def moves(self, name: str, key: str, up: str, down: str) -> str:
        """``up`` or ``down``, by the sign of a setting."""
        return down if self.pack.order(name, key) < 0 else up

    def gains(self, name: str, skip: tuple[str, ...] = ()) -> str:
        """e.g. "+1 Authority; −2 Mon". Empty when the order changes nothing."""
        return "; ".join(
            f"{self.change(name, key)} {key.capitalize()}"
            for key in COMMON
            if key not in skip and self.pack.order(name, key)
        )

    def also(self, name: str, *skip: str) -> str:
        """gains(), to follow other text in a table cell."""
        gains = self.gains(name, skip)
        return f"; {gains}" if gains else ""

    def gains_line(self, name: str) -> str:
        gains = self.gains(name).replace("; ", ", ")
        return f"> **Gains and costs:** {gains}.\n\n" if gains else ""

    def reputation_rows(self) -> str:
        """Rows for every order in this game that changes Reputation."""
        absent = {
            "administrate_province": not self.tech("administrate_province"),
            "bribe_hostile_army": not self.tech("bribe_army"),
            "recruit_character": not self.tech("recruit_character"),
            "conduct_experiments": not self.built("laboratory"),
            "produce_siege_weapons": not self.siege_weapons,
            "firearm_drill": not self.guns,
        }
        return "\n".join(
            f"| {name.replace('_', ' ').title()}"
            f"{' (success)' if name == 'bribe_hostile_army' else ''} | "
            f"{self.change(name, 'reputation')} |"
            for name in ORDERS
            if self.pack.order(name, "reputation") and not absent.get(name)
        )

    @property
    def letters(self) -> bool:
        """Can some orders be given by letter?"""
        return self.pack.orders.get("require_presence") == LETTER

    def reach_text(self) -> str:
        """Where an order by letter can be sent from."""
        reach = self.pack.letter_range
        if reach is None:
            return "any province"
        return f"up to {_count(reach, 'province')} away"

    def movement(self, verb: str, place: str, in_person: bool = False) -> str:
        """What an order does to its character's location."""
        if self.letters and not in_person:
            return (
                f"Your character stays where they are. They can give this order at "
                f"{place}, or by letter from {self.reach_text()}."
            )
        if self.pack.require_presence:
            return f"Your character must already be at {place}."
        return f"Your character {verb} {place}."

    # -- techs --------------------------------------------------------------

    def _levels(self, effect: str) -> list[tuple[str, float]]:
        return [
            (self.name(f"{tree.name} {level}"), effects[effect])
            for tree in self.pack.trees.values()
            for level, effects in sorted(tree.levels.items())
            if effects.get(effect)
        ]

    def tech(self, effect: str) -> bool:
        return bool(self._levels(effect))

    def req(self, effect: str) -> str:
        return self.name(self.pack.requirement(effect))

    def sources(self, effect: str, sign: int = 1, percent: bool = False) -> str:
        """e.g. "Seafaring 2 (+1) and Runes 4 (+1)". Pass sign=-1 for reductions."""
        scale, unit = (100, "%") if percent else (1, "")
        return _join(
            [
                f"{name} ({_signed(round(sign * v * scale, 2))}{unit})"
                for name, v in self._levels(effect)
            ]
        )

    def _requires(self, requires: dict[str, int]) -> str:
        needs = [f"{self.pack.tree_name(s)} {n}" for s, n in requires.items()]
        return self.name(_join(needs)) if needs else "—"

    def tech_table(self) -> str:
        trees = list(self.pack.trees.values())
        rows = []
        for level in range(1, max(max(t.levels, default=0) for t in trees) + 1):
            row: list[str] = [f"**{level}**"]
            for tree in trees:
                cell = _describe(tree.levels.get(level, {}), TECH_TEXT)
                needs = {tree.slot: level}
                cell += [
                    f"Unlocks the {self.name(b.name)} building"
                    for b in self.pack.buildings.values()
                    if b.requires == needs
                ]
                cell += [
                    f"Unlocks the {self.name(o.name)} title"
                    for o in self.pack.officers
                    if o.requires == needs
                ]
                row.append(". ".join(cell) or "—")
            rows.append(row)
        return _table(["Level", *(self.name(t.name) for t in trees)], rows)

    def breakpoints_table(self) -> str:
        points = self.pack.breakpoints
        return _table(
            ["Advance", "Total Knowledge needed"],
            [[i, total] for i, total in enumerate(points) if i],
        )

    # -- buildings ----------------------------------------------------------

    def built(self, effect: str) -> bool:
        return bool(self.pack.buildings_with(effect))

    def buildings(self, effect: str, sign: int = 1) -> str:
        """e.g. "Harbour (+2)". Pass sign=-1 for discounts."""
        return _join(
            [
                f"{self.name(b.name)} ({_signed(sign * b.effects[effect])})"
                for b in self.pack.buildings.values()
                if b.effects.get(effect)
            ]
        )

    def building_names(self, effect: str) -> str:
        return _join([self.name(b) for b in self.pack.buildings_with(effect)], "or")

    def building_table(self) -> str:
        rows = []
        for b in self.pack.buildings.values():
            what = _describe(b.effects, BUILDING_TEXT)
            if b.unit:
                what.insert(0, f"The province raises {self.name(self.unit(b.unit))}")
            where = "Any province"
            if b.type == "RGO":
                where = f"Provinces with {self.name(b.resource)}"
            elif b.type != "Universal":
                where = f"{self.name(b.type)} provinces"
            rows.append(
                [
                    self.name(b.name),
                    where,
                    f"{b.cost} Mon",
                    ". ".join(what) or self.name(b.description),
                    self._requires(b.requires),
                ]
            )
        return _table(["Building", "Where", "Cost", "Effect", "Requires"], rows)

    # -- units --------------------------------------------------------------

    def unit(self, slot: str) -> str:
        return self.pack.unit_name(slot)

    def _order(self, slots) -> list[str]:
        return [self.name(self.unit(s)) for s in slots if s in self.pack.units]

    def unit_table(self) -> str:
        rows = []
        for slot, unit in self.pack.units.items():
            makers = [
                self.name(b.name)
                for b in self.pack.buildings.values()
                if b.unit == slot
            ]
            source = f"Levies in a province with {_join(makers, 'or')}"
            if slot == self.pack.default_levy:
                source = "Levies where no building says otherwise"
            elif unit.role == "elite":
                source = (
                    f"Hire Samurai ({unit.cost} Mon) or "
                    f"Rally Samurai ({unit.cost_supreme} Mon)"
                )
            elif unit.role == "siege":
                source = (
                    f"Produce Siege Weapons ({unit.cost} Mon), at "
                    f"{self.building_names('siege_works')}"
                )
            elif unit.uses_guns:
                source = "Firearm Drill, from other levies"
            elif not makers:
                source = "—"
            notes = [
                f"{value:g} on {self.name(terrain)}"
                for terrain, value in unit.terrain_strength.items()
            ]
            if unit.paired_with in self.pack.units:
                partner = self.name(self.unit(unit.paired_with))
                notes.append(f"+1 for each pair with {partner}")
            strength = f"{unit.strength:g}"
            if unit.role == "siege":
                levels = _count(unit.siege_power, "level")
                strength = "—"
                notes = [f"Doesn't fight; lowers a Fortress by {levels}"]
            rows.append(
                [self.name(unit.name), source, strength, ". ".join(notes) or "—"]
            )
        return _table(["Unit", "Source", "CS each", "Notes"], rows)

    @property
    def default_levy(self) -> str:
        return self.name(self.unit(self.pack.default_levy))

    def drill_order(self) -> str:
        """Levies that can be given guns, in the order they get them."""
        return _join(
            self._order(s for s in self.pack.levies if s not in self.pack.gun_units)
        )

    def drill_options(self) -> str:
        """Count options of Firearm Drill, e.g. "[raiders] [riders]"."""
        return " ".join(
            f"[{vocab.option_name(self.unit(s))}]"
            for s in self.pack.levies
            if s not in self.pack.gun_units
        )

    def tie_breakers(self) -> str:
        """Units that win a head-on meeting of equal armies. Empty when none do."""
        return _join(
            self._order(u.slot for u in self.pack.units.values() if u.breaks_ties)
        )

    def cost(self, slots, supreme: bool = False) -> str:
        return self.pack.unit_cost(slots, supreme)

    def free_elite(self) -> str:
        return self.name(self.unit(self.pack.default_elite))

    @property
    def siege_power(self) -> bool:
        """Does any siege unit take off more than one level?"""
        return any(u.siege_power > 1 for u in self.pack.units.values())

    def casualty_order(self) -> str:
        return _join(self._order(self.pack.casualty_order), "then")

    def garrison_order(self) -> str:
        return _join(self._order(reversed(self.pack.casualty_order)), "then")

    def winter_order(self) -> str:
        return _join(self._order(self.pack.winter_order), "then")

    def winter_proof(self) -> str:
        """Levies that attrition never touches, if the pack has any."""
        return _join(
            self._order(s for s in self.pack.levies if s not in self.pack.winter_order)
        )

    # -- everything else ----------------------------------------------------

    def season_table(self) -> str:
        rows, start = [], 1
        for s in self.pack.seasons:
            end = start + s.turns - 1
            turns = f"{start}–{end}" if s.turns > 1 else start
            effects = ". ".join(_describe(s.effects, SEASON_TEXT))
            rows.append([self.name(s.name), turns, effects or "—"])
            start = end + 1
        return _table(["Season", "Turns", "Effect"], rows)

    def season_with(self, effect: str) -> str:
        return _join(
            [self.name(s.name) for s in self.pack.seasons if s.effects.get(effect)]
        )

    def season_bonus(self, effect: str, sign: int = 1) -> str:
        return _join(
            [
                f"{self.name(s.name)} ({_signed(sign * s.effects[effect])})"
                for s in self.pack.seasons
                if s.effects.get(effect)
            ]
        )

    def title_table(self) -> str:
        rows = [["**Daimyo**", "—", "Leads the clan. Chooses tech advances"]]
        for o in self.pack.officers:
            text = ". ".join(_describe(o.effects, OFFICER_TEXT)) or "—"
            rows.append([f"**{self.name(o.name)}**", self._requires(o.requires), text])
        return _table(["Title", "Requires", "Effect"], rows)

    def officers(self, effect: str) -> str:
        """e.g. "Marshal (+5)". Empty when no title has the effect."""
        return _join(
            [
                f"{self.name(o.name)} ({_signed(o.effects[effect])})"
                for o in self.pack.officers
                if o.effects.get(effect)
            ]
        )

    def officer_names(self, effect: str) -> str:
        held = [o.name for o in self.pack.officers if o.effects.get(effect)]
        return _join([self.name(n) for n in held], "or")

    def terrain_table(self) -> str:
        rows = [
            [self.name(t.name), t.attack, t.defend] for t in self.pack.terrain.values()
        ]
        return _table(["Terrain", "Attacker", "Defender"], rows)

    def fortress_table(self) -> str:
        rows = [
            [level, f"{f.capacity} units", f.attack, f.defend]
            for level, f in sorted(self.pack.fortress_levels.items())
        ]
        return _table(
            ["Fortress level", "Garrison capacity", "Attacker", "Defender"], rows
        )

    def province_table(self) -> str:
        elite = self.tech("free_elite_on_recruit")
        header = ["Province type", "Urban", "Regen per turn", "Stockpile cap"]
        rows = [
            [self.name(t.name), "Yes" if t.urban else "No", t.regen, t.cap]
            + ([f"{t.free_elite_at} units"] if elite else [])
            for t in self.pack.province_types.values()
        ]
        if elite:
            header.append(f"Levy that earns a free {self.free_elite()} unit")
        return _table(header, rows)

    def garrison_table(self) -> str:
        rows = [
            [
                self.name(kind),
                ", ".join(f"{n} {self.name(self.unit(s))}" for s, n in units.items()),
            ]
            for kind, units in self.pack.start_units.items()
        ]
        return _table(["Province type", "Starting garrison"], rows)

    def trade_table(self) -> str:
        rows = [
            [
                self.name(name),
                _signed(p["mon"]) if p["mon"] else "—",
                _signed(p["knowledge"]) if p["knowledge"] else "—",
                _signed(p["rep"]) if p["rep"] else "—",
            ]
            + (["Yes" if p.get("guns_allowed") else "No"] if self.guns else [])
            for name, p in self.pack.trade_partners.items()
        ]
        header = ["Trade partner", "Extra Mon", "Extra Knowledge", "Reputation"]
        if self.guns:
            header.append("Sells guns")
        return _table(header, rows)

    def tier_table(self) -> str:
        rows, top = [], 100
        for tier, minimum in self.pack.reputation_tiers:
            low, high = (f"{n}".replace("-", "−") for n in (minimum, top))
            rows.append([f"**{tier.title()}**", f"{low} to {high}"])
            top = minimum - 1
        return _table(["Tier", "Score"], rows)

    def winter_loss(self) -> str:
        return f"{self.pack.combat['winter_loss_rate']:.0%}"

    @property
    def guns(self) -> bool:
        """Can anyone in this game get and use guns?"""
        sold = self.pack.gun_traders() and self.tech("buy_guns")
        return bool(self.pack.gun_units) and bool(sold or self.built("guns_per_turn"))

    @property
    def siege_weapons(self) -> bool:
        return bool(self.pack.siege_units) and self.built("siege_works")

    @property
    def fortress_cost(self) -> int:
        return self.pack.buildings[self.pack.buildings_with("fortress")[0]].cost


# ---------------------------------------------------------------------------
# Wording
# ---------------------------------------------------------------------------


def _translate_code(code: str, pack: GamePack) -> str:
    """Rename commands and options in a code span the way the bot registers them."""
    if code.startswith("/"):
        path, bracket, options = code.partition("[")
        path = re.sub(r"[a-z][a-z-]*", lambda m: vocab.slug(m[0], "-", pack), path)
        options = re.sub(
            r"(^|\[)([a-z_]+)",
            lambda m: m[1] + vocab.slug(m[2], "_", pack),
            options,
        )
        return path + bracket + options
    return re.sub(r"^[a-z_]+(?=:|$)", lambda m: vocab.slug(m[0], "_", pack), code)


def _translate(text: str, pack: GamePack) -> str:
    parts = re.split(r"(```.*?```|`[^`\n]+`)", text, flags=re.S)
    for i, part in enumerate(parts):
        if i % 2 == 0:
            parts[i] = vocab.translate(part, pack)
        elif not part.startswith("```"):
            parts[i] = f"`{_translate_code(part[1:-1], pack)}`"
    return "".join(parts)


def _fix_articles(text: str, pack: GamePack) -> str:
    """ "a ronin" became "a outlaw": agree a/an with the pack's word."""
    words = "|".join(re.escape(w) for w in set(vocab.vocabulary(pack).values()) if w)
    if not words:
        return text

    def fix(m: re.Match) -> str:
        return m[1] + ("n" if m[3][0].lower() in "aeiou" else "") + m[2] + m[3]

    return re.sub(rf"\b(a)n?( \**)({words})\b", fix, text, flags=re.I)


def heading_id(heading: str) -> str:
    """The anchor the admin site gives a heading (admin/lib/marked-with-ids.ts)."""
    text = heading.replace("`", "").replace("**", "")
    for char, entity in (("&", "amp"), ("'", "39"), ('"', "quot")):
        text = text.replace(char, entity)
    text = re.sub(r"[^\w\s-]", "", text.lower(), flags=re.ASCII)
    return re.sub(r"-+", "-", re.sub(r"\s+", "-", text))


def _headings(text: str) -> list[tuple[int, str]]:
    return [(len(m[1]), m[2]) for m in re.finditer(r"^(#+) (.+)$", text, flags=re.M)]


def _contents(text: str) -> str:
    """Sections and sub-sections, leaving out headings that are a command."""
    return "\n".join(
        f"{'  ' * (depth - 2)}- [{title}](#{heading_id(title)})"
        for depth, title in _headings(text)
        if depth in (2, 3) and "`/" not in title.split(" ")[0]
    )


def render(guide: str, pack: GamePack) -> str:
    """One guide as Markdown, for the given pack."""
    env = Environment(undefined=StrictUndefined, keep_trailing_newline=True)
    template = (TEMPLATES / guide).read_text(encoding="utf-8")
    # A line holding only a tag leaves no line behind, so tables stay unbroken.
    template = re.sub(r"^(\{%[^\n]*?%\})\n", r"\1", template, flags=re.M)
    facts = _Facts(pack)
    source = env.from_string(template).render(
        g=facts,
        game=facts.name(pack.name),
        setting=facts.name(pack.setting),
        year=pack.turns_per_year,
        combat=pack.combat,
        economy=pack.economy,
        characters=pack.characters,
        tier=dict(pack.reputation_tiers),
        signed=_signed,
        count=_count,
    )
    text = _fix_articles(facts.restore(_translate(source, pack)), pack)

    # Links are written against the engine's headings; follow them to the new ones.
    before = [heading_id(t) for _, t in _headings(facts.restore(source))]
    after = [heading_id(t) for _, t in _headings(text)]
    moved = dict(zip(before, after, strict=True))
    text = re.sub(r"\]\(#([^)]+)\)", lambda m: f"](#{moved.get(m[1], m[1])})", text)
    text = text.replace("[[contents]]", _contents(text))
    return re.sub(r"\n{3,}", "\n\n", text)


def write(pack: GamePack) -> list[str]:
    paths = []
    for guide in GUIDES:
        path = OUTPUT / guide
        path.write_text(render(guide, pack), encoding="utf-8")
        paths.append(str(path.relative_to(REPO_ROOT)))
    return paths
