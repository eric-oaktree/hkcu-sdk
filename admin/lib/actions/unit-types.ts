"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import type { UnitType } from "@/lib/units";

export async function listUnitTypes(): Promise<UnitType[]> {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`
    SELECT unit_key, name, role, strength, terrain_strength, paired_with
    FROM unit_types ORDER BY position
  `;
  return rows as unknown as UnitType[];
}
