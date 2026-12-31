"use server";
import getDb from "@/lib/db";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const FortressSchema = z.object({
  province_name: z.string().min(1),
  fortress_level: z.coerce.number().int().default(0),
  siege_timer: z.coerce.number().int().default(0),
  siege_status: z.string().default(""),
  spear_levies: z.coerce.number().int().default(0),
  sword_levies: z.coerce.number().int().default(0),
  archer_levies: z.coerce.number().int().default(0),
  cavalry: z.coerce.number().int().default(0),
  firearm_levies: z.coerce.number().int().default(0),
  samurai: z.coerce.number().int().default(0),
});

const UpdateFortressSchema = FortressSchema.omit({ province_name: true });

export async function listFortressStatus() {
  const sql = getDb();
  const rows = await sql`
    SELECT
      province_name,
      fortress_level,
      siege_timer,
      siege_status,
      spear_levies,
      sword_levies,
      archer_levies,
      cavalry,
      firearm_levies,
      samurai
    FROM fortress_status
    ORDER BY province_name
  `;
  return rows as unknown as Record<string, unknown>[];
}

export async function createFortressStatus(data: FormData) {
  const parsed = FortressSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO fortress_status (province_name, fortress_level, siege_timer, siege_status, spear_levies, sword_levies, archer_levies, cavalry, firearm_levies, samurai)
      VALUES (${d.province_name}, ${d.fortress_level}, ${d.siege_timer}, ${d.siege_status}, ${d.spear_levies}, ${d.sword_levies}, ${d.archer_levies}, ${d.cavalry}, ${d.firearm_levies}, ${d.samurai})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/fortress-status");
}

export async function updateFortressStatus(pk: string, data: FormData) {
  const parsed = UpdateFortressSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE fortress_status SET
        fortress_level = ${d.fortress_level},
        siege_timer = ${d.siege_timer},
        siege_status = ${d.siege_status},
        spear_levies = ${d.spear_levies},
        sword_levies = ${d.sword_levies},
        archer_levies = ${d.archer_levies},
        cavalry = ${d.cavalry},
        firearm_levies = ${d.firearm_levies},
        samurai = ${d.samurai}
      WHERE province_name = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/fortress-status");
}

export async function deleteFortressStatus(pk: string) {
  const sql = getDb();
  try {
    await sql`DELETE FROM fortress_status WHERE province_name = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/fortress-status");
}
