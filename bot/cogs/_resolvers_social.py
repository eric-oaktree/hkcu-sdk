from __future__ import annotations

import logging
import random
from typing import TYPE_CHECKING

from bot.cogs._order_effects import OrderEffects
from bot.cogs._order_base import buildings_in
from bot.game import game
from bot.game.orders import signed

if TYPE_CHECKING:
    from bot.cogs.resolvers import GameState, ResolversCog

logger = logging.getLogger(__name__)


def _movement_update(character: dict) -> dict:
    from bot.cogs.resolvers import _movement_update as _mu

    return _mu(character)


def is_npc_id(discord_id: str) -> bool:
    from bot.cogs.resolvers import is_npc_id as _is_npc_id

    return _is_npc_id(discord_id)


async def _create_jail_thread(
    bot, guild, discord_id, name, capturing_faction, absent_member_ids=None
):
    from bot.cogs.resolvers import _create_jail_thread as _cjt

    return await _cjt(
        bot, guild, discord_id, name, capturing_faction, absent_member_ids
    )


def within_reach(
    start: str, destination: str, connections: list[dict], reach: int | None
) -> bool:
    """Can a character travel this far in a turn? Any border counts, mountains too.

    ``reach`` None is unlimited. A character who isn't on the map yet may go anywhere.
    """
    if reach is None or not start or start == destination:
        return True
    return destination in _provinces_within_hops(start, connections, reach)


async def resolve_move(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social move."""
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "travel")
    reach = fx.value("range")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        order_meta = character.get("order_meta", "")
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        # Resolve follow-player destination from GameState snapshot
        if order_meta.startswith("follow:"):
            follow_id = order_meta[len("follow:") :]
            follow_char = next(
                (r for r in state.roster if r.get("discord_id") == follow_id), None
            )
            destination = (follow_char or {}).get("current_location", "")
            if not destination:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}** could not follow their target (not found this turn) — no movement.",
                )
                continue
        else:
            destination = character.get("location", "Unknown")

        # Checked again here: a followed player may be anywhere.
        start = character.get("current_location") or ""
        if not within_reach(start, destination, state.province_connections, reach):
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** could not travel: the destination is more than "
                f"{reach} province(s) away.",
            )
            await cog._append_mission_log(character, state)
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        fx.apply(updates, character)
        character = dict(character, location=destination)
        await cog._append_mission_log(character, state)
        await cog._append_character_log(character, state, **fx.log())
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** traveled to **{destination}**.",
        )
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


async def resolve_slander_opponent(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social slander-opponent."""
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "slander_opponent")

    world_decs = cog._get_named_channel("world_decs")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        actor_name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        target_id = character.get("order_meta", "")
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        target_row = next(
            (r for r in state.roster if r.get("discord_id") == target_id), None
        )
        target_name = (
            target_row.get("character_name", target_id) if target_row else target_id
        )
        if not target_row:
            logger.warning(
                "resolve_slander_opponent: target discord_id %r not found on roster",
                target_id,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        target_discord_id = target_row.get("discord_id", "")
        target_change = fx.value("target_authority", character)
        current_authority = int(target_row.get("authority") or 0)
        new_authority = max(0, current_authority + target_change)

        if target_discord_id:
            updates.append((target_discord_id, {"authority": new_authority}))
        # Update in-memory so stacked slanders on the same target accumulate correctly.
        target_row["authority"] = new_authority

        fx.apply(updates, character)
        await cog._append_mission_log(character, state)
        await cog._post_to_channel(
            orders_channel,
            f"**{actor_name}** spread slander against **{target_name}** in **{character.get('location', 'Unknown')}**, tarnishing their reputation ({signed(target_change)} Authority).",
        )
        await cog._post_to_channel(
            world_decs,
            f"**{target_name}**'s integrity has been slandered!",
        )
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


async def resolve_bestow_praises(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social bestow-praises."""
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "bestow_praises")

    world_decs = cog._get_named_channel("world_decs")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        actor_name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        target_id = character.get("order_meta", "")
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        target_row = next(
            (r for r in state.roster if r.get("discord_id") == target_id), None
        )
        target_name = (
            target_row.get("character_name", target_id) if target_row else target_id
        )

        if not target_row:
            logger.warning(
                "resolve_bestow_praises: target discord_id %r not found on roster",
                target_id,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        target_discord_id = target_row.get("discord_id", "")
        target_change = fx.value("target_authority", character)
        current_authority = int(target_row.get("authority") or 0)
        new_authority = max(0, current_authority + target_change)

        if target_discord_id:
            updates.append((target_discord_id, {"authority": new_authority}))
        # Update in-memory so stacked praises on the same target accumulate correctly.
        target_row["authority"] = new_authority
        fx.apply(updates, character)

        await cog._append_mission_log(character, state)
        await cog._post_to_channel(
            orders_channel,
            f"**{actor_name}** publicly praised **{target_name}**'s deeds in **{character.get('location', 'Unknown')}**, elevating their standing ({signed(target_change)} Authority).",
        )
        await cog._post_to_channel(
            world_decs,
            f"**{target_name}**'s deeds have been praised!",
        )
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


async def resolve_praise_self(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social promote-self."""
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "promote_self")

    world_decs = cog._get_named_channel("world_decs")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )
        fx.apply(updates, character)
        await cog._append_mission_log(character, state)
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** made a grand proclamation in **{character.get('location', 'Unknown')}**, boosting their own Authority ({signed(fx.value('authority', character))}).",
        )
        await cog._post_to_channel(
            world_decs,
            f"**{name}** has proclaimed their own greatness!",
        )
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


async def resolve_establish_relations(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social establish-relations.

    Creates a private Discord text channel between the briber's clan and the
    target clan under the diplomacy category. If a channel already exists for
    either name order, skips creation and notifies the orders channel.
    """
    import discord

    _SLOWMODE_SECONDS = 7200  # 2 hours

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "establish_relations")

    guild = cog.bot.get_guild(cog.bot.config.guild_id)

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        target_clan = (character.get("order_meta") or "").strip()
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        # Check if a channel for this pair already exists (either name order)
        existing = None
        if guild:
            search_channels = [
                ch
                for cat_id in cog.bot.config.diplo_category_ids
                if (category := cog.bot.get_channel(cat_id))
                for ch in category.channels
            ] or guild.text_channels
            faction_lower = faction.lower()
            target_lower = target_clan.lower()
            for ch in search_channels:
                ch_lower = ch.name.lower()
                if faction_lower in ch_lower and target_lower in ch_lower:
                    existing = ch
                    break

        if existing:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** sought to establish relations with **{target_clan}**, but diplomatic channels already exist.",
            )
            await cog._append_mission_log(character, state)
            fx.apply(updates, character)
            updates.append((discord_id, _movement_update(character)))
            continue

        # Create the private channel with both clan roles, under the newest category
        if guild:
            diplo_ids = cog.bot.config.diplo_category_ids
            category = cog.bot.get_channel(diplo_ids[0]) if diplo_ids else None
            clan_role = discord.utils.get(guild.roles, name=faction)
            target_role = discord.utils.get(guild.roles, name=target_clan)

            missing_roles = [
                clan
                for clan, role in ((faction, clan_role), (target_clan, target_role))
                if role is None
            ]
            if missing_roles:
                logger.warning(
                    "resolve_establish_relations: no Discord role for %s; "
                    "channel %s - %s will be missing access for them",
                    ", ".join(missing_roles),
                    faction,
                    target_clan,
                )

            overwrites: dict = {
                guild.default_role: discord.PermissionOverwrite(view_channel=False),
            }
            if clan_role:
                overwrites[clan_role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True
                )
            if target_role:
                overwrites[target_role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True
                )

            new_channel = await guild.create_text_channel(
                name=f"{faction} - {target_clan}",
                category=category,
                overwrites=overwrites,
                slowmode_delay=_SLOWMODE_SECONDS,
            )

            mentions = " ".join(r.mention for r in [clan_role, target_role] if r)
            if mentions:
                await new_channel.send(mentions)

            if missing_roles:
                umpire_ch = cog._get_named_channel("umpire")
                await cog._post_to_channel(
                    umpire_ch,
                    f"⚠️ Created diplomatic channel **{faction} - {target_clan}**, but "
                    f"could not find a Discord role for: {', '.join(missing_roles)}. "
                    "That clan cannot see the channel until the role is fixed and "
                    "`/resolve refresh-colos` is run.",
                )

        target_orders_channel = cog._get_named_channel(f"{target_clan.lower()}_orders")
        await cog._post_to_channel(
            orders_channel,
            f"**{name}** established diplomatic relations with **{target_clan}** in **{character.get('location', 'Unknown')}**.",
        )
        await cog._post_to_channel(
            target_orders_channel,
            f"**{faction}** has established relations with your clan.",
        )

        await cog._append_mission_log(character, state)
        fx.apply(updates, character)
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


async def resolve_infiltrate_province(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social infiltrate-province."""
    import discord
    from bot.services.queries import provinces as prov_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "infiltrate_province")

    guild = cog.bot.get_guild(cog.bot.config.guild_id)
    world_decs = cog._get_named_channel("world_decs")
    graveyard = cog._get_named_channel("graveyard")

    # Accumulate province stockpile drains: province_name -> count of spies
    province_drain: dict[str, int] = {}

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        # Without captivity a caught spy was sent home before learning anything.
        if not game().has("captivity") and discord_id in getattr(
            cog, "_counterspy_caught_spy_ids", set()
        ):
            fx.apply(updates, character)
            await cog._append_mission_log(character, state)
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")
        province_name = character.get("location", "")
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        sabotage_flag = character.get("order_meta", "") != "no_sabotage"

        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if province_row is None:
            logger.warning(
                "resolve_infiltrate_province: province %r not found, skipping",
                province_name,
            )
            await cog._append_mission_log(character, state)
            updates.append((discord_id, _movement_update(character)))
            continue

        if sabotage_flag:
            province_drain[province_name] = province_drain.get(
                province_name, 0
            ) + fx.value("stockpile_drain")

        # --- Intel embed ---
        current_tax = int(province_row.get("tax_stockpile_current") or 0)
        current_manpower = int(province_row.get("manpower_stockpile_current") or 0)
        drain_count = province_drain.get(province_name, 0)
        drained_tax = max(0, current_tax - drain_count)
        drained_manpower = max(0, current_manpower - drain_count)

        embed = discord.Embed(title=province_name, color=discord.Color.dark_gray())
        for col, label in (
            ("province_terrain", "Province Terrain"),
            ("rgo_type", "RGO Type"),
            ("province_type", "Province Type"),
            ("coastal", "Coastal?"),
            ("unit_produced_type", "Unit Produced Type"),
        ):
            val = province_row.get(col, "")
            if col == "unit_produced_type":
                val = game().unit_name(val)
            if val:
                embed.add_field(name=label, value=str(val), inline=True)

        embed.add_field(
            name="Tax",
            value=f"{drained_tax} / {province_row.get('tax_stockpile_cap', 0)} (+{province_row.get('tax_regen_per_turn', 0)})",
            inline=True,
        )
        mon_bonus = province_row.get("mon_bonus", "")
        if mon_bonus not in (None, ""):
            embed.add_field(name="Mon Bonus", value=str(mon_bonus), inline=True)
        embed.add_field(
            name="Manpower",
            value=f"{drained_manpower} / {province_row.get('manpower_stockpile_cap', 0)} (+{province_row.get('manpower_regen_per_turn', 0)})",
            inline=True,
        )
        levy_bonus = province_row.get("levy_bonus", "")
        if levy_bonus not in (None, ""):
            embed.add_field(name="Levy Bonus", value=str(levy_bonus), inline=True)

        embed.add_field(name="\u200b", value="**Buildings**", inline=False)
        cost_reduction = province_row.get("building_cost_reduction", "")
        if cost_reduction not in (None, ""):
            embed.add_field(
                name="Cost Reduction", value=str(cost_reduction), inline=True
            )
        for slot in (
            "building_slot_1",
            "building_slot_2",
            "building_slot_3",
            "building_slot_4",
            "building_slot_5",
        ):
            val = province_row.get(slot, "")
            embed.add_field(
                name=slot.replace("_", " ").title(),
                value=val if val else "—",
                inline=True,
            )

        province_armies = [
            a for a in state.armies if a.get("location") == province_name
        ]
        for army in province_armies:
            embed.add_field(
                name=f"Army: {army.get('army_name', '?')} ({army.get('clan', '?')})",
                value=game().unit_list(army) or "No units",
                inline=False,
            )

        if orders_channel:
            try:
                await orders_channel.send(embed=embed)
            except Exception:
                logger.warning(
                    "resolve_infiltrate_province: could not send intel embed to %r",
                    (
                        orders_channel.name
                        if hasattr(orders_channel, "name")
                        else orders_channel
                    ),
                )

        # --- Risk roll ---
        capture_chance = fx.value("capture_chance")
        kill_chance = fx.value("kill_chance")

        best_authority = 0
        for army in province_armies:
            leader_id = army.get("leader_id", "")
            if leader_id:
                leader = next(
                    (r for r in state.roster if r.get("discord_id") == leader_id), None
                )
                if leader:
                    auth = int(leader.get("authority") or 0)
                    if auth > best_authority:
                        best_authority = auth

        capture_chance += best_authority
        if not game().has("captivity"):
            capture_chance = 0
        kill_chance += best_authority

        controlling_faction = province_row.get("controlled_by", "")
        if controlling_faction != faction:
            watch = game().bonus(
                "spy_defense",
                knowledge=next(
                    (
                        k
                        for k in state.knowledge
                        if controlling_faction and k.get("clan") == controlling_faction
                    ),
                    None,
                ),
                buildings=buildings_in(province_row),
            )
            capture_chance += watch if game().has("captivity") else 0
            kill_chance += watch

        roll = random.randint(1, 100)

        owner_orders_channel = (
            cog._get_named_channel(f"{controlling_faction.lower()}_orders")
            if controlling_faction
            else None
        )

        # Spies already targeted by a counterspy this turn auto-escape the risk roll.
        counterspy_checked = getattr(cog, "_counterspy_checked_spy_ids", set())
        if discord_id in counterspy_checked:
            # The order still costs Authority for counterspy-targeted spies (spec section 4).
            fx.apply(updates, character)
            await cog._append_mission_log(character, state)
            # Counterspy-caught spies must not overwrite the jail current_location set by
            # the counterspy resolver — only clear the mission fields.
            counterspy_caught = getattr(cog, "_counterspy_caught_spy_ids", set())
            if discord_id in counterspy_caught:
                updates.append(
                    (discord_id, {"location": "", "mission": "", "order_meta": ""})
                )
            else:
                updates.append((discord_id, _movement_update(character)))
            continue

        was_captured = roll <= capture_chance
        # Applies whatever happens (prisoners keep their Authority; it drives escape odds).
        fx.apply(updates, character)
        jail_capital = None

        if was_captured:
            updates.append(
                (
                    discord_id,
                    {"status": "captured", "capturing_clan": controlling_faction or ""},
                )
            )
            if controlling_faction:
                jail_capital = await _create_jail_thread(
                    cog.bot,
                    guild,
                    discord_id,
                    name,
                    controlling_faction,
                    getattr(cog, "_absent_member_ids", None),
                )
            # Public: brief, no province or faction revealed
            capture_world_msg = f"**{name}** was captured."
            if jail_capital:
                capture_world_msg += f" Moved to **{jail_capital}**."
            await cog._post_to_channel(world_decs, capture_world_msg)
            # Spy's orders: descriptive
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** was captured while infiltrating **{province_name}**.",
            )
            # Province controller's orders: notification
            if owner_orders_channel and owner_orders_channel is not orders_channel:
                await cog._post_to_channel(
                    owner_orders_channel,
                    f"A spy was captured infiltrating **{province_name}**.",
                )
        elif roll <= capture_chance + kill_chance:
            updates.append((discord_id, {"status": "dead", "title": "", "faction": ""}))
            await cog._post_to_channel(
                graveyard,
                f"**{name}** of **{faction}** was killed while infiltrating **{province_name}**.",
            )
            # Spy's orders: descriptive
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** was killed while infiltrating **{province_name}**.",
            )
            # Province controller's orders: notification
            if owner_orders_channel and owner_orders_channel is not orders_channel:
                await cog._post_to_channel(
                    owner_orders_channel,
                    f"A spy was killed infiltrating **{province_name}**.",
                )
            if guild and not is_npc_id(discord_id):
                member = guild.get_member(int(discord_id))
                if member:
                    role_names = []
                    if character.get("title", "").strip().lower() == "daimyo":
                        role_names.append(game().leader_title)
                    title = character.get("title", "").strip()
                    if title and title.lower() != "daimyo":
                        role_names.append(title)
                    roles_to_remove = [
                        r
                        for n in role_names
                        if n
                        and (r := discord.utils.get(guild.roles, name=n))
                        and r in member.roles
                    ]
                    if roles_to_remove:
                        try:
                            await member.remove_roles(*roles_to_remove)
                        except Exception:
                            logger.warning(
                                "resolve_infiltrate_province: could not remove roles from %r",
                                discord_id,
                            )
            else:
                logger.warning(
                    "resolve_infiltrate_province: guild not found; Discord roles not removed for %r",
                    discord_id,
                )
        else:
            # Escaped: vague completion message only to spy's own channel
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** completed a spy mission in **{province_name}**.",
            )

        # Umpire: full roll details
        if was_captured:
            outcome_str = "**captured**"
        elif roll <= capture_chance + kill_chance:
            outcome_str = "**killed**"
        else:
            outcome_str = "**escaped**"
        umpire_msg = (
            f"🎲 **Infiltrate Province** | **{name}** ({faction}) → **{province_name}**"
            f" | Roll: **{roll}** / Capture ≤ **{capture_chance}** / Kill ≤ **{capture_chance + kill_chance}**"
            f" | Outcome: {outcome_str}"
        )
        if jail_capital:
            umpire_msg += f"\n  ↳ moved to **{jail_capital}** — jail thread created."
        umpire_ch = cog._get_named_channel("umpire")
        await cog._post_to_channel(umpire_ch, umpire_msg)

        await cog._append_mission_log(character, state)
        movement = _movement_update(character)
        if jail_capital:
            movement["current_location"] = jail_capital
        elif was_captured:
            # No controlling faction — leave at pre-mission location rather than enemy province
            movement["current_location"] = character.get("current_location", "")
        updates.append((discord_id, movement))

    # Batch-write province stockpile drains; also update in-memory so downstream
    # resolvers (tax_province, recruit_levies, etc.) see the drained values.
    if any(province_drain.values()):
        province_batch: list[tuple[str, dict]] = []
        for pname, drain in province_drain.items():
            prow = next(
                (p for p in state.provinces if p.get("province_name") == pname), None
            )
            if prow is None:
                continue
            new_tax = max(0, int(prow.get("tax_stockpile_current") or 0) - drain)
            new_mp = max(0, int(prow.get("manpower_stockpile_current") or 0) - drain)
            province_batch.append(
                (
                    pname,
                    {
                        "tax_stockpile_current": new_tax,
                        "manpower_stockpile_current": new_mp,
                    },
                )
            )
            prow["tax_stockpile_current"] = new_tax
            prow["manpower_stockpile_current"] = new_mp
            cog._tax_consumed_provinces.add(pname)
            cog._mp_consumed_provinces.add(pname)
        if province_batch:
            await prov_queries.update_provinces_bulk(cog.bot.db, province_batch)

    await fx.settle()
    return updates, messages


async def resolve_counterspy(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social counterspy.

    Resolves BEFORE infiltrate_province. Each counterspy selects one enemy spy
    in the faction's controlled territory and makes a contested authority roll:
      chance = clamp(catch_chance + (cs_auth - spy_auth) * catch_per_authority, 0, 100)
    On a miss the spy's province (not faction) is revealed to the counterspy's
    orders channel. On a catch, faction and province are revealed. Targeted spies
    (caught or not) are recorded in cog._counterspy_checked_spy_ids so
    infiltrate_province skips their risk roll. Caught spies are additionally
    recorded in cog._counterspy_caught_spy_ids so infiltrate_province does not
    overwrite their jail current_location.
    """
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "counterspy")

    # Build province → controlled_by lookup
    province_controlled_by: dict[str, str] = {
        p.get("province_name", ""): p.get("controlled_by", "")
        for p in state.provinces
        if p.get("province_name")
    }

    # Ensure the cross-resolver sets exist (initialised in run_resolution; present in tests too)
    if not isinstance(getattr(cog, "_counterspy_checked_spy_ids", None), set):
        cog._counterspy_checked_spy_ids = set()
    if not isinstance(getattr(cog, "_counterspy_caught_spy_ids", None), set):
        cog._counterspy_caught_spy_ids = set()

    # Group counterspies by faction
    by_faction: dict[str, list[dict]] = {}
    for character in characters:
        faction = character.get("faction", "")
        by_faction.setdefault(faction, []).append(character)

    for faction, counterspies in by_faction.items():
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        # Build pool of catchable covert operatives in this faction's controlled territory:
        # infiltrators and ronin actively agitating peasants
        catchable: list[dict] = [
            r
            for r in state.roster
            if r.get("mission") in ("infiltrate_province", "rally_peasants")
            and (r.get("status") or "").lower() not in ("captured", "dead")
            and r.get("faction", "") != faction
            and province_controlled_by.get(r.get("location", ""), "") == faction
        ]

        for counterspy_char in counterspies:
            counterspy_id = counterspy_char.get("discord_id", "")
            if not counterspy_id:
                continue

            counterspy_name = counterspy_char.get("character_name", "Unknown")
            cs_auth = int(counterspy_char.get("authority") or 0)

            if catchable:
                spy = random.choice(catchable)
                catchable.remove(spy)

                spy_discord_id = spy.get("discord_id", "")
                spy_name = spy.get("character_name", "Unknown")
                spy_faction = spy.get("faction", "Unknown")
                spy_province = spy.get("location", "Unknown")

                # Mark spy as targeted — infiltrate_province will skip their risk roll
                if spy_discord_id:
                    cog._counterspy_checked_spy_ids.add(spy_discord_id)

                # Contested authority roll
                spy_auth = int(spy.get("authority") or 0)
                chance = fx.value("catch_chance")
                chance += (cs_auth - spy_auth) * fx.value("catch_per_authority")
                chance = max(0.0, min(100.0, chance))
                roll = random.randint(1, 100)
                caught = roll <= chance

                spy_mission = spy.get("mission", "")
                if caught and spy_discord_id and not game().has("captivity"):
                    cog._counterspy_caught_spy_ids.add(spy_discord_id)
                    home = next(
                        (
                            c.get("capital")
                            for c in state.clans
                            if spy_faction and c.get("clan_name") == spy_faction
                        ),
                        "",
                    )
                    if home:
                        updates.append((spy_discord_id, {"current_location": home}))
                    if spy_mission == "rally_peasants":
                        await _reset_rally_progress(cog.bot.db, spy_discord_id)
                    await cog._post_to_channel(
                        orders_channel,
                        f"**{counterspy_name}** caught **{spy_name}** at work in "
                        f"**{spy_province}** and drove them out.",
                    )
                    await cog._post_to_channel(
                        cog._get_named_channel(
                            f"{spy_faction.lower()}_orders"
                            if spy_faction
                            else "world_decs"
                        ),
                        f"**{spy_name}** was caught in **{spy_province}** and driven "
                        "out. Their work there came to nothing.",
                    )
                elif caught and spy_discord_id:
                    updates.append(
                        (
                            spy_discord_id,
                            {
                                "status": "captured",
                                "capturing_clan": faction,
                            },
                        )
                    )
                    spy["status"] = "captured"  # prevent cross-faction double-capture
                    cog._counterspy_caught_spy_ids.add(spy_discord_id)
                    jail_guild = cog.bot.get_guild(cog.bot.config.guild_id)
                    jail_capital = await _create_jail_thread(
                        cog.bot,
                        jail_guild,
                        spy_discord_id,
                        spy_name,
                        faction,
                        getattr(cog, "_absent_member_ids", None),
                    )
                    if jail_capital:
                        updates.append(
                            (spy_discord_id, {"current_location": jail_capital})
                        )
                    dungeon_location = (
                        f"**{jail_capital}**" if jail_capital else "the capital"
                    )
                    if spy_mission == "rally_peasants":
                        # Reset peasant agitation progress on capture
                        await _reset_rally_progress(cog.bot.db, spy_discord_id)
                        catch_msg = (
                            f"**{counterspy_name}** caught **{spy_name}** (ronin) "
                            f"agitating peasants in **{spy_province}**. "
                            f"They have been brought to the dungeon in {dungeon_location}. "
                            f"The peasant agitation has been suppressed."
                        )
                        notify_msg = (
                            f"**{spy_name}** was captured while rallying peasants in **{spy_province}**. "
                            f"Their progress has been lost."
                        )
                    else:
                        catch_msg = (
                            f"**{counterspy_name}** caught **{spy_name}** of **{spy_faction}** "
                            f"infiltrating **{spy_province}**. "
                            f"They have been brought to the dungeon in {dungeon_location}."
                        )
                        notify_msg = f"**{spy_name}** was captured while infiltrating **{spy_province}**."
                    await cog._post_to_channel(orders_channel, catch_msg)
                    # Notify the target so they know what happened
                    notify_channel_key = (
                        f"{spy_faction.lower()}_orders" if spy_faction else "world_decs"
                    )
                    spy_orders_channel = cog._get_named_channel(notify_channel_key)
                    if not spy_faction:
                        # Ronin have no orders channel — use world_decs
                        spy_orders_channel = cog._get_named_channel("world_decs")
                    await cog._post_to_channel(spy_orders_channel, notify_msg)
                else:
                    await cog._post_to_channel(
                        orders_channel,
                        f"A spy was seen operating in **{spy_province}**, "
                        f"but **{counterspy_name}** could not apprehend them.",
                    )

                # Umpire: full roll details including spy identity regardless of outcome
                outcome_str = "**caught**" if caught else "**missed**"
                umpire_msg = (
                    f"🎲 **Counterspy** | **{counterspy_name}** ({faction}) targets"
                    f" **{spy_name}** ({spy_faction}) in **{spy_province}**"
                    f" | Authority: {cs_auth} vs {spy_auth}"
                    f" | Roll: **{roll}** / Threshold: **{int(chance)}**"
                    f" | Outcome: {outcome_str}"
                )
                umpire_ch = cog._get_named_channel("umpire")
                await cog._post_to_channel(umpire_ch, umpire_msg)
            else:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{counterspy_name}** completed a counter spy mission but found none.",
                )

            fx.apply(updates, counterspy_char)
            await cog._append_mission_log(counterspy_char, state)
            updates.append((counterspy_id, _movement_update(counterspy_char)))

    await fx.settle()
    return updates, messages


def _province_neighbors(province_name: str, connections: list[dict]) -> set[str]:
    neighbors: set[str] = set()
    for edge in connections:
        a, b = edge.get("province_a", ""), edge.get("province_b", "")
        if a == province_name and b:
            neighbors.add(b)
        elif b == province_name and a:
            neighbors.add(a)
    return neighbors


def _provinces_within_hops(start: str, connections: list[dict], hops: int) -> set[str]:
    visited = {start}
    frontier = {start}
    for _ in range(hops):
        next_frontier = set()
        for p in frontier:
            for neighbor in _province_neighbors(p, connections):
                if neighbor not in visited:
                    next_frontier.add(neighbor)
                    visited.add(neighbor)
        frontier = next_frontier
    visited.discard(start)
    return visited


def _has_fortress(province_row: dict, fortress_status: list[dict]) -> bool:
    """Return True if the province has a fortress (determined by fortress_status, not building slots)."""
    province_name = province_row.get("province_name", "")
    return any(
        f.get("province_name") == province_name
        and int(f.get("fortress_level") or 0) >= 1
        for f in fortress_status
    )


def _flee_threshold(
    authority_gap: int,
    loser_has_fortress: bool,
    loser_leads_army: bool,
) -> int:
    """Compute d20 flee threshold for the loser (flee if roll ≤ threshold)."""
    rules = game().contest
    threshold = rules["base_threshold"] - authority_gap * rules["per_authority"]
    if loser_has_fortress:
        threshold += rules["fortress_bonus"]
    if loser_leads_army:
        threshold += rules["army_bonus"]
    return max(rules["threshold_min"], min(rules["threshold_max"], threshold))


def _living_player_daimyo(roster: list[dict], faction: str) -> dict | None:
    """The clan's Daimyo, or None if the title is vacant (dead or NPC holders)."""
    return next(
        (
            r
            for r in roster
            if r.get("faction") == faction
            and (r.get("title") or "").strip().lower() == "daimyo"
            and (r.get("status") or "").lower() != "dead"
            and not is_npc_id(r.get("discord_id", ""))
        ),
        None,
    )


async def resolve_claim_daimyo(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social claim-daimyo.

    Groups usurpers by faction. Highest authority usurper challenges the Daimyo;
    others are silently blocked. Winner gets the Daimyo title and Discord role;
    loser either flees (takes command of a leaderless army outside the capital)
    or is killed (status → 'dead').

    If the clan has no living player Daimyo, the highest-authority player claimant
    takes the vacant title unopposed.
    """
    import discord
    from bot.services.queries import armies as army_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "claim_daimyo")

    guild = cog.bot.get_guild(cog.bot.config.guild_id)
    daimyo_role = (
        discord.utils.get(guild.roles, name=game().leader_title) if guild else None
    )

    world_decs_channel = cog._get_named_channel("world_decs")
    graveyard_channel = cog._get_named_channel("graveyard")
    umpire_channel = cog._get_named_channel("umpire")

    # Group usurpers by faction
    by_faction: dict[str, list[dict]] = {}
    for character in characters:
        faction = character.get("faction", "")
        by_faction.setdefault(faction, []).append(character)

    for faction, usurpers in by_faction.items():
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        # Find the current Daimyo (must be a living player, not an NPC)
        daimyo_char = _living_player_daimyo(state.roster, faction)

        # A sitting Daimyo has nothing to claim, and must not fight themselves
        # (e.g. an umpire gave them the title after they ordered the claim).
        if daimyo_char is not None:
            daimyo_id = daimyo_char.get("discord_id", "")
            for character in usurpers:
                if character.get("discord_id", "") == daimyo_id:
                    await cog._append_mission_log(character, state)
                    updates.append((daimyo_id, _movement_update(character)))
            usurpers = [u for u in usurpers if u.get("discord_id", "") != daimyo_id]
            if not usurpers:
                continue

        # Pick the highest-authority usurper; block the rest
        usurpers_sorted = sorted(
            usurpers,
            key=lambda c: int(c.get("authority") or 0),
            reverse=True,
        )
        if daimyo_char is None:
            # Vacant title: only a player can hold it, so NPCs step aside.
            usurpers_sorted.sort(key=lambda c: is_npc_id(c.get("discord_id", "")))
        usurper = usurpers_sorted[0]
        blocked_usurpers = usurpers_sorted[1:]

        for blocked in blocked_usurpers:
            blocked_id = blocked.get("discord_id", "")
            if not blocked_id:
                continue
            await cog._post_to_channel(
                orders_channel,
                f"**{blocked.get('character_name', 'Unknown')}** attempted to claim the Daimyo title but was outranked by **{usurpers_sorted[0].get('character_name', 'Unknown')}**'s challenge.",
            )
            await cog._append_mission_log(blocked, state)
            updates.append((blocked_id, _movement_update(blocked)))

        usurper_id = usurper.get("discord_id", "")
        if not usurper_id:
            continue

        if daimyo_char is None:
            await cog._append_mission_log(usurper, state)
            updates.append((usurper_id, _movement_update(usurper)))
            if is_npc_id(usurper_id):
                logger.warning(
                    "resolve_claim_daimyo: only NPCs claimed the vacant title of %r",
                    faction,
                )
                continue
            usurper_name = usurper.get("character_name", "Unknown")
            old_title = (usurper.get("title") or "").strip()
            updates.append((usurper_id, {"title": game().leader_title}))
            # Later steps this turn (e.g. battle authority) read the roster.
            usurper["title"] = game().leader_title
            member = guild.get_member(int(usurper_id)) if guild else None
            if member:
                try:
                    if daimyo_role:
                        await member.add_roles(daimyo_role)
                    old_role = (
                        discord.utils.get(guild.roles, name=old_title)
                        if old_title
                        else None
                    )
                    if old_role:
                        await member.remove_roles(old_role)
                except Exception:
                    logger.warning(
                        "resolve_claim_daimyo: could not update roles for %r",
                        usurper_id,
                    )
            await cog._post_to_channel(
                orders_channel,
                f"**{usurper_name}** has taken the vacant Daimyo title.",
            )
            fx.apply(updates, usurper)
            await cog._post_to_channel(
                umpire_channel,
                f"🎲 **Claim Daimyo** | **{usurper_name}** ({faction}) took the "
                "vacant title unopposed.",
            )
            await cog._post_to_channel(
                world_decs_channel,
                f"**{usurper_name}** has claimed the position of Daimyo of clan **{faction}**.",
            )
            continue

        usurper_authority = int(usurper.get("authority") or 0)
        daimyo_authority = int(daimyo_char.get("authority") or 0)

        # Determine winner (coin flip on tie)
        if usurper_authority > daimyo_authority:
            winner, loser = usurper, daimyo_char
        elif daimyo_authority > usurper_authority:
            winner, loser = daimyo_char, usurper
        else:
            if random.random() < 0.5:
                winner, loser = usurper, daimyo_char
            else:
                winner, loser = daimyo_char, usurper

        authority_gap = int(winner.get("authority") or 0) - int(
            loser.get("authority") or 0
        )
        capital = next(
            (
                c.get("capital", "")
                for c in state.clans
                if c.get("clan_name") == faction
            ),
            "",
        )

        loser_name = ""
        jail_capital = None

        # Loser flee check
        loser_province = next(
            (
                p
                for p in state.provinces
                if p.get("province_name") == loser.get("location", "")
            ),
            None,
        )
        loser_fortress = (
            _has_fortress(loser_province, state.fortress_status)
            if loser_province
            else False
        )
        loser_leads_army = any(
            a.get("leader_id") == loser.get("discord_id") for a in state.armies
        )
        threshold = _flee_threshold(authority_gap, loser_fortress, loser_leads_army)
        flee_roll = random.randint(1, 20)
        over = flee_roll - threshold
        loser_flees = over <= -game().contest["flee_margin"]
        loser_captured = not loser_flees and over <= game().contest["capture_margin"]
        # dies if neither
        if loser_captured and not game().has("captivity"):
            loser_flees, loser_captured = True, False

        loser_id = loser.get("discord_id", "")
        winner_id = winner.get("discord_id", "")

        # Apply winner: grant Daimyo title
        if winner_id:
            updates.append((winner_id, {"title": game().leader_title}))
        if guild and daimyo_role and winner_id and not is_npc_id(winner_id):
            winner_member = guild.get_member(int(winner_id))
            if winner_member:
                try:
                    await winner_member.add_roles(daimyo_role)
                except Exception:
                    logger.warning(
                        "resolve_claim_daimyo: could not add Daimyo role to %r",
                        winner_id,
                    )
                # Strip winner's old title role if they held one other than Daimyo.
                winner_old_title = winner.get("title", "").strip()
                if winner_old_title and winner_old_title.lower() != "daimyo":
                    winner_title_role = discord.utils.get(
                        guild.roles, name=winner_old_title
                    )
                    if winner_title_role:
                        try:
                            await winner_member.remove_roles(winner_title_role)
                        except Exception:
                            logger.warning(
                                "resolve_claim_daimyo: could not remove old title role %r from %r",
                                winner_old_title,
                                winner_id,
                            )

        if loser_flees:
            # Apply loser: flee — remove title, clan, and all roles; place in exile
            rebel_faction = f"Rebel {faction}"
            loser_updates: dict = {"title": "", "faction": rebel_faction}
            if loser_leads_army:
                # Loser keeps their army and goes rebel — both character and army change faction
                led_army = next(
                    (a for a in state.armies if a.get("leader_id") == loser_id), None
                )
                if led_army is not None:
                    await army_queries.update_army(
                        cog.bot.db, led_army.get("army_name", ""), clan=rebel_faction
                    )
                    logger.info(
                        "resolve_claim_daimyo: %r flees with army %r as %r",
                        loser.get("character_name"),
                        led_army.get("army_name"),
                        rebel_faction,
                    )
            else:
                # Prefer a leaderless clan army outside the capital
                refuge_army = next(
                    (
                        a
                        for a in state.armies
                        if a.get("clan") == faction
                        and not a.get("leader_id", "")
                        and a.get("location", "") != capital
                    ),
                    None,
                )
                if refuge_army is not None:
                    army_name = refuge_army.get("army_name", "")
                    await army_queries.update_army(
                        cog.bot.db, army_name, leader_id=loser_id, clan=rebel_faction
                    )
                else:
                    # No army — exile to a random province near the capital
                    reachable = _provinces_within_hops(
                        capital,
                        state.province_connections,
                        game().contest["exile_range"],
                    )
                    exile_province = (
                        random.choice(list(reachable)) if reachable else capital
                    )
                    loser_updates["location"] = exile_province
                    loser_updates["current_location"] = exile_province
                    logger.info(
                        "resolve_claim_daimyo: %r exiled to %r (no leaderless army)",
                        loser.get("character_name"),
                        exile_province,
                    )
            if winner is usurper:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{winner.get('character_name', 'Unknown')}** has seized the Daimyo title — **{loser.get('character_name', 'Unknown')}** has fled.",
                )
            else:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{winner.get('character_name', 'Unknown')}** repelled the challenge — **{loser.get('character_name', 'Unknown')}** has fled.",
                )
            if loser_id:
                updates.append((loser_id, loser_updates))
            # Strip Daimyo role, clan role, and any title role from loser
            if guild and loser_id and not is_npc_id(loser_id):
                loser_member = guild.get_member(int(loser_id))
                if loser_member:
                    roles_to_remove = []
                    if daimyo_role:
                        roles_to_remove.append(daimyo_role)
                    clan_role = discord.utils.get(guild.roles, name=faction)
                    if clan_role:
                        roles_to_remove.append(clan_role)
                    loser_title = loser.get("title", "").strip()
                    if loser_title and loser_title.lower() != "daimyo":
                        title_role = discord.utils.get(guild.roles, name=loser_title)
                        if title_role:
                            roles_to_remove.append(title_role)
                    if roles_to_remove:
                        try:
                            await loser_member.remove_roles(*roles_to_remove)
                        except Exception:
                            logger.warning(
                                "resolve_claim_daimyo: could not remove roles from %r",
                                loser_id,
                            )
        elif loser_captured:
            # Apply loser: captured — status=captured, title cleared (Authority kept)
            loser_updates_c = {
                "status": "captured",
                "title": "",
                "capturing_clan": faction,
            }
            loser_name = loser.get("character_name", "Unknown")
            if winner is usurper:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{winner.get('character_name', 'Unknown')}** has seized the Daimyo title — **{loser_name}** was captured.",
                )
            else:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{winner.get('character_name', 'Unknown')}** repelled the challenge — **{loser_name}** was captured.",
                )
            await cog._post_to_channel(
                world_decs_channel,
                f"**{loser_name}** of **{faction}** has been captured.",
            )
            if loser_id:
                updates.append((loser_id, loser_updates_c))
                jail_guild = cog.bot.get_guild(cog.bot.config.guild_id)
                jail_capital = await _create_jail_thread(
                    cog.bot,
                    jail_guild,
                    loser_id,
                    loser_name,
                    faction,
                    getattr(cog, "_absent_member_ids", None),
                )
                if jail_capital:
                    updates.append((loser_id, {"current_location": jail_capital}))
            # Remove Daimyo role only if loser was the Daimyo
            if guild and loser_id and not is_npc_id(loser_id):
                loser_member = guild.get_member(int(loser_id))
                if loser_member:
                    loser_was_daimyo = (
                        loser.get("title", "").strip().lower() == "daimyo"
                    )
                    roles_to_remove = []
                    if daimyo_role and loser_was_daimyo:
                        roles_to_remove.append(daimyo_role)
                    if roles_to_remove:
                        try:
                            await loser_member.remove_roles(*roles_to_remove)
                        except Exception:
                            logger.warning(
                                "resolve_claim_daimyo: could not remove Daimyo role from captured %r",
                                loser_id,
                            )
        else:
            # Apply loser: dies — remove title, clan, and all roles
            loser_updates_d = {"title": "", "faction": "", "status": "dead"}
            loser_slain_name = loser.get("character_name", "Unknown")
            if winner is usurper:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{winner.get('character_name', 'Unknown')}** has seized the Daimyo title — **{loser_slain_name}** was slain in the struggle.",
                )
            else:
                await cog._post_to_channel(
                    orders_channel,
                    f"**{winner.get('character_name', 'Unknown')}** repelled the challenge — **{loser_slain_name}** was slain.",
                )
            await cog._post_to_channel(
                graveyard_channel,
                f"**{loser_slain_name}** of **{faction}** has died.",
            )
            if loser_id:
                updates.append((loser_id, loser_updates_d))
            # Strip Daimyo role, clan role, and any title role from loser
            if guild and loser_id and not is_npc_id(loser_id):
                loser_member = guild.get_member(int(loser_id))
                if loser_member:
                    roles_to_remove = []
                    if daimyo_role:
                        roles_to_remove.append(daimyo_role)
                    clan_role = discord.utils.get(guild.roles, name=faction)
                    if clan_role:
                        roles_to_remove.append(clan_role)
                    loser_title = loser.get("title", "").strip()
                    if loser_title and loser_title.lower() != "daimyo":
                        title_role = discord.utils.get(guild.roles, name=loser_title)
                        if title_role:
                            roles_to_remove.append(title_role)
                    if roles_to_remove:
                        try:
                            await loser_member.remove_roles(*roles_to_remove)
                        except Exception:
                            logger.warning(
                                "resolve_claim_daimyo: could not remove roles from %r",
                                loser_id,
                            )

        # Umpire report
        loser_outcome = (
            "flees" if loser_flees else ("captured" if loser_captured else "dies")
        )
        umpire_msg = (
            f"🎲 **Claim Daimyo** | **{usurper.get('character_name', 'Unknown')}** ({faction})"
            f" vs **{daimyo_char.get('character_name', 'Unknown')}** (Daimyo)"
            f" | Authority: {usurper_authority} vs {daimyo_authority}"
            f" | Winner: **{winner.get('character_name', 'Unknown')}**"
            f" | Loser outcome: {loser_outcome}"
            f" | Flee roll: {flee_roll} / Threshold: {threshold}"
        )
        if loser_captured and jail_capital:
            umpire_msg += f"\n  ↳ **{loser_name}** moved to **{jail_capital}** — jail thread created."
        await cog._post_to_channel(umpire_channel, umpire_msg)

        # World announcement (only when usurper wins)
        if winner is usurper:
            fx.apply(updates, usurper)
            await cog._post_to_channel(
                world_decs_channel,
                f"**{winner.get('character_name', 'Unknown')}** has claimed the position of Daimyo of clan **{faction}**.",
            )

        await cog._append_mission_log(usurper, state)
        # Skip movement reset if usurper was captured — jail location was already set
        # and would be overwritten by _movement_update's current_location field.
        if not (loser is usurper and loser_captured):
            updates.append((usurper_id, _movement_update(usurper)))

    await fx.settle()
    return updates, messages


async def resolve_infamize_clan(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social infamize-clan. Lowers own clan's Reputation; broadcast to world_decs."""
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "infamize_clan")
    world_decs = cog._get_named_channel("world_decs")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue
        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")

        fx.apply(updates, character, reason="Spread shame upon own clan")

        msg = f"**{name}** of **{faction}** has brought shame upon their clan. ({signed(fx.value('reputation'))} Reputation)"
        await cog._post_to_channel(world_decs, msg)
        await cog._append_mission_log(character, state)
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


async def resolve_promote_clan(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social promote-clan. Raises own clan's Reputation; broadcast to world_decs."""
    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "promote_clan")
    world_decs = cog._get_named_channel("world_decs")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue
        name = character.get("character_name", "Unknown")
        faction = character.get("faction", "")

        fx.apply(updates, character, reason="Promote clan honour")

        msg = f"**{name}** of **{faction}** has promoted their clan's honour. ({signed(fx.value('reputation'))} Reputation)"
        await cog._post_to_channel(world_decs, msg)
        await cog._append_mission_log(character, state)
        updates.append((discord_id, _movement_update(character)))

    await fx.settle()
    return updates, messages


def _clan_province_count(faction: str, provinces: list[dict]) -> int:
    return sum(1 for p in provinces if p.get("province_owner") == faction)


def _clan_unit_count(faction: str, armies: list[dict]) -> int:
    return sum(
        game().unit_total(a, game().units) for a in armies if a.get("clan") == faction
    )


async def resolve_claim_shogunate(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social claim-shogunate.

    Claimant must be a Daimyo. If a Shogun exists, claimant's clan must have
    25% more provinces and deployed units, and claimant must have higher Authority
    than the current Shogun. If the Shogun's clan has no living Daimyo, it still
    holds the Shogunate: provinces and units count, authority does not. An
    eliminated clan holds nothing. Multiple claimants: highest province count wins
    (tiebreak: authority).
    """
    import discord
    from bot.services.queries import game_state as gs_queries

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "claim_shogunate")
    lead = fx.value("lead_percent")
    needed_ratio = 1 + lead / 100

    guild = cog.bot.get_guild(cog.bot.config.guild_id)
    shogun_role = (
        discord.utils.get(guild.roles, name=game().supreme_title) if guild else None
    )
    world_decs_channel = cog._get_named_channel("world_decs")
    umpire_channel = cog._get_named_channel("umpire")

    # --- Filter to valid claimants (must be a Daimyo) ---
    valid: list[dict] = []
    for character in characters:
        char_id = character.get("discord_id", "")
        if not char_id:
            continue
        if character.get("title", "").strip().lower() != "daimyo":
            logger.warning(
                "resolve_claim_shogunate: %r is not a Daimyo, skipping",
                character.get("character_name"),
            )
            faction = character.get("faction", "")
            name = character.get("character_name", "Unknown")
            orders_channel = (
                cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
            )
            await cog._post_to_channel(
                orders_channel,
                f"**{name}**'s bid for the Shogunate was rejected — only a Daimyo may claim the Shogunate.",
            )
            await cog._post_to_channel(
                umpire_channel,
                f"⚠️ **Claim Shogunate (Invalid)** | **{name}** ({faction}) attempted to claim the Shogunate but does not hold the Daimyo title.",
            )
            await cog._append_mission_log(character, state)
            updates.append((char_id, _movement_update(character)))
            continue
        valid.append(character)

    if not valid:
        return updates, messages

    # --- Find existing Shogun character (if any) ---
    shogun_faction = state.shogun_clan
    shogun_char = (
        _living_player_daimyo(state.roster, shogun_faction) if shogun_faction else None
    )
    shogunate_held = bool(shogun_faction) and not any(
        c.get("clan_name") == shogun_faction and c.get("eliminated")
        for c in state.clans
    )
    shogun_name = (
        shogun_char.get("character_name", "Unknown") if shogun_char else "no Daimyo"
    )

    # --- Qualify claimants against Shogun requirements ---
    qualified: list[dict] = []
    for character in valid:
        faction = character.get("faction", "")
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )
        char_id = character.get("discord_id", "")

        if shogunate_held:
            clan_provinces = _clan_province_count(faction, state.provinces)
            shogun_provinces = _clan_province_count(shogun_faction, state.provinces)
            clan_units = _clan_unit_count(faction, state.armies)
            shogun_units = _clan_unit_count(shogun_faction, state.armies)
            claimant_authority = int(character.get("authority") or 0)
            shogun_authority = (
                int(shogun_char.get("authority") or 0) if shogun_char else None
            )

            province_ok = clan_provinces >= shogun_provinces * needed_ratio
            units_ok = clan_units >= shogun_units * needed_ratio
            authority_ok = (
                shogun_authority is None or claimant_authority > shogun_authority
            )

            if not (province_ok and units_ok and authority_ok):
                import math

                name = character.get("character_name", "Unknown")
                shortfalls: list[str] = []
                if not province_ok:
                    needed = math.ceil(shogun_provinces * needed_ratio)
                    shortfalls.append(
                        f"— **Provinces**: your clan holds **{clan_provinces}**; the Shogunate holds **{shogun_provinces}** (you need ≥ **{needed}**)"
                    )
                if not units_ok:
                    shortfalls.append(
                        f"— **Deployed forces**: your **{clan_units}** deployed units did not outnumber the Shogunate's forces by the required {lead}%"
                    )
                if not authority_ok:
                    shortfalls.append(
                        f"— **Authority**: your Authority of **{claimant_authority}** did not exceed the Shogun's"
                    )
                shortfall_str = "\n".join(shortfalls)
                await cog._post_to_channel(
                    orders_channel,
                    f"**{name}**'s bid for the Shogunate has failed.\n"
                    f"To challenge the Shogunate your clan must control {lead}% more provinces and deploy {lead}% more forces than the reigning clan, and you must hold higher Authority than the current Shogun.\n"
                    f"{shortfall_str}",
                )
                # Notify the Shogun's orders channel — province count is public; auth/units are not
                shogun_orders_channel = cog._get_named_channel(
                    f"{shogun_faction.lower()}_orders"
                )
                await cog._post_to_channel(
                    shogun_orders_channel,
                    f"**{name}** of clan **{faction}** made a bid for the Shogunate but fell short of the required strength. "
                    f"They controlled **{clan_provinces}** province(s). The Shogunate remains secure.",
                )
                # Umpire gets full numbers for both sides
                umpire_checks = (
                    f"Provinces: {clan_provinces} vs {shogun_provinces} (need ≥ {shogun_provinces * needed_ratio:.2f}) → {'✅' if province_ok else '❌'} | "
                    f"Units: {clan_units} vs {shogun_units} (need ≥ {shogun_units * needed_ratio:.2f}) → {'✅' if units_ok else '❌'} | "
                    f"Authority: {claimant_authority} vs {'vacant' if shogun_authority is None else shogun_authority} → {'✅' if authority_ok else '❌'}"
                )
                await cog._post_to_channel(
                    umpire_channel,
                    f"⚔️ **Claim Shogunate (Threshold Failure)** | **{name}** ({faction}) vs Shogun **{shogun_name}** ({shogun_faction})\n  {umpire_checks}",
                )
                await cog._append_mission_log(character, state)
                updates.append((char_id, _movement_update(character)))
                continue

        qualified.append(character)

    if not qualified:
        return updates, messages

    # --- Among qualified claimants, highest province count wins (tiebreak: authority) ---
    winner = max(
        qualified,
        key=lambda c: (
            _clan_province_count(c.get("faction", ""), state.provinces),
            int(c.get("authority") or 0),
        ),
    )
    losers = [c for c in qualified if c is not winner]

    winner_faction = winner.get("faction", "")
    winner_id = winner.get("discord_id", "")
    winner_provinces = _clan_province_count(winner_faction, state.provinces)

    for character in losers:
        char_id = character.get("discord_id", "")
        loser_faction = character.get("faction", "")
        loser_name = character.get("character_name", "Unknown")
        loser_provinces = _clan_province_count(loser_faction, state.provinces)
        orders_channel = cog._get_named_channel(f"{loser_faction.lower()}_orders")
        await cog._post_to_channel(
            orders_channel,
            f"**{loser_name}**'s bid for the Shogunate was surpassed. "
            f"**{winner.get('character_name', 'Unknown')}** of clan **{winner_faction}** secured the Shogunate, "
            f"controlling **{winner_provinces}** province(s) to your **{loser_provinces}**.",
        )
        await cog._append_mission_log(character, state)
        if char_id:
            updates.append((char_id, _movement_update(character)))

    # --- Strip previous Shogun's Discord role (title stays as Daimyo) ---
    if shogunate_held and shogun_faction != winner_faction:
        prev_shogun_orders = cog._get_named_channel(f"{shogun_faction.lower()}_orders")
        await cog._post_to_channel(
            prev_shogun_orders,
            f"**{winner.get('character_name', 'Unknown')}** of clan **{winner_faction}** has seized the Shogunate. "
            f"Clan **{shogun_faction}** has lost the title.",
        )
        if (
            guild
            and shogun_role
            and shogun_char
            and shogun_char.get("discord_id") != winner_id
        ):
            prev_member = guild.get_member(int(shogun_char["discord_id"]))
            if prev_member:
                try:
                    await prev_member.remove_roles(shogun_role)
                except Exception:
                    logger.warning(
                        "resolve_claim_shogunate: could not remove Shogun role from %r",
                        shogun_char.get("discord_id"),
                    )

    # --- Grant winner the Shogunate ---
    # Update shogun_clan in DB and in-memory
    await gs_queries.set_shogun(cog.bot.db, winner_faction)
    state.shogun_clan = winner_faction

    if guild and shogun_role and winner_id and not is_npc_id(winner_id):
        winner_member = guild.get_member(int(winner_id))
        if winner_member:
            try:
                await winner_member.add_roles(shogun_role)
            except Exception:
                logger.warning(
                    "resolve_claim_shogunate: could not add Shogun role to %r",
                    winner_id,
                )

    await cog._post_to_channel(
        world_decs_channel,
        f"**{winner.get('character_name', 'Unknown')}** of clan **{winner_faction}** has claimed the Shogunate!",
    )

    winner_orders_channel = cog._get_named_channel(f"{winner_faction.lower()}_orders")
    await cog._post_to_channel(
        winner_orders_channel,
        f"**{winner.get('character_name', 'Unknown')}** has claimed the Shogunate for clan **{winner_faction}**! ({signed(fx.value('authority'))} Authority)",
    )

    # Umpire report
    winner_units = _clan_unit_count(winner_faction, state.armies)
    winner_authority = int(winner.get("authority") or 0)
    if shogun_char:
        prev_shogun_provinces = _clan_province_count(shogun_faction, state.provinces)
        prev_shogun_units = _clan_unit_count(shogun_faction, state.armies)
        prev_shogun_authority = int(shogun_char.get("authority") or 0)
        prev_shogun_str = (
            f"**{shogun_char.get('character_name', 'Unknown')}** ({shogun_faction})"
            f" — Provinces: {prev_shogun_provinces}, Units: {prev_shogun_units}, Authority: {prev_shogun_authority}"
        )
    elif shogunate_held:
        prev_shogun_str = f"{shogun_faction} (no Daimyo)"
    else:
        prev_shogun_str = "none"
    umpire_msg = (
        f"🎲 **Claim Shogunate** | Winner: **{winner.get('character_name', 'Unknown')}** ({winner_faction})"
        f" — Provinces: {winner_provinces}, Units: {winner_units}, Authority: {winner_authority}"
        f" | Previous Shogun: {prev_shogun_str}"
    )
    await cog._post_to_channel(umpire_channel, umpire_msg)

    await cog._append_mission_log(winner, state)
    if winner_id:
        fx.apply(updates, winner)
        updates.append((winner_id, _movement_update(winner)))

    await fx.settle()
    return updates, messages


async def resolve_track_down(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social track-down. Reveals target's current location, mission, and end-of-turn location."""
    from bot.cogs.resolvers import _ends_turn_at

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "track_down")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        faction = character.get("faction") or ""
        target_ref = character.get("order_meta", "").strip()
        orders_channel = (
            cog._get_named_channel(f"{faction.lower()}_orders") if faction else None
        )

        # The command stores the target's discord_id (autocomplete value); fall
        # back to a character-name match for free-typed targets.
        target_char = next(
            (r for r in state.roster if r.get("discord_id") == target_ref), None
        ) or next(
            (
                r
                for r in state.roster
                if (r.get("character_name") or "").lower() == target_ref.lower()
            ),
            None,
        )
        target_name = (
            target_char.get("character_name") or target_ref
            if target_char
            else target_ref
        )

        if not target_char:
            await cog._post_to_channel(
                orders_channel,
                f"**{name}** attempted to track down **{target_name}** but no such character was found.",
            )
        else:
            target_faction = target_char.get("faction", "Unknown")
            last_location = target_char.get("current_location", "Unknown")
            mission = target_char.get("mission", "idle") or "idle"
            end_location = _ends_turn_at(target_char) or last_location
            report = (
                f"**{name}** tracked down **{target_name}** ({target_faction}):\n"
                f"• Last known location: **{last_location}**\n"
                f"• Mission this turn: **{mission}**\n"
                f"• End-of-turn location: **{end_location}**"
            )
            await cog._post_to_channel(orders_channel, report)
            fx.apply(updates, character)

        await cog._append_mission_log(character, state)
        updates.append((discord_id, {"location": "", "mission": "", "order_meta": ""}))

    await fx.settle()
    return updates, messages


async def _reset_rally_progress(db, discord_id: str) -> None:
    """Delete any rally-peasants progress row for this ronin."""
    async with db.acquire() as conn:
        await conn.execute(
            "DELETE FROM rally_peasants_progress WHERE discord_id = $1", discord_id
        )


async def _get_or_create_clan_channel(guild, name: str, overwrites: dict):
    """Return the text channel named `name` with `overwrites` applied, creating it if absent."""
    import discord

    existing = discord.utils.get(guild.text_channels, name=name)
    if existing:
        await existing.edit(overwrites=overwrites)
        return existing
    return await guild.create_text_channel(name=name, overwrites=overwrites)


async def resolve_rally_peasants(
    cog: "ResolversCog",
    characters: list[dict],
    state: "GameState",
) -> tuple[list[tuple[str, dict]], list[str]]:
    """Resolve /social rally-peasants.

    Multi-attempt mechanic: the ronin must agitate the same province across
    multiple turns before the rebellion triggers. Threshold depends on the
    controlling clan's reputation tier (the pack's `rebellion` settings).
    Each attempt notifies the controlling clan. Progress resets if the ronin
    moves to a different province. Counterspy can catch and capture the ronin,
    which also resets their progress.
    """
    import discord

    from bot.services.queries import (
        armies as army_queries,
        characters as char_queries,
        provinces as prov_queries,
    )

    updates: list[tuple[str, dict]] = []
    messages: list[str] = []
    fx = OrderEffects(cog, state, "rally_peasants")

    for character in characters:
        discord_id = character.get("discord_id", "")
        if not discord_id:
            continue

        name = character.get("character_name", "Unknown")
        province_name = character.get("location", "")
        clan_name = (character.get("order_meta") or "").strip()
        ronin_authority = int(character.get("authority") or 0)
        umpire_channel = cog._get_named_channel("umpire")

        # Counterspy resolves earlier in the same pass and may have captured this ronin.
        # Their progress is already reset and they've been notified — just clear the order.
        status = (character.get("status") or "").lower()
        if status in ("captured", "dead") or discord_id in getattr(
            cog, "_counterspy_caught_spy_ids", set()
        ):
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        if character.get("used_rally_peasants"):
            await cog._post_to_channel(
                umpire_channel,
                f"**{name}** attempted to rally peasants but has already successfully founded a clan this game.",
            )
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        if not clan_name:
            await cog._post_to_channel(
                umpire_channel,
                f"**{name}** attempted to rally peasants but no clan name was provided.",
            )
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        province_row = next(
            (p for p in state.provinces if p.get("province_name") == province_name),
            None,
        )
        if not province_row:
            await cog._post_to_channel(
                umpire_channel,
                f"**{name}** attempted to rally peasants at **{province_name}** but province not found.",
            )
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        controlling_clan = province_row.get("controlled_by", "") or ""

        # Some reputation tiers can't be rebelled against (0 attempts)
        controlling_tier = ""
        if controlling_clan:
            from bot.cogs.resolvers import _reputation_tier

            controlling_clan_row = next(
                (c for c in state.clans if c.get("clan_name") == controlling_clan),
                None,
            )
            controlling_rep = int(
                (controlling_clan_row or {}).get("reputation_score") or 0
            )
            controlling_tier = _reputation_tier(controlling_rep)
            if not game().rally_attempts(controlling_tier):
                await cog._post_to_channel(
                    umpire_channel,
                    f"**{name}** failed to rally peasants in **{province_name}** — "
                    f"**{controlling_clan}** is {controlling_tier} and cannot be targeted by Rally Peasants.",
                )
                updates.append(
                    (discord_id, {"location": "", "mission": "", "order_meta": ""})
                )
                continue

        controlling_daimyo = next(
            (
                r
                for r in state.roster
                if r.get("faction") == controlling_clan
                and r.get("title") == game().leader_title
                and r.get("status", "").lower() not in ("dead", "captured")
            ),
            None,
        )
        controlling_authority = int((controlling_daimyo or {}).get("authority") or 0)
        if ronin_authority <= controlling_authority:
            await cog._post_to_channel(
                umpire_channel,
                f"**{name}** failed to rally peasants in **{province_name}** — "
                f"authority ({ronin_authority}) did not exceed the controlling Daimyo's ({controlling_authority}).",
            )
            try:
                from bot.cogs.letters import _get_or_create_personal_thread

                personal_thread = await _get_or_create_personal_thread(
                    cog.bot, discord_id, name
                )
                await personal_thread.send(
                    f"Your attempt to rally peasants in **{province_name}** failed — "
                    f"your Authority ({ronin_authority}) did not exceed the controlling Daimyo's ({controlling_authority})."
                )
            except Exception:
                logger.exception(
                    "resolve_rally_peasants: failed to notify %s via personal thread",
                    discord_id,
                )
            if controlling_clan:
                target_orders = cog._get_named_channel(
                    f"{controlling_clan.lower()}_orders"
                )
                await cog._post_to_channel(
                    target_orders,
                    f"A ronin attempted to rally peasants against your clan in **{province_name}** but lacked sufficient Authority.",
                )
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        # Court building blocks rally_peasants entirely
        has_court = province_row and any(
            game().is_building(province_row.get(slot), "seat")
            for slot in (
                "building_slot_1",
                "building_slot_2",
                "building_slot_3",
                "building_slot_4",
                "building_slot_5",
            )
        )
        if has_court:
            await cog._post_to_channel(
                umpire_channel,
                f"**{name}** attempted to rally peasants in **{province_name}** — BLOCKED by a Court.",
            )
            if controlling_clan:
                clan_orders_ch = cog._get_named_channel(
                    f"{controlling_clan.lower()}_orders"
                )
                await cog._post_to_channel(
                    clan_orders_ch,
                    f"A rally attempt in **{province_name}** was thwarted by your Court.",
                )
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        # --- Multi-attempt progress tracking ---
        threshold = game().rally_attempts(controlling_tier)

        async with cog.bot.db.acquire() as conn:
            progress_row = await conn.fetchrow(
                "SELECT province, attempt_count FROM rally_peasants_progress WHERE discord_id = $1",
                discord_id,
            )
            stored_province = progress_row["province"] if progress_row else None
            if stored_province != province_name:
                # Moved to a different province — reset progress
                await conn.execute(
                    """
                    INSERT INTO rally_peasants_progress (discord_id, province, attempt_count)
                    VALUES ($1, $2, 1)
                    ON CONFLICT (discord_id) DO UPDATE
                        SET province = EXCLUDED.province, attempt_count = 1
                    """,
                    discord_id,
                    province_name,
                )
                attempt_count = 1
            else:
                await conn.execute(
                    """
                    UPDATE rally_peasants_progress
                    SET attempt_count = attempt_count + 1
                    WHERE discord_id = $1
                    """,
                    discord_id,
                )
                attempt_count = (progress_row["attempt_count"] or 0) + 1

        fx.apply(updates, character)

        # Notify the controlling clan that peasants are restless
        if controlling_clan:
            clan_orders_ch = cog._get_named_channel(
                f"{controlling_clan.lower()}_orders"
            )
            await cog._post_to_channel(
                clan_orders_ch,
                f"The peasants in **{province_name}** are agitated.",
            )

        await cog._post_to_channel(
            umpire_channel,
            f"🌾 **Rally Peasants** | **{name}** agitates **{province_name}** "
            f"(attempt {attempt_count}/{threshold}, targeting **{controlling_clan or 'uncontrolled'}**).",
        )

        if attempt_count < threshold:
            # Not enough attempts yet — clear mission and wait for next turn
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        # Another ronin may have founded a clan with this name earlier in this pass
        # (the order-time uniqueness check can't see same-turn rebellions).
        if any(
            (c.get("clan_name") or "").lower() == clan_name.lower() for c in state.clans
        ):
            await cog._post_to_channel(
                umpire_channel,
                f"**{name}** reached the rally threshold in **{province_name}** but a clan "
                f"named **{clan_name}** already exists — rebellion not triggered, progress kept.",
            )
            try:
                from bot.cogs.letters import _get_or_create_personal_thread

                personal_thread = await _get_or_create_personal_thread(
                    cog.bot, discord_id, name
                )
                await personal_thread.send(
                    f"The peasants of **{province_name}** are ready to rise, but a clan named "
                    f"**{clan_name}** already exists. Order Rally Peasants again with a different name."
                )
            except Exception:
                logger.exception(
                    "resolve_rally_peasants: failed to notify %s via personal thread",
                    discord_id,
                )
            # Keep progress at threshold so the next attempt (with a new name) triggers.
            async with cog.bot.db.acquire() as conn:
                await conn.execute(
                    "UPDATE rally_peasants_progress SET attempt_count = attempt_count - 1 WHERE discord_id = $1",
                    discord_id,
                )
            updates.append(
                (discord_id, {"location": "", "mission": "", "order_meta": ""})
            )
            continue

        # Threshold reached — trigger rebellion
        await _reset_rally_progress(cog.bot.db, discord_id)

        # Create clan row
        async with cog.bot.db.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO clans (clan_name, treasury_mon, capital)
                VALUES ($1, 0, $2)
                ON CONFLICT (clan_name) DO NOTHING
                """,
                clan_name,
                province_name,
            )
        new_clan_row = {
            "clan_name": clan_name,
            "treasury_mon": 0,
            "capital": province_name,
            "reputation_score": 0,
        }
        state.clans.append(new_clan_row)

        # Create Discord role and channels. @everyone is hidden; the clan role and
        # the bot itself get access. _sync_player_roles grants the role to the new
        # Daimyo at the end of resolution.
        guild = next((g for g in cog.bot.guilds), None)
        orders_ch_id = None
        team_chat_ch_id = None
        role_id = None
        if guild:
            try:
                # Reuse a role/channels left behind by an earlier, failed run so
                # a re-resolve doesn't create duplicates (role lookup is by name).
                role = discord.utils.get(
                    guild.roles, name=clan_name
                ) or await guild.create_role(name=clan_name)
                role_id = role.id
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(view_channel=False),
                    role: discord.PermissionOverwrite(
                        view_channel=True, send_messages=True
                    ),
                    guild.me: discord.PermissionOverwrite(
                        view_channel=True, send_messages=True
                    ),
                }
                channel_slug = clan_name.lower().replace(" ", "-")
                orders_ch = await _get_or_create_clan_channel(
                    guild, f"{channel_slug}-orders", overwrites
                )
                orders_ch_id = orders_ch.id
                team_chat_ch = await _get_or_create_clan_channel(
                    guild, f"{channel_slug}-team-chat", overwrites
                )
                team_chat_ch_id = team_chat_ch.id
            except Exception as discord_err:
                logger.warning(
                    "resolve_rally_peasants: Discord channel/role creation failed for %r: %s",
                    clan_name,
                    discord_err,
                )

        # Register channels under the same config keys static clans use, so
        # {clan}_orders / {clan}_team_chat lookups reach the new clan.
        # bot/core.py re-registers these from the clans table on startup.
        if orders_ch_id:
            cog.bot.config.channels[f"{clan_name.lower()}_orders"] = orders_ch_id
        if team_chat_ch_id:
            cog.bot.config.channels[f"{clan_name.lower()}_team_chat"] = team_chat_ch_id
        new_clan_row.update(
            orders_channel_id=orders_ch_id,
            team_chat_channel_id=team_chat_ch_id,
            discord_role_id=role_id,
        )

        # Store Discord IDs in clan row
        async with cog.bot.db.acquire() as conn:
            await conn.execute(
                """
                UPDATE clans SET orders_channel_id = $2, team_chat_channel_id = $3,
                    discord_role_id = $4
                WHERE clan_name = $1
                """,
                clan_name,
                orders_ch_id,
                team_chat_ch_id,
                role_id,
            )

        # Assign character as Daimyo of new clan
        await char_queries.update_character(
            cog.bot.db,
            discord_id,
            faction=clan_name,
            title=game().leader_title,
            used_rally_peasants=True,
        )
        character["faction"] = clan_name
        character["title"] = game().leader_title

        # Convert province manpower into rebel army using the province's levy type.
        manpower = int(province_row.get("manpower_stockpile_current") or 0)
        levy_units = manpower * game().rebellion["levies_per_manpower"]
        unit_type = province_row.get("unit_produced_type", "")
        default_levy = game().default_levy
        levy_column = unit_type if unit_type in game().levies else default_levy
        # Every rebellion also raises a base of the default levy on top of the province
        # levy, so a clan founded in a drained province isn't eliminated (no army,
        # no control) the same turn.
        army_name = f"{clan_name} Army"
        army_data = {
            "army_name": army_name,
            "clan": clan_name,
            "location": province_name,
            **dict.fromkeys(game().units, 0),
        }
        army_data[levy_column] = levy_units
        army_data[default_levy] += game().rebellion["levies"]
        await army_queries.create_army(cog.bot.db, army_data)
        # Battles run later this pass off state.armies — add the rebels so they
        # fight (or occupy) this turn rather than sitting out until next turn.
        if not any(a.get("army_name") == army_name for a in state.armies):
            state.armies.append(
                {
                    **army_data,
                    "leader_id": "",
                    "retreated": False,
                }
            )
        await prov_queries.update_province(
            cog.bot.db, province_name, manpower_stockpile_current=0
        )
        province_row["manpower_stockpile_current"] = 0

        # The new clan needs a knowledge row, or downstream resolvers crash.
        from bot.services.queries import knowledge as know_queries

        async with cog.bot.db.acquire() as conn:
            blank = await know_queries.create_clan_knowledge(conn, clan_name)
        if not any(k.get("clan") == clan_name for k in state.knowledge):
            state.knowledge.append(blank)

        # Set province ownership to new clan but leave controlled_by unchanged.
        # The rebel army's presence in the province will trigger the normal
        # battle/occupation path — if the old clan has defenders they can fight
        # and retreat to the fortress; if not, occupation grants control naturally.
        await prov_queries.update_province(
            cog.bot.db,
            province_name,
            province_owner=clan_name,
        )
        province_row["province_owner"] = clan_name

        # A rebellion is an open war with the controlling clan. Record it before
        # battles resolve so the rebel army doesn't take undeclared-war penalties.
        # No ally cascade: the controller's allies aren't forced to choose a side.
        msg = f"**{name}** has rallied the people of **{province_name}** and founded **{clan_name}**!"
        if controlling_clan and controlling_clan != "NPC":
            from bot.cogs.resolvers import _absolute_turn
            from bot.services.queries import diplomacy as diplo_queries
            from bot.services.queries import logs as log_queries

            abs_turn = _absolute_turn(state.current_year, state.current_turn)
            await diplo_queries.set_relation(
                cog.bot.db,
                clan_name,
                controlling_clan,
                "at_war",
                established_turn=abs_turn,
                declared_by=clan_name,
            )
            clan_a, clan_b = sorted([clan_name, controlling_clan])
            state.clan_relations.append(
                {
                    "clan_a": clan_a,
                    "clan_b": clan_b,
                    "state": "at_war",
                    "established_turn": abs_turn,
                    "combats_fought": 0,
                    "declared_by": clan_name,
                }
            )
            await log_queries.append_diplo_log(
                cog.bot.db,
                turn=state.current_turn,
                year=state.current_year,
                clan=clan_name,
                target=controlling_clan,
                action_type="rebellion",
                event="applied",
            )
            msg += f" They are at **WAR** with **{controlling_clan}**."
        await cog._post_to_channel(cog._get_named_channel("world_decs"), msg)
        await cog._append_mission_log(character, state)
        updates.append((discord_id, {"location": "", "mission": "", "order_meta": ""}))

    await fx.settle()
    return updates, messages
