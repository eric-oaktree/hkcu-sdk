# bot/cogs/tech_selection.py
from __future__ import annotations

import logging
from dataclasses import dataclass

import discord
from discord import app_commands
from discord.ext import commands

from bot.game import game
from bot.checks import require_admin

logger = logging.getLogger(__name__)

# Discord's limits.
MAX_BUTTONS = 25
MAX_OPTIONS = 25
MAX_FIELDS = 25


def tech_choosers() -> list[str]:
    """Titles that may allocate a faction's tech advances."""
    officers = [o.name for o in game().officers if o.effects.get("choose_tech")]
    return [game().leader_title, *officers]


def _calc_techs_unlocked(knowledge: int) -> int:
    """Return number of tech advances unlocked for a given knowledge total."""
    result = 0
    for advances, threshold in enumerate(game().breakpoints):
        if knowledge >= threshold:
            result = advances
        else:
            break
    return result


def add_tree_levels(embed: discord.Embed, knowledge: dict) -> None:
    """List every tree's level: as fields, or as text past Discord's 25 fields."""
    trees = game().trees
    levels = [
        (f"{t.emoji} {t.name}", str(int(knowledge.get(slot) or 0)))
        for slot, t in trees.items()
    ]
    if len(embed.fields) + len(levels) <= MAX_FIELDS:
        for name, value in levels:
            embed.add_field(name=name, value=value, inline=True)
        return
    lines = [f"{name}: **{value}**" for name, value in levels]
    embed.description = "\n".join([embed.description or "", *lines]).strip()[:4096]


@dataclass
class PendingSelection:
    clan: str
    channel_id: int
    remaining: int  # count when prompt was posted; used for footer text only


class TechSelectionView(discord.ui.View):
    def __init__(self, cog: "TechSelectionCog", clan: str) -> None:
        super().__init__(
            timeout=86400
        )  # 24 hours; admin can re-run /tech-check after restart
        self.cog = cog
        self.clan = clan
        trees = list(game().trees.items())
        if len(trees) > MAX_BUTTONS:
            self._add_menus(trees)
            return
        for tree, info in trees:
            button = discord.ui.Button(
                label=info.name,
                emoji=info.emoji,
                style=discord.ButtonStyle.secondary,
            )
            button.callback = self._make_callback(tree)
            self.add_item(button)

    def _add_menus(self, trees: list) -> None:
        """Too many trees for buttons: offer them in menus of 25."""
        for start in range(0, len(trees), MAX_OPTIONS):
            page = trees[start : start + MAX_OPTIONS]
            menu = discord.ui.Select(
                placeholder=f"{page[0][1].name} – {page[-1][1].name}"[:150],
                options=[
                    discord.SelectOption(label=t.name, value=slot, emoji=t.emoji)
                    for slot, t in page
                ],
            )
            menu.callback = self._make_menu_callback(menu)
            self.add_item(menu)

    def _make_menu_callback(self, menu: discord.ui.Select):
        async def callback(interaction: discord.Interaction) -> None:
            await self.cog._handle_tech_button(
                interaction, self.clan, menu.values[0], self
            )

        return callback

    def _make_callback(self, tree: str):
        async def callback(interaction: discord.Interaction) -> None:
            await self.cog._handle_tech_button(interaction, self.clan, tree, self)

        return callback


class TechSelectionCog(commands.Cog):
    def __init__(self, bot) -> None:
        self.bot = bot
        self._pending: dict[int, PendingSelection] = {}

    async def check_and_prompt_all(self) -> int:
        """Check all clans for unallocated tech points and post selection prompts.

        Returns the count of clans prompted. Never raises — errors are logged.
        """
        from bot.services.queries import knowledge as knowledge_queries

        try:
            rows = await knowledge_queries.get_all_knowledge(self.bot.db)
        except Exception:
            logger.exception("tech_selection: failed to fetch knowledge data")
            return 0

        prompted = 0
        for row in rows:
            clan = row.get("clan", "")
            if not clan:
                continue
            try:
                techs_unlocked = _calc_techs_unlocked(int(row.get("knowledge") or 0))
                allocated = sum(int(row.get(t) or 0) for t in game().trees)
                remaining = techs_unlocked - allocated
            except (ValueError, TypeError):
                logger.warning("tech_selection: could not parse row for clan %r", clan)
                continue

            if remaining < 0:
                logger.warning(
                    "tech_selection: clan %r has negative remaining techs (%d), skipping",
                    clan,
                    remaining,
                )
                continue
            if remaining == 0:
                continue

            channel_key = f"{clan.lower()}_orders"
            channel_id = self.bot.config.channels.get(channel_key)
            if not channel_id:
                logger.warning(
                    "tech_selection: no orders channel configured for clan %r (key %r)",
                    clan,
                    channel_key,
                )
                continue

            await self._prompt_clan(clan, channel_id, remaining, row)
            prompted += 1

        return prompted

    async def _prompt_clan(
        self, clan: str, channel_id: int, remaining: int, row_dict: dict
    ) -> None:
        """Post a tech selection embed+buttons to the clan's channel."""
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            logger.warning(
                "tech_selection: channel %d not found for clan %r", channel_id, clan
            )
            return
        embed = self._build_prompt_embed(clan, remaining, row_dict)
        view = TechSelectionView(self, clan)
        msg = await channel.send(embed=embed, view=view)
        self._pending[msg.id] = PendingSelection(
            clan=clan, channel_id=channel_id, remaining=remaining
        )

    def _build_prompt_embed(
        self, clan: str, remaining: int, row_dict: dict
    ) -> discord.Embed:
        """Build the gold embed for tech selection."""
        embed = discord.Embed(
            title=f"⚙️ Technology Selection — {clan}",
            description="A new technology point is available. Choose a tree to advance.",
            color=0xFFD700,
        )
        add_tree_levels(embed, row_dict)
        after = remaining - 1
        if after == 0:
            footer = "This is the last tech point to allocate"
        elif after == 1:
            footer = "1 tech point remaining after this selection"
        else:
            footer = f"{after} tech points remaining after this selection"
        embed.set_footer(text=footer)
        return embed

    def _build_confirm_embed(
        self, clan: str, tree: str, new_value: int, remaining_after: int
    ) -> discord.Embed:
        """Build the green confirmation embed after a successful click."""
        emoji = game().trees[tree].emoji
        display = game().trees[tree].name
        embed = discord.Embed(
            title=f"✅ Technology Updated — {clan}",
            description=f"{emoji} {display} advanced to level {new_value}.",
            color=0x57F287,
        )
        if remaining_after > 0:
            embed.set_footer(text="Another selection prompt has been posted.")
        return embed

    async def _handle_tech_button(
        self,
        interaction: discord.Interaction,
        clan: str,
        tree: str,
        view: TechSelectionView,
    ) -> None:
        """Button callback — validates auth, writes to DB, continues loop."""
        from bot.services.queries import characters as character_queries
        from bot.services.queries import knowledge as knowledge_queries

        await interaction.response.defer(ephemeral=True)

        pending = self._pending.get(interaction.message.id)
        if pending is None:
            await interaction.followup.send(
                "This tech selection is no longer active. Ask an admin to run /tech-check.",
                ephemeral=True,
            )
            return

        # Authorization check — always fetches fresh
        roster_row = await character_queries.get_character(
            self.bot.db, str(interaction.user.id)
        )
        # Reject if no row, wrong title, OR wrong faction (both must be correct to authorize)
        if not roster_row or (
            roster_row.get("title") not in tech_choosers()
            or roster_row.get("faction") != clan
        ):
            await interaction.followup.send(
                f"Only the clan's {' or '.join(tech_choosers())} may select a technology.",
                ephemeral=True,
            )
            return

        # Authorized — remove from pending and disable buttons immediately
        del self._pending[interaction.message.id]
        for item in view.children:
            item.disabled = True
        await interaction.message.edit(view=view)

        # Re-fetch the knowledge row to get current values
        row_data = await knowledge_queries.get_clan_knowledge(self.bot.db, clan)

        if row_data is None:
            logger.error(
                "tech_selection: could not find knowledge row for clan %r after click",
                clan,
            )
            await interaction.followup.send(
                "Error: could not locate knowledge data. Contact an admin.",
                ephemeral=True,
            )
            return

        # Increment chosen tree and write to DB
        new_value = int(row_data.get(tree) or 0) + 1
        try:
            await knowledge_queries.update_clan_knowledge(
                self.bot.db, clan, **{tree: new_value}
            )
        except Exception:
            logger.exception(
                "tech_selection: failed to write tree update for clan %r tree %r",
                clan,
                tree,
            )
            await interaction.followup.send(
                "Error: failed to save tech selection. Ask an admin to run /tech-check to retry.",
                ephemeral=True,
            )
            return

        # Update local row dict for remaining calculation
        row_data = dict(row_data)
        row_data[tree] = new_value
        remaining = _calc_techs_unlocked(int(row_data.get("knowledge") or 0)) - sum(
            int(row_data.get(t) or 0) for t in game().trees
        )

        # Post confirmation embed
        confirm_embed = self._build_confirm_embed(clan, tree, new_value, remaining)
        channel = self.bot.get_channel(pending.channel_id)
        if channel:
            await channel.send(embed=confirm_embed)
        else:
            await interaction.followup.send(embed=confirm_embed)

        # Continue the loop if more techs remain
        if remaining > 0:
            await self._prompt_clan(clan, pending.channel_id, remaining, row_data)

    @app_commands.command(
        name="tech-check",
        description="Check and prompt clans with unallocated tech points. Admin only.",
    )
    @require_admin()
    async def tech_check(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            count = await self.check_and_prompt_all()
            if count > 0:
                await interaction.followup.send(
                    f"Prompted {count} clan(s) with pending tech selections.",
                    ephemeral=True,
                )
            else:
                await interaction.followup.send(
                    "No clans have pending technology selections.", ephemeral=True
                )
        except Exception as e:
            await interaction.followup.send(f"Error: {e}", ephemeral=True)


async def setup(bot) -> None:
    await bot.add_cog(TechSelectionCog(bot))
