"""Discord panels for capture, execution, prisoners, escape and recruit/revive.

The panels only collect choices. Every action re-validates through the owning
cog's helpers when a button is pressed, because the game may have changed while
the panel was open. Not auto-loaded as a cog.

Target Authority is secret, so odds are shown as a guaranteed minimum.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Awaitable, Callable

import discord

from bot.cogs import _jail
from bot.game import game
from bot.game.orders import signed

if TYPE_CHECKING:
    from bot.cogs.status import StatusCog

logger = logging.getLogger(__name__)

PANEL_TIMEOUT = 600
MAX_OPTIONS = 25

COLOR_CAPTURE = discord.Color.orange()
COLOR_EXECUTE = discord.Color.dark_red()
COLOR_PRISONERS = discord.Color.blue()
COLOR_RECRUIT = discord.Color.green()


def _pct(target: dict, secret: bool) -> int:
    return _jail.min_chance_pct(
        secret=secret, leads_army=target["leads_army"], foreign=target["foreign"]
    )


def _target_tags(target: dict) -> str:
    return ("🔒" if target.get("prisoner") else "") + (
        "⏳" if target.get("queued") else ""
    )


def _target_line(target: dict, secret: bool, selected: bool) -> str:
    where = [target["faction"] if target["foreign"] else "own clan"]
    if target.get("location"):
        where.append(target["location"])
    if target["leads_army"]:
        where.append("leads army")
    chance = f"≥ {_pct(target, secret)}%"
    if not secret:
        chance += f" (secret ≥ {_pct(target, True)}%)"
    tags = _target_tags(target)
    name = f"**{target['name']}**"
    line = f"{tags + ' ' if tags else ''}{name} ({' · '.join(where)}) · {chance}"
    return f"▸ {line}" if selected else f"• {line}"


def _execution_cost() -> str:
    change = game().rep("execution")
    if not change:
        return ""
    return f" A public execution: **{signed(change)} reputation** for your clan."


def _breakdown_block(target: dict, secret: bool, own_authority: int) -> str:
    rows = _jail.visible_breakdown(
        secret=secret, leads_army=target["leads_army"], foreign=target["foreign"]
    )
    lines = []
    for i, (label, value) in enumerate(rows):
        shown = str(value) if i == 0 else f"{value:+d}".replace("-", "−")
        lines.append(f"{label:<24}{shown:>4}")
    threshold = _jail.min_threshold(
        secret=secret, leads_army=target["leads_army"], foreign=target["foreign"]
    )
    lines.append("─" * 28)
    lines.append(f"{'Threshold at least':<24}{threshold:>4} / 20")
    lines.append(f"{'Chance at least':<24}{threshold * 5:>3}%")
    swing = game().captivity["authority_swing"]
    bonus = 5 * (swing + min(swing, own_authority))
    return (
        "```\n" + "\n".join(lines) + "\n```"
        f"Your Authority is **{own_authority}**; theirs is hidden. Each point you "
        f"have over them adds 5%, up to +{bonus}% above this minimum."
    )


class _OwnedView(discord.ui.View):
    """A panel only its opener can use, which removes its controls on timeout."""

    def __init__(self, owner_id: int) -> None:
        super().__init__(timeout=PANEL_TIMEOUT)
        self.owner_id = owner_id
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == self.owner_id

    async def on_timeout(self) -> None:
        if self.message is not None:
            try:
                await self.message.edit(view=None)
            except discord.HTTPException:
                pass

    async def _finish(
        self, interaction: discord.Interaction, content: str, embed=None
    ) -> None:
        """Show the outcome in place of the panel's controls."""
        self.stop()
        kwargs: dict[str, Any] = {"content": content, "view": None}
        if embed is not None:
            kwargs["embed"] = embed
        await interaction.edit_original_response(**kwargs)

    async def _run(
        self,
        interaction: discord.Interaction,
        action: Callable[[], Awaitable[str]],
        embed=None,
    ) -> None:
        await interaction.response.defer()
        try:
            message = await action()
        except Exception as e:
            logger.exception("captivity panel action failed")
            message = f"Error: {e}"
        await self._finish(interaction, message, embed)


def jail_link_button(guild_id: int, thread_id) -> discord.ui.Button:
    """A link button that opens a jail thread in Discord."""
    return discord.ui.Button(
        label="Open jail thread",
        emoji="🔗",
        style=discord.ButtonStyle.link,
        url=f"https://discord.com/channels/{guild_id}/{thread_id}",
    )


def _close_button(view: _OwnedView) -> discord.ui.Button:
    button = discord.ui.Button(label="Close", style=discord.ButtonStyle.secondary)

    async def _close(interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        await view._finish(interaction, "Panel closed.")

    button.callback = _close
    return button


# ---------------------------------------------------------------------------
# Capture / execute
# ---------------------------------------------------------------------------


class TargetPanelView(_OwnedView):
    """Pick a capture or execution target, toggle Secret, see the minimum odds."""

    def __init__(
        self,
        cog: "StatusCog",
        owner_id: int,
        *,
        mode: str,
        own_authority: int,
        capital: str,
        targets: list[dict],
        queued: list[dict] | None = None,
        preselect: str | None = None,
    ) -> None:
        super().__init__(owner_id)
        assert mode in ("capture", "execute")
        self.cog = cog
        self.mode = mode
        self.own_authority = int(own_authority or 0)
        self.capital = capital
        self.all_targets = targets
        self.targets = targets[:MAX_OPTIONS]
        self.queued = queued or []
        self.secret = False
        ids = {t["id"] for t in self.targets}
        self.selected: str | None = preselect if preselect in ids else None
        self._build()

    @property
    def target(self) -> dict | None:
        return next((t for t in self.targets if t["id"] == self.selected), None)

    def _build(self) -> None:
        self.clear_items()
        target = self.target
        if self.targets:
            select = discord.ui.Select(
                placeholder="Choose a target…",
                options=[
                    discord.SelectOption(
                        label=t["name"][:100],
                        value=t["id"],
                        description=(
                            f"{t['faction'] if t['foreign'] else 'Own clan'}"
                            f"{' · prisoner' if t.get('prisoner') else ''}"
                            f"{' · queued' if t.get('queued') else ''}"
                            f" · ≥ {_pct(t, self.secret)}%"
                        )[:100],
                        emoji=("🔒" if t.get("prisoner") else None),
                        default=t["id"] == self.selected,
                    )
                    for t in self.targets
                ],
            )
            select.callback = self._on_select
            self.add_item(select)

        secret = discord.ui.Button(
            label=f"Secret: {'On' if self.secret else 'Off'}",
            emoji="🕶",
            style=(
                discord.ButtonStyle.primary
                if self.secret
                else discord.ButtonStyle.secondary
            ),
        )
        secret.callback = self._on_secret
        self.add_item(secret)

        queued = bool(target and target.get("queued"))
        if self.mode == "capture":
            label = "Attempt capture"
        else:
            label = "Update order" if queued else "Queue execution"
        go = discord.ui.Button(
            label=label, style=discord.ButtonStyle.danger, disabled=target is None
        )
        go.callback = self._on_confirm
        self.add_item(go)

        if self.mode == "execute" and queued:
            cancel = discord.ui.Button(
                label="Cancel queued execution", style=discord.ButtonStyle.secondary
            )
            cancel.callback = self._on_cancel_queued
            self.add_item(cancel)

        self.add_item(_close_button(self))

    def embed(self) -> discord.Embed:
        target = self.target
        if self.mode == "capture":
            embed = discord.Embed(
                title="Capture: choose a target",
                description=(
                    "Resolves **immediately**: roll d20, succeed on ≤ threshold. "
                    "Each character can be targeted once per turn."
                ),
                color=COLOR_CAPTURE,
            )
        else:
            embed = discord.Embed(
                title="Execution orders",
                description="Resolves at **end of turn**." + _execution_cost(),
                color=COLOR_EXECUTE,
            )
            embed.add_field(
                name="Queued this turn",
                value="\n".join(
                    f"⏳ **{q['name']}** · {'secret' if q['secret'] else 'public'}"
                    for q in self.queued
                )
                or "None",
                inline=False,
            )

        if self.targets:
            lines = [
                _target_line(t, self.secret, t["id"] == self.selected)
                for t in self.targets
            ]
            hidden = len(self.all_targets) - len(self.targets)
            if hidden > 0:
                lines.append(f"…and {hidden} more not shown.")
            text = "\n".join(lines)
            embed.add_field(
                name="Targets (minimum chance; their Authority is hidden)",
                value=text[:1024],
                inline=False,
            )
        else:
            where = f"at **{self.capital}**" if self.capital else "at your capital"
            embed.add_field(
                name="Targets",
                value=(
                    "No valid targets. You can target your own clan members, and "
                    f"foreigners {where}"
                    + (", and prisoners you hold." if self.mode == "execute" else ".")
                ),
                inline=False,
            )

        if target is not None:
            embed.add_field(
                name=f"Selected: {target['name']}",
                value=_breakdown_block(target, self.secret, self.own_authority),
                inline=False,
            )

        footer = (
            "Secret: no world announcement, and the target's clan isn't told of "
            "a failed attempt. Costs −4."
        )
        if self.mode == "execute":
            footer = "🔒 prisoner you hold · ⏳ already queued by you\n" + footer
        embed.set_footer(text=footer)
        return embed

    async def _refresh(self, interaction: discord.Interaction) -> None:
        self._build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        self.selected = interaction.data["values"][0]
        await self._refresh(interaction)

    async def _on_secret(self, interaction: discord.Interaction) -> None:
        self.secret = not self.secret
        await self._refresh(interaction)

    async def _on_confirm(self, interaction: discord.Interaction) -> None:
        target = self.target
        if target is None:
            await interaction.response.defer()
            return
        embed = self.embed()
        if self.mode == "capture":
            action = lambda: self.cog._attempt_capture(  # noqa: E731
                interaction.user.id, target["id"], self.secret
            )
        else:
            action = lambda: self.cog._queue_execution(  # noqa: E731
                interaction.user.id, target["id"], self.secret
            )
        await self._run(interaction, action, embed)

    async def _on_cancel_queued(self, interaction: discord.Interaction) -> None:
        target = self.target
        if target is None:
            await interaction.response.defer()
            return
        await self._run(
            interaction,
            lambda: self.cog._cancel_execution(interaction.user.id, target["id"]),
            self.embed(),
        )


# ---------------------------------------------------------------------------
# Prisoners
# ---------------------------------------------------------------------------


def prisoners_embed(
    faction: str, held: list[dict], held_elsewhere: list[dict]
) -> discord.Embed:
    embed = discord.Embed(title=f"{faction} prisoners", color=COLOR_PRISONERS)

    def _held_line(p: dict) -> str:
        parts = [f"🔒 **{p['name']}** ({p['faction'] or 'no clan'})"]
        if p.get("location"):
            parts.append(p["location"])
        if p.get("thread_id"):
            parts.append(f"<#{p['thread_id']}>")
        if p.get("queued"):
            parts.append("⏳ execution queued")
        guard = int(p.get("guard_mon") or 0)
        if guard:
            parts.append(
                f"🛡 {guard} Mon/turn (−{_jail.guard_reduction(guard)}% escape)"
            )
        if p.get("assisting"):  # only ever set for the assister's own view
            parts.append("🤝 you are secretly helping them")
        return " · ".join(parts)

    embed.add_field(
        name=f"Held by {faction}",
        value="\n".join(_held_line(p) for p in held)[:1024] or "None",
        inline=False,
    )
    embed.add_field(
        name=f"{faction} members held elsewhere",
        value="\n".join(
            f"⛓ **{p['name']}** held by **{p['captor']}**"
            + (f" at {p['location']}" if p.get("location") else "")
            for p in held_elsewhere
        )[:1024]
        or "None",
        inline=False,
    )
    return embed


class PrisonersView(_OwnedView):
    """Daimyo controls for held prisoners: release, transfer, execute."""

    def __init__(
        self,
        cog: "StatusCog",
        owner_id: int,
        *,
        embed: discord.Embed,
        prisoners: list[dict],
        clans: list[str],
    ) -> None:
        super().__init__(owner_id)
        self.cog = cog
        self.base_embed = embed
        self.prisoners = prisoners[:MAX_OPTIONS]
        self.clans = clans[:MAX_OPTIONS]
        self.selected: str | None = None
        self.choosing: str | None = None  # "clan" (transfer) or "guard"
        self._build()

    @property
    def prisoner(self) -> dict | None:
        return next((p for p in self.prisoners if p["id"] == self.selected), None)

    def embed(self) -> discord.Embed:
        embed = self.base_embed.copy()
        embed.set_footer(
            text=(
                "Release frees a prisoner now. Transfer hands them to another clan "
                "immediately; no acceptance is needed. Guard: every "
                f"{game().captivity['guard_cost']} Mon per turn cuts their escape "
                f"chance by {game().captivity['guard_effect']}%, paid now and renewed each resolve. "
                "Execute opens the execution panel with that prisoner selected."
            )
        )
        return embed

    def _build(self) -> None:
        self.clear_items()
        select = discord.ui.Select(
            placeholder="Choose a prisoner…",
            options=[
                discord.SelectOption(
                    label=p["name"][:100],
                    value=p["id"],
                    emoji="🔒",
                    description=(
                        f"{p['faction'] or 'no clan'}"
                        f"{' · execution queued' if p.get('queued') else ''}"
                    )[:100],
                    default=p["id"] == self.selected,
                )
                for p in self.prisoners
            ],
        )
        select.callback = self._on_select
        self.add_item(select)

        none = self.prisoner is None
        release = discord.ui.Button(
            label="Release", style=discord.ButtonStyle.success, disabled=none
        )
        release.callback = self._on_release
        transfer = discord.ui.Button(
            label="Transfer…",
            style=discord.ButtonStyle.primary,
            disabled=none or not self.clans,
        )
        transfer.callback = self._on_transfer
        execute = discord.ui.Button(
            label="Execute…", style=discord.ButtonStyle.danger, disabled=none
        )
        execute.callback = self._on_execute
        guard = discord.ui.Button(
            label="Guard…",
            emoji="🛡",
            style=discord.ButtonStyle.secondary,
            disabled=none,
        )
        guard.callback = self._on_guard
        for item in (release, transfer, guard, execute):
            self.add_item(item)
        thread_id = (self.prisoner or {}).get("thread_id")
        if thread_id:
            self.add_item(jail_link_button(self.cog.bot.config.guild_id, thread_id))
        self.add_item(_close_button(self))

        if self.choosing == "guard" and not none:
            current = int(self.prisoner.get("guard_mon") or 0)
            guard_select = discord.ui.Select(
                placeholder="Guard level (Mon per turn)…",
                options=[
                    discord.SelectOption(
                        label=(
                            f"{mon} Mon/turn: −{_jail.guard_reduction(mon)}% escape"
                            if mon
                            else "No guard"
                        ),
                        value=str(mon),
                        default=mon == current,
                    )
                    for mon in _jail.guard_levels()
                ][:MAX_OPTIONS],
            )
            guard_select.callback = self._on_guard_level
            self.add_item(guard_select)

        if self.choosing == "clan" and not none:
            prisoner_clan = self.prisoner.get("faction")
            clan_select = discord.ui.Select(
                placeholder="Transfer to which clan?",
                options=[
                    discord.SelectOption(label=c[:100], value=c)
                    for c in self.clans
                    if c != prisoner_clan
                ][:MAX_OPTIONS]
                or [discord.SelectOption(label="No clan available", value="")],
            )
            clan_select.callback = self._on_clan
            self.add_item(clan_select)

    async def _refresh(self, interaction: discord.Interaction) -> None:
        self._build()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def _on_select(self, interaction: discord.Interaction) -> None:
        self.selected = interaction.data["values"][0]
        self.choosing = None
        await self._refresh(interaction)

    async def _on_release(self, interaction: discord.Interaction) -> None:
        target = self.selected
        await self._run(
            interaction, lambda: self.cog._release(interaction.user.id, target)
        )

    async def _on_transfer(self, interaction: discord.Interaction) -> None:
        self.choosing = "clan"
        await self._refresh(interaction)

    async def _on_guard(self, interaction: discord.Interaction) -> None:
        self.choosing = "guard"
        await self._refresh(interaction)

    async def _on_guard_level(self, interaction: discord.Interaction) -> None:
        mon = int(interaction.data["values"][0])
        target = self.selected
        await self._run(
            interaction,
            lambda: self.cog._set_escape_guard(interaction.user.id, target, mon),
        )

    async def _on_clan(self, interaction: discord.Interaction) -> None:
        clan = interaction.data["values"][0]
        if not clan:
            await interaction.response.defer()
            return
        target = self.selected
        await self._run(
            interaction,
            lambda: self.cog._transfer_prisoner(interaction.user.id, target, clan),
        )

    async def _on_execute(self, interaction: discord.Interaction) -> None:
        target = self.selected
        await interaction.response.defer()
        self.stop()
        await interaction.edit_original_response(
            content="Opened the execution panel below.", view=None
        )
        await self.cog._send_target_panel(interaction, "execute", preselect=target)


# ---------------------------------------------------------------------------
# Captive's view + escape
# ---------------------------------------------------------------------------


def captive_embed(
    character: dict, *, odds: dict, attempted_this_year: bool, year: int | None
) -> discord.Embed:
    captor = character.get("capturing_clan") or "an unknown clan"
    where = character.get("current_location") or "an unknown place"
    embed = discord.Embed(
        title="You are a prisoner",
        description=(
            f"You are held by **{captor}** at **{where}**. You can't give orders "
            "until you are free."
        ),
        color=COLOR_PRISONERS,
    )
    thread_id = character.get("jail_thread_id")
    embed.add_field(
        name="Your jail thread",
        value=(
            f"<#{thread_id}>. Your captors can read it, so you can negotiate there."
            if thread_id
            else "Not open yet. It will be created at the next resolve."
        ),
        inline=False,
    )
    embed.add_field(
        name="Ways out",
        value=(
            f"• {captor}'s Daimyo releases you\n"
            f"• Your clan takes {where}, which frees prisoners held there\n"
            "• Escape"
        ),
        inline=False,
    )
    rules = game().captivity
    resolves = int(character.get("captured_resolves") or 0)
    helpers = odds["assisters"]
    helper_text = f"{helpers} helper{'s' if helpers != 1 else ''}"
    year_text = f" (year {year})" if year else ""
    lines = [
        f"{'Resolves captured':<20}{resolves:>4} × {odds['rate']}%",
        f"{'Base chance':<20}{odds['base']:>3}%   (max {rules['escape_max']}%)",
        f"{'Inside help':<20}{'+' + str(odds['assist']):>3}%   ({helper_text}, max +{rules['assist_max']}%)",
        f"{'Rescue':<20}{'+' + str(odds['rescue']):>3}%   ({odds['rescuers']} infiltrating {where})",
        f"{'Guards':<20}{'−' + str(odds['guard']):>3}%   ({odds['guard_mon']} Mon/turn)",
        "─" * 32,
        f"{'Chance':<20}{odds['final']:>3}%",
        f"{'Attempts this year':<20}{1 if attempted_this_year else 0:>4} / 1{year_text}",
    ]
    embed.add_field(
        name="Escape",
        value=(
            "```\n" + "\n".join(lines) + "\n```"
            f"You gain {odds['rate']}% per resolve: "
            f"{rules['escape_per_turn']}%, plus 1% for every "
            f"{rules['escape_authority_step']} Authority you have. Members of your captors' clan may secretly help "
            f"you. A clanmate infiltrating {where} this turn adds "
            f"{rules['rescue_base']}% plus {rules['rescue_per_authority']}% per "
            f"Authority (up to +{rules['rescue_max']}%; the best one counts) and "
            "comes home with you. Your captors can pay for guards. If you escape you go to your "
            "capital, or to the nearest province your captors don't control if they "
            "hold it."
        ),
        inline=False,
    )
    embed.set_footer(
        text="Your clan's channels are read-only for you while you are captured."
    )
    return embed


class EscapeView(_OwnedView):
    def __init__(
        self,
        cog: "StatusCog",
        owner_id: int,
        *,
        chance: int,
        can_escape: bool = True,
        thread_id=None,
    ) -> None:
        super().__init__(owner_id)
        self.cog = cog
        if can_escape:
            button = discord.ui.Button(
                label=f"Attempt escape ({chance}%)",
                style=discord.ButtonStyle.danger,
                disabled=chance <= 0,
            )
            button.callback = self._on_escape
            self.add_item(button)
        if thread_id:
            self.add_item(jail_link_button(cog.bot.config.guild_id, thread_id))
        self.add_item(_close_button(self))

    async def _on_escape(self, interaction: discord.Interaction) -> None:
        await self._run(
            interaction, lambda: self.cog._attempt_escape(interaction.user.id)
        )


class AssistView(_OwnedView):
    """Captor-clan members (not the Daimyo): secretly help one of your prisoners escape."""

    def __init__(
        self,
        cog: "StatusCog",
        owner_id: int,
        *,
        prisoners: list[dict],
        bonus: int,
        reveal: int,
    ) -> None:
        super().__init__(owner_id)
        self.cog = cog
        self.prisoners = prisoners[:MAX_OPTIONS]
        self.bonus = bonus
        self.reveal = reveal
        self.selected: str | None = None
        self._build()

    @property
    def prisoner(self) -> dict | None:
        return next((p for p in self.prisoners if p["id"] == self.selected), None)

    def note(self) -> str:
        return (
            f"🤝 **Assist escape** betrays your clan: you secretly help one of its "
            f"prisoners escape. It is a free action, stays on until you stop it, and "
            f"your Daimyo isn't told. Your Authority adds **+{self.bonus}%** to their "
            f"escape chance (all assists together add at most "
            f"+{game().captivity['assist_max']}%). If they escape, there is a **{self.reveal}%** "
            f"chance your clan learns you helped."
        )

    def _build(self) -> None:
        self.clear_items()
        select = discord.ui.Select(
            placeholder="Choose one of your clan's prisoners…",
            options=[
                discord.SelectOption(
                    label=p["name"][:100],
                    value=p["id"],
                    emoji="🤝" if p.get("assisting") else "🔒",
                    description=(
                        f"{p.get('faction') or 'no clan'}"
                        + (" · you are helping" if p.get("assisting") else "")
                    )[:100],
                    default=p["id"] == self.selected,
                )
                for p in self.prisoners
            ],
        )
        select.callback = self._on_select
        self.add_item(select)
        prisoner = self.prisoner
        assisting = bool(prisoner and prisoner.get("assisting"))
        button = discord.ui.Button(
            label="Stop assisting" if assisting else "Assist escape",
            emoji="🤝",
            style=(
                discord.ButtonStyle.secondary
                if assisting
                else discord.ButtonStyle.primary
            ),
            disabled=prisoner is None,
        )
        button.callback = self._on_toggle
        self.add_item(button)
        self.add_item(_close_button(self))

    async def _on_select(self, interaction: discord.Interaction) -> None:
        self.selected = interaction.data["values"][0]
        self._build()
        await interaction.response.edit_message(view=self)

    async def _on_toggle(self, interaction: discord.Interaction) -> None:
        prisoner = self.prisoner
        if prisoner is None:
            await interaction.response.defer()
            return
        on = not prisoner.get("assisting")
        await self._run(
            interaction,
            lambda: self.cog._set_escape_assist(
                interaction.user.id, prisoner["id"], on
            ),
        )


# ---------------------------------------------------------------------------
# Recruit or revive
# ---------------------------------------------------------------------------


class RecruitView(_OwnedView):
    """Choose between recruiting a new NPC and reviving a fallen player."""

    def __init__(
        self,
        owner_id: int,
        *,
        dead_players: list[dict],
        on_choice: Callable[[str | None], Awaitable[str]],
    ) -> None:
        super().__init__(owner_id)
        self.on_choice = on_choice
        npc = discord.ui.Button(
            label="Recruit new NPC", style=discord.ButtonStyle.primary
        )
        npc.callback = self._on_npc
        self.add_item(npc)
        self.add_item(_close_button(self))
        select = discord.ui.Select(
            placeholder="Revive a fallen player…",
            options=[
                discord.SelectOption(
                    label=d["name"][:100],
                    value=d["id"],
                    emoji="💀",
                    description=(
                        f"formerly {d['faction']}" if d.get("faction") else "no clan"
                    )[:100],
                )
                for d in dead_players[:MAX_OPTIONS]
            ],
            row=1,
        )
        select.callback = self._on_revive
        self.add_item(select)

    async def _on_npc(self, interaction: discord.Interaction) -> None:
        await self._run(interaction, lambda: self.on_choice(None))

    async def _on_revive(self, interaction: discord.Interaction) -> None:
        target = interaction.data["values"][0]
        await self._run(interaction, lambda: self.on_choice(target))


def recruit_embed(
    faction: str,
    capital: str,
    cost: int,
    used: int,
    limit: int,
    dead_players: list[dict],
) -> discord.Embed:
    embed = discord.Embed(
        title="Recruit Character",
        description=(
            f"Costs **{cost} Mon** and resolves at end of turn in **{capital}**. "
            f"{faction} has **{used} / {limit}** character slots filled."
        ),
        color=COLOR_RECRUIT,
    )
    embed.add_field(
        name=f"Choose who joins {faction}",
        value=(
            "• **New NPC**: a generated retainer your Daimyo directs\n"
            f"• **Revive a fallen player**: a dead player rejoins as a member of "
            f"{faction}, with no title and Authority 0"
        ),
        inline=False,
    )
    lines = [
        f"💀 **{d['name']}**"
        + (f" (formerly {d['faction']})" if d.get("faction") else "")
        for d in dead_players[:MAX_OPTIONS]
    ]
    embed.add_field(
        name="Fallen players", value="\n".join(lines)[:1024] or "None", inline=False
    )
    embed.set_footer(
        text=(
            "If two clans revive the same player in one turn, the first order "
            "resolved wins. The other clan isn't charged."
        )
    )
    return embed
