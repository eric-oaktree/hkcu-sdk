"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const BuildingSchema = z.object({
  building_key: z.string().min(1),
  name: z.string().default(""),
  effect: z.string().default(""),
  building_type: z.string().default(""),
  resource_locked: z.string().default(""),
  cost: z.coerce.number().int().default(0),
  tech_locked: z.boolean().default(false),
  coastal_locked: z.boolean().default(false),
});

const UpdateBuildingSchema = BuildingSchema.omit({ building_key: true });

export async function listBuildings() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM building_types ORDER BY building_key`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createBuilding(data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = BuildingSchema.safeParse({
    ...raw,
    tech_locked: raw.tech_locked === "on",
    coastal_locked: raw.coastal_locked === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO building_types (building_key, name, effect, building_type, resource_locked, cost, tech_locked, coastal_locked)
      VALUES (${d.building_key}, ${d.name}, ${d.effect}, ${d.building_type}, ${d.resource_locked}, ${d.cost}, ${d.tech_locked}, ${d.coastal_locked})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/buildings");
}

export async function updateBuilding(pk: string, data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = UpdateBuildingSchema.safeParse({
    ...raw,
    tech_locked: raw.tech_locked === "on",
    coastal_locked: raw.coastal_locked === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE building_types SET
        name=${d.name}, effect=${d.effect}, building_type=${d.building_type},
        resource_locked=${d.resource_locked}, cost=${d.cost},
        tech_locked=${d.tech_locked}, coastal_locked=${d.coastal_locked}
      WHERE building_key=${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/buildings");
}

export async function deleteBuilding(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM building_types WHERE building_key=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/buildings");
}
