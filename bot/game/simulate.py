"""``python -m bot.game simulate``: play a pack's opening position many times over.

Every turn is resolved by the same code as a real game, on a throwaway database and
without Discord. Only the players are simple: see bots.py.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import math
import os
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path
from types import SimpleNamespace

import asyncpg

from bot.game import bots, scratch_db
from bot.game.pack import GamePack, game, load_pack, use_pack


@dataclass
class Result:
    seed: int
    provinces: dict[str, int]  # controlled at the end, per faction
    eliminated: list[str]

    @property
    def winners(self) -> list[str]:
        most = max(self.provinces.values())
        return [f for f, n in self.provinces.items() if n == most]


class _Channel:
    """Swallows what the bot says."""

    id = 0
    mention = ""

    async def send(self, *args, **kwargs):
        return SimpleNamespace(id=0)


class _AnyChannel(dict):
    def get(self, key, default=None):
        return 0


def _bot(db) -> SimpleNamespace:
    """As much of the bot as a turn needs when nobody is on Discord."""
    from bot.cogs.state import StateCog

    channel = _Channel()

    async def fetch_channel(_id):
        return channel

    bot = SimpleNamespace(
        db=db,
        cogs={},
        guilds=[],
        config=SimpleNamespace(channels=_AnyChannel(), guild_id=0),
        get_channel=lambda _id: channel,
        get_guild=lambda _id: None,
        get_cog=lambda _name: None,
        fetch_channel=fetch_channel,
    )
    bot.cogs["StateCog"] = StateCog(bot)
    return bot


async def _world(db) -> bots.World:
    from bot.services.queries import (
        armies,
        characters,
        clans,
        diplomacy,
        game_state,
        knowledge,
        provinces,
    )

    turn = await game_state.get_game_state(db)
    relations = await diplomacy.get_all_relations(db)
    rows = await provinces.get_all_provinces(db)
    return bots.World(
        turn=int(turn["current_turn"]),
        provinces={
            p["province_name"]: p
            for p in sorted(rows, key=lambda p: p["province_name"])
        },
        armies=sorted(await armies.get_all_armies(db), key=lambda a: a["army_name"]),
        clans={c["clan_name"]: c for c in await clans.get_all_clans(db)},
        knowledge={k["clan"]: k for k in await knowledge.get_all_knowledge(db)},
        fortresses={
            f["province_name"]: f for f in await provinces.get_all_fortress_status(db)
        },
        connections=await provinces.get_all_connections(db),
        roster=sorted(
            await characters.get_all_characters(db), key=lambda c: c["discord_id"]
        ),
        wars={
            frozenset((r["clan_a"], r["clan_b"]))
            for r in relations
            if r["state"] == "at_war"
        },
    )


async def _fill_seats(db, players: int) -> None:
    """Give every faction its characters: a leader, and officers its techs allow.

    Whoever died or was captured is replaced, as a new player would be.
    """
    pack = game()
    world = await _world(db)
    for i, name in enumerate(pack.factions):
        if world.clans[name]["eliminated"]:
            continue
        know = world.knowledge.get(name)
        titles = [pack.leader_title]
        titles += [o.name for o in pack.officers if pack.meets(o.requires, know)]
        for seat in range(players):
            who, title = f"{i}-{seat}", titles[seat] if seat < len(titles) else ""
            old = next((c for c in world.roster if c["discord_id"] == who), None)
            if old and old["status"].lower() == "active":
                await db.execute(
                    "UPDATE characters SET title = $2 WHERE discord_id = $1", who, title
                )
                continue
            await db.execute("DELETE FROM characters WHERE discord_id = $1", who)
            await db.execute(
                "INSERT INTO characters (discord_id, character_name, faction, title, "
                "current_location) VALUES ($1, $2, $3, $4, $5)",
                who,
                f"{name} {seat + 1}",
                name,
                title,
                world.clans[name]["capital"],
            )


async def _merge_armies(db) -> None:
    """What /army merge does, for all armies of a faction that share a province."""
    from bot.services.queries import armies

    pack = game()
    groups: dict[tuple[str, str], list[dict]] = {}
    for a in sorted(await armies.get_all_armies(db), key=lambda a: a["army_name"]):
        if a["clan"] in pack.factions and not a["retreated"]:
            groups.setdefault((a["clan"], a["location"]), []).append(a)
    for group in groups.values():
        if len(group) > 1:
            keep = max(group, key=lambda a: pack.unit_total(a, pack.units))
            total = {u: sum(int(a.get(u) or 0) for a in group) for u in pack.units}
            await armies.update_army(db, keep["army_name"], **total)
            for a in group:
                if a is not keep:
                    await armies.delete_army(db, a["army_name"])


async def play(url: str, pack: GamePack, seed: int, years: int, players: int) -> Result:
    """One whole game on an empty database."""
    from bot.cogs.resolvers import ResolversCog, _absolute_turn
    from bot.game.seed import seed as write_opening
    from bot.services.db import DatabaseService
    from bot.services.queries import diplomacy, knowledge
    from migrations.runner import run_migrations

    random.seed(seed)  # for the engine's dice
    rng = random.Random(seed)
    with contextlib.redirect_stdout(io.StringIO()):
        await run_migrations(url)
    with use_pack(pack):
        await write_opening(url, pack)
        async with asyncpg.create_pool(url, min_size=1, max_size=4) as pool:
            db = DatabaseService(pool)
            cog = ResolversCog(_bot(db))
            for turn in range(years * pack.turns_per_year):
                if turn % pack.turns_per_year == 0:
                    await _fill_seats(db, players)
                await _merge_armies(db)
                world = await _world(db)
                for name, know in sorted(world.knowledge.items()):
                    while tree := bots.choose_tech(know, rng):
                        know[tree] = know.get(tree, 0) + 1
                        await knowledge.update_clan_knowledge(
                            db, name, **{tree: know[tree]}
                        )
                now = _absolute_turn(
                    pack.start_year + turn // pack.turns_per_year, world.turn
                )
                # In a new order each turn, so that nobody is always first to declare war.
                for name in rng.sample(list(pack.factions), len(pack.factions)):
                    if world.clans[name]["eliminated"]:
                        continue
                    plan = bots.plan(world, name, rng)
                    for enemy in plan.wars:
                        await diplomacy.set_relation(
                            db, name, enemy, "at_war", now, declared_by=name
                        )
                        world.wars.add(frozenset((name, enemy)))
                    for o in plan.orders:
                        await db.execute(
                            "UPDATE characters SET mission = $2, location = $3, "
                            "order_meta = $4 WHERE discord_id = $1",
                            o.who,
                            o.mission,
                            o.place,
                            o.meta,
                        )
                await cog.run_resolution()
            world = await _world(db)
    held = Counter(p["controlled_by"] for p in world.provinces.values())
    return Result(
        seed=seed,
        provinces={f: held.get(f, 0) for f in pack.factions},
        eliminated=[f for f in pack.factions if world.clans[f]["eliminated"]],
    )


def _play_some(
    server: str, path: str, seeds: list[int], years: int, players: int
) -> list[Result]:
    """Play several games one after another. Runs in a process of its own."""
    logging.disable(logging.CRITICAL)

    async def run() -> list[Result]:
        pack, results = load_pack(path), []
        for seed in seeds:
            async with scratch_db.database(server) as url:
                try:
                    results.append(await play(url, pack, seed, years, players))
                except Exception as e:
                    raise RuntimeError(
                        f"the game with seed {seed} stopped: {type(e).__name__}: {e}"
                    ) from e
        return results

    return asyncio.run(run())


async def simulate(
    pack: GamePack,
    games: int,
    years: int,
    players: int,
    first_seed: int = 1,
    server_url: str | None = None,
) -> list[Result]:
    seeds = list(range(first_seed, first_seed + games))
    # Games mostly wait for the database, so this leaves the computer usable.
    workers = max(1, min(8, (os.cpu_count() or 2) - 2, games))
    loop = asyncio.get_running_loop()
    path = str(Path(pack.path).resolve())
    async with scratch_db.server(server_url) as server:
        with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
            parts = await asyncio.gather(
                *(
                    loop.run_in_executor(
                        pool,
                        _play_some,
                        server,
                        path,
                        seeds[i::workers],
                        years,
                        players,
                    )
                    for i in range(workers)
                )
            )
    return sorted((r for part in parts for r in part), key=lambda r: r.seed)


def _chance_of(wins: float, games: int, share: float) -> float:
    """How likely a fair game is to give a faction this many wins, or as extreme."""
    each = [
        math.comb(games, k) * share**k * (1 - share) ** (games - k)
        for k in range(games + 1)
    ]
    k = round(wins)
    return min(1.0, 2 * min(sum(each[: k + 1]), sum(each[k:])))


def report(pack: GamePack, results: list[Result], years: int, players: int) -> str:
    games, factions = len(results), list(pack.factions)
    wins = dict.fromkeys(factions, 0.0)
    for r in results:
        for f in r.winners:
            wins[f] += 1 / len(r.winners)  # a shared first place is a shared win
    start = Counter(p.owner for p in pack.provinces.values())
    width = max(8, *(len(f) for f in factions)) + 2
    lines = [
        f"{pack.name}: {games} games of {years} years, {players} bots per faction",
        "",
        f"{'Faction':{width}}{'Won':>6}{'Provinces':>16}{'Eliminated':>12}",
    ]
    for f in sorted(factions, key=lambda f: -wins[f]):
        average = sum(r.provinces[f] for r in results) / games
        out = sum(f in r.eliminated for r in results) / games
        lines.append(
            f"{f:{width}}{wins[f] / games:>6.0%}{f'{start[f]} → {average:.1f}':>16}"
            f"{out:>12.0%}"
        )
    even = 1 / len(factions)
    lines += ["", f"The most provinces at the end wins. Even odds are {even:.0%} each."]
    # Testing every faction at once needs a stricter limit than the usual 5%.
    odd = [
        f for f in factions if _chance_of(wins[f], games, even) < 0.05 / len(factions)
    ]
    for f in odd:
        more = "more" if wins[f] > games * even else "less"
        lines.append(f"{f} wins {more} often than luck explains. Check its position.")
    if not odd:
        lines.append(
            "No faction stands out from luck. More --games would show smaller gaps."
        )
    lines.append(
        "Bots fight and build but don't ally, spy or scheme, so people will play "
        "differently."
    )
    return "\n".join(lines)
