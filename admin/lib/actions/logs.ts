"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";

export async function listMissionLog() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`
    SELECT id, discord_id, character_name, faction, location, mission, title, order_meta, year, turn, logged_at
    FROM mission_log
    ORDER BY logged_at DESC
    LIMIT 1000
  `;
  return rows as unknown as Record<string, unknown>[];
}

export async function listCharacterLog() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`
    SELECT id, discord_id, character_name, year, turn,
           authority, authority_delta, mon_earned, buildings_built,
           knowledge_gained, units_killed, battles_won, units_lost, battles_lost, logged_at
    FROM character_log
    ORDER BY logged_at DESC
    LIMIT 1000
  `;
  return rows as unknown as Record<string, unknown>[];
}

export async function listClanLog() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`
    SELECT id, clan, year, turn, mon, provinces, armies, units,
           knowledge, battles, kills, letters_sent, letters_received, guns, murders, logged_at
    FROM clan_log
    ORDER BY logged_at DESC
    LIMIT 1000
  `;
  return rows as unknown as Record<string, unknown>[];
}
