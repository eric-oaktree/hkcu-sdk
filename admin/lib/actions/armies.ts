"use server";
import getDb from "@/lib/db";
import { z } from "zod";
import { revalidatePath } from "next/cache";
import { calcArmyCS, calcLeaderCS, type ArmyUnits } from "@/lib/army-cs";

export type ArmyStrengthRow = {
  army_name: string;
  clan: string;
  location: string;
  spear_levies: number;
  sword_levies: number;
  archer_levies: number;
  cavalry: number;
  firearm_levies: number;
  samurai: number;
  leader_name: string | null;
  leader_cs: number;
  unit_cs: number;
  unit_cs_plains: number;
  total_cs: number;
};

const ArmySchema = z.object({
  army_name: z.string().min(1),
  location: z.string().default(""),
  leader_id: z.string().nullable().optional(),
  clan: z.string().default(""),
  spear_levies: z.coerce.number().int().default(0),
  sword_levies: z.coerce.number().int().default(0),
  archer_levies: z.coerce.number().int().default(0),
  cavalry: z.coerce.number().int().default(0),
  firearm_levies: z.coerce.number().int().default(0),
  samurai: z.coerce.number().int().default(0),
  siege_weapons: z.coerce.number().int().default(0),
  retreated: z.boolean().default(false),
});

const UpdateArmySchema = ArmySchema.omit({ army_name: true }).extend({
  leader_id: z.string().nullable(),
});

export async function listArmies() {
  const sql = getDb();
  const rows = await sql`SELECT * FROM armies ORDER BY army_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createArmy(data: FormData) {
  const raw = Object.fromEntries(data);
  const parsed = ArmySchema.safeParse({
    ...raw,
    leader_id: raw.leader_id || null,
    retreated: raw.retreated === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO armies (army_name, location, leader_id, clan, spear_levies, sword_levies, archer_levies, cavalry, firearm_levies, samurai, siege_weapons, retreated)
      VALUES (${d.army_name}, ${d.location}, ${d.leader_id ?? null}, ${d.clan}, ${d.spear_levies}, ${d.sword_levies}, ${d.archer_levies}, ${d.cavalry}, ${d.firearm_levies}, ${d.samurai}, ${d.siege_weapons}, ${d.retreated})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/armies");
}

export async function updateArmy(pk: string, data: FormData) {
  const raw = Object.fromEntries(data);
  const parsed = UpdateArmySchema.safeParse({
    ...raw,
    leader_id: raw.leader_id || null,
    retreated: raw.retreated === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE armies SET
        location = ${d.location},
        leader_id = ${d.leader_id ?? null},
        clan = ${d.clan},
        spear_levies = ${d.spear_levies},
        sword_levies = ${d.sword_levies},
        archer_levies = ${d.archer_levies},
        cavalry = ${d.cavalry},
        firearm_levies = ${d.firearm_levies},
        samurai = ${d.samurai},
        siege_weapons = ${d.siege_weapons},
        retreated = ${d.retreated}
      WHERE army_name = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/armies");
}

export async function deleteArmy(pk: string) {
  const sql = getDb();
  try {
    await sql`DELETE FROM armies WHERE army_name = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/armies");
}

export async function listArmyCombatStrength(): Promise<ArmyStrengthRow[]> {
  const sql = getDb();
  const rows = await sql`
    SELECT
      a.army_name,
      a.clan,
      a.location,
      a.spear_levies,
      a.sword_levies,
      a.archer_levies,
      a.cavalry,
      a.firearm_levies,
      a.samurai,
      c.character_name  AS leader_name,
      c.title           AS leader_title,
      c.status          AS leader_status,
      COALESCE((k.tech_levels->>'warfare')::int, 0) AS clan_warfare,
      COALESCE((k.tech_levels->>'piety')::int, 0) AS clan_piety,
      COALESCE(cl.reputation_score, 0) AS clan_reputation
    FROM armies a
    LEFT JOIN characters c ON c.discord_id = a.leader_id
    LEFT JOIN clan_knowledge k ON k.clan = a.clan
    LEFT JOIN clans cl ON cl.clan_name = a.clan
    ORDER BY a.army_name
  `;

  return rows.map((row) => {
    const units: ArmyUnits = {
      spear_levies:   Number(row.spear_levies),
      sword_levies:   Number(row.sword_levies),
      archer_levies:  Number(row.archer_levies),
      cavalry:        Number(row.cavalry),
      firearm_levies: Number(row.firearm_levies),
      samurai:        Number(row.samurai),
    };
    const piety = Number(row.clan_piety);
    const reputationScore = Number(row.clan_reputation);
    const isActiveLeader =
      row.leader_name != null &&
      !["dead", "captured"].includes(String(row.leader_status ?? "").toLowerCase());

    const unit_cs        = calcArmyCS(units, piety, false, reputationScore);
    const unit_cs_plains = calcArmyCS(units, piety, true, reputationScore);
    const leader_cs      = isActiveLeader
      ? calcLeaderCS(Number(row.clan_warfare), String(row.leader_title ?? ""))
      : 0;

    return {
      army_name:      String(row.army_name),
      clan:           String(row.clan),
      location:       String(row.location),
      ...units,
      leader_name:    isActiveLeader ? String(row.leader_name) : null,
      leader_cs,
      unit_cs,
      unit_cs_plains,
      total_cs: unit_cs + leader_cs,
    };
  });
}
