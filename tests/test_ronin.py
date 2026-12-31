import pytest
from unittest.mock import AsyncMock, MagicMock
from tests.conftest import make_mock_db


@pytest.mark.asyncio
async def test_slander_does_not_move_character():
    """The slander command should set location=current_location, not capital."""
    mock_db, mock_conn = make_mock_db(
        fetchrow={
            "discord_id": "1",
            "faction": "Oda",
            "title": "Samurai",
            "status": "active",
            "current_location": "Osaka",
            "character_name": "Test",
            "mission": "",
            "location": "",
            "used_rally_peasants": False,
        }
    )
    bot = MagicMock()
    bot.db = mock_db
    bot.config = MagicMock()
    bot.config.admin_user_ids = []
    bot.game_locked = False

    interaction = MagicMock()
    interaction.user.id = 1
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    captured_location = {}

    async def fake_set_mission(discord_id, mission, location, order_meta="", **kwargs):
        captured_location["location"] = location

    from bot.cogs.social_orders import SocialOrdersCog

    cog = SocialOrdersCog(bot)
    cog._set_character_mission = fake_set_mission

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.characters.get_all_characters",
        new_callable=AsyncMock,
        return_value=[
            {
                "discord_id": "1",
                "faction": "Oda",
                "title": "Samurai",
                "status": "active",
                "current_location": "Osaka",
                "character_name": "Test",
            }
        ],
    ):
        await cog.slander_opponent.callback(cog, interaction, target="EnemyChar")
    # The command must set location = current_location ("Osaka"), not capital
    assert captured_location.get("location") == "Osaka"


@pytest.mark.asyncio
async def test_infiltrate_no_sabotage_skips_drain():
    mock_db, _ = make_mock_db()
    char = {
        "discord_id": "10",
        "character_name": "Spy",
        "faction": "Oda",
        "location": "Edo",
        "current_location": "Edo",
        "mission": "infiltrate_province",
        "order_meta": "no_sabotage",  # sabotage_flag=False
        "status": "active",
        "authority": 5,
    }
    province = {
        "province_name": "Edo",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "tax_stockpile_current": 10,
        "tax_stockpile_cap": 20,
        "tax_regen_per_turn": 2,
        "manpower_stockpile_current": 8,
        "manpower_stockpile_cap": 10,
        "manpower_regen_per_turn": 1,
        "unit_produced_type": "spear_levies",
        "building_slot_1": "",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = MagicMock()
    state.provinces = [province]
    state.roster = [char]
    state.clans = []
    state.knowledge = []
    state.buildings = []
    state.armies = []
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()
    cog._counterspy_checked_spy_ids = set()
    cog._counterspy_caught_spy_ids = set()
    from bot.cogs._resolvers_social import resolve_infiltrate_province

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.provinces.update_provinces_bulk", new_callable=AsyncMock
    ) as mock_prov:
        await resolve_infiltrate_province(cog, [char], state)
        # With no_sabotage, province stockpile update should NOT be called
        mock_prov.assert_not_called()


@pytest.mark.asyncio
async def test_track_down_posts_target_info():
    mock_db, _ = make_mock_db()
    tracker = {
        "discord_id": "20",
        "character_name": "Tracker",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "track_down",
        "order_meta": "TargetChar",
        "status": "active",
    }
    target = {
        "discord_id": "21",
        "character_name": "TargetChar",
        "faction": "Tokugawa",
        "current_location": "Edo",
        "location": "Osaka",
        "mission": "move",
        "order_meta": "",
        "status": "active",
    }
    state = MagicMock()
    state.roster = [tracker, target]
    state.clans = []
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    from bot.cogs._resolvers_social import resolve_track_down

    await resolve_track_down(cog, [tracker], state)
    cog._post_to_channel.assert_called()
    call_args_text = str(cog._post_to_channel.call_args_list)
    assert "TargetChar" in call_args_text
    assert "Edo" in call_args_text  # last known location


@pytest.mark.asyncio
async def test_track_down_resolves_target_by_discord_id():
    """The command stores the autocomplete value (discord_id), not the name."""
    mock_db, _ = make_mock_db()
    tracker = {
        "discord_id": "20",
        "character_name": "Tracker",
        "faction": "Oda",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "track_down",
        "order_meta": "21",
        "status": "active",
    }
    target = {
        "discord_id": "21",
        "character_name": "TargetChar",
        "faction": "Tokugawa",
        "current_location": "Edo",
        "location": "Osaka",
        "mission": "move",
        "order_meta": "",
        "status": "active",
    }
    state = MagicMock()
    state.roster = [tracker, target]
    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    from bot.cogs._resolvers_social import resolve_track_down

    await resolve_track_down(cog, [tracker], state)
    text = str(cog._post_to_channel.call_args_list)
    assert "no such character" not in text
    assert "TargetChar" in text
    assert "Edo" in text and "Osaka" in text


@pytest.mark.asyncio
async def test_rally_peasants_blocked_for_non_ronin():
    mock_db, mock_conn = make_mock_db(
        fetchrow={
            "discord_id": "30",
            "faction": "Oda",
            "title": "Samurai",
            "status": "active",
            "current_location": "Kyoto",
            "character_name": "Not Ronin",
            "mission": "",
            "location": "",
            "used_rally_peasants": False,
        }
    )
    bot = MagicMock()
    bot.db = mock_db
    bot.config = MagicMock()
    bot.config.admin_user_ids = []
    bot.game_locked = False

    interaction = MagicMock()
    interaction.user.id = 30
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    from bot.cogs.social_orders import SocialOrdersCog

    cog = SocialOrdersCog(bot)
    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value={
            "discord_id": "30",
            "faction": "Oda",
            "title": "Samurai",
            "status": "active",
            "current_location": "Kyoto",
            "character_name": "Not Ronin",
            "used_rally_peasants": False,
        },
    ):
        await cog.rally_peasants.callback(cog, interaction, clan_name="NewClan")
    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "ronin" in msg.lower()


@pytest.mark.asyncio
async def test_rally_peasants_blocked_if_already_used():
    """Command rejects a ronin who has already used rally_peasants this game."""
    mock_db, mock_conn = make_mock_db(
        fetchrow={
            "discord_id": "31",
            "faction": None,
            "title": "Ronin",
            "status": "active",
            "current_location": "Kyoto",
            "character_name": "Used Up",
            "mission": "",
            "location": "",
            "used_rally_peasants": True,
        }
    )
    bot = MagicMock()
    bot.db = mock_db
    bot.config = MagicMock()
    bot.config.admin_user_ids = []
    bot.game_locked = False

    interaction = MagicMock()
    interaction.user.id = 31
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    from bot.cogs.social_orders import SocialOrdersCog

    cog = SocialOrdersCog(bot)
    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.characters.get_character",
        new_callable=AsyncMock,
        return_value={
            "discord_id": "31",
            "faction": None,
            "title": "Ronin",
            "status": "active",
            "current_location": "Kyoto",
            "character_name": "Used Up",
            "used_rally_peasants": True,
        },
    ):
        await cog.rally_peasants.callback(cog, interaction, clan_name="AnotherClan")
    interaction.followup.send.assert_called_once()
    msg = interaction.followup.send.call_args[0][0]
    assert "rally peasants" in msg.lower() or "already" in msg.lower()


@pytest.mark.asyncio
async def test_rally_peasants_resolver_skips_if_already_used():
    """Resolver skips rally_peasants if used_rally_peasants is already True."""
    mock_db, mock_conn = make_mock_db()

    char = {
        "discord_id": "41",
        "character_name": "TwiceRonin",
        "faction": None,
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "rally_peasants",
        "order_meta": "SecondClan",
        "status": "active",
        "authority": 10,
        "used_rally_peasants": True,
    }
    province = {
        "province_name": "Kyoto",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 5,
        "authority": 3,
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    state.clans = [{"clan_name": "Tokugawa", "capital": "Edo", "authority": 8}]
    state.armies = []
    state.knowledge = []
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock(return_value=MagicMock(id=9999))
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=8888))
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = [guild]
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ):
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update:
            with __import__("unittest.mock", fromlist=["patch"]).patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            ):
                with __import__("unittest.mock", fromlist=["patch"]).patch(
                    "bot.services.queries.armies.create_army", new_callable=AsyncMock
                ):
                    from bot.cogs._resolvers_social import resolve_rally_peasants

                    await resolve_rally_peasants(cog, [char], state)
                    # No clan should have been added to state
                    assert not any(
                        c.get("clan_name") == "SecondClan" for c in state.clans
                    ), "Resolver must not create clan for used_rally_peasants=True"
                    # No Daimyo assignment should have been made
                    for call in mock_char_update.call_args_list:
                        assert "SecondClan" not in str(
                            call
                        ), "Resolver must not assign faction for used_rally_peasants=True"


@pytest.mark.asyncio
async def test_rally_peasants_creates_clan_row():
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=None)

    char = {
        "discord_id": "40",
        "character_name": "Ronin",
        "faction": None,
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "rally_peasants",
        "order_meta": "NewClan",
        "status": "active",
        "authority": 10,
        "used_rally_peasants": False,
    }
    province = {
        "province_name": "Kyoto",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 5,
        "authority": 3,
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    # Pariah clan (reputation_score -70) → threshold 1, so one attempt triggers rebellion
    state.clans = [
        {
            "clan_name": "Tokugawa",
            "capital": "Edo",
            "authority": 8,
            "reputation_score": -70,
        }
    ]
    state.armies = []
    state.knowledge = []
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock(return_value=MagicMock(id=9999))
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=8888))
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = [guild]
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ):
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update:
            with __import__("unittest.mock", fromlist=["patch"]).patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            ):
                with __import__("unittest.mock", fromlist=["patch"]).patch(
                    "bot.services.queries.armies.create_army", new_callable=AsyncMock
                ):
                    from bot.cogs._resolvers_social import resolve_rally_peasants

                    await resolve_rally_peasants(cog, [char], state)
                    # Character should be assigned to new faction as Daimyo
                    update_calls = mock_char_update.call_args_list
                    found = any(
                        "NewClan" in str(call) or "Daimyo" in str(call)
                        for call in update_calls
                    )
                    assert found, f"Expected faction/Daimyo update; got {update_calls}"


@pytest.mark.asyncio
async def test_rally_peasants_blocked_by_court():
    """Court building in the province blocks rally_peasants — no clan is created."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=None)

    char = {
        "discord_id": "60",
        "character_name": "Ronin",
        "faction": None,
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "rally_peasants",
        "order_meta": "NewClan",
        "status": "active",
        "authority": 10,
        "used_rally_peasants": False,
    }
    province = {
        "province_name": "Kyoto",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 5,
        "building_slot_1": "Court",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    state.clans = [
        {
            "clan_name": "Tokugawa",
            "capital": "Edo",
            "authority": 3,
            "reputation_score": -70,  # pariah → threshold 1
        }
    ]
    state.armies = []
    state.knowledge = []
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = []
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ):
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update:
            with __import__("unittest.mock", fromlist=["patch"]).patch(
                "bot.services.queries.armies.create_army", new_callable=AsyncMock
            ):
                from bot.cogs._resolvers_social import resolve_rally_peasants

                await resolve_rally_peasants(cog, [char], state)

                # No clan should have been created
                assert not any(
                    c.get("clan_name") == "NewClan" for c in state.clans
                ), "Court should block clan creation"

                # Character should NOT have been assigned as Daimyo of new clan
                for call in mock_char_update.call_args_list:
                    assert "NewClan" not in str(
                        call
                    ), "Court should block Daimyo assignment"

                # A blocking message must have been posted
                post_args = str(cog._post_to_channel.call_args_list)
                assert (
                    "Court" in post_args or "court" in post_args.lower()
                ), "Expected a Court-blocked message to be posted"


@pytest.mark.asyncio
async def test_rally_peasants_province_owner_set_but_controlled_by_unchanged():
    """Rebellion sets province_owner to new clan but leaves controlled_by alone."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=None)

    char = {
        "discord_id": "70",
        "character_name": "Ronin",
        "faction": None,
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "rally_peasants",
        "order_meta": "RebelClan",
        "status": "active",
        "authority": 10,
        "used_rally_peasants": False,
    }
    province = {
        "province_name": "Kyoto",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 4,
        "unit_produced_type": "spear_levies",
        "building_slot_1": "",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    state.clans = [{"clan_name": "Tokugawa", "capital": "Edo", "reputation_score": -70}]
    state.armies = []
    state.knowledge = []
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock(return_value=MagicMock(id=9999))
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=8888))
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = [guild]
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    prov_update_calls = []

    async def fake_update_province(db, province_name, **kwargs):
        prov_update_calls.append(kwargs)

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ):
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ):
            with __import__("unittest.mock", fromlist=["patch"]).patch(
                "bot.services.queries.provinces.update_province",
                side_effect=fake_update_province,
            ):
                with __import__("unittest.mock", fromlist=["patch"]).patch(
                    "bot.services.queries.armies.create_army", new_callable=AsyncMock
                ):
                    from bot.cogs._resolvers_social import resolve_rally_peasants

                    await resolve_rally_peasants(cog, [char], state)

    # province_owner must be set to the new clan
    assert any(
        c.get("province_owner") == "RebelClan" for c in prov_update_calls
    ), f"Expected province_owner=RebelClan in update calls; got {prov_update_calls}"

    # controlled_by must NOT be set in any update call
    assert not any(
        "controlled_by" in c for c in prov_update_calls
    ), f"controlled_by should not be set during rebellion; got {prov_update_calls}"


@pytest.mark.asyncio
async def test_rally_peasants_army_uses_province_levy_type_and_3x_stockpile():
    """Rebel army uses province unit_produced_type at 3× the manpower stockpile."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=None)

    char = {
        "discord_id": "71",
        "character_name": "Ronin",
        "faction": None,
        "location": "Osaka",
        "current_location": "Osaka",
        "mission": "rally_peasants",
        "order_meta": "ArcherClan",
        "status": "active",
        "authority": 10,
        "used_rally_peasants": False,
    }
    province = {
        "province_name": "Osaka",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 5,
        "unit_produced_type": "archer_levies",
        "building_slot_1": "",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    state.clans = [{"clan_name": "Tokugawa", "capital": "Edo", "reputation_score": -70}]
    state.armies = []
    state.knowledge = []
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock(return_value=MagicMock(id=9999))
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=8888))
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = [guild]
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    army_create_calls = []

    async def fake_create_army(db, army_data):
        army_create_calls.append(army_data)

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ):
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ):
            with __import__("unittest.mock", fromlist=["patch"]).patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            ):
                with __import__("unittest.mock", fromlist=["patch"]).patch(
                    "bot.services.queries.armies.create_army",
                    side_effect=fake_create_army,
                ):
                    from bot.cogs._resolvers_social import resolve_rally_peasants

                    await resolve_rally_peasants(cog, [char], state)

    assert army_create_calls, "Expected create_army to be called"
    army = army_create_calls[0]
    assert (
        army["archer_levies"] == 15
    ), f"Expected 15 archer_levies (3×5); got {army.get('archer_levies')}"
    assert (
        army["spear_levies"] == 5
    ), f"Expected only the base 5 spear_levies alongside archers; got {army.get('spear_levies')}"


@pytest.mark.asyncio
async def test_rally_peasants_world_dec_omits_levy_count():
    """World decs announcement must not reveal how many levies were raised."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=None)

    char = {
        "discord_id": "72",
        "character_name": "Ronin",
        "faction": None,
        "location": "Edo",
        "current_location": "Edo",
        "mission": "rally_peasants",
        "order_meta": "SecretClan",
        "status": "active",
        "authority": 10,
        "used_rally_peasants": False,
    }
    province = {
        "province_name": "Edo",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 7,
        "unit_produced_type": "spear_levies",
        "building_slot_1": "",
        "building_slot_2": "",
        "building_slot_3": "",
        "building_slot_4": "",
        "building_slot_5": "",
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    state.clans = [{"clan_name": "Tokugawa", "capital": "Edo", "reputation_score": -70}]
    state.armies = []
    state.knowledge = []
    world_decs_ch = MagicMock()
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock(return_value=MagicMock(id=9999))
    guild.create_text_channel = AsyncMock(return_value=MagicMock(id=8888))
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = [guild]
    cog._get_named_channel.return_value = world_decs_ch
    posted_msgs = []
    cog._post_to_channel = AsyncMock(
        side_effect=lambda ch, msg: posted_msgs.append((ch, msg))
    )
    cog._append_mission_log = AsyncMock()
    cog._append_character_log = AsyncMock()

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ):
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ):
            with __import__("unittest.mock", fromlist=["patch"]).patch(
                "bot.services.queries.provinces.update_province", new_callable=AsyncMock
            ):
                with __import__("unittest.mock", fromlist=["patch"]).patch(
                    "bot.services.queries.armies.create_army", new_callable=AsyncMock
                ):
                    from bot.cogs._resolvers_social import resolve_rally_peasants

                    await resolve_rally_peasants(cog, [char], state)

    world_dec_msgs = [msg for ch, msg in posted_msgs if ch is world_decs_ch]
    founding_msgs = [m for m in world_dec_msgs if "SecretClan" in m]
    assert founding_msgs, "Expected a founding announcement in world_decs"
    for msg in founding_msgs:
        assert (
            "21" not in msg and "levies" not in msg.lower()
        ), f"World dec should not reveal levy count; got: {msg}"


@pytest.mark.asyncio
async def test_faction_elimination_marks_clan_eliminated():
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()

    state = MagicMock()
    state.clans = [
        {
            "clan_name": "Doomed",
            "eliminated": False,
            "discord_role_id": None,
            "orders_channel_id": None,
            "team_chat_channel_id": None,
        },
    ]
    state.armies = []  # no armies
    state.provinces = []  # no controlled provinces
    state.roster = [
        {
            "discord_id": "50",
            "faction": "Doomed",
            "status": "active",
            "character_name": "Loser",
        },
    ]

    cog = MagicMock()
    cog.bot.db = mock_db
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.get_role.return_value = None
    cog.bot.guilds = [guild]

    with __import__("unittest.mock", fromlist=["patch"]).patch(
        "bot.services.queries.clans.update_clan", new_callable=AsyncMock
    ) as mock_clan_update:
        with __import__("unittest.mock", fromlist=["patch"]).patch(
            "bot.services.queries.characters.update_character", new_callable=AsyncMock
        ) as mock_char_update:
            from bot.cogs.resolvers import _check_faction_elimination

            await _check_faction_elimination(cog, state)
            mock_clan_update.assert_called_once()
            args = mock_clan_update.call_args
            assert args[1].get("eliminated") is True or "eliminated" in str(args)


def _rally_threshold_setup(*, status="active", existing_clans=()):
    """Ronin at threshold-1 rally against a pariah clan (threshold 1)."""
    mock_db, mock_conn = make_mock_db()
    mock_conn.execute = AsyncMock()
    mock_conn.fetchrow = AsyncMock(return_value=None)
    char = {
        "discord_id": "50",
        "character_name": "Ronin",
        "faction": None,
        "location": "Kyoto",
        "current_location": "Kyoto",
        "mission": "rally_peasants",
        "order_meta": "NewClan",
        "status": status,
        "authority": 10,
        "used_rally_peasants": False,
    }
    province = {
        "province_name": "Kyoto",
        "province_owner": "Tokugawa",
        "controlled_by": "Tokugawa",
        "manpower_stockpile_current": 0,
    }
    state = MagicMock()
    state.roster = [char]
    state.provinces = [province]
    state.clans = [
        {"clan_name": "Tokugawa", "capital": "Edo", "reputation_score": -70},
        *existing_clans,
    ]
    state.armies = []
    state.knowledge = []
    role = MagicMock(id=9999)
    guild = MagicMock()
    guild.roles = []
    guild.text_channels = []
    guild.create_role = AsyncMock(return_value=role)
    guild.create_text_channel = AsyncMock(
        side_effect=[MagicMock(id=8881), MagicMock(id=8882)]
    )
    cog = MagicMock()
    cog.bot.db = mock_db
    cog.bot.guilds = [guild]
    cog.bot.config.channels = {}
    cog._counterspy_caught_spy_ids = set()
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    return cog, state, char, mock_conn, guild, role


async def _run_rally(cog, state, char):
    from unittest.mock import patch
    from bot.cogs._resolvers_social import resolve_rally_peasants

    with (
        patch("bot.services.queries.characters.update_character", AsyncMock()),
        patch("bot.services.queries.provinces.update_province", AsyncMock()),
        patch("bot.services.queries.armies.create_army", AsyncMock()),
        patch(
            "bot.cogs.letters._get_or_create_personal_thread",
            AsyncMock(return_value=MagicMock(send=AsyncMock())),
        ),
    ):
        return await resolve_rally_peasants(cog, [char], state)


@pytest.mark.asyncio
async def test_rally_peasants_inserts_into_clan_knowledge():
    """Regression: the knowledge row must go to clan_knowledge (table 'knowledge' doesn't exist)."""
    cog, state, char, mock_conn, _, _ = _rally_threshold_setup()
    await _run_rally(cog, state, char)
    sqls = [str(c.args[0]) for c in mock_conn.execute.call_args_list]
    assert any("INSERT INTO clan_knowledge" in s for s in sqls)
    assert not any("INTO knowledge " in s for s in sqls)
    k = next(k for k in state.knowledge if k["clan"] == "NewClan")
    assert k["warfare"] == 0 and k["learning"] == 0


@pytest.mark.asyncio
async def test_rally_peasants_channels_visible_to_clan_role_and_registered():
    cog, state, char, _, guild, role = _rally_threshold_setup()
    await _run_rally(cog, state, char)
    for call in guild.create_text_channel.call_args_list:
        overwrites = call.kwargs["overwrites"]
        assert overwrites[role].view_channel is True
        assert overwrites[guild.me].view_channel is True
        assert overwrites[guild.default_role].view_channel is False
    assert cog.bot.config.channels["newclan_orders"] == 8881
    assert cog.bot.config.channels["newclan_team_chat"] == 8882
    new_row = next(c for c in state.clans if c["clan_name"] == "NewClan")
    assert new_row["discord_role_id"] == 9999


@pytest.mark.asyncio
async def test_rally_peasants_skips_ronin_captured_by_counterspy_this_turn():
    cog, state, char, mock_conn, guild, _ = _rally_threshold_setup(status="captured")
    cog._counterspy_caught_spy_ids = {"50"}
    updates, _ = await _run_rally(cog, state, char)
    guild.create_role.assert_not_called()
    mock_conn.execute.assert_not_called()  # no progress re-created
    assert updates == [("50", {"location": "", "mission": "", "order_meta": ""})]


@pytest.mark.asyncio
async def test_rally_peasants_same_turn_name_collision_does_not_found_clan():
    cog, state, char, mock_conn, guild, _ = _rally_threshold_setup(
        existing_clans=({"clan_name": "newclan", "capital": "Osaka"},)
    )
    await _run_rally(cog, state, char)
    guild.create_role.assert_not_called()
    assert sum(1 for c in state.clans if c["clan_name"].lower() == "newclan") == 1
    sqls = [str(c.args[0]) for c in mock_conn.execute.call_args_list]
    assert not any("INSERT INTO clans" in s for s in sqls)
    assert any("attempt_count = attempt_count - 1" in s for s in sqls)


@pytest.mark.asyncio
async def test_rally_peasants_command_rejects_case_insensitive_clan_name():
    from unittest.mock import patch
    from bot.cogs.social_orders import SocialOrdersCog

    mock_db, _ = make_mock_db()
    bot = MagicMock()
    bot.db = mock_db
    bot.config.admin_user_ids = []
    bot.config.channels = {}
    bot.game_locked = False
    interaction = MagicMock()
    interaction.user.id = 60
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    cog = SocialOrdersCog(bot)
    cog._set_character_mission = AsyncMock()
    with (
        patch(
            "bot.services.queries.characters.get_character",
            AsyncMock(
                return_value={
                    "discord_id": "60",
                    "faction": "",
                    "status": "active",
                    "current_location": "Kyoto",
                    "used_rally_peasants": False,
                }
            ),
        ),
        patch(
            "bot.services.queries.clans.get_all_clans",
            AsyncMock(return_value=[{"clan_name": "Oda"}]),
        ),
    ):
        await cog.rally_peasants.callback(cog, interaction, clan_name="oda")
    cog._set_character_mission.assert_not_called()
    assert "already exists" in interaction.followup.send.call_args[0][0]


@pytest.mark.asyncio
async def test_rally_peasants_rebellion_declares_war_on_controller():
    from unittest.mock import patch

    cog, state, char, _, _, _ = _rally_threshold_setup()
    state.current_year = 1560
    state.current_turn = 3
    state.clan_relations = []
    with (
        patch("bot.services.queries.diplomacy.set_relation", AsyncMock()) as set_rel,
        patch("bot.services.queries.logs.append_diplo_log", AsyncMock()),
    ):
        await _run_rally(cog, state, char)
    set_rel.assert_awaited_once()
    args, kwargs = set_rel.call_args
    assert args[1:4] == ("NewClan", "Tokugawa", "at_war")
    assert kwargs["declared_by"] == "NewClan"
    rel = state.clan_relations[0]
    assert {rel["clan_a"], rel["clan_b"]} == {"NewClan", "Tokugawa"}
    assert rel["state"] == "at_war"
    world_msgs = [str(c.args[1]) for c in cog._post_to_channel.call_args_list]
    assert any("WAR" in m and "Tokugawa" in m for m in world_msgs)


@pytest.mark.asyncio
async def test_rally_peasants_uncontrolled_province_declares_no_war():
    from unittest.mock import patch

    cog, state, char, _, _, _ = _rally_threshold_setup()
    state.provinces[0]["controlled_by"] = ""
    state.clan_relations = []
    with patch("bot.services.queries.diplomacy.set_relation", AsyncMock()) as set_rel:
        await _run_rally(cog, state, char)
    set_rel.assert_not_called()
    assert state.clan_relations == []


@pytest.mark.asyncio
async def test_rally_peasants_reuses_role_and_channels_from_failed_run():
    cog, state, char, _, guild, _ = _rally_threshold_setup()
    old_role = MagicMock(id=7777)
    old_role.name = "NewClan"
    old_orders = MagicMock(id=6661, edit=AsyncMock())
    old_orders.name = "newclan-orders"
    old_team = MagicMock(id=6662, edit=AsyncMock())
    old_team.name = "newclan-team-chat"
    guild.roles = [old_role]
    guild.text_channels = [old_orders, old_team]
    await _run_rally(cog, state, char)
    guild.create_role.assert_not_called()
    guild.create_text_channel.assert_not_called()
    old_orders.edit.assert_awaited_once()
    assert old_orders.edit.call_args.kwargs["overwrites"][old_role].view_channel
    assert cog.bot.config.channels["newclan_orders"] == 6661


@pytest.mark.asyncio
async def test_rally_peasants_rebel_army_added_to_state_for_battles():
    cog, state, char, _, _, _ = _rally_threshold_setup()
    state.provinces[0]["manpower_stockpile_current"] = 4
    state.provinces[0]["unit_produced_type"] = "archer_levies"
    state.armies = []
    await _run_rally(cog, state, char)
    army = next(a for a in state.armies if a["clan"] == "NewClan")
    assert army["location"] == "Kyoto"
    assert army["archer_levies"] == 12


@pytest.mark.parametrize(
    "manpower,levy_type,expected",
    [
        (0, "archer_levies", {"spear_levies": 5, "archer_levies": 0}),
        (1, "archer_levies", {"spear_levies": 5, "archer_levies": 3}),
        (4, "archer_levies", {"spear_levies": 5, "archer_levies": 12}),
        (2, "spear_levies", {"spear_levies": 11, "archer_levies": 0}),
    ],
)
@pytest.mark.asyncio
async def test_rally_peasants_rebel_army_adds_five_spear(manpower, levy_type, expected):
    """Rebel army = province levy (manpower x 3) + 5 spear levies, always."""
    cog, state, char, _, _, _ = _rally_threshold_setup()
    state.provinces[0]["manpower_stockpile_current"] = manpower
    state.provinces[0]["unit_produced_type"] = levy_type
    state.armies = []
    await _run_rally(cog, state, char)
    army = next(a for a in state.armies if a["clan"] == "NewClan")
    for col, n in expected.items():
        assert army[col] == n
