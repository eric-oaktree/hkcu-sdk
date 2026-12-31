"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";
import { calcArmyCS, calcLeaderCS, type TechLevels } from "@/lib/army-cs";
import { getPackRules } from "@/lib/actions/pack-rules";
import { listUnitTypes } from "@/lib/actions/unit-types";
import { parseUnits, type UnitCounts } from "@/lib/units";

export type ArmyStrengthRow = {
  army_name: string;
  clan: string;
  location: string;
  terrain: string;
  units: UnitCounts;
  leader_name: string | null;
  leader_cs: number;
  unit_cs: number;
  total_cs: number;
};

const ArmySchema = z.object({
  army_name: z.string().min(1),
  location: z.string().default(""),
  leader_id: z.string().nullable().optional(),
  clan: z.string().default(""),
  retreated: z.boolean().default(false),
});

const UpdateArmySchema = ArmySchema.omit({ army_name: true }).extend({
  leader_id: z.string().nullable(),
});

export async function listArmies() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM armies ORDER BY army_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createArmy(data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = ArmySchema.safeParse({
    ...raw,
    leader_id: raw.leader_id || null,
    retreated: raw.retreated === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const units = parseUnits(data);
  if (!units.success) return { error: units.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO armies (army_name, location, leader_id, clan, units, retreated)
      VALUES (${d.army_name}, ${d.location}, ${d.leader_id ?? null}, ${d.clan}, ${sql.json(units.data)}, ${d.retreated})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/armies");
}

export async function updateArmy(pk: string, data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = UpdateArmySchema.safeParse({
    ...raw,
    leader_id: raw.leader_id || null,
    retreated: raw.retreated === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const units = parseUnits(data);
  if (!units.success) return { error: units.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE armies SET
        location = ${d.location},
        leader_id = ${d.leader_id ?? null},
        clan = ${d.clan},
        units = units || ${sql.json(units.data)},
        retreated = ${d.retreated}
      WHERE army_name = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/armies");
}

export async function deleteArmy(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM armies WHERE army_name = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/armies");
}

export async function listArmyCombatStrength(): Promise<ArmyStrengthRow[]> {
  await requireRole("protected");
  const sql = getDb();
  const [unitTypes, rules] = await Promise.all([listUnitTypes(), getPackRules()]);
  // The bot fills in the rules when it starts; without them there is nothing to go by.
  if (!rules) return [];
  const rows = await sql`
    SELECT
      a.army_name,
      a.clan,
      a.location,
      a.units,
      c.character_name  AS leader_name,
      c.title           AS leader_title,
      c.status          AS leader_status,
      COALESCE(p.province_terrain, '') AS terrain,
      COALESCE(k.tech_levels, '{}'::jsonb) AS tech_levels,
      COALESCE(cl.reputation_score, 0) AS clan_reputation
    FROM armies a
    LEFT JOIN characters c ON c.discord_id = a.leader_id
    LEFT JOIN clan_knowledge k ON k.clan = a.clan
    LEFT JOIN clans cl ON cl.clan_name = a.clan
    LEFT JOIN provinces p ON p.province_name = a.location
    ORDER BY a.army_name
  `;

  return rows.map((row) => {
    const units = (row.units ?? {}) as UnitCounts;
    const levels = (row.tech_levels ?? {}) as TechLevels;
    const terrain = String(row.terrain ?? "");
    const isActiveLeader =
      row.leader_name != null &&
      !["dead", "captured"].includes(String(row.leader_status ?? "").toLowerCase());

    const unit_cs = calcArmyCS(units, unitTypes, rules, levels, terrain, Number(row.clan_reputation));
    const leader_cs = isActiveLeader ? calcLeaderCS(rules, levels, String(row.leader_title ?? "")) : 0;

    return {
      army_name:      String(row.army_name),
      clan:           String(row.clan),
      location:       String(row.location),
      terrain,
      units,
      leader_name:    isActiveLeader ? String(row.leader_name) : null,
      leader_cs,
      unit_cs,
      total_cs: unit_cs + leader_cs,
    };
  });
}
