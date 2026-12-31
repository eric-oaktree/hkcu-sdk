from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------


def make_bot():
    bot = MagicMock()
    bot.config.admin_user_ids = [111111111111111111]
    bot.db = MagicMock()
    bot.webhooks = AsyncMock()
    return bot


def make_interaction(user_id: int = 123456789, bot=None):
    interaction = AsyncMock()
    interaction.user.id = user_id
    interaction.user.name = "TestUser"
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.client = bot or make_bot()
    return interaction


# Common character rows used in tests — snake_case keys as returned by DB queries
INVOKER_CHARACTER = {
    "discord_id": "123456789",
    "character_name": "Nobunaga",
    "faction": "Oda",
    "title": "Daimyo",
    "mission": "",
    "status": "active",
}

TARGET_CHARACTER = {
    "discord_id": "999",
    "character_name": "Hideyoshi",
    "faction": "Oda",
    "title": "Retainer",
    "mission": "",
    "current_location": "Osaka",
}


# ---------------------------------------------------------------------------
# move set_for tests
# ---------------------------------------------------------------------------


async def test_move_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()
    cog._canonical_province_name = AsyncMock(return_value="Kyoto")

    await cog.move.callback(
        cog, interaction, province="Kyoto", target_player=None, set_for="999"
    )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "move",
        "Kyoto",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# move follow-player tests
# ---------------------------------------------------------------------------


async def test_move_follow_player_stores_follow_meta():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    invoker_char = {
        "discord_id": "123456789",
        "character_name": "Nobunaga",
        "faction": "Oda",
        "current_location": "Kyoto",
    }
    cog._resolve_target = AsyncMock(return_value=invoker_char)
    cog._canonical_province_name = AsyncMock(return_value=None)
    cog._set_character_mission = AsyncMock()

    target_char = {
        "discord_id": "999",
        "character_name": "Hideyoshi",
        "faction": "Oda",
        "current_location": "Osaka",
    }

    with patch(
        "bot.services.queries.characters.get_all_characters",
        AsyncMock(return_value=[target_char]),
    ):
        await cog.move.callback(
            cog, interaction, province=None, target_player="999", set_for=None
        )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "move",
        "",
        order_meta="follow:999",
        submitted_by="123456789",
        character=invoker_char,
    )


async def test_move_requires_province_or_player():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(
        return_value={
            "discord_id": "123456789",
            "character_name": "Nobunaga",
            "faction": "Oda",
        }
    )
    cog._set_character_mission = AsyncMock()

    await cog.move.callback(
        cog, interaction, province=None, target_player=None, set_for=None
    )

    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "province" in msg.lower() or "player" in msg.lower()
    cog._set_character_mission.assert_not_called()


# ---------------------------------------------------------------------------
# establish-relations set_for tests
# ---------------------------------------------------------------------------


async def test_establish_relations_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Shimazu", "capital": "Kyushu"}),
    ):
        await cog.establish_relations.callback(
            cog, interaction, target_clan="Shimazu", set_for="999"
        )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "establish_relations",
        "Osaka",
        order_meta="Shimazu",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


async def test_establish_relations_set_for_uses_target_id_in_conflict_check():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._check_faction_conflict = AsyncMock(return_value=False)
    cog._set_character_mission = AsyncMock()

    with patch(
        "bot.services.queries.clans.get_clan",
        new=AsyncMock(return_value={"clan_name": "Shimazu", "capital": "Kyushu"}),
    ):
        await cog.establish_relations.callback(
            cog, interaction, target_clan="Shimazu", set_for="999"
        )

    # exclude_discord_id should be target's id, not invoker's
    cog._check_faction_conflict.assert_awaited_once_with(
        TARGET_CHARACTER.get("faction", ""),
        "establish_relations",
        "Kyushu",
        "999",
    )


# ---------------------------------------------------------------------------
# slander-opponent set_for tests
# ---------------------------------------------------------------------------


async def test_slander_opponent_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.slander_opponent.callback(
        cog, interaction, target="EnemyChar", set_for="999"
    )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "slander_opponent",
        "Osaka",
        order_meta="EnemyChar",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# bestow-praises set_for tests
# ---------------------------------------------------------------------------


async def test_bestow_praises_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.bestow_praises.callback(
        cog, interaction, target="AllyChar", set_for="999"
    )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "bestow_praises",
        "Osaka",
        order_meta="AllyChar",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# promote-self set_for tests
# ---------------------------------------------------------------------------


async def test_promote_self_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.promote_self.callback(cog, interaction, set_for="999")

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "praise_self",
        "Osaka",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# claim-daimyo set_for tests
# ---------------------------------------------------------------------------


async def test_claim_daimyo_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    # Target is a Retainer (not Daimyo), so can claim
    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._get_own_capital = AsyncMock(return_value="Kyoto")
    cog._set_character_mission = AsyncMock()

    await cog.claim_daimyo.callback(cog, interaction, set_for="999")

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "claim_daimyo",
        "Kyoto",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# claim-shogunate set_for tests
# ---------------------------------------------------------------------------


async def test_claim_shogunate_set_for_sets_mission_for_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    # Target must be a Daimyo for claim-shogunate
    daimyo_target = {**TARGET_CHARACTER, "title": "Daimyo"}
    cog._resolve_target = AsyncMock(return_value=daimyo_target)
    cog._get_own_capital = AsyncMock(return_value="Kyoto")
    cog._set_character_mission = AsyncMock()

    await cog.claim_shogunate.callback(cog, interaction, set_for="999")

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "claim_shogunate",
        "Kyoto",
        submitted_by="123456789",
        character=daimyo_target,
    )


async def test_claim_shogunate_set_for_rejects_non_daimyo_target():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    non_daimyo_target = {
        "discord_id": "999",
        "character_name": "Hideyoshi",
        "faction": "Oda",
        "title": "Retainer",
        "mission": "",
        "status": "active",
    }
    cog._resolve_target = AsyncMock(return_value=non_daimyo_target)

    await cog.claim_shogunate.callback(cog, interaction, set_for="999")

    interaction.followup.send.assert_called_once()
    call_args = interaction.followup.send.call_args
    assert "Daimyo" in call_args.args[0]
    assert call_args.kwargs.get("ephemeral") is True


# ---------------------------------------------------------------------------
# infiltrate-province tests
# ---------------------------------------------------------------------------


async def test_infiltrate_province_sets_mission():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.infiltrate_province.callback(
        cog, interaction, province="Kyoto", set_for=None
    )

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "infiltrate_province",
        "Kyoto",
        order_meta="",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    interaction.followup.send.assert_awaited_once_with(
        "Action set: **Infiltrate Province** in **Kyoto**.", ephemeral=True
    )


async def test_infiltrate_province_not_on_roster():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)
    cog._set_character_mission = AsyncMock()

    await cog.infiltrate_province.callback(
        cog, interaction, province="Kyoto", set_for=None
    )

    cog._set_character_mission.assert_not_awaited()
    interaction.followup.send.assert_awaited_once_with(
        "You are not on the roster.", ephemeral=True
    )


async def test_infiltrate_province_set_for_delegates():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()

    await cog.infiltrate_province.callback(
        cog, interaction, province="Osaka", set_for="999"
    )

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "infiltrate_province",
        "Osaka",
        order_meta="",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )


# ---------------------------------------------------------------------------
# counterspy tests
# ---------------------------------------------------------------------------


async def test_counterspy_sets_mission():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=INVOKER_CHARACTER)
    cog._set_character_mission = AsyncMock()
    cog._get_own_capital = AsyncMock(return_value="Owari")

    await cog.counterspy.callback(cog, interaction, set_for=None)

    cog._set_character_mission.assert_awaited_once_with(
        "123456789",
        "counterspy",
        "Owari",
        submitted_by="123456789",
        character=INVOKER_CHARACTER,
    )
    interaction.followup.send.assert_awaited_once_with(
        "Action set: **Counterspy**.", ephemeral=True
    )


async def test_counterspy_not_on_roster():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=None)
    cog._set_character_mission = AsyncMock()

    await cog.counterspy.callback(cog, interaction, set_for=None)

    cog._set_character_mission.assert_not_awaited()
    interaction.followup.send.assert_awaited_once_with(
        "You are not on the roster.", ephemeral=True
    )


async def test_counterspy_set_for_delegates():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = make_bot()
    cog = SocialOrdersCog(bot)
    interaction = make_interaction(user_id=123456789, bot=bot)

    cog._resolve_target = AsyncMock(return_value=TARGET_CHARACTER)
    cog._set_character_mission = AsyncMock()
    cog._get_own_capital = AsyncMock(return_value="Owari")

    await cog.counterspy.callback(cog, interaction, set_for="999")

    cog._set_character_mission.assert_awaited_once_with(
        "999",
        "counterspy",
        "Owari",
        submitted_by="123456789",
        character=TARGET_CHARACTER,
    )
