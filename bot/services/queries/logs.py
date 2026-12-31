from __future__ import annotations
import json as _json
from bot.services.db import DatabaseService


async def append_mission_log(
    db: DatabaseService,
    *,
    discord_id: str,
    character_name: str,
    faction: str,
    location: str,
    mission: str,
    title: str,
    order_meta: str,
    year: int,
    turn: int,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """INSERT INTO mission_log
               (discord_id, character_name, faction, location, mission, title, order_meta, year, turn)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)""",
            discord_id,
            character_name,
            faction,
            location,
            mission,
            title,
            order_meta,
            year,
            turn,
        )


async def append_character_log(
    db: DatabaseService,
    *,
    discord_id: str,
    character_name: str,
    year: int,
    turn: int,
    authority: int,
    authority_delta: int,
    mon_earned: int,
    buildings_built: int,
    knowledge_gained: int,
    units_killed: int,
    battles_won: int,
    units_lost: int,
    battles_lost: int,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """INSERT INTO character_log
               (discord_id, character_name, year, turn, authority, authority_delta,
                mon_earned, buildings_built, knowledge_gained, units_killed,
                battles_won, units_lost, battles_lost)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)""",
            discord_id,
            character_name,
            year,
            turn,
            authority,
            authority_delta,
            mon_earned,
            buildings_built,
            knowledge_gained,
            units_killed,
            battles_won,
            units_lost,
            battles_lost,
        )


async def append_clan_log(
    db: DatabaseService,
    *,
    clan: str,
    year: int,
    turn: int,
    mon: int,
    provinces: int,
    armies: int,
    units: int,
    knowledge: int,
    battles: int,
    kills: int,
    letters_sent: int,
    letters_received: int,
    guns: int,
    murders: int,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """INSERT INTO clan_log
               (clan, year, turn, mon, provinces, armies, units, knowledge,
                battles, kills, letters_sent, letters_received, guns, murders)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)""",
            clan,
            year,
            turn,
            mon,
            provinces,
            armies,
            units,
            knowledge,
            battles,
            kills,
            letters_sent,
            letters_received,
            guns,
            murders,
        )


async def append_order_log(
    db: DatabaseService,
    *,
    turn: int,
    year: int,
    submitter_discord_id: str,
    target_discord_id: str,
    target_character_name: str,
    target_faction: str,
    is_proxy: bool,
    order_data: dict,
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """INSERT INTO pit_order_log
               (turn, year, submitter_discord_id, target_discord_id,
                target_character_name, target_faction, is_proxy, order_data)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb)""",
            turn,
            year,
            submitter_discord_id,
            target_discord_id,
            target_character_name,
            target_faction,
            is_proxy,
            _json.dumps(order_data),
        )


async def append_diplo_log(
    db: DatabaseService,
    *,
    turn: int,
    year: int,
    clan: str,
    target: str,
    action_type: str,
    event: str,
    action_meta: str = "",
    discord_id: str = "",
) -> None:
    async with db.acquire() as conn:
        await conn.execute(
            """INSERT INTO diplo_log
               (turn, year, clan, target, action_type, action_meta, event, discord_id)
               VALUES ($1, $2, $3, $4, $5, $6, $7, $8)""",
            turn,
            year,
            clan,
            target,
            action_type,
            action_meta,
            event,
            discord_id,
        )


async def has_order_log_mission(
    db: DatabaseService, *, faction: str, year: int, turn: int, mission: str
) -> bool:
    """True if pit_order_log has an entry for faction/year/turn with this mission."""
    async with db.acquire() as conn:
        return bool(
            await conn.fetchval(
                """SELECT EXISTS (
                       SELECT 1 FROM pit_order_log
                       WHERE target_faction = $1 AND year = $2 AND turn = $3
                         AND order_data->>'mission' = $4
                   )""",
                faction,
                year,
                turn,
                mission,
            )
        )
