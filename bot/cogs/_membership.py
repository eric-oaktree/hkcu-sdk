"""Clan membership: Daimyo invitations, accepting them, and leaving to become Ronin.

Discord clan roles are the source of truth for membership (``_sync_player_roles``
copies them into the DB each resolve), so every change here swaps the player's
roles at once as well as updating the DB. Not auto-loaded as a cog.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord

from bot.game import game
from bot.cogs._captivity_views import MAX_OPTIONS, _close_button, _OwnedView

if TYPE_CHECKING:
    from bot.cogs.status import StatusCog

logger = logging.getLogger(__name__)

COLOR_MEMBERSHIP = discord.Color.gold()


async def character_slots(db, faction: str) -> tuple[int, int]:
    """(members counting toward the cap, cap) — mirrors /econ recruit-character.

    Dead and captured members don't count.
    """
    from bot.cogs.resolvers import _reputation_tier, _shogun_clan
    from bot.services.queries import characters, clans, game_state, knowledge

    clan_knowledge = await knowledge.get_clan_knowledge(db, faction) or {}
    gs = await game_state.get_game_state(db) or {}
    clan_rec = await clans.get_clan(db, faction) or {}
    limit = game().character_limit(
        clan_knowledge,
        supreme=_shogun_clan(gs) == faction,
        pariah=_reputation_tier(int(clan_rec.get("reputation_score") or 0)) == "pariah",
    )
    used = sum(
        1
        for c in await characters.get_all_characters(db)
        if c.get("faction") == faction
        and (c.get("status") or "").lower() not in ("dead", "captured")
    )
    return used, limit


async def change_clan(bot, character: dict, new_faction: str) -> str:
    """Move a character to ``new_faction`` ("" = Ronin). Returns a note on Discord trouble.

    Clears their title and pending order (both belonged to the old clan), gives
    up command of any army, drops their other invitations, and swaps Discord
    roles so the role sync keeps the change.
    """
    from bot.cogs.resolvers import is_npc_id
    from bot.services.queries import armies, characters, clans, invites, reference

    discord_id = str(character["discord_id"])
    old_title = (character.get("title") or "").strip()
    await characters.update_character(
        bot.db,
        discord_id,
        faction=new_faction,
        title="",
        mission="",
        location="",
        order_meta="",
    )
    for army in await armies.get_all_armies(bot.db):
        if army.get("leader_id") == discord_id:
            await armies.update_army(bot.db, army["army_name"], leader_id="")
    await invites.clear_invites_for(bot.db, discord_id)

    if is_npc_id(discord_id):
        return ""
    guild = bot.get_guild(bot.config.guild_id)
    member = guild.get_member(int(discord_id)) if guild else None
    if member is None and guild is not None:
        try:
            member = await guild.fetch_member(int(discord_id))
        except discord.HTTPException:
            member = None
    if member is None:
        return " Their Discord roles will need updating by an umpire."

    clan_names = {c.get("clan_name") for c in await clans.get_all_clans(bot.db)}
    # Titles belong to the old clan, so every title role goes too.
    title_names = set(await reference.get_all_titles(bot.db)) | {
        game().leader_title,
        old_title,
    }
    stale = [
        r
        for r in member.roles
        if (r.name in clan_names and r.name != new_faction) or r.name in title_names
    ]
    new_role = discord.utils.get(guild.roles, name=new_faction) if new_faction else None
    try:
        if stale:
            await member.remove_roles(*stale, reason="Changed clan")
        if new_role and new_role not in member.roles:
            await member.add_roles(new_role, reason="Joined clan")
    except discord.HTTPException:
        logger.warning("membership: could not swap roles for %s", discord_id)
        return " Their Discord roles could not be updated; please ask an umpire."

    # Letter threads, jail threads and per-member overwrites follow the clan too.
    resolvers_cog = bot.cogs.get("ResolversCog")
    if resolvers_cog is not None:
        try:
            await resolvers_cog._sync_clan_change_access(
                member, character.get("faction") or "", new_faction
            )
        except Exception:
            logger.warning(
                "membership: could not move channel access for %s",
                discord_id,
                exc_info=True,
            )
            return " Their channel access will update at the next resolve."
    return ""


# ---------------------------------------------------------------------------
# Daimyo: invite players at the capital
# ---------------------------------------------------------------------------


def _who(c: dict) -> str:
    return f"member of {c['faction']}" if c.get("faction") else "Ronin"


class InviteView(_OwnedView):
    def __init__(
        self,
        cog: "StatusCog",
        owner_id: int,
        *,
        clan: str,
        capital: str,
        candidates: list[dict],
        used: int,
        limit: int,
    ) -> None:
        super().__init__(owner_id)
        self.cog = cog
        self.clan = clan
        self.capital = capital
        self.candidates = candidates[:MAX_OPTIONS]
        self.used = used
        self.limit = limit
        self.selected: str | None = None
        self._build()

    @property
    def candidate(self) -> dict | None:
        return next((c for c in self.candidates if c["id"] == self.selected), None)

    def embed(self) -> discord.Embed:
        embed = discord.Embed(
            title=f"Invite to {self.clan}",
            description=(
                f"Invite a player at **{self.capital}** to join **{self.clan}**. "
                "They can accept with `/player clan` until the next resolve. "
                f"**{self.used} / {self.limit}** character slots are filled; a slot "
                "must be free when they accept."
            ),
            color=COLOR_MEMBERSHIP,
        )
        lines = [
            ("▸ " if c["id"] == self.selected else "• ")
            + f"**{c['name']}** ({_who(c)})"
            + (" · ✉️ invited" if c.get("invited") else "")
            for c in self.candidates
        ]
        embed.add_field(
            name=f"Players at {self.capital}",
            value="\n".join(lines)[:1024] or "Nobody you can invite is here.",
            inline=False,
        )
        embed.set_footer(
            text=(
                "Members of other clans who accept leave their old clan. Daimyo and "
                "prisoners can't be invited."
            )
        )
        return embed

    def _build(self) -> None:
        self.clear_items()
        if self.candidates:
            select = discord.ui.Select(
                placeholder="Choose a player…",
                options=[
                    discord.SelectOption(
                        label=c["name"][:100],
                        value=c["id"],
                        emoji="✉️" if c.get("invited") else None,
                        description=(
                            _who(c) + (" · invited" if c.get("invited") else "")
                        )[:100],
                        default=c["id"] == self.selected,
                    )
                    for c in self.candidates
                ],
            )
            select.callback = self._on_select
            self.add_item(select)
        candidate = self.candidate
        invited = bool(candidate and candidate.get("invited"))
        button = discord.ui.Button(
            label="Withdraw invite" if invited else "Send invite",
            emoji="✉️",
            style=(
                discord.ButtonStyle.secondary
                if invited
                else discord.ButtonStyle.primary
            ),
            disabled=candidate is None,
        )
        button.callback = self._on_toggle
        self.add_item(button)
        self.add_item(_close_button(self))

    async def _on_select(self, interaction: discord.Interaction) -> None:
        self.selected = interaction.data["values"][0]
        self._build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def _on_toggle(self, interaction: discord.Interaction) -> None:
        candidate = self.candidate
        if candidate is None:
            await interaction.response.defer()
            return
        if candidate.get("invited"):
            action = lambda: self.cog._withdraw_invite(  # noqa: E731
                interaction.user.id, candidate["id"]
            )
        else:
            action = lambda: self.cog._send_invite(  # noqa: E731
                interaction.user.id, candidate["id"]
            )
        await self._run(interaction, action, self.embed())


# ---------------------------------------------------------------------------
# Player: accept / decline invites, leave the clan
# ---------------------------------------------------------------------------


def membership_embed(character: dict, invites: list[str]) -> discord.Embed:
    faction = character.get("faction") or ""
    title = character.get("title") or ""
    if faction:
        description = f"You are a member of **{faction}**" + (
            f" (**{title}**)." if title else "."
        )
    else:
        description = "You are a **Ronin**: you belong to no clan."
    embed = discord.Embed(
        title="Clan membership", description=description, color=COLOR_MEMBERSHIP
    )
    embed.add_field(
        name="Invitations",
        value="\n".join(f"✉️ **{clan}**" for clan in invites)
        or "None. A Daimyo can invite you while you are at their capital.",
        inline=False,
    )
    notes = [
        "Accepting an invitation moves you to that clan at once; you must still be "
        "at its capital and it must have a free slot.",
        "Changing clan (or leaving) clears your title and this turn's order, and "
        "you give up command of any army.",
    ]
    if faction:
        notes.append(
            "A Daimyo can't leave or change clan; pass the title on first."
            if title == game().leader_title
            else "Leaving makes you a Ronin."
        )
    embed.add_field(name="How it works", value="\n".join(f"• {n}" for n in notes))
    embed.set_footer(text="Invitations lapse at the next resolve.")
    return embed


class MembershipView(_OwnedView):
    def __init__(
        self,
        cog: "StatusCog",
        owner_id: int,
        *,
        character: dict,
        invites: list[str],
    ) -> None:
        super().__init__(owner_id)
        self.cog = cog
        self.character = character
        self.invites = invites[:MAX_OPTIONS]
        self.selected: str | None = None
        self.confirming_leave = False
        self._build()

    def embed(self) -> discord.Embed:
        return membership_embed(self.character, self.invites)

    def _build(self) -> None:
        self.clear_items()
        faction = self.character.get("faction") or ""
        is_daimyo = self.character.get("title") == game().leader_title

        if self.confirming_leave:
            confirm = discord.ui.Button(
                label=f"Leave {faction} and become Ronin"[:80],
                style=discord.ButtonStyle.danger,
            )
            confirm.callback = self._on_confirm_leave
            keep = discord.ui.Button(
                label="Keep my clan", style=discord.ButtonStyle.secondary
            )
            keep.callback = self._on_keep
            self.add_item(confirm)
            self.add_item(keep)
            return

        if self.invites:
            select = discord.ui.Select(
                placeholder="Choose an invitation…",
                options=[
                    discord.SelectOption(
                        label=clan[:100],
                        value=clan,
                        emoji="✉️",
                        default=clan == self.selected,
                    )
                    for clan in self.invites
                ],
            )
            select.callback = self._on_select
            self.add_item(select)
            none = self.selected is None
            accept = discord.ui.Button(
                label="Accept",
                style=discord.ButtonStyle.success,
                disabled=none or is_daimyo,
            )
            accept.callback = self._on_accept
            decline = discord.ui.Button(
                label="Decline", style=discord.ButtonStyle.secondary, disabled=none
            )
            decline.callback = self._on_decline
            self.add_item(accept)
            self.add_item(decline)

        if faction:
            leave = discord.ui.Button(
                label="Leave clan…",
                style=discord.ButtonStyle.danger,
                disabled=is_daimyo,
            )
            leave.callback = self._on_leave
            self.add_item(leave)
        self.add_item(_close_button(self))

    async def _refresh(self, interaction: discord.Interaction) -> None:
        self._build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        self.selected = interaction.data["values"][0]
        await self._refresh(interaction)

    async def _on_accept(self, interaction: discord.Interaction) -> None:
        clan = self.selected
        await self._run(
            interaction, lambda: self.cog._accept_invite(interaction.user.id, clan)
        )

    async def _on_decline(self, interaction: discord.Interaction) -> None:
        clan = self.selected
        await self._run(
            interaction, lambda: self.cog._decline_invite(interaction.user.id, clan)
        )

    async def _on_leave(self, interaction: discord.Interaction) -> None:
        self.confirming_leave = True
        await self._refresh(interaction)

    async def _on_keep(self, interaction: discord.Interaction) -> None:
        self.confirming_leave = False
        await self._refresh(interaction)

    async def _on_confirm_leave(self, interaction: discord.Interaction) -> None:
        await self._run(interaction, lambda: self.cog._leave_clan(interaction.user.id))


# ---------------------------------------------------------------------------
# Court titles (Daimyo grants / revokes)
# ---------------------------------------------------------------------------


def court_embed(clan: str, court: dict) -> discord.Embed:
    embed = discord.Embed(title=f"Court of {clan}", color=COLOR_MEMBERSHIP)
    lines = [f"👑 **Daimyo**: {court.get('daimyo') or 'vacant'}"]
    for t in court["titles"]:
        if t["holder"]:
            who = t["holder"] + (" (⛓ captured)" if t.get("holder_captured") else "")
        else:
            who = "*vacant*"
        line = f"🎖 **{t['title']}**: {who}"
        if t["locked"]:
            line += f" · 🔒 {t['locked']}"
        lines.append(line)
    embed.add_field(name="Titles", value="\n".join(lines)[:1024], inline=False)
    embed.set_footer(
        text=(
            "Each title has one holder and each member holds one title. Granting a "
            "title takes it from its holder and replaces the new holder's old title."
        )
    )
    return embed


ABDICATE = "__leader__"  # title-select value for passing on the leader title


class TitlesView(_OwnedView):
    """Daimyo: pick a title, then grant it to a member or revoke it.

    Picking the leader title instead offers abdication to a player member (with a
    confirmation step).
    """

    def __init__(
        self, cog: "StatusCog", owner_id: int, *, clan: str, court: dict
    ) -> None:
        super().__init__(owner_id)
        self.cog = cog
        self.clan = clan
        self.court = court
        self.titles = court["titles"][:MAX_OPTIONS]
        self.members = court["members"][:MAX_OPTIONS]
        from bot.cogs.resolvers import is_npc_id

        self.heirs = [m for m in court["members"] if not is_npc_id(m["id"])][
            :MAX_OPTIONS
        ]
        self.title: str | None = None
        self.member: str | None = None
        self.confirming = False
        self._build()

    @property
    def abdicating(self) -> bool:
        return self.title == ABDICATE

    @property
    def entry(self) -> dict | None:
        return next((t for t in self.titles if t["title"] == self.title), None)

    def embed(self) -> discord.Embed:
        embed = court_embed(self.clan, self.court)
        if self.abdicating:
            heir = next((m for m in self.heirs if m["id"] == self.member), None)
            if not self.heirs:
                text = "No free player member of your clan can succeed you."
            elif heir is None:
                text = "Choose your heir. They become Daimyo at once."
            else:
                text = f"Abdicate in favour of **{heir['name']}**"
                if heir["title"]:
                    text += f", who gives up **{heir['title']}**"
                text += ". You will hold no title."
                if self.confirming:
                    text = f"⚠️ {text}\n**This can't be undone.** Confirm?"
            embed.add_field(name="Selected: Abdicate", value=text, inline=False)
            return embed
        entry = self.entry
        if entry is not None:
            member = next((m for m in self.members if m["id"] == self.member), None)
            if entry["locked"]:
                text = f"🔒 Your clan can't grant this yet: {entry['locked']}."
            elif member is None:
                text = "Choose who should hold it."
            else:
                text = f"Grant **{entry['title']}** to **{member['name']}**"
                if entry["holder"] and entry["holder_id"] != member["id"]:
                    text += f", taking it from **{entry['holder']}**"
                if member["title"]:
                    text += f". {member['name']} gives up **{member['title']}**"
                text += "."
            embed.add_field(
                name=f"Selected: {entry['title']}", value=text, inline=False
            )
        return embed

    def _build(self) -> None:
        self.clear_items()
        if self.abdicating and self.confirming:
            confirm = discord.ui.Button(
                label="Confirm abdication", style=discord.ButtonStyle.danger
            )
            confirm.callback = self._on_confirm_abdicate
            back = discord.ui.Button(label="Back", style=discord.ButtonStyle.secondary)
            back.callback = self._on_back
            self.add_item(confirm)
            self.add_item(back)
            return

        title_select = discord.ui.Select(
            placeholder="Choose a title…",
            options=[
                discord.SelectOption(
                    label="Daimyo (abdicate)",
                    value=ABDICATE,
                    emoji="👑",
                    description="pass rule of the clan to another member",
                    default=self.abdicating,
                )
            ]
            + [
                discord.SelectOption(
                    label=t["title"][:100],
                    value=t["title"],
                    emoji="🔒" if t["locked"] else "🎖",
                    description=(f"held by {t['holder']}" if t["holder"] else "vacant")[
                        :100
                    ],
                    default=t["title"] == self.title,
                )
                for t in self.titles[: MAX_OPTIONS - 1]
            ],
        )
        title_select.callback = self._on_title
        self.add_item(title_select)

        if self.abdicating:
            if self.heirs:
                heir_select = discord.ui.Select(
                    placeholder="Abdicate to…",
                    options=[
                        discord.SelectOption(
                            label=m["name"][:100],
                            value=m["id"],
                            description=(
                                f"currently {m['title']}" if m["title"] else "no title"
                            )[:100],
                            default=m["id"] == self.member,
                        )
                        for m in self.heirs
                    ],
                )
                heir_select.callback = self._on_member
                self.add_item(heir_select)
            abdicate = discord.ui.Button(
                label="Abdicate",
                emoji="👑",
                style=discord.ButtonStyle.danger,
                disabled=self.member is None,
            )
            abdicate.callback = self._on_abdicate
            self.add_item(abdicate)
            self.add_item(_close_button(self))
            return

        entry = self.entry
        if entry is not None and not entry["locked"] and self.members:
            member_select = discord.ui.Select(
                placeholder="Grant it to…",
                options=[
                    discord.SelectOption(
                        label=m["name"][:100],
                        value=m["id"],
                        description=(
                            f"currently {m['title']}" if m["title"] else "no title"
                        )[:100],
                        default=m["id"] == self.member,
                    )
                    for m in self.members
                ],
            )
            member_select.callback = self._on_member
            self.add_item(member_select)

        grant = discord.ui.Button(
            label="Grant title",
            style=discord.ButtonStyle.success,
            disabled=(
                entry is None
                or bool(entry["locked"])
                or self.member is None
                or self.member == entry["holder_id"]
            ),
        )
        grant.callback = self._on_grant
        revoke = discord.ui.Button(
            label="Revoke title",
            style=discord.ButtonStyle.danger,
            disabled=entry is None or not entry["holder"],
        )
        revoke.callback = self._on_revoke
        self.add_item(grant)
        self.add_item(revoke)
        self.add_item(_close_button(self))

    async def _refresh(self, interaction: discord.Interaction) -> None:
        self._build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def _on_title(self, interaction: discord.Interaction) -> None:
        self.title = interaction.data["values"][0]
        self.member = None
        self.confirming = False
        await self._refresh(interaction)

    async def _on_abdicate(self, interaction: discord.Interaction) -> None:
        self.confirming = True
        await self._refresh(interaction)

    async def _on_back(self, interaction: discord.Interaction) -> None:
        self.confirming = False
        await self._refresh(interaction)

    async def _on_confirm_abdicate(self, interaction: discord.Interaction) -> None:
        heir = self.member
        await self._run(
            interaction, lambda: self.cog._abdicate(interaction.user.id, heir)
        )

    async def _on_member(self, interaction: discord.Interaction) -> None:
        self.member = interaction.data["values"][0]
        await self._refresh(interaction)

    async def _on_grant(self, interaction: discord.Interaction) -> None:
        title, member = self.title, self.member
        await self._run(
            interaction,
            lambda: self.cog._grant_title(interaction.user.id, member, title),
        )

    async def _on_revoke(self, interaction: discord.Interaction) -> None:
        title = self.title
        await self._run(
            interaction, lambda: self.cog._revoke_title(interaction.user.id, title)
        )
