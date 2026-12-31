"""Admin command cog — admin-only game management commands."""

from __future__ import annotations

import logging
from zoneinfo import ZoneInfo
import datetime

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from bot.checks import require_admin
from bot.game import game
from bot.services import railway_backup
from bot.services.railway_backup import create_backup

logger = logging.getLogger(__name__)

ADMIN_CLEAR_ORDERS_MISSION = "admin_clear_clan_orders"


def _parse_deadline_ts(date_str: str, time_str: str) -> int:
    """Parse YYYY-MM-DD and HH:MM strings in the pack's time zone; return Unix timestamp."""
    dt = datetime.datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    dt = dt.replace(tzinfo=ZoneInfo(game().timezone))
    return int(dt.timestamp())


class AdminClearOrdersConfirmView(discord.ui.View):
    """Confirm/cancel buttons for /admin clear-orders."""

    def __init__(self, cog: "AdminCog", admin_id: int, clan: str) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.admin_id = admin_id
        self.clan = clan

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.admin_id

    @discord.ui.button(label="Clear all clan orders", style=discord.ButtonStyle.danger)
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        self.stop()
        try:
            message = await self.cog._admin_clear_clan_orders(
                self.clan, interaction.user.id
            )
        except Exception as e:
            logger.exception("admin clear-orders: failed")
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


class AdminCog(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    admin_group = app_commands.Group(
        name="admin", description="Admin game management commands"
    )

    @admin_group.command(
        name="set-deadline",
        description="Set the turn submission deadline. Posts to deadlines channel and locks game when reached.",
    )
    @require_admin()
    async def set_deadline(
        self,
        interaction: discord.Interaction,
        date: str,
        time: str,
    ) -> None:
        """Set the turn deadline.

        Parameters
        ----------
        date:
            Date in YYYY-MM-DD format (Boston time).
        time:
            Time in HH:MM format (Boston time, 24-hour clock).
        """
        await interaction.response.defer(ephemeral=True)
        try:
            ts = _parse_deadline_ts(date, time)
        except ValueError:
            await interaction.followup.send(
                "Invalid date or time format. Use `YYYY-MM-DD` for date and `HH:MM` for time.",
                ephemeral=True,
            )
            return

        from bot.services.queries import game_state as gs_queries

        try:
            await gs_queries.set_deadline(self.bot.db, ts)

            # Post announcement to deadlines channel
            deadlines_channel_id = self.bot.config.channels.get("deadlines")
            if deadlines_channel_id:
                channel = self.bot.get_channel(deadlines_channel_id)
                if channel:
                    state = await gs_queries.get_game_state(self.bot.db)
                    turn = state.get("current_turn", "?") if state else "?"
                    year = state.get("current_year", "?") if state else "?"
                    await channel.send(
                        f"**Turn {turn} {year} Deadline:** <t:{ts}:F> (<t:{ts}:R>)"
                    )

            await interaction.followup.send(
                f"Deadline set: <t:{ts}:F> (<t:{ts}:R>)", ephemeral=True
            )
        except Exception as e:
            logger.exception("set-deadline command failed")
            try:
                await interaction.followup.send(f"Error: {e}", ephemeral=True)
            except Exception:
                logger.exception("set-deadline: failed to send error followup")

    @admin_group.command(
        name="relations",
        description="Inspect diplomatic relations for any clan (or all clans).",
    )
    @require_admin()
    @app_commands.describe(
        clan="Clan name to inspect (leave blank to show all relations)"
    )
    async def admin_relations(
        self,
        interaction: discord.Interaction,
        clan: str = "",
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import diplomacy as diplo_queries

            if clan:
                relations = await diplo_queries.get_relations_for_clan(
                    self.bot.db, clan
                )
                title = f"Relations for '{clan}'"
            else:
                relations = await diplo_queries.get_all_relations(self.bot.db)
                title = "All Clan Relations"

            if not relations:
                await interaction.followup.send(
                    f"No relations found{(' for ' + repr(clan)) if clan else ''}.",
                    ephemeral=True,
                )
                return

            lines = []
            for r in relations:
                lines.append(
                    f"`{r['clan_a']}` ↔ `{r['clan_b']}`: **{r['state']}**"
                    f" (turn {r.get('established_turn', '?')})"
                )

            chunks = []
            current = ""
            for line in lines:
                if len(current) + len(line) + 1 > 1900:
                    chunks.append(current)
                    current = line
                else:
                    current = f"{current}\n{line}" if current else line
            if current:
                chunks.append(current)

            embed = discord.Embed(title=title, color=discord.Color.orange())
            embed.description = chunks[0]
            await interaction.followup.send(embed=embed, ephemeral=True)
            for extra in chunks[1:]:
                await interaction.followup.send(extra, ephemeral=True)
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    @admin_group.command(
        name="auto-res",
        description="Enable or disable automated turn resolution after deadline lock.",
    )
    @require_admin()
    async def set_auto_res(
        self,
        interaction: discord.Interaction,
        enabled: bool,
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.services.queries import game_state as gs_queries

            await gs_queries.set_auto_res(self.bot.db, enabled)
            status = "enabled" if enabled else "disabled"
            msg = f"Automated resolution is now **{status}**."
            if not enabled:
                # Drop any pending schedule so re-enabling later can't fire a
                # stale one (possibly mid-turn).
                await gs_queries.clear_res_scheduled_ts(self.bot.db)
            else:
                state = await gs_queries.get_game_state(self.bot.db) or {}
                if (
                    state.get("locked")
                    and state.get("deadline_ts") is None
                    and state.get("res_scheduled_ts") is None
                ):
                    msg += (
                        "\nNote: this turn's deadline already passed and the game is "
                        "locked, so nothing is scheduled for it — run `/resolve` "
                        "manually. Auto-resolve applies from the next deadline."
                    )
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            logger.exception("set-auto-res command failed")
            try:
                await interaction.followup.send(f"Error: {e}", ephemeral=True)
            except Exception:
                logger.exception("set-auto-res: failed to send error followup")
            return

        try:
            umpire_ch_id = self.bot.config.channels.get("umpire")
            if umpire_ch_id:
                ch = self.bot.get_channel(umpire_ch_id)
                if ch:
                    await ch.send(f"Auto-resolve {status} by <@{interaction.user.id}>.")
        except Exception:
            logger.exception("set-auto-res: failed to notify umpire channel")

    @admin_group.command(
        name="backup",
        description="Back up the database now. Only for games hosted on Railway.",
    )
    @require_admin()
    async def backup(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        if not railway_backup.configured():
            await interaction.followup.send(
                "The bot can only make backups on Railway, with `RAILWAY_API_TOKEN` set. "
                "Anywhere else, back the database up with `pg_dump`.",
                ephemeral=True,
            )
            return
        try:
            async with aiohttp.ClientSession() as session:
                backup = await create_backup(session)
            backup_id = backup.get("id", "unknown")
            logger.info("admin backup: complete: %r", backup_id)
            await interaction.followup.send(
                f"Backup complete. ID: `{backup_id}`", ephemeral=True
            )
        except Exception as e:
            logger.exception("admin backup: failed")
            try:
                await interaction.followup.send(f"Backup failed: {e}", ephemeral=True)
            except Exception:
                logger.exception("admin backup: failed to send error followup")

    async def _all_clans_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        from bot.services.queries import clans

        all_clans = await clans.get_all_clans(self.bot.db)
        return [
            app_commands.Choice(name=c["clan_name"], value=c["clan_name"])
            for c in all_clans
            if c.get("clan_name") and current.lower() in c["clan_name"].lower()
        ][:25]

    @admin_group.command(
        name="clear-orders",
        description="Clear every order set in a clan this turn (no once-per-turn limit).",
    )
    @require_admin()
    @app_commands.describe(clan="Clan whose orders to clear")
    @app_commands.autocomplete(clan=_all_clans_autocomplete)
    async def admin_clear_orders(
        self, interaction: discord.Interaction, clan: str
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            from bot.cogs._order_base import describe_order
            from bot.services.queries import characters, clans

            clan_row = await clans.get_clan(self.bot.db, clan)
            if clan_row is None:
                await interaction.followup.send(
                    f"Unknown clan: {clan!r}.", ephemeral=True
                )
                return
            clan = clan_row["clan_name"]

            all_chars = await characters.get_all_characters(self.bot.db)
            pending = [
                c
                for c in all_chars
                if c.get("faction") == clan and (c.get("mission") or "").strip()
            ]
            if not pending:
                await interaction.followup.send(
                    f"No one in **{clan}** has an order set this turn.",
                    ephemeral=True,
                )
                return

            lines = [
                f"• **{c.get('character_name', 'Unknown')}** — "
                f"{describe_order(c.get('mission', ''), c.get('location', ''), c.get('order_meta', ''))}"
                for c in pending
            ]
            await interaction.followup.send(
                f"This will clear **every** order in **{clan}** for this turn.\n\n"
                + "\n".join(lines),
                view=AdminClearOrdersConfirmView(self, interaction.user.id, clan),
                ephemeral=True,
            )
        except Exception as e:
            logger.exception("admin clear-orders command failed")
            await interaction.followup.send(f"Error: {e}", ephemeral=True)

    async def _admin_clear_clan_orders(self, clan: str, admin_id: int) -> str:
        """Clear all of clan's orders, log the admin action, and notify the clan."""
        from bot.cogs._order_base import describe_order
        from bot.services.queries import characters, game_state, logs

        cleared = await characters.clear_faction_missions(self.bot.db, clan)
        if not cleared:
            return f"No one in **{clan}** has an order set this turn."

        gs = await game_state.get_game_state(self.bot.db)
        await logs.append_order_log(
            self.bot.db,
            turn=gs["current_turn"] if gs else 0,
            year=gs["current_year"] if gs else 0,
            submitter_discord_id=str(admin_id),
            target_discord_id=str(admin_id),
            target_character_name="Admin",
            target_faction=clan,
            is_proxy=True,
            order_data={
                "mission": ADMIN_CLEAR_ORDERS_MISSION,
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
        ch_id = self.bot.config.channels.get(f"{clan.lower()}_orders")
        channel = self.bot.get_channel(int(ch_id)) if ch_id else None
        if channel is not None:
            try:
                await channel.send(
                    "An **admin** has cleared all clan orders for this turn. "
                    f"Everyone must resubmit:\n{summary}"
                )
            except discord.HTTPException:
                pass
        return f"Cleared {len(cleared)} order(s) in **{clan}**:\n{summary}"


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AdminCog(bot))
