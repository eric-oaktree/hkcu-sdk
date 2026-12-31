import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from bot.cogs.umpire import FOOTER_PREFIX, UmpireCog, split_for_discord

GUILD_ID = 1
UMPIRE_CH = 500
BOT_ID = 999
ADMIN_ID = 42


def _role(name="Umpire", role_id=77):
    r = MagicMock()
    r.name = name
    r.id = role_id
    return r


def _bot(settings=None):
    bot = MagicMock()
    bot.config.guild_id = GUILD_ID
    bot.config.admin_user_ids = [ADMIN_ID]
    bot.config.channels = {"umpire": UMPIRE_CH}
    bot.config.umpire_assist = settings or {}
    bot.user.id = BOT_ID
    bot.db = MagicMock()
    return bot


def _message(
    content="@Umpire can I move?", roles=None, channel_id=10, bot_author=False
):
    m = MagicMock()
    m.content = content
    m.role_mentions = roles if roles is not None else [_role()]
    m.author.bot = bot_author
    m.author.id = 123
    m.author.display_name = "Player"
    m.author.display_avatar.url = "https://cdn/avatar.png"
    m.guild.id = GUILD_ID
    m.channel.id = channel_id
    m.channel.name = "oda-orders"
    m.jump_url = f"https://discord.com/channels/{GUILD_ID}/{channel_id}/321"
    m.created_at = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    m.reference = None
    m.attachments = []
    return m


@pytest.fixture
def char_lookup():
    with patch(
        "bot.cogs.umpire.char_queries.get_character",
        AsyncMock(
            return_value={
                "character_name": "Nobu",
                "faction": "Oda",
                "title": "Daimyo",
                "current_location": "Owari",
                "mission": "idle",
            }
        ),
    ) as m:
        yield m


# ---------------------------------------------------------------------------
# Forwarding
# ---------------------------------------------------------------------------


async def test_forwards_umpire_role_ping(char_lookup):
    bot = _bot()
    umpire_channel = MagicMock()
    umpire_channel.send = AsyncMock()
    bot.get_channel.return_value = umpire_channel
    cog = UmpireCog(bot)

    await cog.on_message(_message())

    umpire_channel.send.assert_awaited_once()
    embed = umpire_channel.send.call_args.kwargs["embed"]
    assert embed.description == "@Umpire can I move?"
    assert embed.url.endswith("/10/321")
    assert embed.footer.text.startswith(f"{FOOTER_PREFIX}123")
    assert "Nobu" in embed.fields[0].value


@pytest.mark.parametrize(
    "kwargs",
    [
        {"roles": []},
        {"roles": [_role("Oda")]},
        {"bot_author": True},
        {"channel_id": UMPIRE_CH},
    ],
)
async def test_does_not_forward(kwargs, char_lookup):
    bot = _bot()
    umpire_channel = MagicMock()
    umpire_channel.send = AsyncMock()
    bot.get_channel.return_value = umpire_channel
    await UmpireCog(bot).on_message(_message(**kwargs))
    umpire_channel.send.assert_not_called()


async def test_forward_respects_role_id_setting(char_lookup):
    bot = _bot({"role_id": 555})
    umpire_channel = MagicMock()
    umpire_channel.send = AsyncMock()
    bot.get_channel.return_value = umpire_channel
    cog = UmpireCog(bot)
    await cog.on_message(_message(roles=[_role("Umpire", 77)]))
    umpire_channel.send.assert_not_called()
    await cog.on_message(_message(roles=[_role("Refs", 555)]))
    umpire_channel.send.assert_awaited_once()


async def test_forward_disabled(char_lookup):
    bot = _bot({"forward_enabled": False})
    bot.get_channel.return_value = MagicMock(send=AsyncMock())
    await UmpireCog(bot).on_message(_message())
    bot.get_channel.assert_not_called()


# ---------------------------------------------------------------------------
# ❓ assessment
# ---------------------------------------------------------------------------


def _payload(emoji="❓", user_id=ADMIN_ID, channel_id=UMPIRE_CH, member=None):
    p = MagicMock()
    p.emoji = emoji
    p.user_id = user_id
    p.channel_id = channel_id
    p.message_id = 888
    p.member = member
    return p


def _assess_setup(monkeypatch, settings=None):
    monkeypatch.setenv("DEEPSEEK_TOKEN", "tok")
    bot = _bot(settings)
    channel = MagicMock()
    channel.send = AsyncMock()
    typing_cm = MagicMock()
    typing_cm.__aenter__ = AsyncMock(return_value=None)
    typing_cm.__aexit__ = AsyncMock(return_value=None)
    channel.typing.return_value = typing_cm
    target = MagicMock()
    target.content = "Is this legal?"
    target.author.id = 5
    target.author.display_name = "Umpire Bob"
    target.embeds = []
    target.reply = AsyncMock()
    channel.fetch_message = AsyncMock(return_value=target)
    bot.get_channel.return_value = channel
    cog = UmpireCog(bot)
    cog._agent = MagicMock()
    cog._agent.assess = AsyncMock(return_value="**Assessment:** yes")
    return cog, channel, target


async def test_assess_on_question_reaction(monkeypatch, char_lookup):
    cog, _, target = _assess_setup(monkeypatch)
    with patch("bot.cogs.umpire.gs_queries.get_game_state", AsyncMock(return_value={})):
        await cog.on_raw_reaction_add(_payload())
    cog._agent.assess.assert_awaited_once()
    req = cog._agent.assess.call_args.args[0]
    assert req.question == "Is this legal?"
    reply_text = target.reply.call_args.args[0]
    assert "Umpire Assist" in reply_text and "**Assessment:** yes" in reply_text


async def test_assess_only_once_per_message(monkeypatch, char_lookup):
    cog, _, _ = _assess_setup(monkeypatch)
    with patch("bot.cogs.umpire.gs_queries.get_game_state", AsyncMock(return_value={})):
        await cog.on_raw_reaction_add(_payload())
        await cog.on_raw_reaction_add(_payload())
    assert cog._agent.assess.await_count == 1


async def test_assess_uses_forwarded_embed(monkeypatch, char_lookup):
    cog, _, target = _assess_setup(monkeypatch)
    target.author.id = BOT_ID
    embed = discord.Embed(
        description="@Umpire can I raid?", url="https://x/channels/1/2/3"
    )
    embed.set_author(name="Player")
    embed.set_footer(text=f"{FOOTER_PREFIX}123 · react ❓")
    target.embeds = [embed]
    cog._context_from_jump = AsyncMock(return_value=("oda-orders", ["[A]: hi"], ""))
    with patch("bot.cogs.umpire.gs_queries.get_game_state", AsyncMock(return_value={})):
        await cog.on_raw_reaction_add(_payload())
    req = cog._agent.assess.call_args.args[0]
    assert req.question == "@Umpire can I raid?"
    assert req.origin_channel == "oda-orders"
    char_lookup.assert_awaited_with(cog.bot.db, "123")


@pytest.mark.parametrize(
    "payload",
    [
        _payload(emoji="👍"),
        _payload(channel_id=1234),
        _payload(user_id=BOT_ID),
        _payload(user_id=7, member=MagicMock(roles=[_role("Oda")])),
        _payload(user_id=7, member=None),
    ],
)
async def test_assess_ignored(monkeypatch, payload, char_lookup):
    cog, _, _ = _assess_setup(monkeypatch)
    await cog.on_raw_reaction_add(payload)
    cog._agent.assess.assert_not_called()


async def test_umpire_role_member_can_assess(monkeypatch, char_lookup):
    cog, _, _ = _assess_setup(monkeypatch)
    member = MagicMock(roles=[_role("Umpire")])
    with patch("bot.cogs.umpire.gs_queries.get_game_state", AsyncMock(return_value={})):
        await cog.on_raw_reaction_add(_payload(user_id=7, member=member))
    cog._agent.assess.assert_awaited_once()


async def test_assess_without_token_replies_not_configured(monkeypatch, char_lookup):
    cog, _, target = _assess_setup(monkeypatch)
    cog.client.api_key = ""
    await cog.on_raw_reaction_add(_payload())
    assert "not configured" in target.reply.call_args.args[0]
    cog._agent.assess.assert_not_called()


async def test_assess_failure_reports_and_allows_retry(monkeypatch, char_lookup):
    cog, _, target = _assess_setup(monkeypatch)
    cog._agent.assess.side_effect = RuntimeError("boom")
    with patch("bot.cogs.umpire.gs_queries.get_game_state", AsyncMock(return_value={})):
        await cog.on_raw_reaction_add(_payload())
    assert "boom" in target.reply.call_args.args[0]
    assert 888 not in cog._assessed


def test_split_for_discord():
    text = "\n".join("x" * 100 for _ in range(50))
    chunks = split_for_discord(text)
    assert all(len(c) <= 2000 for c in chunks)
    assert "".join(chunks).count("x") == 5000


# ---------------------------------------------------------------------------
# Channel search tool backend
# ---------------------------------------------------------------------------


def _hist_msg(content, day, embed_desc=None):
    m = MagicMock()
    m.content = content
    m.embeds = []
    if embed_desc:
        e = MagicMock()
        e.title, e.description, e.fields = "", embed_desc, []
        m.embeds = [e]
    m.created_at = datetime.datetime(2026, 1, day, tzinfo=datetime.timezone.utc)
    return m


def _history_channel(messages):
    ch = MagicMock()

    def history(limit=None, oldest_first=False):
        async def gen():
            for m in messages:
                yield m

        return gen()

    ch.history = history
    return ch


async def test_search_channels_filters_keywords_and_embeds():
    bot = _bot()
    bot.config.channels.update({"world_decs": 1001, "graveyard": 1002})
    chans = {
        1001: _history_channel(
            [
                _hist_msg("Oda declares war on Imagawa", 5),
                _hist_msg("", 3, embed_desc="Peace between Takeda and Oda"),
                _hist_msg("Unrelated", 2),
            ]
        ),
        1002: _history_channel([_hist_msg("Oda Nobuhide has died", 4)]),
    }
    bot.get_channel.side_effect = lambda cid: chans.get(cid)
    cog = UmpireCog(bot)
    out = await cog.search_channels("both", ["oda"], 10)
    assert "declares war" in out and "Peace between" in out and "has died" in out
    assert "Unrelated" not in out
    # newest first across channels
    assert out.index("declares war") < out.index("has died") < out.index("Peace")
    out = await cog.search_channels("graveyard", ["oda", "died"], 1)
    assert "has died" in out and "[graveyard" in out
    assert await cog.search_channels("graveyard", ["zzz"], 5) == "No matching messages."


async def test_search_channels_missing_channel():
    bot = _bot()
    bot.get_channel.return_value = None
    out = await UmpireCog(bot).search_channels("world_decs", [], 5)
    assert "channel not found" in out
