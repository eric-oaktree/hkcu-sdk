"use server";
import getDb from "@/lib/db";
import type { UnitType } from "@/lib/units";

export async function listUnitTypes(): Promise<UnitType[]> {
  const sql = getDb();
  const rows = await sql`
    SELECT unit_key, name, role, strength, terrain_strength, paired_with
    FROM unit_types ORDER BY position
  `;
  return rows as unknown as UnitType[];
}
