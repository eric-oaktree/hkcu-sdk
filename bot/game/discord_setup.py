"""Set up a Discord server for a game pack: roles, channels and categories.

``python -m bot.game discord [pack]`` shows what is missing; ``--apply`` creates it and
writes the IDs to config.yaml. Existing roles and channels are reused by configured ID
or by name, and are never changed or deleted.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import discord
import yaml

from bot.game.pack import GamePack

UMPIRE_ROLE = "Umpire"
DIPLO_CATEGORY = "Diplomacy"
DIPLO_KEY = "diplo_category_ids"
PUBLIC_CHANNELS = ("world_decs", "graveyard", "deadlines")  # players read, bot posts
UMPIRE_CHANNELS = ("umpire", "resolution", "dry_run")
REASON = "Game setup"


class SetupError(Exception):
    """Setup can't go ahead. The message says what to fix."""


@dataclass(frozen=True)
class RoleSpec:
    name: str
    color: str = ""
    mentionable: bool = False


@dataclass(frozen=True)
class ChannelSpec:
    key: str  # config.yaml key under channels:, or DIPLO_KEY
    name: str
    category: bool = False
    public: bool = False
    role: str = ""  # the one role let into a private channel


@dataclass
class Plan:
    roles: dict[str, discord.Role] = field(default_factory=dict)
    channels: dict[str, discord.abc.GuildChannel] = field(default_factory=dict)
    new_roles: list[RoleSpec] = field(default_factory=list)
    new_channels: list[ChannelSpec] = field(default_factory=list)
    diplo_ids: list[int] = field(default_factory=list)


def slug(name: str) -> str:
    """A channel name as Discord stores it, with _ and - treated alike."""
    return re.sub(r"[\s_-]+", "-", name.strip().lower())


def role_specs(pack: GamePack) -> list[RoleSpec]:
    return [
        *(RoleSpec(f.name, color=f.color) for f in pack.factions.values()),
        RoleSpec(pack.leader_title),
        *([RoleSpec(pack.supreme_title)] if pack.has("supreme") else []),
        *(RoleSpec(o.name) for o in pack.officers),
        # Players ping this role to reach the umpires.
        RoleSpec(UMPIRE_ROLE, mentionable=True),
    ]


def channel_specs(pack: GamePack) -> list[ChannelSpec]:
    specs = [ChannelSpec(k, slug(k), public=True) for k in PUBLIC_CHANNELS]
    specs += [ChannelSpec(k, slug(k), role=UMPIRE_ROLE) for k in UMPIRE_CHANNELS]
    for faction in pack.factions:
        for suffix in ("orders", "team_chat"):
            key = f"{faction.lower()}_{suffix}"
            specs.append(ChannelSpec(key, slug(key), role=faction))
    specs += [ChannelSpec(k, r, category=True) for r, k in pack.regions.items()]
    specs.append(ChannelSpec(DIPLO_KEY, DIPLO_CATEGORY, category=True))
    return specs


def make_plan(pack: GamePack, config: dict, roles, channels) -> Plan:
    """Match what the pack needs against what the server has."""
    plan = Plan()
    umpire_id = (config.get("umpire_assist") or {}).get("role_id")
    for spec in role_specs(pack):
        found = next((r for r in roles if r.name == spec.name), None)
        if spec.name == UMPIRE_ROLE:
            # Same rule as the bot: the configured role, else the name in any case.
            found = next((r for r in roles if r.id == umpire_id), None) or next(
                (r for r in roles if r.name.strip().lstrip("@").lower() == "umpire"),
                None,
            )
        if found:
            plan.roles[spec.name] = found
        else:
            plan.new_roles.append(spec)

    configured = config.get("channels") or {}
    for spec in channel_specs(pack):
        kind = discord.CategoryChannel if spec.category else discord.TextChannel
        usable = [c for c in channels if isinstance(c, kind)]
        by_id = {c.id: c for c in usable}
        if spec.key == DIPLO_KEY:
            plan.diplo_ids = [i for i in config.get(DIPLO_KEY) or [] if i in by_id]
            found = by_id[plan.diplo_ids[0]] if plan.diplo_ids else None
        else:
            found = by_id.get(configured.get(spec.key))
        found = found or next(
            (c for c in usable if slug(c.name) == slug(spec.name)), None
        )
        if found:
            plan.channels[spec.key] = found
        else:
            plan.new_channels.append(spec)
    return plan


def overwrites(spec: ChannelSpec, everyone, me, roles: dict) -> dict:
    allow = discord.PermissionOverwrite(
        view_channel=True, send_messages=True, read_message_history=True
    )
    if spec.public:
        closed = discord.PermissionOverwrite(
            view_channel=True,
            read_message_history=True,
            send_messages=False,
            send_messages_in_threads=False,
            create_public_threads=False,
            create_private_threads=False,
        )
    else:
        closed = discord.PermissionOverwrite(view_channel=False)
    result = {everyone: closed, me: allow}
    if spec.role:
        result[roles[spec.role]] = allow
    return result


async def apply_plan(guild, me, plan: Plan) -> None:
    """Create what the plan lists as new, recording each result on the plan."""
    for spec in plan.new_roles:
        plan.roles[spec.name] = await guild.create_role(
            name=spec.name,
            colour=(
                discord.Colour.from_str(spec.color)
                if spec.color
                else discord.Colour.default()
            ),
            mentionable=spec.mentionable,
            reason=REASON,
        )
        print(f"created role {spec.name}")
    for spec in plan.new_channels:
        create = guild.create_category if spec.category else guild.create_text_channel
        plan.channels[spec.key] = await create(
            spec.name,
            overwrites=overwrites(spec, guild.default_role, me, plan.roles),
            reason=REASON,
        )
        print(f"created {describe(spec)}")


def describe(spec: ChannelSpec) -> str:
    if spec.category:
        return f"category {spec.name}"
    who = "everyone reads, bot posts" if spec.public else f"{spec.role} only"
    return f"#{spec.name} ({who})"


# ---------------------------------------------------------------------------
# config.yaml
# ---------------------------------------------------------------------------


def _block(lines: list[str], key: str) -> tuple[int, int]:
    """Line range of a top-level key's indented body, adding the key if absent."""
    head = next((i for i, x in enumerate(lines) if re.match(rf"{key}\s*:", x)), None)
    if head is None:
        lines += ["", f"{key}:"]
        return len(lines), len(lines)
    # Turn "key: []", "key: {}" or "key: null" into an open block.
    lines[head] = re.sub(r":\s*(\[.*?\]|\{\s*\}|null|~)", ":", lines[head], count=1)
    end = head + 1
    for i in range(head + 1, len(lines)):
        if re.match(r"\s*(#|$)", lines[i]):
            continue
        if not re.match(r"\s|-", lines[i]):
            break
        end = i + 1
    return head + 1, end


def update_config(text: str, channels: dict[str, int], diplo_ids: list[int]) -> str:
    """Set IDs in config.yaml's text, leaving its comments and other keys alone."""
    lines = text.splitlines()
    start, end = _block(lines, "channels")
    missing = []
    for key, value in channels.items():
        pattern = re.compile(rf"(\s+(['\"]?){re.escape(key)}\2\s*:)[^#]*?(\s*#.*)?$")
        for i in range(start, end):
            if m := pattern.match(lines[i]):
                lines[i] = f"{m[1]} {value}{m[3] or ''}"
                break
        else:
            missing.append(f"  {key}: {value}")
    lines[end:end] = missing

    start, end = _block(lines, DIPLO_KEY)
    lines[start:end] = [f"  - {i}" for i in diplo_ids]

    result = "\n".join(lines) + "\n"
    # The edits above work on text, so prove the result before anyone saves it.
    try:
        data = yaml.safe_load(result)
        ok = data[DIPLO_KEY] == diplo_ids and all(
            data["channels"].get(k) == v for k, v in channels.items()
        )
    except (yaml.YAMLError, KeyError, TypeError, AttributeError):
        ok = False
    if not ok:
        ids = "\n".join(f"  {k}: {v}" for k, v in channels.items())
        raise SetupError(
            "Couldn't update config.yaml safely, so it was left alone. Set these "
            f"yourself:\nchannels:\n{ids}\n{DIPLO_KEY}: {diplo_ids}"
        )
    return result


# ---------------------------------------------------------------------------
# Running it
# ---------------------------------------------------------------------------


def invite_url(application_id: int) -> str:
    return discord.utils.oauth_url(
        application_id,
        permissions=discord.Permissions(administrator=True),
        scopes=("bot", "applications.commands"),
    )


def check_bot(flags, me, plan: Plan, invite: str) -> list[str]:
    """What would stop the bot from running this game here."""
    problems = []
    if not (flags.gateway_guild_members or flags.gateway_guild_members_limited):
        problems.append("Turn on the Server Members intent in the developer portal.")
    if not (flags.gateway_message_content or flags.gateway_message_content_limited):
        problems.append("Turn on the Message Content intent in the developer portal.")
    # The bot hides province and diplomacy channels from @everyone without letting
    # itself back in, so it loses sight of them unless it is an administrator.
    if not me.guild_permissions.administrator:
        problems.append(
            f"Give the bot the Administrator permission, or re-add: {invite}"
        )
    above = [r.name for r in plan.roles.values() if r >= me.top_role]
    if above:
        problems.append(
            "In Server Settings > Roles, drag the bot's role above: " + ", ".join(above)
        )
    return problems


async def setup(pack: GamePack, token: str, config_path: Path, apply: bool) -> None:
    text = config_path.read_text(encoding="utf-8")
    config = yaml.safe_load(text) or {}
    # REST only: no gateway connection, so a running bot isn't disturbed.
    async with discord.Client(intents=discord.Intents.none()) as client:
        try:
            await client.login(token)
        except discord.LoginFailure:
            raise SetupError("Discord rejected DISCORD_BOT_TOKEN.") from None
        invite = invite_url(client.application_id)
        guild_id = config.get("guild_id")
        try:
            guild = await client.fetch_guild(guild_id)
            me = await guild.fetch_member(client.user.id)
            channels = await guild.fetch_channels()
        except (discord.NotFound, discord.Forbidden):
            raise SetupError(
                f"The bot isn't in server {guild_id}. Check guild_id in "
                f"{config_path.name}, then invite the bot: {invite}"
            ) from None

        plan = make_plan(pack, config, guild.roles, channels)
        print(f"{pack.name} on {guild.name}")
        for name in plan.roles:
            print(f"  keep    role {name}")
        for channel in plan.channels.values():
            print(f"  keep    {channel.name} (permissions not checked)")
        for spec in plan.new_roles:
            print(f"  create  role {spec.name}")
        for spec in plan.new_channels:
            print(f"  create  {describe(spec)}")
        wanted = {s.key for s in channel_specs(pack)} | {"jail"}
        unused = [k for k in config.get("channels") or {} if k not in wanted]
        if unused:
            print(f"  not used by this pack: {', '.join(unused)}")

        problems = check_bot(client.application.flags, me, plan, invite)
        for problem in problems:
            print(f"fix: {problem}")
        if not apply:
            print("Nothing changed. Add --apply to do this.")
            return
        if problems:
            raise SetupError("Nothing changed. Fix the above, then run it again.")

        try:
            await apply_plan(guild, me, plan)
        except discord.HTTPException as e:
            raise SetupError(
                f"Discord refused: {e}\nRun this again to carry on from here."
            ) from e

    ids = {k: c.id for k, c in plan.channels.items() if k != DIPLO_KEY}
    diplo = plan.diplo_ids or [plan.channels[DIPLO_KEY].id]
    updated = update_config(text, ids, diplo)
    if updated != text:
        config_path.write_text(updated, encoding="utf-8")
    print(f"{config_path.name} is up to date. Next: give each player a faction role.")
