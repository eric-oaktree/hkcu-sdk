"""Fill an empty, migrated database with a pack's opening position."""

from __future__ import annotations

import json
import random
from types import SimpleNamespace

import asyncpg

from bot.game.pack import NEUTRAL_CLAN, GamePack, use_pack
from bot.game.settings import SYSTEMS
from bot.game.vocab import vocabulary


class SeedError(RuntimeError):
    pass


async def seed(database_url: str, pack: GamePack) -> dict[str, int]:
    """Write the opening position. Refuses to touch a database that has a map."""
    from bot.cogs.state import StateCog
    from bot.services.db import DatabaseService

    pool = await asyncpg.create_pool(database_url, min_size=1, max_size=3)
    try:
        async with pool.acquire() as conn, conn.transaction():
            for table in ("provinces", "clans", "armies"):
                if await conn.fetchval(f"SELECT EXISTS (SELECT 1 FROM {table})"):
                    raise SeedError(
                        f"The {table} table already has rows. Seeding only works on "
                        "a new database, so nothing was changed."
                    )
            armies = await _insert(conn, pack)
        # Derived columns (yields, caps...) come from the engine's own rules.
        with use_pack(pack):
            db = DatabaseService(pool)
            await StateCog(SimpleNamespace(db=db)).set_province_stats()
        await pool.execute(
            "UPDATE provinces SET tax_stockpile_current = tax_regen_per_turn, "
            "manpower_stockpile_current = manpower_regen_per_turn"
        )
    finally:
        await pool.close()
    return {
        "provinces": len(pack.provinces),
        "connections": len(pack.connections),
        "factions": len(pack.factions),
        "buildings": len(pack.buildings),
        "armies": armies,
    }


async def sync_unit_types(conn: asyncpg.Connection, pack: GamePack) -> None:
    """Copy the pack's units to unit_types, where the admin site reads them."""
    await conn.execute(
        "DELETE FROM unit_types WHERE unit_key <> ALL($1::text[])", list(pack.units)
    )
    await conn.executemany(
        "INSERT INTO unit_types (unit_key, name, role, position, strength, "
        "terrain_strength, paired_with) VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7) "
        "ON CONFLICT (unit_key) DO UPDATE SET name = EXCLUDED.name, "
        "role = EXCLUDED.role, position = EXCLUDED.position, "
        "strength = EXCLUDED.strength, terrain_strength = EXCLUDED.terrain_strength, "
        "paired_with = EXCLUDED.paired_with",
        [
            (
                u.slot,
                u.name,
                u.role,
                position,
                u.strength,
                json.dumps(u.terrain_strength),
                u.paired_with,
            )
            for position, u in enumerate(pack.units.values())
        ],
    )


# Tech effects behind an army's strength, which the admin site works out too.
_STRENGTH_TECHS = ("leader_strength", "elite_support_rate", "elite_support_cap")


def admin_rules(pack: GamePack) -> dict:
    """What the admin site needs of the pack (PackRules in admin/lib/pack.ts)."""
    tiers = pack.reputation_tiers if pack.has("reputation") else [("neutral", -100)]
    return {
        "words": vocabulary(pack),
        "systems": {name: pack.has(name) for name in SYSTEMS},
        "tiers": [
            {
                "key": tier,
                "from": lowest,
                "elite_strength": pack.reputation.get(f"elite_strength_{tier}", 0),
                "levy_strength": (
                    pack.reputation["levy_strength_honorable"]
                    if tier == "honorable"
                    else 0
                ),
            }
            for tier, lowest in tiers
        ],
        "combat": {
            key: pack.combat[key]
            for key in (
                "leader_strength",
                "levies_per_support",
                "elite_support_rate",
                "elite_support_cap",
            )
        },
        "techs": {
            effect: {
                tree.slot: {
                    str(level): effects[effect]
                    for level, effects in tree.levels.items()
                    if effect in effects
                }
                for tree in pack.trees.values()
            }
            for effect in _STRENGTH_TECHS
        },
        "officers": {
            o.name: o.effects["leader_strength"]
            for o in pack.officers
            if "leader_strength" in o.effects
        },
    }


async def sync_pack(conn: asyncpg.Connection, pack: GamePack) -> None:
    """Copy what the admin site reads of the pack to the database."""
    await sync_unit_types(conn, pack)
    await conn.execute(
        "INSERT INTO pack_rules (rules) VALUES ($1::jsonb) "
        "ON CONFLICT (id) DO UPDATE SET rules = EXCLUDED.rules",
        json.dumps(admin_rules(pack)),
    )


async def _insert(conn: asyncpg.Connection, pack: GamePack) -> int:
    await conn.execute(
        "INSERT INTO game_state (id, current_turn, current_year) VALUES (TRUE, 1, $1) "
        "ON CONFLICT (id) DO UPDATE SET current_turn = 1, current_year = $1, "
        "shogun_clan = ''",
        pack.start_year,
    )
    await conn.executemany(
        "INSERT INTO titles (title_name) VALUES ($1) ON CONFLICT DO NOTHING",
        [(o.name,) for o in pack.officers],
    )
    await conn.executemany(
        "INSERT INTO terrain_types (terrain_name, base_attack_power, "
        "base_defend_power, emoji) VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING",
        [(t.name, t.attack, t.defend, t.emoji) for t in pack.terrain.values()],
    )
    await sync_pack(conn, pack)
    await conn.executemany(
        "INSERT INTO building_types (building_key, name, effect, building_type, "
        "resource_locked, cost, tech_locked, coastal_locked) "
        "VALUES ($1, $1, $2, $3, $4, $5, $6, FALSE) ON CONFLICT DO NOTHING",
        [
            (b.name, b.description, b.type, b.resource, b.cost, bool(b.requires))
            for b in pack.buildings.values()
        ],
    )
    await conn.executemany(
        "INSERT INTO clans (clan_name, capital, treasury_mon, color) "
        "VALUES ($1, $2, $3, $4)",
        [(f.name, f.capital, f.treasury, f.color) for f in pack.factions.values()],
    )
    levels = json.dumps(dict.fromkeys(pack.trees, 0))
    await conn.executemany(
        "INSERT INTO clan_knowledge (clan, tech_levels) VALUES ($1, $2::jsonb)",
        [(f, levels) for f in pack.factions],
    )
    await conn.executemany(
        "INSERT INTO provinces (province_name, province_owner, controlled_by, "
        "province_terrain, rgo_type, province_type, coastal, region, map_x, map_y, "
        "building_slot_1, building_slot_2, building_slot_3, building_slot_4, "
        "building_slot_5) "
        "VALUES ($1, $2, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)",
        [
            (
                p.name,
                p.owner,
                p.terrain,
                p.resource,
                p.type,
                p.coastal,
                p.region,
                p.x,
                p.y,
                *(list(p.buildings) + [""] * 5)[:5],
            )
            for p in pack.provinces.values()
        ],
    )
    await conn.executemany(
        "INSERT INTO province_connections (province_a, province_b, mountain, "
        "has_river, has_crossing) VALUES ($1, $2, $3, $4, $5)",
        [(c.a, c.b, c.mountain, c.river, c.crossing) for c in pack.connections],
    )
    await conn.executemany(
        "INSERT INTO fortress_status (province_name, fortress_level) VALUES ($1, $2)",
        [(p.name, p.fortress) for p in pack.provinces.values() if p.fortress],
    )
    return await _insert_armies(conn, pack)


async def _insert_armies(conn: asyncpg.Connection, pack: GamePack) -> int:
    rows, used = [], set()
    for p in pack.provinces.values():
        units = pack.start_units.get(p.type)
        if not units:
            continue
        name = ""
        while not name or name in used:
            name = "-".join(random.sample(sorted(set(pack.name_words)), 3))
        used.add(name)
        clan = p.owner or NEUTRAL_CLAN
        rows.append((name, p.name, clan, json.dumps(units)))
    await conn.executemany(
        "INSERT INTO armies (army_name, location, clan, units) "
        "VALUES ($1, $2, $3, $4::jsonb)",
        rows,
    )
    return len(rows)
