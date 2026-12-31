"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const TerrainSchema = z.object({
  terrain_name: z.string().min(1),
  base_attack_power: z.coerce.number().int().default(0),
  base_defend_power: z.coerce.number().int().default(0),
});

const UpdateTerrainSchema = TerrainSchema.omit({ terrain_name: true });

export async function listTerrain() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM terrain_types ORDER BY terrain_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createTerrain(data: FormData) {
  await requireRole("protected");
  const parsed = TerrainSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`INSERT INTO terrain_types (terrain_name, base_attack_power, base_defend_power) VALUES (${d.terrain_name}, ${d.base_attack_power}, ${d.base_defend_power})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/terrain");
}

export async function updateTerrain(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = UpdateTerrainSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`UPDATE terrain_types SET base_attack_power=${d.base_attack_power}, base_defend_power=${d.base_defend_power} WHERE terrain_name=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/terrain");
}

export async function deleteTerrain(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM terrain_types WHERE terrain_name=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/terrain");
}
