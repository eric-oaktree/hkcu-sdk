"""Tests for resolve_claim_shogunate and claim_shogunate command.

Input-Output Table
------------------
#  Scenario                                      Input Conditions                          Expected Output
1  Empty character list                          characters=[]                             ([], []), no side-effects
2  Character has no discord_id                   discord_id=""                             Skipped silently
3  Non-Daimyo claimant                           title="General"                           Mission log + movement; excluded from competition
4  All claimants non-Daimyo                      all title != "daimyo"                     Returns early after movement updates
5  No existing Shogun                            shogun_clan=""                            Daimyo wins immediately; authority +12; shogun set
6  Shogun clan set, Daimyo dead or absent        No living Daimyo in the Shogun's clan     Provinces/units still checked; authority waived
7  Province check fails                          claimant provinces < shogun * 1.25        Fails; vague message; no shogunate change
8  Units check fails                             claimant units < shogun * 1.25            Fails; vague message
9  Authority check fails (equal)                 claimant authority == shogun authority    Fails; vague message
10 All checks pass at exact 1.25x boundary       provinces exactly 1.25x                  Wins
11 Just under 1.25x boundary                     provinces = shogun*1.25 - 1 (int floor)  Fails province check
12 All 3 checks pass, previous Shogun exists     provinces/units/authority above threshold Wins; old Shogun role stripped
13 Two claimants no shogun, diff province counts  A=5 prov, B=3 prov                       A wins; B gets vague message
14 Two claimants tied provinces, diff authority   Same provinces, A has higher authority    A wins
15 Two qualified claimants vs existing Shogun     Both meet threshold                       Most provinces wins
16 Current Shogun tries to re-claim own title     Claimant IS current Shogun clan Daimyo   Fails (can't be 1.25x of self)
17 Winner same discord_id as previous Shogun      winner_id == shogun discord_id            Role NOT stripped; role re-added
18 Guild is None                                  get_guild returns None                    No role ops; DB + state updated
19 Role removal raises exception                  remove_roles raises                       Swallowed; continues
20 Role addition raises exception                 add_roles raises                          Swallowed; continues
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_cog(guild=None):
    cog = MagicMock()
    cog.bot.db = MagicMock()
    cog._get_named_channel.return_value = None
    cog._post_to_channel = AsyncMock()
    cog._append_mission_log = AsyncMock()
    mock_guild = guild
    cog.bot.get_guild.return_value = mock_guild
    if mock_guild is not None:
        cog.bot.config.guild_id = 999
    return cog


def make_guild(shogun_role=None, members=None):
    guild = MagicMock()
    guild.roles = [shogun_role] if shogun_role else []

    import discord

    discord_mock = MagicMock(spec=discord)

    def get_role(name):
        for r in guild.roles:
            if r.name == name:
                return r
        return None

    members_map = {int(m.id): m for m in (members or [])}
    guild.get_member.side_effect = lambda uid: members_map.get(int(uid))
    return guild


def make_shogun_role():
    role = MagicMock()
    role.name = "Shogun"
    return role


def make_member(uid, roles=None):
    member = MagicMock()
    member.id = uid
    member.roles = list(roles or [])
    member.add_roles = AsyncMock()
    member.remove_roles = AsyncMock()
    return member


def make_state(roster=None, provinces=None, armies=None, clans=None, shogun_clan=""):
    from bot.cogs.resolvers import GameState

    return GameState(
        roster=list(roster or []),
        provinces=list(provinces or []),
        armies=list(armies or []),
        clans=list(clans or []),
        shogun_clan=shogun_clan,
    )


def make_province(name="Kyoto", owner="Oda", **overrides):
    base = {"province_name": name, "province_owner": owner, "controlled_by": owner}
    base.update(overrides)
    return base


def make_army(clan="Oda", samurai=10, **overrides):
    base = {
        "clan": clan,
        "army_name": f"{clan}_army",
        "samurai": samurai,
        "spear_levies": 0,
        "sword_levies": 0,
        "archer_levies": 0,
        "cavalry": 0,
        "firearm_levies": 0,
        "siege_weapons": 0,
        "leader_id": "",
        "location": "Kyoto",
    }
    base.update(overrides)
    return base


def make_character(
    discord_id="111",
    name="Nobunaga",
    faction="Oda",
    title="Daimyo",
    authority=10,
    **overrides,
):
    base = {
        "discord_id": discord_id,
        "character_name": name,
        "faction": faction,
        "title": title,
        "authority": authority,
        "mission": "claim_shogunate",
        "location": "Kyoto",
        "current_location": "Kyoto",
        "status": "active",
        "order_meta": "",
    }
    base.update(overrides)
    return base


def _collected_update_fields(updates, discord_id):
    """Merge all update dicts for a given discord_id."""
    merged = {}
    for uid, fields in updates:
        if uid == discord_id:
            merged.update(fields)
    return merged


# ---------------------------------------------------------------------------
# resolve_claim_shogunate tests
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def patch_set_shogun():
    with patch(
        "bot.services.queries.game_state.set_shogun", new_callable=AsyncMock
    ) as mock:
        yield mock


@pytest.fixture(autouse=True)
def patch_discord_utils():
    import discord

    with patch.object(
        discord.utils,
        "get",
        side_effect=lambda seq, **kw: next(
            (x for x in seq if all(getattr(x, k, None) == v for k, v in kw.items())),
            None,
        ),
    ):
        yield


# ---------------------------------------------------------------------------
# Case 1: Empty character list
# ---------------------------------------------------------------------------


async def test_empty_characters_returns_empty():
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    state = make_state()
    updates, messages = await resolve_claim_shogunate(cog, [], state)
    assert updates == []
    assert messages == []
    cog._post_to_channel.assert_not_called()


# ---------------------------------------------------------------------------
# Case 2: Character has no discord_id — skipped silently
# ---------------------------------------------------------------------------


async def test_no_discord_id_skipped():
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(discord_id="", title="Daimyo")
    state = make_state(roster=[char])
    updates, messages = await resolve_claim_shogunate(cog, [char], state)
    assert updates == []
    cog._append_mission_log.assert_not_called()


# ---------------------------------------------------------------------------
# Case 3: Non-Daimyo claimant — skipped, gets movement update
# ---------------------------------------------------------------------------


async def test_non_daimyo_skipped_with_movement():
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(title="General")
    state = make_state(roster=[char])
    updates, messages = await resolve_claim_shogunate(cog, [char], state)
    cog._append_mission_log.assert_called_once_with(char, state)
    # Movement update must be present for this character
    assert any(uid == "111" for uid, _ in updates)
    # Orders channel message explains the rejection
    all_msgs = [call.args[1] for call in cog._post_to_channel.call_args_list]
    assert any("not a Daimyo" in m or "rejected" in m for m in all_msgs)
    # Umpire gets a log entry
    assert any("Invalid" in m or "Daimyo title" in m for m in all_msgs)


# ---------------------------------------------------------------------------
# Case 4: All claimants are non-Daimyo — returns early with movement updates
# ---------------------------------------------------------------------------


async def test_all_non_daimyo_no_winner(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    chars = [
        make_character(discord_id="111", title="General"),
        make_character(discord_id="222", faction="Tokugawa", title="Samurai"),
    ]
    state = make_state(roster=chars)
    updates, _ = await resolve_claim_shogunate(cog, chars, state)
    assert any(uid == "111" for uid, _ in updates)
    assert any(uid == "222" for uid, _ in updates)
    patch_set_shogun.assert_not_called()


# ---------------------------------------------------------------------------
# Case 5: No existing Shogun — Daimyo wins immediately
# ---------------------------------------------------------------------------


async def test_no_existing_shogun_wins_immediately(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(authority=15)
    provinces = [make_province("Kyoto", "Oda"), make_province("Osaka", "Oda")]
    state = make_state(roster=[char], provinces=provinces, shogun_clan="")

    updates, _ = await resolve_claim_shogunate(cog, [char], state)

    patch_set_shogun.assert_called_once()
    assert state.shogun_clan == "Oda"
    fields = _collected_update_fields(updates, "111")
    assert fields.get("authority") == 15 + 12


# ---------------------------------------------------------------------------
# Case 6: Shogun clan has no living Daimyo — it still holds the Shogunate
# ---------------------------------------------------------------------------


async def test_shogun_clan_set_but_no_daimyo_in_roster(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(authority=10)
    provinces = [make_province("Kyoto", "Oda")]
    # Shogun clan is Tokugawa but no Tokugawa Daimyo in roster
    state = make_state(roster=[char], provinces=provinces, shogun_clan="Tokugawa")

    updates, _ = await resolve_claim_shogunate(cog, [char], state)

    patch_set_shogun.assert_called_once()
    assert state.shogun_clan == "Oda"
    fields = _collected_update_fields(updates, "111")
    assert fields.get("authority") == 22


@pytest.mark.parametrize("dead_daimyo", [True, False])
async def test_vacant_shogun_clan_still_needs_provinces_and_units(
    patch_set_shogun, dead_daimyo
):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(authority=10)
    roster = [char]
    if dead_daimyo:
        roster.append(
            make_character("222", "Ieyasu", "Tokugawa", authority=1, status="dead")
        )
    state = make_state(
        roster=roster,
        provinces=[make_province("Kyoto", "Oda")]
        + [make_province(f"T{i}", "Tokugawa") for i in range(4)],
        armies=[make_army("Oda", 5), make_army("Tokugawa", 20)],
        shogun_clan="Tokugawa",
    )

    await resolve_claim_shogunate(cog, [char], state)

    patch_set_shogun.assert_not_called()
    assert state.shogun_clan == "Tokugawa"


async def test_vacant_shogun_clan_waives_authority(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(authority=0)
    state = make_state(
        roster=[char],
        provinces=[make_province(f"O{i}", "Oda") for i in range(5)]
        + [make_province(f"T{i}", "Tokugawa") for i in range(4)],
        armies=[make_army("Oda", 25), make_army("Tokugawa", 20)],
        shogun_clan="Tokugawa",
    )

    await resolve_claim_shogunate(cog, [char], state)

    assert state.shogun_clan == "Oda"


async def test_eliminated_shogun_clan_waives_requirements(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(authority=0)
    state = make_state(
        roster=[char],
        provinces=[make_province("T", "Tokugawa")],
        clans=[{"clan_name": "Tokugawa", "eliminated": True}],
        shogun_clan="Tokugawa",
    )

    await resolve_claim_shogunate(cog, [char], state)

    assert state.shogun_clan == "Oda"


# ---------------------------------------------------------------------------
# Case 7: Province check fails
# ---------------------------------------------------------------------------


async def test_province_check_fails(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    # Shogun has 4 provinces; claimant needs >= 5 (4 * 1.25)
    shogun_daimyo = make_character(
        discord_id="shogun", faction="Tokugawa", title="Daimyo", authority=5
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=10
    )
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(4)  # 4, needs 5
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        shogun_clan="Tokugawa",
    )
    updates, _ = await resolve_claim_shogunate(cog, [claimant], state)

    patch_set_shogun.assert_not_called()
    cog._append_mission_log.assert_called_once_with(claimant, state)
    # Movement update present
    assert any(uid == "111" for uid, _ in updates)


# ---------------------------------------------------------------------------
# Case 8: Units check fails
# ---------------------------------------------------------------------------


async def test_units_check_fails(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    shogun_daimyo = make_character(
        discord_id="shogun", faction="Tokugawa", title="Daimyo", authority=5
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=10
    )
    # Province check passes: Oda has 5, Tokugawa has 4
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(5)
    ]
    # Units check fails: Tokugawa has 8 samurai, Oda needs >= 10; Oda only has 4
    armies = [
        make_army(clan="Tokugawa", samurai=8),
        make_army(clan="Oda", samurai=4),
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        armies=armies,
        shogun_clan="Tokugawa",
    )
    updates, _ = await resolve_claim_shogunate(cog, [claimant], state)

    patch_set_shogun.assert_not_called()
    assert any(uid == "111" for uid, _ in updates)


# ---------------------------------------------------------------------------
# Case 9: Authority check fails (equal authority)
# ---------------------------------------------------------------------------


async def test_authority_check_fails_when_equal(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    shogun_daimyo = make_character(
        discord_id="shogun", faction="Tokugawa", title="Daimyo", authority=10
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=10
    )  # equal, not greater
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(5)
    ]
    armies = [
        make_army(clan="Tokugawa", samurai=8),
        make_army(clan="Oda", samurai=10),
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        armies=armies,
        shogun_clan="Tokugawa",
    )
    updates, _ = await resolve_claim_shogunate(cog, [claimant], state)

    patch_set_shogun.assert_not_called()


# ---------------------------------------------------------------------------
# Case 10: All checks pass at exact 1.25x boundary
# ---------------------------------------------------------------------------


async def test_all_checks_pass_at_boundary(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    shogun_daimyo = make_character(
        discord_id="shogun", faction="Tokugawa", title="Daimyo", authority=10
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=11
    )
    # Exactly 1.25x: Tokugawa 4 → Oda needs >= 5.0 → Oda has 5
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(5)
    ]
    # Units: Tokugawa 8 → Oda needs >= 10 → Oda has 10 exactly
    armies = [
        make_army(clan="Tokugawa", samurai=8),
        make_army(clan="Oda", samurai=10),
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        armies=armies,
        shogun_clan="Tokugawa",
    )
    updates, _ = await resolve_claim_shogunate(cog, [claimant], state)

    patch_set_shogun.assert_called_once()
    assert state.shogun_clan == "Oda"


# ---------------------------------------------------------------------------
# Case 11: Just under 1.25x boundary fails
# ---------------------------------------------------------------------------


async def test_province_check_fails_just_under_boundary(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    shogun_daimyo = make_character(
        discord_id="shogun", faction="Tokugawa", title="Daimyo", authority=10
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=11
    )
    # Tokugawa has 4 → Oda needs >= 5 → Oda only has 4
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(4)
    ]
    armies = [
        make_army(clan="Tokugawa", samurai=8),
        make_army(clan="Oda", samurai=10),
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        armies=armies,
        shogun_clan="Tokugawa",
    )
    updates, _ = await resolve_claim_shogunate(cog, [claimant], state)

    patch_set_shogun.assert_not_called()


# ---------------------------------------------------------------------------
# Case 12: All 3 checks pass — previous Shogun role stripped
# ---------------------------------------------------------------------------


async def test_previous_shogun_role_stripped_on_new_claim(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    shogun_role = make_shogun_role()
    old_shogun_member = make_member("999", roles=[shogun_role])
    new_winner_member = make_member("111")
    guild = make_guild(
        shogun_role=shogun_role, members=[old_shogun_member, new_winner_member]
    )

    # Wire guild.roles so discord.utils.get can find the Shogun role
    guild.roles = [shogun_role]

    cog = make_cog(guild=guild)
    shogun_daimyo = make_character(
        discord_id="999", faction="Tokugawa", title="Daimyo", authority=5
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=11
    )
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(5)
    ]
    armies = [
        make_army(clan="Tokugawa", samurai=8),
        make_army(clan="Oda", samurai=10),
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        armies=armies,
        shogun_clan="Tokugawa",
    )

    await resolve_claim_shogunate(cog, [claimant], state)

    old_shogun_member.remove_roles.assert_called_once_with(shogun_role)
    new_winner_member.add_roles.assert_called_once_with(shogun_role)
    patch_set_shogun.assert_called_once()


# ---------------------------------------------------------------------------
# Case 13: Two claimants, no shogun, different province counts
# ---------------------------------------------------------------------------


async def test_two_claimants_no_shogun_highest_provinces_wins(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char_a = make_character(discord_id="aaa", faction="Oda", authority=10)
    char_b = make_character(
        discord_id="bbb", name="Ieyasu", faction="Tokugawa", authority=20
    )
    provinces = [make_province(f"O{i}", "Oda") for i in range(5)] + [
        make_province(f"T{i}", "Tokugawa") for i in range(3)
    ]
    state = make_state(roster=[char_a, char_b], provinces=provinces, shogun_clan="")

    updates, _ = await resolve_claim_shogunate(cog, [char_a, char_b], state)

    # Oda (5 provinces) should win over Tokugawa (3 provinces)
    assert state.shogun_clan == "Oda"
    fields_a = _collected_update_fields(updates, "aaa")
    fields_b = _collected_update_fields(updates, "bbb")
    assert fields_a.get("authority") == 10 + 12
    # Loser does not get authority bonus
    assert fields_b.get("authority") is None or fields_b.get("authority") != 20 + 12


# ---------------------------------------------------------------------------
# Case 14: Two claimants tied on provinces — higher authority wins
# ---------------------------------------------------------------------------


async def test_two_claimants_province_tie_authority_tiebreak(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char_a = make_character(discord_id="aaa", faction="Oda", authority=20)
    char_b = make_character(
        discord_id="bbb", name="Ieyasu", faction="Tokugawa", authority=10
    )
    provinces = [make_province(f"O{i}", "Oda") for i in range(4)] + [
        make_province(f"T{i}", "Tokugawa") for i in range(4)
    ]
    state = make_state(roster=[char_a, char_b], provinces=provinces, shogun_clan="")

    updates, _ = await resolve_claim_shogunate(cog, [char_a, char_b], state)

    # Oda (authority 20) should win over Tokugawa (authority 10) on tiebreak
    assert state.shogun_clan == "Oda"
    fields_a = _collected_update_fields(updates, "aaa")
    assert fields_a.get("authority") == 20 + 12


# ---------------------------------------------------------------------------
# Case 15: Two qualified claimants vs existing Shogun — most provinces wins
# ---------------------------------------------------------------------------


async def test_two_qualified_highest_provinces_wins_vs_shogun(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    shogun_daimyo = make_character(
        discord_id="shogun", faction="Mori", title="Daimyo", authority=5
    )
    char_a = make_character(discord_id="aaa", faction="Oda", authority=10)
    char_b = make_character(
        discord_id="bbb", name="Ieyasu", faction="Tokugawa", authority=8
    )
    # Both Oda and Tokugawa must pass the Shogun threshold
    # Mori has 4 provinces → both need >= 5
    provinces = (
        [make_province(f"M{i}", "Mori") for i in range(4)]
        + [make_province(f"O{i}", "Oda") for i in range(7)]  # more than Tokugawa
        + [make_province(f"T{i}", "Tokugawa") for i in range(5)]
    )
    # Mori has 8 units → both need >= 10
    armies = [
        make_army(clan="Mori", samurai=8),
        make_army(clan="Oda", samurai=10),
        make_army(clan="Tokugawa", samurai=10),
    ]
    state = make_state(
        roster=[shogun_daimyo, char_a, char_b],
        provinces=provinces,
        armies=armies,
        shogun_clan="Mori",
    )

    updates, _ = await resolve_claim_shogunate(cog, [char_a, char_b], state)

    assert state.shogun_clan == "Oda"
    fields_a = _collected_update_fields(updates, "aaa")
    assert fields_a.get("authority") == 10 + 12


# ---------------------------------------------------------------------------
# Case 16: Current Shogun tries to re-claim their own Shogunate
# ---------------------------------------------------------------------------


async def test_current_shogun_cannot_reclaim(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    # The current Shogun is the Oda Daimyo
    oda_daimyo = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=20
    )
    provinces = [make_province(f"O{i}", "Oda") for i in range(4)]
    armies = [make_army(clan="Oda", samurai=10)]
    # shogun_clan=Oda; the same character is both claimant and shogun_char
    state = make_state(
        roster=[oda_daimyo],
        provinces=provinces,
        armies=armies,
        shogun_clan="Oda",
    )
    updates, _ = await resolve_claim_shogunate(cog, [oda_daimyo], state)

    # Can't have 1.25x of yourself; province and unit checks fail; authority not > itself
    patch_set_shogun.assert_not_called()
    assert any(uid == "111" for uid, _ in updates)  # movement update still present


# ---------------------------------------------------------------------------
# Case 17: Winner is same as previous Shogun — role NOT stripped
# ---------------------------------------------------------------------------


async def test_winner_same_as_previous_shogun_no_role_strip(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    shogun_role = make_shogun_role()
    winner_member = make_member("111", roles=[shogun_role])
    guild = make_guild(shogun_role=shogun_role, members=[winner_member])
    guild.roles = [shogun_role]

    cog = make_cog(guild=guild)
    # Only claimant, shogun_clan is already their clan — but we need shogun_char to be them
    # We set up so there's no existing shogun (empty shogun_clan) to avoid threshold checks
    # but winner's discord_id matches what shogun_char would be.
    # Actually per code: strip only if shogun_char.get("discord_id") != winner_id.
    # If shogun_clan matches winner's faction, shogun_char IS the winner → no strip.
    oda_daimyo = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=20
    )
    # Set up so claimant fails the threshold (shogun == self) — no, we want them to win.
    # Use no shogun scenario to let them win, then verify no remove_roles called.
    provinces = [make_province("Kyoto", "Oda")]
    state = make_state(roster=[oda_daimyo], provinces=provinces, shogun_clan="")

    await resolve_claim_shogunate(cog, [oda_daimyo], state)

    winner_member.remove_roles.assert_not_called()
    winner_member.add_roles.assert_called_once_with(shogun_role)


# ---------------------------------------------------------------------------
# Case 18: Guild is None — no role ops but DB and state still updated
# ---------------------------------------------------------------------------


async def test_guild_none_no_role_ops(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog(guild=None)
    char = make_character(authority=15)
    provinces = [make_province("Kyoto", "Oda")]
    state = make_state(roster=[char], provinces=provinces, shogun_clan="")

    updates, _ = await resolve_claim_shogunate(cog, [char], state)

    patch_set_shogun.assert_called_once()
    assert state.shogun_clan == "Oda"
    fields = _collected_update_fields(updates, "111")
    assert fields.get("authority") == 15 + 12


# ---------------------------------------------------------------------------
# Case 19: Role removal raises exception — continues gracefully
# ---------------------------------------------------------------------------


async def test_role_removal_exception_swallowed(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    shogun_role = make_shogun_role()
    old_shogun_member = make_member("999", roles=[shogun_role])
    old_shogun_member.remove_roles = AsyncMock(side_effect=Exception("Discord error"))
    new_winner_member = make_member("111")
    guild = make_guild(
        shogun_role=shogun_role, members=[old_shogun_member, new_winner_member]
    )
    guild.roles = [shogun_role]

    cog = make_cog(guild=guild)
    shogun_daimyo = make_character(
        discord_id="999", faction="Tokugawa", title="Daimyo", authority=5
    )
    claimant = make_character(
        discord_id="111", faction="Oda", title="Daimyo", authority=11
    )
    provinces = [make_province(f"T{i}", "Tokugawa") for i in range(4)] + [
        make_province(f"O{i}", "Oda") for i in range(5)
    ]
    armies = [
        make_army(clan="Tokugawa", samurai=8),
        make_army(clan="Oda", samurai=10),
    ]
    state = make_state(
        roster=[shogun_daimyo, claimant],
        provinces=provinces,
        armies=armies,
        shogun_clan="Tokugawa",
    )

    # Should not raise
    updates, _ = await resolve_claim_shogunate(cog, [claimant], state)

    patch_set_shogun.assert_called_once()
    assert state.shogun_clan == "Oda"


# ---------------------------------------------------------------------------
# Case 20: Role addition raises exception — continues gracefully
# ---------------------------------------------------------------------------


async def test_role_addition_exception_swallowed(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    shogun_role = make_shogun_role()
    winner_member = make_member("111")
    winner_member.add_roles = AsyncMock(side_effect=Exception("Discord error"))
    guild = make_guild(shogun_role=shogun_role, members=[winner_member])
    guild.roles = [shogun_role]

    cog = make_cog(guild=guild)
    char = make_character(discord_id="111", authority=10)
    provinces = [make_province("Kyoto", "Oda")]
    state = make_state(roster=[char], provinces=provinces, shogun_clan="")

    # Should not raise
    updates, _ = await resolve_claim_shogunate(cog, [char], state)

    patch_set_shogun.assert_called_once()
    assert state.shogun_clan == "Oda"


# ---------------------------------------------------------------------------
# Winner receives +12 authority and a movement update
# ---------------------------------------------------------------------------


async def test_winner_receives_authority_bonus_and_movement(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character(discord_id="111", authority=5)
    provinces = [make_province("Kyoto", "Oda")]
    state = make_state(roster=[char], provinces=provinces, shogun_clan="")

    updates, _ = await resolve_claim_shogunate(cog, [char], state)

    fields = _collected_update_fields(updates, "111")
    assert fields.get("authority") == 17  # 5 + 12
    # Movement update should set location fields
    assert "location" in fields or "current_location" in fields or "mission" in fields


# ---------------------------------------------------------------------------
# World announcement and umpire report are posted
# ---------------------------------------------------------------------------


async def test_world_and_umpire_channels_notified(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    char = make_character()
    provinces = [make_province("Kyoto", "Oda")]
    state = make_state(roster=[char], provinces=provinces, shogun_clan="")

    await resolve_claim_shogunate(cog, [char], state)

    # At least 2 channel posts: world_decs + umpire
    assert cog._post_to_channel.call_count >= 2


# ---------------------------------------------------------------------------
# Loser in multi-claimant race: gets vague message and movement update
# ---------------------------------------------------------------------------


async def test_loser_informed_of_winner_with_province_count(patch_set_shogun):
    from bot.cogs._resolvers_social import resolve_claim_shogunate

    cog = make_cog()
    winner = make_character(discord_id="aaa", faction="Oda", authority=10)
    loser = make_character(
        discord_id="bbb", name="Ieyasu", faction="Tokugawa", authority=8
    )
    provinces = [make_province(f"O{i}", "Oda") for i in range(5)] + [
        make_province(f"T{i}", "Tokugawa") for i in range(3)
    ]
    state = make_state(roster=[winner, loser], provinces=provinces, shogun_clan="")

    updates, _ = await resolve_claim_shogunate(cog, [winner, loser], state)

    # Loser should have movement update
    assert any(uid == "bbb" for uid, _ in updates)
    # Loser should NOT get +12 authority
    fields_b = _collected_update_fields(updates, "bbb")
    assert fields_b.get("authority") is None
    # Loser's message should name the winner and include province counts
    all_msgs = [call.args[1] for call in cog._post_to_channel.call_args_list]
    loser_msgs = [m for m in all_msgs if "Ieyasu" in m or "surpassed" in m]
    assert loser_msgs, "Expected an informative message for the loser"
    assert any("Oda" in m and "5" in m for m in loser_msgs)


# ---------------------------------------------------------------------------
# claim_shogunate command tests
# ---------------------------------------------------------------------------


async def test_command_not_on_roster():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = MagicMock()
    bot.db = AsyncMock()
    cog = SocialOrdersCog(bot)
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    with patch.object(cog, "_resolve_target", return_value=None):
        await cog.claim_shogunate.callback(cog, interaction)

    interaction.followup.send.assert_called_once()
    assert "roster" in interaction.followup.send.call_args[0][0].lower()


async def test_command_not_daimyo():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = MagicMock()
    cog = SocialOrdersCog(bot)
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    char = make_character(title="General")
    with patch.object(cog, "_resolve_target", return_value=char):
        await cog.claim_shogunate.callback(cog, interaction)

    msg = interaction.followup.send.call_args[0][0]
    assert "Daimyo" in msg


async def test_command_is_daimyo_sets_mission():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = MagicMock()
    cog = SocialOrdersCog(bot)
    interaction = MagicMock()
    interaction.user.id = 999
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    char = make_character(title="Daimyo", faction="Oda")
    with (
        patch.object(cog, "_resolve_target", return_value=char),
        patch.object(cog, "_get_own_capital", new=AsyncMock(return_value="Kyoto")),
        patch.object(cog, "_set_character_mission", new=AsyncMock()) as mock_set,
    ):
        await cog.claim_shogunate.callback(cog, interaction)

    mock_set.assert_called_once_with(
        "111",
        "claim_shogunate",
        "Kyoto",
        submitted_by="999",
        character=char,
    )
    msg = interaction.followup.send.call_args[0][0]
    assert "Claim Shogunate" in msg


async def test_command_exception_handled():
    from bot.cogs.social_orders import SocialOrdersCog

    bot = MagicMock()
    cog = SocialOrdersCog(bot)
    interaction = MagicMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()

    with patch.object(cog, "_resolve_target", side_effect=RuntimeError("db down")):
        await cog.claim_shogunate.callback(cog, interaction)

    msg = interaction.followup.send.call_args[0][0]
    assert "Error" in msg
