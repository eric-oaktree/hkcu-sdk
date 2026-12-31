"""Rewrite what the bot says into the active pack's words.

Engine messages are written with one fixed vocabulary (clan, Mon, Daimyo,
Samurai, Fortress...). A pack that uses other words gets them swapped in as
text leaves the bot: messages, embeds, buttons, modals, and the names and
descriptions of slash commands. Text that players wrote is sent inside
``with raw():`` and is never touched.

A pack that keeps the engine's own words installs nothing.
"""

from __future__ import annotations

import contextvars
import re
from contextlib import contextmanager
from functools import lru_cache

import discord
from discord import app_commands

from bot.game.pack import GamePack, game

# Tech trees the engine's messages may name. Any other tree goes by its pack name.
TREE_WORDS = ("expansion", "development", "warfare", "piety", "learning")
# Buildings the engine's messages name, by the effect that makes them special.
BUILDING_WORDS = {
    "Fortress": "fortress",
    "Court": "seat",
    "Wharf": "trade_levies",
    "Siege Works": "siege_works",
    "Laboratory": "laboratory",
}
_raw: contextvars.ContextVar[bool] = contextvars.ContextVar("raw_text", default=False)
# "/clan invite" → "/house invite", filled in by rename_commands().
_command_paths: dict[str, str] = {}


@contextmanager
def raw():
    """Send text as it is. Use around anything a player wrote."""
    token = _raw.set(True)
    try:
        yield
    finally:
        _raw.reset(token)


def vocabulary(pack: GamePack) -> dict[str, str]:
    """Every engine word the pack replaces: terms, titles, units, techs, buildings."""
    words = {
        "Daimyo": pack.leader_title,
        "Shogun": pack.supreme_title or "Shogun",
        "Winter": next(
            (s.name for s in pack.seasons if s.effects.get("winter")), "Winter"
        ),
    }
    for word, effect in BUILDING_WORDS.items():
        words[word] = next(iter(pack.buildings_with(effect)), word)
    # The engine's words for a kind of unit. A pack with one such unit gets its name;
    # with several, a general word that `terms` can change.
    for word, slots, several in (
        ("Samurai", pack.elites, "Elites"),
        ("Siege Weapons", pack.siege_units, "Siege Weapons"),
        ("Firearm Levies", pack.gun_units, "Firearm Levies"),
    ):
        if slots:
            words[word] = pack.unit_name(slots[0]) if len(slots) == 1 else several
    for slot in TREE_WORDS:
        if slot in pack.trees:
            words[slot.title()] = pack.trees[slot].name
    words |= pack.terms
    return {k: v for k, v in words.items() if k != v}


def _match_case(source: str, target: str) -> str:
    if source.isupper() and len(source) > 1:
        return target.upper()
    if source[0].isupper():
        return target[0].upper() + target[1:]
    if source.islower():
        return target.lower()
    return target


@lru_cache(maxsize=16)
def _compiled(items: tuple[tuple[str, str], ...]):
    lookup = {k.lower(): v for k, v in items}
    keys = "|".join(re.escape(k) for k in sorted(lookup, key=len, reverse=True))
    return re.compile(rf"(?<![\w@#<]){'(' + keys + ')'}(s?)(?!\w)", re.I), lookup


def translate(text: str, pack: GamePack | None = None) -> str:
    """Swap engine words for the pack's, keeping case and a plural -s."""
    pack = pack or game()
    words = vocabulary(pack)
    if not text or not words:
        return text
    # Unit names are already the pack's: leave "Elite Samurai" whole.
    names = {u.name.lower(): u.name for u in pack.units.values()}
    names = {k: v for k, v in names.items() if k not in map(str.lower, words)}
    words = names | words
    pattern, lookup = _compiled(tuple(words.items()))

    def swap(m: re.Match) -> str:
        source, plural = m.group(1), m.group(2)
        return _match_case(source, lookup[source.lower()]) + plural

    if not _command_paths:
        return pattern.sub(swap, text)
    # Command mentions first, so they match the renamed commands exactly.
    paths = "|".join(
        re.escape(p) for p in sorted(_command_paths, key=len, reverse=True)
    )
    out, last = [], 0
    for m in re.finditer(rf"(?<![\w/])(?:{paths})(?![\w-])", text):
        out += [pattern.sub(swap, text[last : m.start()]), _command_paths[m.group()]]
        last = m.end()
    return "".join([*out, pattern.sub(swap, text[last:])])


def slug(name: str, separator: str, pack: GamePack | None = None) -> str:
    """Translate an identifier such as "hire-samurai" and keep it a valid name."""
    words = name if "_" in name and "-" not in name else name.replace("-", " ")
    new = translate(words, pack)
    if new == words:
        # "samurai_count" has no word breaks; try it as separate words.
        spaced = words.replace("_", " ")
        new = translate(spaced, pack)
        if new == spaced:
            return name
    return re.sub(r"[^\w]+", separator, new.lower()).strip(separator)[:32]


def option_name(name: str) -> str:
    """A pack name as a slash command option: "Spear Levies" → "spear_levies"."""
    return re.sub(r"[^\w]+", "_", name.lower()).strip("_")[:32]


# ---------------------------------------------------------------------------
# Slash commands
# ---------------------------------------------------------------------------


def _rename_children(parent, commands, prefix: str) -> None:
    for command in list(commands):
        old = command.name
        new = slug(old, "-")
        command.description = translate(str(command.description))[:100]
        if isinstance(command, app_commands.Group):
            _rename_children(command, command.commands, f"{prefix}{old} ")
        else:
            for param in command._params.values():
                param.description = translate(str(param.description))[:100]
                name = slug(param.display_name, "_")
                if name != param.display_name:
                    param._rename = name
                for choice in param.choices or []:
                    choice.name = translate(choice.name)
        if new != old:
            parent.remove_command(old)
            command.name = new
            parent.add_command(command)  # raises if two commands now collide


def remove_commands(tree: app_commands.CommandTree, pack: GamePack) -> None:
    """Take out the commands of orders and systems this game doesn't have."""
    for path in pack.removed_commands():
        group_name, name = path.split(" ")
        group = tree.get_command(group_name)
        if group is None:
            continue
        group.remove_command(name)
        if not group.commands:
            tree.remove_command(group_name)
    if not pack.has("guns"):
        _drop_gun_options(tree)


def _drop_gun_options(tree: app_commands.CommandTree) -> None:
    for name, option in (("lead-trade-mission", "guns"), ("transfer", "resource_type")):
        econ = tree.get_command("econ")
        command = econ and econ.get_command(name)
        if command:
            command._params.pop(option)
            command.description = command.description.replace("(Mon or Guns)", "(Mon)")


def rename_commands(tree: app_commands.CommandTree) -> None:
    """Translate command names, options and descriptions. Call before syncing."""
    commands = [
        c
        for c in tree.get_commands()
        if isinstance(c, app_commands.Command | app_commands.Group)
    ]
    _command_paths.clear()
    for command in commands:
        top = slug(command.name, "-")
        if top != command.name:
            _command_paths[f"/{command.name}"] = f"/{top}"
        for child in getattr(command, "commands", []):
            new = f"/{top} {slug(child.name, '-')}"
            if new != f"/{command.name} {child.name}":
                _command_paths[f"/{command.name} {child.name}"] = new
    _rename_children(tree, commands, "/")


# ---------------------------------------------------------------------------
# Outgoing messages
# ---------------------------------------------------------------------------


def _embed(embed: discord.Embed) -> discord.Embed:
    data = embed.to_dict()
    for key in ("title", "description"):
        if data.get(key):
            data[key] = translate(data[key])
    for part, key in (("footer", "text"), ("author", "name")):
        if data.get(part, {}).get(key):
            data[part][key] = translate(data[part][key])
    for item in data.get("fields", []):
        item["name"] = translate(item["name"])
        item["value"] = translate(item["value"])
    return discord.Embed.from_dict(data)


def _view(view) -> None:
    for item in getattr(view, "children", []):
        for attr in ("label", "placeholder"):
            value = getattr(item, attr, None)
            if isinstance(value, str):
                setattr(item, attr, translate(value))
        for option in getattr(item, "options", None) or []:
            option.label = translate(option.label)[:100]
            if option.description:
                option.description = translate(option.description)[:100]


def _outgoing(kwargs: dict) -> dict:
    if isinstance(kwargs.get("content"), str):
        kwargs["content"] = translate(kwargs["content"])[:2000]
    if isinstance(kwargs.get("embed"), discord.Embed):
        kwargs["embed"] = _embed(kwargs["embed"])
    if isinstance(kwargs.get("embeds"), list | tuple):
        kwargs["embeds"] = [_embed(e) for e in kwargs["embeds"]]
    if kwargs.get("view"):
        _view(kwargs["view"])
    return kwargs


def _wrap(cls, name: str) -> None:
    original = getattr(cls, name)
    if getattr(original, "_translates", False):
        return

    async def wrapper(self, *args, **kwargs):
        if not _raw.get():
            if args and isinstance(args[0], str):
                args = (translate(args[0])[:2000], *args[1:])
            kwargs = _outgoing(kwargs)
        return await original(self, *args, **kwargs)

    wrapper._translates = True
    setattr(cls, name, wrapper)


def _wrap_modal() -> None:
    original = discord.InteractionResponse.send_modal
    if getattr(original, "_translates", False):
        return

    async def wrapper(self, modal):
        modal.title = translate(modal.title)[:45]
        _view(modal)
        return await original(self, modal)

    wrapper._translates = True
    discord.InteractionResponse.send_modal = wrapper


def install(tree: app_commands.CommandTree) -> bool:
    """Set the bot up to speak the pack's vocabulary. True if there was any."""
    if not vocabulary(game()):
        return False
    rename_commands(tree)
    _wrap(discord.abc.Messageable, "send")
    _wrap(discord.Message, "edit")
    _wrap(discord.Webhook, "send")
    _wrap(discord.InteractionResponse, "send_message")
    _wrap(discord.InteractionResponse, "edit_message")
    _wrap_modal()
    return True
