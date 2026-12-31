from __future__ import annotations
import asyncio
import logging
import random
import discord
from discord import app_commands
from discord.ext import commands
from bot.game import game
from bot.checks import require_unlocked
from bot.cogs._order_base import OrderBase, describe_order
from bot.cogs import _jail
from bot.cogs.resolvers import _create_jail_thread

CLEAR_ORDERS_MISSION = "clear_clan_orders"


logger = logging.getLogger(__name__)


class ClearOrdersConfirmView(discord.ui.View):
    """Confirm/cancel buttons for /clan clear-orders."""

    def __init__(self, cog: "StatusCog", daimyo: dict) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.daimyo = daimyo

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return str(interaction.user.id) == self.daimyo.get("discord_id")

    @discord.ui.button(label="Clear all clan orders", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.stop()
        try:
            message = await self.cog._clear_clan_orders(self.daimyo)
        except Exception as e:
            message = f"Error: {e}"
        await interaction.response.edit_message(content=message, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.stop()
        await interaction.response.edit_message(
            content="Cancelled — no orders were cleared.", view=None
        )


def _title_requirement(title: str) -> tuple[str, int] | None:
    """(tech column, minimum level) for an assignable title, or None."""
    officer = next((o for o in game().officers if o.name == title), None)
    return next(iter(officer.requires.items()), None) if officer else None


def _fmt_stockpile(current: str, cap: str, regen: str) -> str:
    return f"{current} / {cap} (+{regen})"


def _add_province_stockpile_fields(embed: discord.Embed, p: dict) -> None:
    """Add Tax and Manpower stockpile fields to a province embed."""
    embed.add_field(
        name="Tax",
        value=_fmt_stockpile(
            p.get("tax_stockpile_current", "0"),
            p.get("tax_stockpile_cap", "0"),
            p.get("tax_regen_per_turn", "0"),
        ),
        inline=True,
    )
    mon_bonus = p.get("mon_bonus", "")
    if mon_bonus not in (None, ""):
        embed.add_field(name="Mon Bonus", value=str(mon_bonus), inline=True)

    embed.add_field(
        name="Manpower",
        value=_fmt_stockpile(
            p.get("manpower_stockpile_current", "0"),
            p.get("manpower_stockpile_cap", "0"),
            p.get("manpower_regen_per_turn", "0"),
        ),
        inline=True,
    )
    levy_bonus = p.get("levy_bonus", "")
    if levy_bonus not in (None, ""):
        embed.add_field(name="Levy Bonus", value=str(levy_bonus), inline=True)


# (db column, display label)
_STATUS_FIELDS: list[tuple[str, str]] = [
    ("character_name", "Character"),
    ("faction", "Faction"),
    ("title", "Title"),
    ("current_location", "Current Location"),
    ("mission", "Mission"),
    ("location", "Mission Location"),
    ("order_meta", "Order Details"),
    ("authority", "Authority"),
    ("status", "Status"),
]


class StatusCog(OrderBase):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    player_group = app_commands.Group(name="player", description="Player commands.")
    clan_group = app_commands.Group(name="clan", description="Clan commands.")

    @player_group.command(
        name="register", description="Register yourself on the roster."
    )
    @require_unlocked()
    async def player_register(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters, clans, reference

            user_id = str(interaction.user.id)
            nickname = interaction.user.display_name
            user_role_names = [r.name for r in interaction.user.roles]

            # Match user roles against clan list and titles — fetch both concurrently
            clan_records, all_titles = await asyncio.gather(
                clans.get_all_clans(self.bot.db),
                reference.get_all_titles(self.bot.db),
            )

            clan_names = {
                r.get("clan_name", "") for r in clan_records if r.get("clan_name")
            }
            matching_clans = [r for r in user_role_names if r in clan_names]

            if len(matching_clans) > 1:
                await interaction.followup.send(
                    f"You have multiple clan roles ({', '.join(matching_clans)}). "
                    "Please contact an admin to resolve this.",
                    ephemeral=True,
                )
                return

            faction = matching_clans[0] if matching_clans else ""

            title_names = set(all_titles)
            matching_titles = [r for r in user_role_names if r in title_names]
            title = matching_titles[0] if matching_titles else ""

            existing = await characters.get_character(self.bot.db, user_id)
            # Where orders need presence, a new character must start somewhere.
            start = {}
            if existing is None and faction and game().require_presence:
                clan_row = next(
                    r for r in clan_records if r.get("clan_name") == faction
                )
                start["current_location"] = clan_row.get("capital") or ""
            await characters.upsert_character(
                self.bot.db,
                user_id,
                character_name=nickname,
                faction=faction,
                title=title,
                **start,
            )

            if existing is not None:
                await interaction.followup.send(
                    "Your roster entry has been updated.", ephemeral=True
                )
            else:
                await interaction.followup.send(
                    "You have been registered on the roster.", ephemeral=True
                )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @player_group.command(name="status", description="Check your status.")
    @require_unlocked()
    async def player_status(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() == "captured":
                await self._send_captive_panel(interaction, row)
                return
            if row.get("status", "").lower() == "dead":
                await interaction.followup.send(
                    "Your character is dead and cannot take actions.",
                    ephemeral=True,
                )
                return

            embed = discord.Embed(
                title="Player Status",
                color=discord.Color.blurple(),
            )
            for col, label in _STATUS_FIELDS:
                value = row.get(col)
                if value not in (None, ""):
                    embed.add_field(name=label, value=str(value), inline=True)

            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @player_group.command(
        name="escape",
        description="Prisoners: try to escape (once per year). Odds rise each resolve and with Authority.",
    )
    @require_unlocked()
    async def player_escape(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() != "captured":
                await interaction.followup.send(
                    "You are not a prisoner.", ephemeral=True
                )
                return
            await self._send_captive_panel(interaction, row)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @app_commands.command(
        name="time", description="Display the current turn, season, and year."
    )
    @require_unlocked()
    async def time(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import game_state as gs_queries
            from bot.cogs.state import _season_for_turn

            state = await gs_queries.get_game_state(self.bot.db)
            turn = state["current_turn"] if state else 0
            year = state["current_year"] if state else 0
            season = _season_for_turn(turn) if state else "—"

            embed = discord.Embed(title="Current Time", color=discord.Color.teal())
            embed.add_field(name="Turn", value=str(turn) if state else "—", inline=True)
            embed.add_field(name="Season", value=season, inline=True)
            embed.add_field(name="Year", value=str(year) if state else "—", inline=True)
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(name="treasury", description="Check your clan's treasury.")
    @require_unlocked()
    async def clan_treasury(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters, clans

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            faction = row.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            clan_row = await clans.get_clan(self.bot.db, faction)
            if clan_row is None:
                await interaction.followup.send(
                    f"Clan '{faction}' not found in the clan tracker.", ephemeral=True
                )
                return

            embed = discord.Embed(
                title=f"{faction} Clan Treasury", color=discord.Color.gold()
            )
            treasury = clan_row.get("treasury_mon", "")
            if treasury not in (None, ""):
                embed.add_field(name="Mon", value=str(treasury), inline=True)

            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(
        name="reputation", description="Check your clan's reputation score and tier."
    )
    @require_unlocked()
    async def clan_reputation(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters, clans
            from bot.cogs.resolvers import _reputation_tier

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            faction = row.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            clan_row = await clans.get_clan(self.bot.db, faction)
            if clan_row is None:
                await interaction.followup.send(
                    f"Clan '{faction}' not found in the clan tracker.", ephemeral=True
                )
                return

            rep_score = int((clan_row or {}).get("reputation_score") or 0)
            rep_tier = _reputation_tier(rep_score)
            embed = discord.Embed(
                title=f"{faction} Reputation", color=discord.Color.blue()
            )
            embed.add_field(
                name="Reputation",
                value=f"{rep_score:+d} ({rep_tier.capitalize()})",
                inline=True,
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(name="members", description="List members of your clan.")
    @require_unlocked()
    async def clan_members(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            faction = row.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            all_rows = await characters.get_all_characters(self.bot.db)
            members = [r for r in all_rows if r.get("faction") == faction]

            embed = discord.Embed(
                title=f"{faction} Members", color=discord.Color.green()
            )
            lines = []
            for m in members:
                character = m.get("character_name", "")
                location = m.get("location", "")
                title = m.get("title", "")
                parts = [p for p in [character, location, title] if p]
                lines.append(" — ".join(parts))

            embed.description = "\n".join(lines) if lines else "No members found."
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(
        name="check-knowledge",
        description="Check your clan's knowledge and tech levels.",
    )
    @require_unlocked()
    async def clan_check_knowledge(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters, knowledge

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            faction = row.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            k_row = await knowledge.get_clan_knowledge(self.bot.db, faction)
            if k_row is None:
                await interaction.followup.send(
                    f"No knowledge data found for **{faction}**.", ephemeral=True
                )
                return

            from bot.cogs.tech_selection import _calc_techs_unlocked, add_tree_levels
            from bot.services.queries import clans

            raw_knowledge = int(k_row.get("knowledge") or 0)
            techs_unlocked = _calc_techs_unlocked(raw_knowledge)
            allocated = sum(int(k_row.get(t) or 0) for t in game().trees)

            clan_row = await clans.get_clan(self.bot.db, faction)
            fortress_points = int((clan_row or {}).get("fortress_points") or 0)

            embed = discord.Embed(
                title=f"{faction} Knowledge", color=discord.Color.blurple()
            )
            embed.add_field(name="knowledge", value=str(raw_knowledge), inline=True)
            embed.add_field(
                name="techs_unlocked", value=str(techs_unlocked), inline=True
            )
            embed.add_field(
                name="techs_remaining",
                value=str(techs_unlocked - allocated),
                inline=True,
            )
            embed.add_field(
                name="fortress_points", value=str(fortress_points), inline=True
            )
            add_tree_levels(embed, k_row)

            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(name="holdings", description="List your clan's provinces.")
    @require_unlocked()
    async def clan_holdings(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters, clans, provinces

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            faction = row.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            clan_row, all_provinces = await asyncio.gather(
                clans.get_clan(self.bot.db, faction),
                provinces.get_all_provinces(self.bot.db),
            )
            capital = clan_row.get("capital", "") if clan_row else ""
            holdings = [p for p in all_provinces if p.get("province_owner") == faction]
            controlled = [
                p
                for p in all_provinces
                if p.get("controlled_by") == faction
                and p.get("province_owner") != faction
            ]

            embed = discord.Embed(
                title=f"{faction} Holdings", color=discord.Color.dark_green()
            )
            lines = []
            for p in holdings:
                name = p.get("province_name", "")
                coastal = p.get("coastal", False)
                coastal_str = "Coastal" if coastal else ""
                parts = [
                    s
                    for s in [
                        name + (" (Capital)" if name and name == capital else ""),
                        p.get("province_terrain", ""),
                        p.get("rgo_type", ""),
                        p.get("province_type", ""),
                        coastal_str,
                    ]
                    if s
                ]
                lines.append(" — ".join(parts))

            for p in controlled:
                name = p.get("province_name", "")
                coastal = p.get("coastal", False)
                coastal_str = "Coastal" if coastal else ""
                owner = p.get("province_owner", "?")
                parts = [
                    s
                    for s in [
                        f"{name} (Controlled, owned by {owner})",
                        p.get("province_terrain", ""),
                        p.get("rgo_type", ""),
                        p.get("province_type", ""),
                        coastal_str,
                    ]
                    if s
                ]
                lines.append(" — ".join(parts))

            header = "**Province — Terrain — RGO — Type — Coastal**"
            embed.description = (
                "\n".join([header] + lines) if lines else "No provinces found."
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(
        name="mission-status",
        description="Show which clan members have submitted a mission this turn. Daimyo only.",
    )
    @require_unlocked()
    async def clan_mission_status(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters

            character = await characters.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if character is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if character.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return
            if character.get("title") != game().leader_title:
                await interaction.followup.send(
                    "Only the **Daimyo** may use this command.", ephemeral=True
                )
                return
            faction = character.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            all_rows = await characters.get_all_characters(self.bot.db)
            members = [r for r in all_rows if r.get("faction") == faction]

            submitted = [
                r.get("character_name", "") for r in members if r.get("mission")
            ]
            not_submitted = [
                r.get("character_name", "") for r in members if not r.get("mission")
            ]

            embed = discord.Embed(
                title=f"{faction} Mission Status",
                color=discord.Color.blurple(),
            )
            embed.add_field(
                name="✅ Submitted",
                value="\n".join(submitted) if submitted else "None",
                inline=False,
            )
            embed.add_field(
                name="❌ Not Submitted",
                value="\n".join(not_submitted) if not_submitted else "None",
                inline=False,
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(
        name="relations", description="List all diplomatic relations your clan has."
    )
    @require_unlocked()
    async def clan_relations(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import (
                characters,
                diplomacy as diplo_queries,
                game_state as gs_queries,
            )

            row = await characters.get_character(self.bot.db, str(interaction.user.id))
            if row is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if row.get("status", "").lower() in ("dead", "captured"):
                await interaction.followup.send(
                    "Your character is dead or captured and cannot take actions.",
                    ephemeral=True,
                )
                return

            faction = row.get("faction", "")
            if not faction:
                await interaction.followup.send(
                    "You have no faction assigned.", ephemeral=True
                )
                return

            relations = await diplo_queries.get_relations_for_clan(self.bot.db, faction)
            game_state = await gs_queries.get_game_state(self.bot.db)
            current_turn = (game_state or {}).get("current_turn", 0)
            current_year = (game_state or {}).get("current_year", game().start_year)
            current_abs_turn = game().absolute_turn(current_year, current_turn)
            last_processed_abs_turn = current_abs_turn - 1

            _STATE_LABEL = {
                "allied": "Allied",
                "at_war": "At War",
                "defensive_pact": "Defensive Pact",
            }
            _STATE_EMOJI = {
                "allied": "🤝",
                "at_war": "⚔️",
                "defensive_pact": "🛡️",
            }

            by_state: dict[str, list[str]] = {}
            for r in relations:
                state = r.get("state", "")
                other = r["clan_b"] if r["clan_a"] == faction else r["clan_a"]
                established = r.get("established_turn") or 0
                duration = last_processed_abs_turn - established
                turn_word = "turn" if duration == 1 else "turns"
                entry = f"{other} ({duration} {turn_word})"
                by_state.setdefault(state, []).append(entry)

            embed = discord.Embed(
                title=f"{faction} Relations", color=discord.Color.blue()
            )
            if not relations:
                embed.description = "No active diplomatic relations."
            else:
                for state, entries in sorted(by_state.items()):
                    label = _STATE_LABEL.get(state, state.replace("_", " ").title())
                    emoji = _STATE_EMOJI.get(state, "•")
                    embed.add_field(
                        name=f"{emoji} {label}",
                        value="\n".join(entries),
                        inline=False,
                    )
            embed.set_footer(
                text=f"Relationship lengths reflect the last processed turn (absolute turn {last_processed_abs_turn}). Current open turn is {current_abs_turn}."
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    # ------------------------------------------------------------------
    # Capture, execution, prisoners, escape
    #
    # Commands open panels (bot/cogs/_captivity_views.py). Panel buttons call
    # the helpers below, which re-validate everything and return the message
    # to show, because the game may have changed while the panel was open.
    # ------------------------------------------------------------------

    async def _daimyo_or_refusal(
        self, invoker_id, verb: str
    ) -> tuple[dict | None, str]:
        """Load the invoker; refuse unless they are an active, free Daimyo."""
        from bot.services.queries import characters

        character = await characters.get_character(self.bot.db, str(invoker_id))
        if not character:
            return None, "You are not on the roster."
        if character.get("status", "").lower() in ("dead", "captured"):
            return None, "Your character is dead or captured and cannot take actions."
        if character.get("title") != game().leader_title:
            return None, f"Only the **Daimyo** may {verb}."
        return character, ""

    async def _besieging_leader_ids(self, faction: str, capital: str) -> set[str]:
        """Leaders of enemy armies besieging this clan's capital (immune to capture/execution)."""
        from bot.cogs._resolvers_battles import _army_unit_total
        from bot.services.queries import armies, provinces

        fortress = await provinces.get_fortress(self.bot.db, capital)
        if not fortress or fortress.get("siege_status") != "Besieged":
            return set()
        return {
            a.get("leader_id")
            for a in await armies.get_all_armies(self.bot.db)
            if a.get("leader_id")
            and a.get("location") == capital
            and a.get("clan") != faction
            and _army_unit_total(a) > 0
        }

    async def _target_candidates(self, character: dict, mode: str) -> list[dict]:
        """Valid capture/execution targets for this Daimyo, prisoners first.

        Own clan members anywhere, foreigners at the capital, and (execute only)
        prisoners the clan holds. Characters already targeted this turn are left
        out, except the Daimyo's own queued executions (so they can be changed).
        """
        from bot.cogs.resolvers import is_npc_id
        from bot.services.queries import armies, characters, queues

        executor_id = str(character.get("discord_id"))
        faction = character.get("faction", "")
        capital = await self._get_own_capital(faction)
        all_chars, entries, all_armies = await asyncio.gather(
            characters.get_all_characters(self.bot.db),
            queues.get_murder_queue(self.bot.db),
            armies.get_all_armies(self.bot.db),
        )
        besiegers = await self._besieging_leader_ids(faction, capital)
        targeted = {e.get("target_discord_id") for e in entries}
        my_queued = {
            e.get("target_discord_id"): bool(e.get("secret"))
            for e in entries
            if e.get("discord_id") == executor_id
            and e.get("entry_type", "") == "execute"
        }
        leaders = {a.get("leader_id") for a in all_armies if a.get("leader_id")}

        candidates = []
        for c in all_chars:
            cid = str(c.get("discord_id", ""))
            status = (c.get("status") or "").lower()
            if cid == executor_id or not c.get("character_name") or is_npc_id(cid):
                continue
            if status == "dead":
                continue
            prisoner = status == "captured" and c.get("capturing_clan") == faction
            if status == "captured" and (mode == "capture" or not prisoner):
                continue
            in_reach = (
                c.get("faction") == faction
                or c.get("current_location") == capital
                or prisoner
            )
            if not in_reach or cid in besiegers:
                continue
            queued = mode == "execute" and cid in my_queued
            if cid in targeted and not queued:
                continue
            candidates.append(
                {
                    "id": cid,
                    "name": c.get("character_name"),
                    "faction": c.get("faction") or "",
                    "location": c.get("current_location") or "",
                    "foreign": c.get("faction") != faction,
                    "leads_army": cid in leaders,
                    "prisoner": prisoner,
                    "queued": queued,
                    "queued_secret": my_queued.get(cid, False),
                }
            )
        candidates.sort(
            key=lambda t: (
                not t["prisoner"],
                not t["queued"],
                t["foreign"],
                t["name"].lower(),
            )
        )
        return candidates

    async def _send_target_panel(
        self,
        interaction: discord.Interaction,
        mode: str,
        preselect: str | None = None,
    ) -> None:
        """Open the capture or execution panel (interaction already deferred)."""
        from bot.cogs._captivity_views import TargetPanelView

        verb = "issue capture orders" if mode == "capture" else "issue execution orders"
        character, refusal = await self._daimyo_or_refusal(interaction.user.id, verb)
        if refusal:
            await interaction.followup.send(refusal, ephemeral=True)
            return
        faction = character.get("faction", "")
        capital = await self._get_own_capital(faction)
        refusal = await self._lost_capital_message(
            faction, capital, "captures" if mode == "capture" else "executions"
        )
        if refusal:
            await interaction.followup.send(refusal, ephemeral=True)
            return

        targets = await self._target_candidates(character, mode)
        queued = [
            {"name": t["name"], "secret": t["queued_secret"]}
            for t in targets
            if t["queued"]
        ]
        view = TargetPanelView(
            self,
            interaction.user.id,
            mode=mode,
            own_authority=int(character.get("authority") or 0),
            capital=capital,
            targets=targets,
            queued=queued,
            preselect=preselect,
        )
        view.message = await interaction.followup.send(
            embed=view.embed(), view=view, ephemeral=True, wait=True
        )

    @clan_group.command(
        name="capture",
        description="Daimyo: capture a character at your capital. Resolves immediately. Free action.",
    )
    @require_unlocked()
    async def capture(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            await self._send_target_panel(interaction, "capture")
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(
        name="execute",
        description="Daimyo: order or cancel executions. Resolves at end of turn. Free action.",
    )
    @require_unlocked()
    async def execute(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            await self._send_target_panel(interaction, "execute")
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _queue_execution(self, invoker_id, target: str, secret: bool) -> str:
        """Queue (or re-queue) an execution order. Returns the message to show."""
        from bot.services.queries import characters, queues

        character, refusal = await self._daimyo_or_refusal(
            invoker_id, "issue execution orders"
        )
        if refusal:
            return refusal

        executor_id = str(invoker_id)
        target = await self._resolve_capture_target(target)
        if target == executor_id:
            return "You cannot order your own execution."

        all_entries = await queues.get_murder_queue(self.bot.db)
        existing_entry = next(
            (
                row
                for row in all_entries
                if row.get("discord_id") == executor_id
                and row.get("target_discord_id") == target
                and row.get("entry_type", "") == "execute"
            ),
            None,
        )
        # Global per-target limit: block if anyone else already targets this character
        if existing_entry is None and any(
            row.get("target_discord_id") == target for row in all_entries
        ):
            return "This character has already been targeted this turn."

        target_row = await characters.get_character(self.bot.db, target)
        if not target_row:
            return "Target not found on the roster."
        if target_row.get("status", "").lower() == "dead":
            return "That character is already dead."

        faction = character.get("faction", "")
        capital = await self._get_own_capital(faction)
        refusal = await self._lost_capital_message(faction, capital, "executions")
        if refusal:
            return refusal

        target_status = target_row.get("status", "").lower()
        is_own_prisoner = (
            target_status == "captured" and target_row.get("capturing_clan") == faction
        )
        if target_status == "captured" and not is_own_prisoner:
            return "That character is held by another clan."
        if target_row.get("faction") != faction and not is_own_prisoner:
            if target_row.get("current_location") != capital:
                return (
                    f"Foreign targets must be at your clan capital (**{capital}**) "
                    "to be executed."
                )

        if await self._leads_siege_of_capital(target, faction, capital):
            return (
                f"**{target_row.get('character_name', target)}** leads an army "
                f"besieging **{capital}** and cannot be executed."
            )

        if existing_entry is not None:
            await queues.delete_murder_entry(self.bot.db, executor_id, target)
        await queues.add_murder_entry(
            self.bot.db, executor_id, target, secret, "execute"
        )
        target_name = target_row.get("character_name", target)
        verb = "updated" if existing_entry is not None else "issued"
        return (
            f"Execution order {verb} for **{target_name}**"
            + (" (secret)" if secret else "")
            + ". It resolves at end of turn."
        )

    async def _cancel_execution(self, invoker_id, target: str) -> str:
        from bot.services.queries import queues

        character, refusal = await self._daimyo_or_refusal(
            invoker_id, "issue execution orders"
        )
        if refusal:
            return refusal
        executor_id = str(invoker_id)
        target = await self._resolve_capture_target(target)
        all_entries = await queues.get_murder_queue(self.bot.db)
        if not any(
            row.get("discord_id") == executor_id
            and row.get("target_discord_id") == target
            and row.get("entry_type", "") == "execute"
            for row in all_entries
        ):
            return "No active execution order for that target found to cancel."
        await queues.delete_murder_entry(self.bot.db, executor_id, target)
        return "Execution order cancelled."

    async def _lost_capital_message(
        self, faction: str, capital: str, action: str
    ) -> str | None:
        """Return a refusal if another clan controls this clan's capital."""
        from bot.services.queries import provinces

        province = await provinces.get_province(self.bot.db, capital)
        controller = (province or {}).get("controlled_by") or ""
        if controller and controller != faction:
            return (
                f"Your clan does not control its capital (**{capital}**), "
                f"so you cannot order {action}."
            )
        return None

    async def _leads_siege_of_capital(
        self, target: str, faction: str, capital: str
    ) -> bool:
        """True if the target leads an enemy army besieging this clan's capital."""
        return target in await self._besieging_leader_ids(faction, capital)

    async def _resolve_capture_target(self, target: str) -> str:
        """Map a character name to a discord_id; IDs pass through unchanged."""
        from bot.services.queries import characters

        target = target.strip()
        if target.isdigit():
            return target
        all_rows = await characters.get_all_characters(self.bot.db)
        if any(r.get("discord_id") == target for r in all_rows):
            return target
        matches = [
            r
            for r in all_rows
            if (r.get("character_name") or "").strip().lower() == target.lower()
            and r.get("status", "").lower() != "dead"
        ]
        if len(matches) > 1:
            raise RuntimeError(
                f"More than one character is named **{target}**. "
                "Pick them from the list."
            )
        return matches[0]["discord_id"] if matches else target

    def _named_channel(self, key: str):
        ch_id = self.bot.config.channels.get(key)
        return self.bot.get_channel(int(ch_id)) if ch_id else None

    async def _post(self, key: str, message: str) -> None:
        ch = self._named_channel(key)
        if ch:
            try:
                await ch.send(message)
            except discord.HTTPException:
                logger.warning("captivity: could not post to %s", key, exc_info=True)

    async def _free_and_lift(self, prisoner: dict, **extra) -> str:
        """Free a prisoner in the DB and lift their Discord restrictions.

        Returns a note if the Discord cleanup failed (it is retried at next resolve).
        """
        from bot.services.queries import captivity, characters

        await characters.update_character(
            self.bot.db,
            prisoner["discord_id"],
            status="active",
            capturing_clan=None,
            jail_thread_id=None,
            captured_resolves=0,
            escape_guard_mon=0,
            escape_guard_paid=0,
            **extra,
        )
        await captivity.clear_assists(self.bot.db, prisoner["discord_id"])
        try:
            resolvers_cog = self.bot.cogs.get("ResolversCog")
            await resolvers_cog._lift_prisoner_restrictions(prisoner)
        except Exception:
            logger.warning(
                "captivity: could not lift channel restrictions for %r",
                prisoner["discord_id"],
                exc_info=True,
            )
            return " Their channel access will update at the next resolve."
        return ""

    async def _release_prisoner(self, prisoner: dict, releaser: dict) -> str:
        """Free a prisoner and announce it. Returns a note if Discord cleanup failed."""
        note = await self._free_and_lift(prisoner)
        name = prisoner.get("character_name", prisoner["discord_id"])
        releaser_name = releaser.get("character_name", "Unknown")
        releaser_clan = releaser.get("faction", "")
        await self._post(
            "umpire",
            f"🔓 **Release** | **{releaser_name}** ({releaser_clan}) released **{name}**.",
        )
        await self._post(
            f"{(prisoner.get('faction') or '').lower()}_orders",
            f"**{name}** has been released by **{releaser_clan}**.",
        )
        return note

    async def _held_prisoner(
        self, invoker_id, target: str, verb: str
    ) -> tuple[dict | None, dict | None, str]:
        """Load (daimyo, prisoner) for a prisoner action, or a refusal."""
        from bot.services.queries import characters

        character, refusal = await self._daimyo_or_refusal(invoker_id, verb)
        if refusal:
            return None, None, refusal
        target = await self._resolve_capture_target(target)
        prisoner = await characters.get_character(self.bot.db, target)
        if not prisoner or prisoner.get("status", "").lower() != "captured":
            return None, None, "That character is not a prisoner."
        name = prisoner.get("character_name", target)
        captor = prisoner.get("capturing_clan")
        if not captor:
            return (
                None,
                None,
                f"**{name}** has no recorded captor. Ask an umpire to release them.",
            )
        if captor != character.get("faction"):
            return None, None, f"**{name}** is not held by your clan."
        return character, prisoner, ""

    async def _drop_own_execution(self, executor_id: str, target_id: str) -> None:
        from bot.services.queries import queues

        all_entries = await queues.get_murder_queue(self.bot.db)
        if any(
            row.get("discord_id") == executor_id
            and row.get("target_discord_id") == target_id
            and row.get("entry_type", "") == "execute"
            for row in all_entries
        ):
            await queues.delete_murder_entry(self.bot.db, executor_id, target_id)

    async def _release(self, invoker_id, target: str) -> str:
        character, prisoner, refusal = await self._held_prisoner(
            invoker_id, target, "release prisoners"
        )
        if refusal:
            return refusal
        # A released prisoner must not die to this clan's queued execution.
        await self._drop_own_execution(str(invoker_id), prisoner["discord_id"])
        note = await self._release_prisoner(prisoner, character)
        return f"🔓 **{prisoner.get('character_name')}** has been released.{note}"

    async def _transfer_prisoner(self, invoker_id, target: str, clan: str) -> str:
        """Hand a prisoner to another clan immediately (no acceptance needed)."""
        from bot.services.queries import characters, clans as clans_queries, provinces

        character, prisoner, refusal = await self._held_prisoner(
            invoker_id, target, "transfer prisoners"
        )
        if refusal:
            return refusal
        name = prisoner.get("character_name", prisoner["discord_id"])
        faction = character.get("faction", "")
        if clan == faction:
            return f"**{name}** is already held by your clan."
        if clan == prisoner.get("faction"):
            return f"To send **{name}** home, use **Release** instead."
        clan_row = await clans_queries.get_clan(self.bot.db, clan)
        if not clan_row or clan_row.get("eliminated"):
            return f"**{clan}** is not an active clan."

        await self._drop_own_execution(str(invoker_id), prisoner["discord_id"])
        # Guards and assists belong to the old captor's clan; they don't carry over.
        await characters.update_character(
            self.bot.db,
            prisoner["discord_id"],
            capturing_clan=clan,
            escape_guard_mon=0,
            escape_guard_paid=0,
        )
        from bot.services.queries import captivity

        await captivity.clear_assists(self.bot.db, prisoner["discord_id"])

        new_capital = clan_row.get("capital", "")
        province = await provinces.get_province(self.bot.db, new_capital)
        controller = (province or {}).get("controlled_by")
        held_at = (
            new_capital
            if new_capital and controller in (clan, "", None)
            else (prisoner.get("current_location") or "")
        )
        if held_at and held_at != prisoner.get("current_location"):
            await characters.update_character(
                self.bot.db, prisoner["discord_id"], current_location=held_at
            )

        note = ""
        guild = self.bot.get_guild(self.bot.config.guild_id)
        opened = (
            await _create_jail_thread(
                self.bot, guild, prisoner["discord_id"], name, clan, held_at=held_at
            )
            if guild
            else None
        )
        if not opened:
            note = " Their jail thread will update at the next resolve."

        where = f" at **{held_at}**" if held_at else ""
        await self._post(
            "umpire",
            f"⛓ **Transfer** | **{character.get('character_name')}** ({faction}) "
            f"handed **{name}** to **{clan}**{where}.",
        )
        await self._post(
            f"{clan.lower()}_orders",
            f"⛓ **{faction}** has handed you their prisoner **{name}**{where}.",
        )
        own_clan = prisoner.get("faction") or ""
        if own_clan:
            await self._post(
                f"{own_clan.lower()}_orders",
                f"⛓ **{name}** has been handed from **{faction}** to **{clan}**.",
            )
        return f"⛓ **{name}** has been handed to **{clan}**{where}.{note}"

    async def _attempt_capture(self, invoker_id, target: str, secret: bool) -> str:
        """Roll a capture immediately. Returns the message to show the Daimyo."""
        from bot.services.queries import armies as armies_queries
        from bot.services.queries import characters, queues

        character, refusal = await self._daimyo_or_refusal(
            invoker_id, "issue capture orders"
        )
        if refusal:
            return refusal

        executor_id = str(invoker_id)
        faction = character.get("faction", "")
        target = await self._resolve_capture_target(target)
        if target == executor_id:
            return "You cannot capture yourself."

        all_entries = await queues.get_murder_queue(self.bot.db)
        if any(row.get("target_discord_id") == target for row in all_entries):
            return "This character has already been targeted this turn."

        target_row = await characters.get_character(self.bot.db, target)
        if not target_row:
            return "Target not found on the roster."
        if target_row.get("status", "").lower() in ("dead", "captured"):
            return "That character is already dead or captured."

        capital = await self._get_own_capital(faction)
        refusal = await self._lost_capital_message(faction, capital, "captures")
        if refusal:
            return refusal

        if target_row.get("faction") != faction:
            if target_row.get("current_location") != capital:
                return (
                    f"Foreign targets must be at your clan capital (**{capital}**) "
                    "to be captured."
                )

        if await self._leads_siege_of_capital(target, faction, capital):
            return (
                f"**{target_row.get('character_name', target)}** leads an army "
                f"besieging **{capital}** and cannot be captured."
            )

        all_armies = await armies_queries.get_all_armies(self.bot.db)
        target_leads_army = any(a.get("leader_id") == target for a in all_armies)
        is_foreign = target_row.get("faction") != faction
        threshold, mods_parts = _jail.roll_threshold(
            int(character.get("authority") or 0),
            int(target_row.get("authority") or 0),
            secret=secret,
            leads_army=target_leads_army,
            foreign=is_foreign,
        )
        roll = random.randint(1, 20)
        success = roll <= threshold

        target_name = target_row.get("character_name", target)
        executor_name = character.get("character_name", "Unknown")
        target_faction = target_row.get("faction", "")

        # Full roll details go to the umpire channel only (Authority is secret).
        mods_str = ", ".join(mods_parts) if mods_parts else "none"
        outcome_str = "**SUCCESS**" if success else "**FAIL**"
        umpire_msg = (
            f"🎲 **Capture** | **{executor_name}** ({faction}) → **{target_name}** ({target_faction})"
            f" | Roll: **{roll}** / Threshold: **{threshold}** | Modifiers: {mods_str}"
            f" | Secret: {'yes' if secret else 'no'} | {outcome_str}"
        )
        if success:
            await characters.update_character(
                self.bot.db,
                target,
                status="captured",
                capturing_clan=faction,
                captured_resolves=0,
                location="",
                mission="",
                order_meta="",
            )
            guild = self.bot.get_guild(self.bot.config.guild_id)
            jail_capital = await _create_jail_thread(
                self.bot, guild, target, target_name, faction
            )
            if jail_capital:
                await characters.update_character(
                    self.bot.db, target, current_location=jail_capital
                )
                umpire_msg += f"\n  ↳ Moved to **{jail_capital}**, jail thread opened."
            else:
                umpire_msg += "\n  ↳ Jail thread creation failed."
            # Mute them in their clan's channels now, not at the next resolve.
            try:
                resolvers_cog = self.bot.cogs.get("ResolversCog")
                if resolvers_cog is not None:
                    await resolvers_cog._restrict_new_prisoner(dict(target_row))
            except Exception:
                logger.warning(
                    "captivity: could not restrict channels for %r",
                    target,
                    exc_info=True,
                )
                umpire_msg += "\n  ↳ Channel restrictions will apply at next resolve."
            await self._post("umpire", umpire_msg)
            if not secret:
                await self._post(
                    "world_decs",
                    f"**{executor_name}** of **{faction}** has imprisoned **{target_name}**.",
                )
        else:
            await self._post("umpire", umpire_msg)
            # Notify executor (unconditional, even if secret)
            await self._post(
                f"{faction.lower()}_orders",
                f"The capture order against **{target_name}** failed.",
            )
            if not secret:
                await self._post(
                    f"{target_faction.lower()}_orders",
                    f"**{target_name}** was the target of a capture attempt!",
                )
            # Move target to their clan capital on failure
            target_capital = (
                capital
                if target_faction == faction
                else await self._get_own_capital(target_faction)
            )
            if target_capital:
                await characters.update_character(
                    self.bot.db, target, current_location=target_capital
                )

        # Tombstone so this target cannot be re-targeted this turn
        await queues.add_murder_entry(
            self.bot.db, executor_id, target, secret, "capture_done"
        )

        if success:
            where = f" They are held at **{jail_capital}**." if jail_capital else ""
            return f"✅ **{target_name}** has been captured.{where}"
        return (
            f"❌ The capture attempt against **{target_name}** failed. "
            "They have been sent back to their capital."
        )

    async def _escape_odds(self, prisoner: dict) -> tuple[dict, list[dict], list[dict]]:
        """Escape breakdown for a prisoner, the assisters and the rescuers who count."""
        from bot.services.queries import captivity, characters

        assist_ids, roster = await asyncio.gather(
            captivity.get_assists(self.bot.db, str(prisoner["discord_id"])),
            characters.get_all_characters(self.bot.db),
        )
        assisters = _jail.eligible_assisters(prisoner, assist_ids, roster)
        rescuers = _jail.eligible_rescuers(prisoner, roster)
        return _jail.escape_odds(prisoner, assisters, rescuers), assisters, rescuers

    async def _set_escape_guard(self, invoker_id, target: str, mon: int) -> str:
        """Set a prisoner's guard level. Raising it pays this turn's difference now."""
        from bot.services.queries import characters, clans as clans_queries

        character, prisoner, refusal = await self._held_prisoner(
            invoker_id, target, "post guards"
        )
        if refusal:
            return refusal
        if mon not in _jail.guard_levels():
            rules = game().captivity
            return (
                f"Guards cost multiples of {rules['guard_cost']} Mon, up to "
                f"{rules['guard_max_cost']}."
            )
        name = prisoner.get("character_name", prisoner["discord_id"])
        faction = character.get("faction", "")
        paid = int(prisoner.get("escape_guard_paid") or 0)
        cost = max(0, mon - paid)
        if cost:
            clan_row = await clans_queries.get_clan(self.bot.db, faction) or {}
            treasury = int(clan_row.get("treasury_mon") or 0)
            if treasury < cost:
                return (
                    f"Your clan has **{treasury} Mon**; this guard needs **{cost} Mon** "
                    "more for this turn."
                )
            await clans_queries.update_clan(
                self.bot.db, faction, treasury_mon=treasury - cost
            )
        await characters.update_character(
            self.bot.db,
            prisoner["discord_id"],
            escape_guard_mon=mon,
            escape_guard_paid=max(paid, mon),
        )
        if not mon:
            return f"🛡 Guards on **{name}** have been stood down. Nothing is refunded."
        charged = f" (−{cost} Mon now)" if cost else " (already paid this turn)"
        return (
            f"🛡 **{name}** is now guarded for **{mon} Mon** per turn{charged}: "
            f"their escape chance is cut by **{_jail.guard_reduction(mon)}%**. "
            "It renews automatically at each resolve."
        )

    async def _set_escape_assist(self, invoker_id, prisoner_id: str, on: bool) -> str:
        """Start or stop assisting a clanmate's escape (free; stays on across turns)."""
        from bot.services.queries import captivity, characters

        character = await characters.get_character(self.bot.db, str(invoker_id))
        if not character:
            return "You are not on the roster."
        if character.get("status", "").lower() in ("dead", "captured"):
            return "Your character is dead or captured and cannot take actions."
        if character.get("title") == game().leader_title:
            return "A Daimyo cannot assist an escape."
        prisoner = await characters.get_character(self.bot.db, prisoner_id)
        if not prisoner or prisoner.get("status", "").lower() != "captured":
            return "That character is not a prisoner."
        name = prisoner.get("character_name", prisoner_id)
        if prisoner.get("capturing_clan") != character.get("faction"):
            return f"**{name}** is not held by your clan."
        if not on:
            await captivity.remove_assist(self.bot.db, prisoner_id, str(invoker_id))
            return f"🤝 You are no longer assisting **{name}**'s escape."
        await captivity.add_assist(self.bot.db, prisoner_id, str(invoker_id))
        authority = character.get("authority")
        return (
            f"🤝 You are secretly helping **{name}** escape: "
            f"**+{_jail.assist_bonus(authority)}%** to their chance, until you stop. "
            f"If they escape, there is a **{_jail.reveal_chance(authority)}%** chance "
            "your clan learns you betrayed it."
        )

    @clan_group.command(
        name="prisoners",
        description="Your prisoners and members held elsewhere. Daimyo: release/transfer/guard. Others: assist.",
    )
    @require_unlocked()
    async def prisoners(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.cogs._captivity_views import (
                AssistView,
                PrisonersView,
                prisoners_embed,
            )
            from bot.services.queries import captivity, characters, clans, queues

            character = await characters.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if not character:
                await interaction.followup.send(
                    "You are not on the roster.", ephemeral=True
                )
                return
            status = character.get("status", "").lower()
            if status == "captured":
                await self._send_captive_panel(interaction, character)
                return
            if status == "dead":
                await interaction.followup.send(
                    "Your character is dead and cannot take actions.", ephemeral=True
                )
                return

            faction = character.get("faction", "")
            all_chars, entries, all_clans, assists = await asyncio.gather(
                characters.get_all_characters(self.bot.db),
                queues.get_murder_queue(self.bot.db),
                clans.get_all_clans(self.bot.db),
                captivity.get_all_assists(self.bot.db),
            )
            my_assists = {
                a["prisoner_id"]
                for a in assists
                if a["assister_id"] == str(interaction.user.id)
            }
            queued = {
                e.get("target_discord_id")
                for e in entries
                if e.get("entry_type", "") == "execute"
                and e.get("discord_id") == str(interaction.user.id)
            }
            captured = [
                c for c in all_chars if (c.get("status") or "").lower() == "captured"
            ]
            held = sorted(
                (
                    {
                        "id": c["discord_id"],
                        "name": c.get("character_name") or c["discord_id"],
                        "faction": c.get("faction") or "",
                        "location": c.get("current_location") or "",
                        "thread_id": c.get("jail_thread_id"),
                        "queued": c["discord_id"] in queued,
                        "guard_mon": int(c.get("escape_guard_mon") or 0),
                        "assisting": c["discord_id"] in my_assists,
                    }
                    for c in captured
                    if c.get("capturing_clan") == faction
                ),
                key=lambda p: p["name"].lower(),
            )
            held_elsewhere = [
                {
                    "id": c["discord_id"],
                    "name": c.get("character_name") or c["discord_id"],
                    "captor": c.get("capturing_clan") or "unknown",
                    "location": c.get("current_location") or "",
                }
                for c in captured
                if c.get("faction") == faction and c.get("capturing_clan") != faction
            ]
            embed = prisoners_embed(faction, held, held_elsewhere)
            if character.get("title") != game().leader_title:
                if not held:
                    await interaction.followup.send(embed=embed, ephemeral=True)
                    return
                view = AssistView(
                    self,
                    interaction.user.id,
                    prisoners=held,
                    bonus=_jail.assist_bonus(character.get("authority")),
                    reveal=_jail.reveal_chance(character.get("authority")),
                )
                embed.add_field(name="Assist escape", value=view.note(), inline=False)
                view.message = await interaction.followup.send(
                    embed=embed, view=view, ephemeral=True, wait=True
                )
                return
            if not held:
                await interaction.followup.send(embed=embed, ephemeral=True)
                return
            other_clans = sorted(
                c["clan_name"]
                for c in all_clans
                if c.get("clan_name")
                and c["clan_name"] != faction
                and not c.get("eliminated")
            )
            view = PrisonersView(
                self,
                interaction.user.id,
                embed=embed,
                prisoners=held,
                clans=other_clans,
            )
            view.message = await interaction.followup.send(
                embed=view.embed(), view=view, ephemeral=True, wait=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _send_captive_panel(
        self, interaction: discord.Interaction, character: dict
    ) -> None:
        from bot.cogs._captivity_views import EscapeView, captive_embed
        from bot.cogs.resolvers import is_npc_id
        from bot.services.queries import game_state

        gs = await game_state.get_game_state(self.bot.db) or {}
        year = gs.get("current_year")
        attempted = year is not None and character.get("last_escape_year") == year
        odds, _, _ = await self._escape_odds(character)
        chance = odds["final"]
        embed = captive_embed(
            character, odds=odds, attempted_this_year=attempted, year=year
        )
        if attempted:
            embed.set_footer(text="You have already tried to escape this year.")
        view = EscapeView(
            self,
            interaction.user.id,
            chance=chance,
            can_escape=not attempted
            and not is_npc_id(str(character.get("discord_id", ""))),
            thread_id=character.get("jail_thread_id"),
        )
        view.message = await interaction.followup.send(
            embed=embed, view=view, ephemeral=True, wait=True
        )

    async def _attempt_escape(self, invoker_id) -> str:
        """Roll an escape immediately. Once per game year."""
        from bot.services.queries import characters, clans, game_state, provinces

        character = await characters.get_character(self.bot.db, str(invoker_id))
        if not character or character.get("status", "").lower() != "captured":
            return "You are not a prisoner."
        captor = character.get("capturing_clan") or ""
        gs = await game_state.get_game_state(self.bot.db) or {}
        year = gs.get("current_year")
        if year is not None and character.get("last_escape_year") == year:
            return "You have already tried to escape this year."

        odds, assisters, rescuers = await self._escape_odds(character)
        chance = odds["final"]
        roll = random.randint(1, 100)
        success = roll <= chance
        await characters.update_character(
            self.bot.db, character["discord_id"], last_escape_year=year
        )

        name = character.get("character_name", "Unknown")
        own_clan = character.get("faction") or ""
        held_at = character.get("current_location") or "captivity"
        await self._post(
            "umpire",
            f"🎲 **Escape** | **{name}** ({own_clan}) held by **{captor or '?'}**"
            f" | Roll: **{roll}** / Chance: **{chance}%**"
            f" (base {odds['base']}%, assist +{odds['assist']}%,"
            f" rescue +{odds['rescue']}%, guards −{odds['guard']}%)"
            f" | {'**SUCCESS**' if success else '**FAIL**'}",
        )
        if not success:
            if captor:
                await self._post(
                    f"{captor.lower()}_orders",
                    f"⛓ **{name}** tried to escape from **{held_at}** and failed.",
                )
            return (
                f"⛓ Your escape failed (rolled {roll}, needed ≤ {chance}). "
                f"{captor or 'Your captors'} have been told. You can try again next year."
            )

        all_clans, all_provinces, connections = await asyncio.gather(
            clans.get_all_clans(self.bot.db),
            provinces.get_all_provinces(self.bot.db),
            provinces.get_all_connections(self.bot.db),
        )
        destination = _jail.escape_destination(
            character, captor, all_clans, all_provinces, connections
        ) or (character.get("current_location") or "")
        note = await self._free_and_lift(
            character,
            current_location=destination,
            location="",
            mission="",
            order_meta="",
        )
        message = f"🏃 **{name}** escaped from **{held_at}**"
        if captor:
            message += f", where **{captor}** held them"
        await self._post("world_decs", message + ".")
        if captor:
            await self._post(
                f"{captor.lower()}_orders",
                f"🏃 **{name}** escaped from **{held_at}**.",
            )
        if own_clan:
            await self._post(
                f"{own_clan.lower()}_orders",
                f"🏃 **{name}** escaped and reached **{destination}**.",
            )
        # Rescuers bring the prisoner home: they go too, and their infiltration ends.
        for rescuer in rescuers:
            await characters.update_character(
                self.bot.db,
                rescuer["discord_id"],
                current_location=destination,
                location="",
                mission="",
                order_meta="",
            )
            await self._post(
                f"{own_clan.lower()}_orders",
                f"🥷 **{rescuer.get('character_name')}** got **{name}** out of "
                f"**{held_at}** and returned with them to **{destination}**. "
                "Their Infiltrate Province order has ended.",
            )
        # Each assister risks exposure: (100 − Authority)% chance, rolled separately.
        exposed = []
        for helper in assisters:
            reveal = _jail.reveal_chance(helper.get("authority"))
            reveal_roll = random.randint(1, 100)
            if reveal_roll <= reveal:
                exposed.append(helper.get("character_name") or helper["discord_id"])
            await self._post(
                "umpire",
                f"🕵 **Assist reveal** | **{helper.get('character_name')}** helped "
                f"**{name}** | Roll: **{reveal_roll}** / Chance: **{reveal}%** | "
                f"{'**REVEALED**' if reveal_roll <= reveal else 'hidden'}",
            )
        if exposed and captor:
            await self._post(
                f"{captor.lower()}_orders",
                f"🕵 **Betrayal!** Your guards learned who helped **{name}** escape: "
                + ", ".join(f"**{n}**" for n in exposed)
                + ".",
            )
        return (
            f"🏃 You escaped (rolled {roll}, needed ≤ {chance}) and made it to "
            f"**{destination}**.{note}"
        )

    # ------------------------------------------------------------------
    # Clan membership: invites, joining, leaving (bot/cogs/_membership.py)
    # ------------------------------------------------------------------

    async def _invite_candidates(self, faction: str, capital: str) -> list[dict]:
        """Players at the capital who could be invited: not ours, not Daimyo, free."""
        from bot.cogs.resolvers import is_npc_id
        from bot.services.queries import characters, invites

        all_chars, invited = await asyncio.gather(
            characters.get_all_characters(self.bot.db),
            invites.get_invites_from(self.bot.db, faction),
        )
        candidates = [
            {
                "id": str(c["discord_id"]),
                "name": c.get("character_name") or str(c["discord_id"]),
                "faction": c.get("faction") or "",
                "invited": str(c["discord_id"]) in set(invited),
            }
            for c in all_chars
            if (c.get("status") or "").lower() == "active"
            and not is_npc_id(str(c.get("discord_id", "")))
            and c.get("character_name")
            and (c.get("current_location") or "") == capital
            and (c.get("faction") or "") != faction
            and c.get("title") != game().leader_title
        ]
        return sorted(candidates, key=lambda c: (bool(c["faction"]), c["name"].lower()))

    @clan_group.command(
        name="invite",
        description="Daimyo: invite players at your capital to join your clan. Free action.",
    )
    @require_unlocked()
    async def clan_invite(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.cogs._membership import InviteView, character_slots

            character, refusal = await self._daimyo_or_refusal(
                interaction.user.id, "invite players"
            )
            if refusal:
                await interaction.followup.send(refusal, ephemeral=True)
                return
            faction = character.get("faction", "")
            capital = await self._get_own_capital(faction)
            used, limit = await character_slots(self.bot.db, faction)
            view = InviteView(
                self,
                interaction.user.id,
                clan=faction,
                capital=capital,
                candidates=await self._invite_candidates(faction, capital),
                used=used,
                limit=limit,
            )
            view.message = await interaction.followup.send(
                embed=view.embed(), view=view, ephemeral=True, wait=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _invite_target(
        self, invoker_id, target_id: str
    ) -> tuple[dict | None, dict | None, str]:
        from bot.services.queries import characters

        character, refusal = await self._daimyo_or_refusal(invoker_id, "invite players")
        if refusal:
            return None, None, refusal
        target = await characters.get_character(self.bot.db, target_id)
        if not target:
            return None, None, "That player is not on the roster."
        return character, target, ""

    async def _send_invite(self, invoker_id, target_id: str) -> str:
        from bot.services.queries import invites

        character, target, refusal = await self._invite_target(invoker_id, target_id)
        if refusal:
            return refusal
        faction = character.get("faction", "")
        capital = await self._get_own_capital(faction)
        candidates = await self._invite_candidates(faction, capital)
        name = target.get("character_name", target_id)
        if not any(c["id"] == str(target_id) for c in candidates):
            return (
                f"**{name}** can't be invited: they must be a free player at "
                f"**{capital}** who isn't in your clan or a Daimyo."
            )
        await invites.add_invite(self.bot.db, faction, str(target_id), str(invoker_id))

        dm_note = ""
        try:
            user = self.bot.get_user(int(target_id)) or await self.bot.fetch_user(
                int(target_id)
            )
            await user.send(
                f"✉️ **{character.get('character_name')}**, Daimyo of **{faction}**, "
                f"invites you to join their clan. Use `/player clan` to accept or "
                "decline before the next resolve."
            )
        except Exception:
            dm_note = " They couldn't be sent a DM, so let them know."
        await self._post(
            "umpire",
            f"✉️ **Invite** | **{character.get('character_name')}** ({faction}) "
            f"invited **{name}**.",
        )
        return (
            f"✉️ **{name}** has been invited to join **{faction}**. They can accept "
            f"with `/player clan` until the next resolve.{dm_note}"
        )

    async def _withdraw_invite(self, invoker_id, target_id: str) -> str:
        from bot.services.queries import invites

        character, target, refusal = await self._invite_target(invoker_id, target_id)
        if refusal:
            return refusal
        await invites.remove_invite(
            self.bot.db, character.get("faction", ""), str(target_id)
        )
        return f"Your invitation to **{target.get('character_name')}** was withdrawn."

    async def _membership_actor(self, invoker_id) -> tuple[dict | None, str]:
        from bot.services.queries import characters

        character = await characters.get_character(self.bot.db, str(invoker_id))
        if not character:
            return None, "You are not on the roster."
        if character.get("status", "").lower() in ("dead", "captured"):
            return None, "Your character is dead or captured and cannot take actions."
        return character, ""

    @player_group.command(
        name="clan",
        description="See your clan membership, accept or decline invitations, or leave to become Ronin.",
    )
    @require_unlocked()
    async def player_clan(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.cogs._membership import MembershipView
            from bot.services.queries import invites

            character, refusal = await self._membership_actor(interaction.user.id)
            if refusal:
                await interaction.followup.send(refusal, ephemeral=True)
                return
            view = MembershipView(
                self,
                interaction.user.id,
                character=character,
                invites=await invites.get_invites_for(
                    self.bot.db, str(interaction.user.id)
                ),
            )
            view.message = await interaction.followup.send(
                embed=view.embed(), view=view, ephemeral=True, wait=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _accept_invite(self, invoker_id, clan: str) -> str:
        from bot.cogs._membership import change_clan, character_slots
        from bot.services.queries import clans, invites

        character, refusal = await self._membership_actor(invoker_id)
        if refusal:
            return refusal
        if character.get("title") == game().leader_title:
            return "A Daimyo can't change clan. Pass the title on first."
        if clan not in await invites.get_invites_for(self.bot.db, str(invoker_id)):
            return f"You have no invitation from **{clan}**."
        if clan == character.get("faction"):
            return f"You are already a member of **{clan}**."
        clan_row = await clans.get_clan(self.bot.db, clan)
        if not clan_row or clan_row.get("eliminated"):
            await invites.remove_invite(self.bot.db, clan, str(invoker_id))
            return f"**{clan}** no longer exists."
        capital = clan_row.get("capital", "")
        if (character.get("current_location") or "") != capital:
            return f"You must be at **{clan}**'s capital (**{capital}**) to join."
        used, limit = await character_slots(self.bot.db, clan)
        if used >= limit:
            return f"**{clan}** has no free character slot ({used} / {limit})."

        old_clan = character.get("faction") or ""
        name = character.get("character_name", "Unknown")
        note = await change_clan(self.bot, character, clan)
        await self._post(
            f"{clan.lower()}_orders", f"✉️ **{name}** has joined **{clan}**."
        )
        if old_clan:
            await self._post(
                f"{old_clan.lower()}_orders",
                f"🚪 **{name}** has left **{old_clan}** to join **{clan}**.",
            )
        await self._post(
            "umpire",
            f"✉️ **Joined** | **{name}** ({old_clan or 'Ronin'}) joined **{clan}**.{note}",
        )
        return f"✉️ You are now a member of **{clan}**.{note}"

    async def _decline_invite(self, invoker_id, clan: str) -> str:
        from bot.services.queries import invites

        character, refusal = await self._membership_actor(invoker_id)
        if refusal:
            return refusal
        await invites.remove_invite(self.bot.db, clan, str(invoker_id))
        await self._post(
            f"{clan.lower()}_orders",
            f"✉️ **{character.get('character_name')}** declined your invitation.",
        )
        return f"You declined **{clan}**'s invitation."

    async def _leave_clan(self, invoker_id) -> str:
        from bot.cogs._membership import change_clan

        character, refusal = await self._membership_actor(invoker_id)
        if refusal:
            return refusal
        old_clan = character.get("faction") or ""
        if not old_clan:
            return "You are already a Ronin."
        if character.get("title") == game().leader_title:
            return "A Daimyo can't leave their clan. Pass the title on first."
        name = character.get("character_name", "Unknown")
        note = await change_clan(self.bot, character, "")
        await self._post(
            f"{old_clan.lower()}_orders",
            f"🚪 **{name}** has left **{old_clan}** and become a Ronin.",
        )
        await self._post(
            "umpire", f"🚪 **Left** | **{name}** left **{old_clan}** (now Ronin).{note}"
        )
        return f"🚪 You have left **{old_clan}** and are now a Ronin.{note}"

    @clan_group.command(
        name="province-detail",
        description="Show detailed stats for one of your clan's provinces.",
    )
    @require_unlocked()
    @app_commands.autocomplete(province=OrderBase._controlled_provinces_autocomplete)
    async def province_detail(
        self, interaction: discord.Interaction, province: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import provinces

            from bot.services.queries import characters as char_queries

            p, character, fortress = await asyncio.gather(
                provinces.get_province(self.bot.db, province),
                char_queries.get_character(self.bot.db, str(interaction.user.id)),
                provinces.get_fortress(self.bot.db, province),
            )
            if p is None:
                await interaction.followup.send(
                    f"Province **{province}** not found.", ephemeral=True
                )
                return

            faction = character.get("faction", "") if character else ""
            if p.get("controlled_by") != faction:
                await interaction.followup.send(
                    f"Province **{province}** is not controlled by your clan.",
                    ephemeral=True,
                )
                return

            embed = discord.Embed(title=province, color=discord.Color.dark_green())

            # Basic info
            for col, label in (
                ("province_terrain", "Province Terrain"),
                ("rgo_type", "RGO Type"),
                ("province_type", "Province Type"),
                ("unit_produced_type", "Unit Produced Type"),
            ):
                val = p.get(col, "")
                if col == "unit_produced_type":
                    val = game().unit_name(val)
                if val:
                    embed.add_field(name=label, value=val, inline=True)

            # Coastal (boolean)
            coastal = p.get("coastal", False)
            if coastal:
                embed.add_field(name="Coastal?", value="Yes", inline=True)

            _add_province_stockpile_fields(embed, p)

            embed.add_field(name="\u200b", value="**Buildings**", inline=False)
            cost_reduction = p.get("building_cost_reduction", "")
            if cost_reduction not in (None, ""):
                embed.add_field(
                    name="Cost Reduction", value=str(cost_reduction), inline=True
                )
            for slot_col, slot_label in (
                ("building_slot_1", "Building Slot 1"),
                ("building_slot_2", "Building Slot 2"),
                ("building_slot_3", "Building Slot 3"),
                ("building_slot_4", "Building Slot 4"),
                ("building_slot_5", "Building Slot 5 (Requires Tech)"),
            ):
                val = p.get(slot_col, "")
                embed.add_field(name=slot_label, value=val if val else "—", inline=True)

            if fortress and int(fortress.get("fortress_level") or 0) >= 1:
                level = int(fortress.get("fortress_level") or 1)
                siege_status = fortress.get("siege_status") or ""
                fortress_label = f"Fortress (Level {level})"
                if siege_status:
                    fortress_label += f" — {siege_status}"
                embed.add_field(name="​", value=f"**{fortress_label}**", inline=False)

            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    # ------------------------------------------------------------------
    # Court titles: /clan titles panel (TitlesView in bot/cogs/_membership.py)
    # ------------------------------------------------------------------

    async def _court(self, faction: str) -> dict:
        """Titles (with holder and whether the clan has unlocked them) and members."""
        from bot.services.queries import characters, knowledge, reference

        all_titles, all_chars, k_row = await asyncio.gather(
            reference.get_all_titles(self.bot.db),
            characters.get_all_characters(self.bot.db),
            knowledge.get_clan_knowledge(self.bot.db, faction),
        )
        # Prisoners keep their titles, so they still count as holders.
        members_alive = [
            c
            for c in all_chars
            if c.get("faction") == faction
            and c.get("discord_id")
            and (c.get("status") or "").lower() != "dead"
        ]
        living = [
            c for c in members_alive if (c.get("status") or "").lower() != "captured"
        ]
        titles = []
        for title in all_titles:
            if title.strip().lower() in ("daimyo", ""):
                continue
            holder = next(
                (c for c in members_alive if (c.get("title") or "").strip() == title),
                None,
            )
            requirement = _title_requirement(title)
            locked = ""
            if requirement:
                tech, level = requirement
                have = int((k_row or {}).get(tech) or 0)
                if have < level:
                    locked = f"needs {tech.title()} {level} (you have {have})"
            titles.append(
                {
                    "title": title,
                    "holder": holder.get("character_name") if holder else "",
                    "holder_id": str(holder["discord_id"]) if holder else "",
                    "holder_captured": bool(
                        holder and (holder.get("status") or "").lower() == "captured"
                    ),
                    "locked": locked,
                }
            )
        daimyo = next(
            (c for c in members_alive if c.get("title") == game().leader_title), None
        )
        members = sorted(
            (
                {
                    "id": str(c["discord_id"]),
                    "name": c.get("character_name") or str(c["discord_id"]),
                    "title": (c.get("title") or "").strip(),
                }
                for c in living
                if c.get("title") != game().leader_title and c.get("character_name")
            ),
            key=lambda m: m["name"].lower(),
        )
        return {
            "titles": titles,
            "members": members,
            "daimyo": (daimyo or {}).get("character_name", ""),
        }

    @clan_group.command(
        name="titles",
        description="See your clan's court titles. Daimyo: grant, revoke, or abdicate. Free action.",
    )
    @require_unlocked()
    async def clan_titles(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.cogs._membership import TitlesView, court_embed
            from bot.services.queries import characters

            character = await characters.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if not character or not character.get("faction"):
                await interaction.followup.send(
                    "You must be in a clan to see its court.", ephemeral=True
                )
                return
            faction = character["faction"]
            court = await self._court(faction)
            daimyo_free = character.get("title") == game().leader_title and (
                character.get("status") or ""
            ).lower() not in ("dead", "captured")
            if not daimyo_free:
                await interaction.followup.send(
                    embed=court_embed(faction, court), ephemeral=True
                )
                return
            view = TitlesView(self, interaction.user.id, clan=faction, court=court)
            view.message = await interaction.followup.send(
                embed=view.embed(), view=view, ephemeral=True, wait=True
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _swap_title_role(
        self,
        discord_id: str,
        remove: str = "",
        add: str = "",
        *,
        allow_daimyo: bool = False,
    ) -> None:
        """Best-effort Discord title role change (NPCs have no account).

        The Daimyo role is only removed when ``allow_daimyo`` is set (abdication).
        """
        from bot.cogs.resolvers import is_npc_id

        if is_npc_id(discord_id):
            return
        guild = self.bot.get_guild(self.bot.config.guild_id)
        member = guild.get_member(int(discord_id)) if guild else None
        if member is None:
            return
        try:
            if remove and (allow_daimyo or remove.lower() != "daimyo"):
                old_role = discord.utils.get(guild.roles, name=remove)
                if old_role and old_role in member.roles:
                    await member.remove_roles(old_role)
            if add:
                new_role = discord.utils.get(guild.roles, name=add)
                if new_role:
                    await member.add_roles(new_role)
        except discord.HTTPException:
            logger.warning("titles: could not update roles for %s", discord_id)

    async def _grant_title(self, invoker_id, member: str, title: str) -> str:
        """Give a clan member a title, taking it from any current holder."""
        from bot.services.queries import characters, knowledge, reference

        character, refusal = await self._daimyo_or_refusal(invoker_id, "assign titles")
        if refusal:
            return refusal
        faction = character.get("faction", "")

        valid_titles = await reference.get_all_titles(self.bot.db)
        if title not in valid_titles or title.strip().lower() == "daimyo":
            return f"**{title}** is not a valid assignable title."
        tech_req = _title_requirement(title)
        if tech_req is not None:
            tech_col, min_level = tech_req
            k_row = await knowledge.get_clan_knowledge(self.bot.db, faction)
            clan_tech = int((k_row or {}).get(tech_col) or 0)
            if clan_tech < min_level:
                return (
                    f"**{title}** requires {tech_col} {min_level} "
                    f"(your clan has {tech_col} {clan_tech})."
                )

        target_row = await characters.get_character(self.bot.db, member)
        if not target_row:
            return "Target not found on the roster."
        if target_row.get("faction") != faction:
            return "You can only assign titles to your own clan members."
        if target_row.get("status", "").lower() in ("dead", "captured"):
            return "That character is dead or captured."
        if target_row.get("title", "").strip().lower() == "daimyo":
            return "You cannot assign a title to the Daimyo."
        target_name = target_row.get("character_name", "Unknown")
        old_title = target_row.get("title", "").strip()
        if old_title == title:
            return f"**{target_name}** already holds **{title}**."

        # A title has one holder: take it from whoever has it now.
        all_chars = await characters.get_all_characters(self.bot.db)
        holder = next(
            (
                c
                for c in all_chars
                if c.get("faction") == faction
                and c.get("discord_id") != member
                and c.get("title", "").strip().lower() == title.strip().lower()
                and c.get("status", "").lower() != "dead"  # prisoners keep titles
            ),
            None,
        )
        notes = []
        if holder is not None:
            await characters.update_character(
                self.bot.db, holder.get("discord_id"), title=""
            )
            await self._swap_title_role(holder.get("discord_id"), remove=title)
            notes.append(f"**{holder.get('character_name')}** no longer holds it")

        await characters.update_character(self.bot.db, member, title=title)
        await self._swap_title_role(member, remove=old_title, add=title)
        if old_title:
            notes.append(f"{target_name} gave up **{old_title}**")

        detail = f" ({'; '.join(notes)})" if notes else ""
        await self._post(
            f"{faction.lower()}_orders",
            f"🎖 **{target_name}** has been granted the title **{title}**{detail}.",
        )
        return f"🎖 **{target_name}** has been granted the title **{title}**{detail}."

    async def _abdicate(self, invoker_id, heir_id: str) -> str:
        """The Daimyo hands rule of the clan to another free, living player member.

        The heir drops their old title; the former Daimyo is left untitled.
        """
        from bot.cogs.resolvers import is_npc_id
        from bot.services.queries import characters

        character, refusal = await self._daimyo_or_refusal(invoker_id, "abdicate")
        if refusal:
            return refusal
        faction = character.get("faction", "")
        daimyo_id = str(character["discord_id"])
        if str(heir_id) == daimyo_id:
            return "You can't abdicate to yourself."
        heir = await characters.get_character(self.bot.db, str(heir_id))
        if not heir:
            return "Heir not found on the roster."
        if heir.get("faction") != faction:
            return "You can only abdicate to a member of your own clan."
        if is_npc_id(str(heir_id)):
            return "The Daimyo must be a player; you can't abdicate to an NPC."
        if (heir.get("status") or "").lower() in ("dead", "captured"):
            return "That character is dead or captured."

        heir_name = heir.get("character_name", "Unknown")
        daimyo_name = character.get("character_name", "Unknown")
        heir_old_title = (heir.get("title") or "").strip()

        await characters.update_character(self.bot.db, daimyo_id, title="")
        await characters.update_character(
            self.bot.db, str(heir_id), title=game().leader_title
        )
        await self._swap_title_role(
            daimyo_id, remove=game().leader_title, allow_daimyo=True
        )
        await self._swap_title_role(
            str(heir_id), remove=heir_old_title, add=game().leader_title
        )

        detail = (
            f" ({heir_name} gives up **{heir_old_title}**)" if heir_old_title else ""
        )
        announcement = (
            f"👑 **{daimyo_name}** has abdicated. **{heir_name}** is now "
            f"Daimyo of **{faction}**{detail}."
        )
        await self._post(f"{faction.lower()}_orders", announcement)
        await self._post(
            "world_decs",
            f"👑 **{daimyo_name}** has abdicated; **{heir_name}** now rules **{faction}**.",
        )
        return announcement

    async def _revoke_title(self, invoker_id, title: str) -> str:
        """Take a title away from whoever in the clan holds it."""
        from bot.services.queries import characters

        character, refusal = await self._daimyo_or_refusal(invoker_id, "revoke titles")
        if refusal:
            return refusal
        if title.strip().lower() == "daimyo":
            return "The Daimyo title can't be revoked."
        faction = character.get("faction", "")
        holder = next(
            (
                c
                for c in await characters.get_all_characters(self.bot.db)
                if c.get("faction") == faction
                and (c.get("title") or "").strip() == title
                and (c.get("status") or "").lower() != "dead"
            ),
            None,
        )
        if holder is None:
            return f"Nobody in **{faction}** holds **{title}**."
        name = holder.get("character_name", "Unknown")
        await characters.update_character(self.bot.db, holder["discord_id"], title="")
        await self._swap_title_role(str(holder["discord_id"]), remove=title)
        await self._post(
            f"{faction.lower()}_orders",
            f"🎖 **{name}** no longer holds the title **{title}**.",
        )
        return f"🎖 **{title}** has been revoked from **{name}**."

    @clan_group.command(
        name="diplo-pending",
        description="Show pending diplomacy actions your clan has submitted this turn.",
    )
    @require_unlocked()
    async def clan_diplo_pending(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters, clans as clan_queries

            character = await characters.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if character is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            if character.get("title", "") != game().leader_title:
                await interaction.followup.send(
                    "Only the **Daimyo** may view pending diplomacy actions.",
                    ephemeral=True,
                )
                return

            faction = character.get("faction", "")
            from bot.services.queries import characters as char_queries

            queue_entries = await clan_queries.get_diplo_queue(self.bot.db)
            my_pending = [
                e
                for e in queue_entries
                if e.get("clan") == faction and e.get("action_type")
            ]

            all_chars = await char_queries.get_all_characters(self.bot.db)
            establish_missions = [
                c
                for c in all_chars
                if c.get("faction") == faction
                and c.get("mission") == "establish_relations"
                and c.get("order_meta")
            ]

            lines = [
                f"• **{e['action_type'].replace('_', ' ').title()}** → {e['target']}"
                for e in my_pending
            ]
            for c in establish_missions:
                lines.append(
                    f"• **Establish Relations** → {c['order_meta']} (via {c.get('name', 'Unknown')})"
                )

            embed = discord.Embed(
                title=f"{faction} — Pending Diplomacy",
                color=discord.Color.dark_gold(),
            )
            embed.description = (
                "\n".join(lines) if lines else "No pending diplomacy actions this turn."
            )

            await interaction.followup.send(embed=embed, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @clan_group.command(
        name="clear-orders",
        description="Daimyo only: clear every order set in your clan this turn (once per turn).",
    )
    @require_unlocked()
    async def clan_clear_orders(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import characters

            character = await characters.get_character(
                self.bot.db, str(interaction.user.id)
            )
            if character is None:
                await interaction.followup.send(
                    "You are not registered in the roster.", ephemeral=True
                )
                return
            error = await self._clear_orders_precheck(character)
            if error:
                await interaction.followup.send(error, ephemeral=True)
                return

            faction = character.get("faction", "")
            all_chars = await characters.get_all_characters(self.bot.db)
            pending = [
                c
                for c in all_chars
                if c.get("faction") == faction and (c.get("mission") or "").strip()
            ]
            if not pending:
                await interaction.followup.send(
                    "No one in your clan has an order set this turn.", ephemeral=True
                )
                return

            lines = [
                f"• **{c.get('character_name', 'Unknown')}** — "
                f"{describe_order(c.get('mission', ''), c.get('location', ''), c.get('order_meta', ''))}"
                for c in pending
            ]
            await interaction.followup.send(
                "This will clear **every** order in your clan for this turn. "
                "You can only do this **once per turn**.\n\n" + "\n".join(lines),
                view=ClearOrdersConfirmView(self, character),
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _clear_orders_precheck(self, character: dict) -> str | None:
        """Return a user-facing error if character may not clear clan orders now."""
        from bot.services.queries import game_state, logs

        if (character.get("title") or "").strip() != game().leader_title:
            return "Only the **Daimyo** may clear clan orders."
        if (character.get("status") or "").lower() in ("dead", "captured"):
            return "Your character is dead or captured and cannot take actions."
        if self.bot.game_locked:
            return "The game is locked for resolution."
        gs = await game_state.get_game_state(self.bot.db)
        already = await logs.has_order_log_mission(
            self.bot.db,
            faction=character.get("faction", ""),
            year=gs["current_year"] if gs else 0,
            turn=gs["current_turn"] if gs else 0,
            mission=CLEAR_ORDERS_MISSION,
        )
        if already:
            return "Your clan's orders have already been cleared once this turn."
        return None

    async def _clear_clan_orders(self, daimyo: dict) -> str:
        """Clear all of daimyo's clan orders, log the use, and notify the clan."""
        from bot.services.queries import characters, game_state, logs

        error = await self._clear_orders_precheck(daimyo)
        if error:
            return error

        faction = daimyo.get("faction", "")
        cleared = await characters.clear_faction_missions(self.bot.db, faction)
        if not cleared:
            return "No one in your clan has an order set this turn."

        gs = await game_state.get_game_state(self.bot.db)
        await logs.append_order_log(
            self.bot.db,
            turn=gs["current_turn"] if gs else 0,
            year=gs["current_year"] if gs else 0,
            submitter_discord_id=daimyo.get("discord_id", ""),
            target_discord_id=daimyo.get("discord_id", ""),
            target_character_name=daimyo.get("character_name", ""),
            target_faction=faction,
            is_proxy=False,
            order_data={
                "mission": CLEAR_ORDERS_MISSION,
                "cleared": [
                    {
                        "discord_id": c["discord_id"],
                        "mission": c["mission"],
                        "location": c["location"],
                        "order_meta": c["order_meta"],
                    }
                    for c in cleared
                ],
            },
        )

        lines = [
            f"• **{c.get('character_name', 'Unknown')}** — "
            f"{describe_order(c['mission'], c['location'], c['order_meta'])}"
            for c in cleared
        ]
        summary = "\n".join(lines)
        ch_id = self.bot.config.channels.get(f"{faction.lower()}_orders")
        channel = self.bot.get_channel(int(ch_id)) if ch_id else None
        if channel is not None:
            try:
                await channel.send(
                    f"**{daimyo.get('character_name', 'The Daimyo')}** has cleared all "
                    f"clan orders for this turn. Everyone must resubmit:\n{summary}"
                )
            except discord.HTTPException:
                pass
        return f"Cleared {len(cleared)} order(s):\n{summary}"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(StatusCog(bot))
