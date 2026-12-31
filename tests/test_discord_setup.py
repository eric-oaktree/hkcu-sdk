"""Discord server setup: planning, creation and config.yaml edits."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
import yaml

from bot.game import load_pack
from bot.game import discord_setup as ds
from bot.game.pack import GAMES_DIR

# Not the real config.yaml: that holds a live server's IDs once a game is set up.
CONFIG = """\
# Top comment
guild_id: 1000

# About diplomacy
diplo_category_ids:
  - 1001
  - 1002

admins:
  user_ids:
    - 1003

umpire_assist:
  role_id: null  # null = by name

channels:
  world_decs: 1004
  graveyard: 1005
  # Region categories
  region_norway: 1006
  hladir_orders: 1007
"""


@pytest.fixture
def pack():
    return load_pack(GAMES_DIR / "norse")


def role(name, id=1, position=1):
    r = MagicMock(spec=discord.Role, id=id, position=position)
    r.name = name
    r.__ge__ = lambda self, other: self.position >= other.position
    return r


def channel(name, id, kind=discord.TextChannel):
    c = MagicMock(spec=kind, id=id)
    c.name = name
    return c


def fake_guild(roles=(), channels=()):
    ids = iter(range(5000, 6000))
    guild = MagicMock(default_role=role("@everyone", 0), roles=list(roles))
    guild.name = "Test"

    async def create_role(*, name, **_):
        guild.roles.append(role(name, next(ids)))
        return guild.roles[-1]

    def creator(kind):
        async def create(name, **_):
            made.append(channel(name, next(ids), kind))
            return made[-1]

        return AsyncMock(side_effect=create)

    made = list(channels)
    guild.create_role = AsyncMock(side_effect=create_role)
    guild.create_text_channel = creator(discord.TextChannel)
    guild.create_category = creator(discord.CategoryChannel)
    guild.fetch_channels = AsyncMock(side_effect=lambda: list(made))
    me = MagicMock(top_role=role("bot", 9, position=50))
    me.guild_permissions.administrator = True
    guild.fetch_member = AsyncMock(return_value=me)
    return guild


@pytest.fixture
def run(pack, tmp_path):
    """Run setup against a fake server and a scratch config.yaml."""
    path = tmp_path / "config.yaml"
    path.write_text(CONFIG)
    flags = SimpleNamespace(
        gateway_guild_members=False,
        gateway_guild_members_limited=True,
        gateway_message_content=False,
        gateway_message_content_limited=True,
    )

    async def go(guild, apply=True):
        client = MagicMock(application_id=42, login=AsyncMock())
        client.application.flags = flags
        client.fetch_guild = AsyncMock(return_value=guild)
        if isinstance(guild, Exception):
            client.fetch_guild.side_effect = guild
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        with patch.object(ds.discord, "Client", return_value=client):
            await ds.setup(pack, "token", path, apply)

    return SimpleNamespace(go=go, path=path, flags=flags)


def test_every_channel_key_the_bot_reads_is_covered(pack):
    keys = {s.key for s in ds.channel_specs(pack)}
    assert keys >= {"world_decs", "graveyard", "deadlines"}
    assert keys >= {"umpire", "resolution", "dry_run", *pack.regions.values()}
    for faction in pack.factions:
        assert {f"{faction.lower()}_orders", f"{faction.lower()}_team_chat"} <= keys


async def test_apply_fills_every_id_and_keeps_comments(run):
    guild = fake_guild()
    await run.go(guild)
    before, after = yaml.safe_load(CONFIG), yaml.safe_load(run.path.read_text())
    ids = [*after["channels"].values(), *after[ds.DIPLO_KEY]]
    assert all(5000 <= i < 6000 for i in ids)
    assert len(set(ids)) == len(ids)
    assert after["guild_id"] == before["guild_id"]
    assert after["admins"] == before["admins"]
    assert after["umpire_assist"] == before["umpire_assist"]
    comments = [x for x in CONFIG.splitlines() if x.strip().startswith("#")]
    assert all(c in run.path.read_text() for c in comments)
    names = {c.kwargs["name"] for c in guild.create_role.await_args_list}
    assert names >= {"Hladir", "Jarl", "High King", "Marshal", "Lawspeaker", "Umpire"}


async def test_second_run_changes_nothing(run):
    guild = fake_guild()
    await run.go(guild)
    text = run.path.read_text()
    creators = (guild.create_role, guild.create_text_channel, guild.create_category)
    for c in creators:
        c.reset_mock()
    await run.go(guild)
    assert run.path.read_text() == text
    assert not any(c.await_count for c in creators)


async def test_preview_changes_nothing(run, capsys):
    guild = fake_guild()
    await run.go(guild, apply=False)
    assert run.path.read_text() == CONFIG
    guild.create_role.assert_not_awaited()
    guild.create_text_channel.assert_not_awaited()
    assert "#hladir-orders (Hladir only)" in capsys.readouterr().out


def test_existing_things_are_reused(pack):
    config = {"channels": {"graveyard": 7}, ds.DIPLO_KEY: [99, 8]}
    plan = ds.make_plan(
        pack,
        config,
        [role("umpire"), role("Svear", 2)],
        [
            channel("valhalla", 7),  # renamed, found by its configured ID
            channel("world_decs", 6),
            channel("old talks", 8, discord.CategoryChannel),
            channel("norway", 5),  # a text channel can't be a region's category
        ],
    )
    assert plan.channels["graveyard"].id == 7
    assert plan.channels["world_decs"].id == 6
    assert plan.diplo_ids == [8]
    assert "region_norway" in {s.key for s in plan.new_channels}
    new = {s.name for s in plan.new_roles}
    assert "Umpire" not in new and "Svear" not in new and "Daner" in new


def test_permissions(pack):
    everyone, me = role("@everyone", 0), object()
    roles = {s.name: role(s.name, i) for i, s in enumerate(ds.role_specs(pack), 1)}
    specs = {s.key: s for s in ds.channel_specs(pack)}

    def over(key):
        return ds.overwrites(specs[key], everyone, me, roles)

    assert over("world_decs")[everyone].view_channel is True
    assert over("world_decs")[everyone].send_messages is False
    for key, allowed in (("dry_run", "Umpire"), ("svear_orders", "Svear")):
        assert over(key)[everyone].view_channel is False
        assert set(over(key)) == {everyone, me, roles[allowed]}
        assert over(key)[roles[allowed]].send_messages is True
    assert set(over("region_norway")) == {everyone, me}


async def test_problems_stop_apply(run, capsys):
    guild = fake_guild(roles=[role("Hladir", 3, position=60)])
    guild.fetch_member.return_value.guild_permissions.administrator = False
    run.flags.gateway_message_content_limited = False
    with pytest.raises(ds.SetupError):
        await run.go(guild)
    out = capsys.readouterr().out
    assert "Message Content" in out and "Server Members" not in out
    assert "Administrator" in out and "client_id=42" in out
    assert "above: Hladir" in out
    guild.create_role.assert_not_awaited()
    assert run.path.read_text() == CONFIG


async def test_bot_not_in_server_gives_invite_link(run):
    error = discord.NotFound(MagicMock(status=404, reason=""), "Unknown Guild")
    with pytest.raises(ds.SetupError, match="client_id=42"):
        await run.go(error)


async def test_discord_failure_midway_can_be_resumed(run):
    guild = fake_guild()
    create = guild.create_text_channel.side_effect
    error = discord.HTTPException(MagicMock(status=500, reason=""), "down")
    first = await create("world-decs")
    guild.create_text_channel.side_effect = error
    with pytest.raises(ds.SetupError, match="again"):
        await run.go(guild)
    assert run.path.read_text() == CONFIG
    guild.create_text_channel.side_effect = create
    guild.create_role.reset_mock()
    await run.go(guild)
    guild.create_role.assert_not_awaited()
    assert yaml.safe_load(run.path.read_text())["channels"]["world_decs"] == first.id


@pytest.mark.parametrize(
    "text",
    [
        "guild_id: 1\n",
        "channels: {}\ndiplo_category_ids: []\nguild_id: 1\n",
        "channels:\n  a: 5  # keep me\n\n# next\nguild_id: 1\ndiplo_category_ids:\n- 3\n- 4\n",
    ],
)
def test_update_config_shapes(text):
    out = ds.update_config(text, {"a": 10, "ten men_orders": 11}, [12])
    assert yaml.safe_load(out) == {
        "guild_id": 1,
        "channels": {"a": 10, "ten men_orders": 11},
        ds.DIPLO_KEY: [12],
    }
    assert ("# keep me" in out) == ("# keep me" in text)


def test_update_config_refuses_what_it_cannot_edit():
    with pytest.raises(ds.SetupError, match="a: 10"):
        ds.update_config("channels: {a: 5}\n", {"a": 10}, [12])
