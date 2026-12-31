"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";
import { parseUnits } from "@/lib/units";

const FortressSchema = z.object({
  province_name: z.string().min(1),
  fortress_level: z.coerce.number().int().default(0),
  siege_timer: z.coerce.number().int().default(0),
  siege_status: z.string().default(""),
});

const UpdateFortressSchema = FortressSchema.omit({ province_name: true });

export async function listFortressStatus() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`
    SELECT
      province_name,
      fortress_level,
      siege_timer,
      siege_status,
      units
    FROM fortress_status
    ORDER BY province_name
  `;
  return rows as unknown as Record<string, unknown>[];
}

export async function createFortressStatus(data: FormData) {
  await requireRole("protected");
  const parsed = FortressSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const units = parseUnits(data);
  if (!units.success) return { error: units.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO fortress_status (province_name, fortress_level, siege_timer, siege_status, units)
      VALUES (${d.province_name}, ${d.fortress_level}, ${d.siege_timer}, ${d.siege_status}, ${sql.json(units.data)})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/fortress-status");
}

export async function updateFortressStatus(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = UpdateFortressSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const units = parseUnits(data);
  if (!units.success) return { error: units.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE fortress_status SET
        fortress_level = ${d.fortress_level},
        siege_timer = ${d.siege_timer},
        siege_status = ${d.siege_status},
        units = units || ${sql.json(units.data)}
      WHERE province_name = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/fortress-status");
}

export async function deleteFortressStatus(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM fortress_status WHERE province_name = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/fortress-status");
}
