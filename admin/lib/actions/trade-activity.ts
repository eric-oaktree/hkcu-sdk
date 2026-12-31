"use server";
import getDb from "@/lib/db";

export async function listTradeActivity() {
  const sql = getDb();
  const rows = await sql`
    SELECT
      discord_id,
      character_name,
      faction,
      mission,
      location AS destination,
      order_meta,
      current_location
    FROM characters
    WHERE mission IN ('lead_trade_mission', 'facilitate_foreign_trade')
    ORDER BY faction, mission
  `;
  return rows as unknown as Record<string, unknown>[];
}
