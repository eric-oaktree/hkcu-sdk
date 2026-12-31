"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const ProgressSchema = z.object({
  discord_id: z.string().min(1),
  province: z.string().min(1),
  attempt_count: z.coerce.number().int().min(0).default(0),
});

const UpdateProgressSchema = ProgressSchema.omit({ discord_id: true });

export async function listRallyPeasants() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM rally_peasants_progress ORDER BY discord_id`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createRallyPeasant(data: FormData) {
  await requireRole("protected");
  const parsed = ProgressSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`INSERT INTO rally_peasants_progress (discord_id, province, attempt_count) VALUES (${d.discord_id}, ${d.province}, ${d.attempt_count})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/rally-peasants");
}

export async function updateRallyPeasant(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = UpdateProgressSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`UPDATE rally_peasants_progress SET province = ${d.province}, attempt_count = ${d.attempt_count} WHERE discord_id = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/rally-peasants");
}

export async function deleteRallyPeasant(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM rally_peasants_progress WHERE discord_id = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/rally-peasants");
}
