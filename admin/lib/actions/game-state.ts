"use server";

import { revalidatePath } from "next/cache";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";

export interface MissionLogEntry {
  character_name: string;
  faction: string;
  mission: string;
  location: string;
  year: number;
  turn: number;
}

export interface ClanLogEntry {
  clan: string;
  year: number;
  turn: number;
  mon: number;
  provinces: number;
  armies: number;
}

export async function getGameState() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM game_state LIMIT 1`;
  return rows[0] ?? null;
}

export async function getDashboardStats() {
  await requireRole("protected");
  const sql = getDb();
  const [
    gameState,
    clanCount,
    characterCounts,
    provinceCount,
    armyCount,
    recentMissions,
    recentClanLog,
  ] = await Promise.all([
    sql`SELECT * FROM game_state LIMIT 1`,
    sql`SELECT COUNT(*)::int AS count FROM clans`,
    sql`
      SELECT
        COUNT(*) FILTER (WHERE status = 'active')::int AS active,
        COUNT(*) FILTER (WHERE status = 'captured')::int AS captured,
        COUNT(*) FILTER (WHERE status = 'dead')::int AS dead
      FROM characters
    `,
    sql`SELECT COUNT(*)::int AS count FROM provinces`,
    sql`SELECT COUNT(*)::int AS count FROM armies`,
    sql`
      SELECT character_name, faction, mission, location, year, turn
      FROM mission_log ORDER BY logged_at DESC LIMIT 5
    `,
    sql`
      SELECT clan, year, turn, mon, provinces, armies
      FROM clan_log ORDER BY logged_at DESC LIMIT 5
    `,
  ]);
  return {
    gameState: gameState[0] ?? null,
    clanCount: clanCount[0].count,
    characterCounts: characterCounts[0],
    provinceCount: provinceCount[0].count,
    armyCount: armyCount[0].count,
    recentMissions: recentMissions as unknown as MissionLogEntry[],
    recentClanLog: recentClanLog as unknown as ClanLogEntry[],
  };
}

const UpdateGameStateSchema = z.object({
  current_turn: z.coerce.number().int().min(1),
  current_year: z.coerce.number().int(),
  shogun_clan: z.string(),
  locked: z.coerce.boolean(),
});

export async function updateGameState(
  _prev: { error?: string } | undefined,
  formData: FormData
) {
  await requireRole("protected");
  const parsed = UpdateGameStateSchema.safeParse({
    current_turn: formData.get("current_turn"),
    current_year: formData.get("current_year"),
    shogun_clan: formData.get("shogun_clan"),
    locked: formData.get("locked") === "on",
  });
  if (!parsed.success) return { error: "Invalid values" };

  const sql = getDb();
  await sql`
    UPDATE game_state SET
      current_turn = ${parsed.data.current_turn},
      current_year = ${parsed.data.current_year},
      shogun_clan  = ${parsed.data.shogun_clan},
      locked       = ${parsed.data.locked}
  `;
  revalidatePath("/game-state");
  revalidatePath("/");
}
