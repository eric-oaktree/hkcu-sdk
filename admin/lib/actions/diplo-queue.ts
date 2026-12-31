"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const DiploSchema = z.object({
  clan: z.string().default(""),
  target: z.string().default(""),
  change: z.string().default(""),
  action_type: z.string().default(""),
  action_meta: z.string().default(""),
});

export async function listDiploQueue() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM diplo_queue ORDER BY id`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createDiploEntry(data: FormData) {
  await requireRole("protected");
  const parsed = DiploSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`INSERT INTO diplo_queue (clan, target, change, action_type, action_meta) VALUES (${d.clan}, ${d.target}, ${d.change}, ${d.action_type}, ${d.action_meta})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/diplo-queue");
}

export async function updateDiploEntry(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = DiploSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`UPDATE diplo_queue SET clan=${d.clan}, target=${d.target}, change=${d.change}, action_type=${d.action_type}, action_meta=${d.action_meta} WHERE id=${parseInt(pk)}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/diplo-queue");
}

export async function deleteDiploEntry(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM diplo_queue WHERE id=${parseInt(pk)}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/diplo-queue");
}
