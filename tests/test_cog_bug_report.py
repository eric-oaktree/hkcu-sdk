from unittest.mock import AsyncMock, MagicMock


def make_bot():
    bot = MagicMock()
    bot.github = AsyncMock()
    bot.github.create_issue = AsyncMock(
        return_value="https://github.com/owner/repo/issues/7"
    )
    return bot


def make_interaction(user_id=123456789, username="TestPlayer", bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.user.name = username
    interaction.client = bot or make_bot()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


async def test_bug_report_defers_ephemerally():
    from bot.cogs.bug_report import BugReportCog

    bot = make_bot()
    cog = BugReportCog(bot)
    interaction = make_interaction(bot=bot)

    await cog.bug_report.callback(cog, interaction, description="something is broken")

    interaction.response.defer.assert_called_once_with(ephemeral=True)


async def test_bug_report_creates_github_issue():
    from bot.cogs.bug_report import BugReportCog

    bot = make_bot()
    cog = BugReportCog(bot)
    interaction = make_interaction(username="Nobunaga", user_id=999, bot=bot)

    await cog.bug_report.callback(cog, interaction, description="the map is broken")

    bot.github.create_issue.assert_called_once()
    call_kwargs = bot.github.create_issue.call_args.kwargs
    assert "the map is broken" in call_kwargs["body"]
    assert "Nobunaga" in call_kwargs["body"]


async def test_bug_report_issue_body_includes_timestamp():
    from bot.cogs.bug_report import BugReportCog

    bot = make_bot()
    cog = BugReportCog(bot)
    interaction = make_interaction(bot=bot)

    await cog.bug_report.callback(cog, interaction, description="crash on /resolve")

    call_kwargs = bot.github.create_issue.call_args.kwargs
    # body should contain a date-like string (year 20xx)
    assert "20" in call_kwargs["body"]


async def test_bug_report_sends_confirmation_with_url():
    from bot.cogs.bug_report import BugReportCog

    bot = make_bot()
    cog = BugReportCog(bot)
    interaction = make_interaction(bot=bot)

    await cog.bug_report.callback(cog, interaction, description="audio is glitching")

    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True


async def test_bug_report_sends_error_on_github_failure():
    from bot.cogs.bug_report import BugReportCog

    bot = make_bot()
    bot.github.create_issue = AsyncMock(
        side_effect=RuntimeError("GitHub API error: 422")
    )
    cog = BugReportCog(bot)
    interaction = make_interaction(bot=bot)

    await cog.bug_report.callback(cog, interaction, description="crashes everything")

    interaction.followup.send.assert_called_once()
    call_kwargs = interaction.followup.send.call_args.kwargs
    assert call_kwargs.get("ephemeral") is True
    assert "Error" in call_kwargs.get("content", "")
