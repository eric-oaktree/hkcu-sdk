"""Applies what the pack says an order gains and costs (bot/game/orders.py)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from bot.game import game
from bot.game.orders import ORDERS, signed

if TYPE_CHECKING:
    from bot.cogs.resolvers import GameState, ResolversCog


class OrderEffects:
    """One order type's Authority, Reputation, Knowledge and Mon for one resolution.

    Call ``apply`` for each character whose order succeeds, and ``settle`` once at the
    end of the resolver. Authority changes at once. Clan totals wait for ``settle``, so
    they can't upset a resolver's own running treasury and Knowledge totals.
    """

    def __init__(self, cog: "ResolversCog", state: "GameState", order: str) -> None:
        self.cog, self.state, self.order = cog, state, order
        self._reputation: dict[str, list[tuple[str, int]]] = {}
        self._clan: dict[str, dict[str, int]] = {}
        self._notes: dict[str, list[str]] = {}

    def value(self, key: str, character: dict | None = None) -> int | float:
        """A setting of this order. Ronin have their own value of some."""
        ronin = character is not None and not character.get("faction")
        return game().order(self.order, key, ronin=ronin)

    def apply(
        self,
        updates: list[tuple[str, dict]],
        character: dict,
        *,
        reason: str = "",
        only: tuple[str, ...] = ("authority", "reputation", "knowledge", "mon"),
    ) -> None:
        name = character.get("character_name", "Unknown")
        faction = character.get("faction") or ""
        authority = self.value("authority", character) if "authority" in only else 0
        if authority:
            total = max(0, int(character.get("authority") or 0) + authority)
            updates.append((character.get("discord_id", ""), {"authority": total}))
            character["authority"] = total
        if not faction:
            return
        label = self.order.replace("_", " ").capitalize()
        reputation = self.value("reputation") if "reputation" in only else 0
        if reputation:
            self._reputation.setdefault(faction, []).append(
                (reason or f"{label} ({name})", reputation)
            )
        changes = []
        for key in ("knowledge", "mon"):
            amount = self.value(key) if key in only else 0
            if amount:
                totals = self._clan.setdefault(faction, {})
                totals[key] = totals.get(key, 0) + amount
                if amount != ORDERS[self.order][key].default:
                    changes.append(f"{signed(amount)} {key.capitalize()}")
        if changes:
            self._notes.setdefault(faction, []).append(
                f"{label} (**{name}**): {', '.join(changes)}"
            )

    def log(self, mon: int = 0, knowledge: int = 0) -> dict[str, int]:
        """Earnings for _append_character_log: the order's own plus the pack's."""
        earned = {
            "mon_earned": mon + max(0, self.value("mon")),
            "knowledge_gained": knowledge + max(0, self.value("knowledge")),
        }
        return {k: v for k, v in earned.items() if v}

    async def settle(self) -> None:
        """Write the clan totals, and report Knowledge and Mon the pack has changed."""
        from bot.cogs.resolvers import _update_rep_notify
        from bot.services.queries import clans as clan_queries
        from bot.services.queries import knowledge as know_queries

        for faction, totals in self._clan.items():
            if amount := totals.get("knowledge"):
                row = next(
                    (k for k in self.state.knowledge if k.get("clan") == faction), None
                )
                if row is not None:
                    new = max(0, int(row.get("knowledge") or 0) + amount)
                    row["knowledge"] = new
                    await know_queries.update_clan_knowledge(
                        self.cog.bot.db, faction, knowledge=new
                    )
            if amount := totals.get("mon"):
                row = next(
                    (c for c in self.state.clans if c.get("clan_name") == faction), None
                )
                if row is not None:
                    new = max(0, int(row.get("treasury_mon") or 0) + amount)
                    row["treasury_mon"] = new
                    await clan_queries.update_clans_bulk(
                        self.cog.bot.db, [(faction, {"treasury_mon": new})]
                    )
        for faction, notes in self._notes.items():
            await self.cog._post_to_channel(
                self.cog._get_named_channel(f"{faction.lower()}_orders"),
                "\n".join(notes),
            )
        for faction, reasons in self._reputation.items():
            await _update_rep_notify(
                self.cog,
                faction,
                sum(delta for _, delta in reasons),
                state=self.state,
                reasons_breakdown=reasons,
            )
