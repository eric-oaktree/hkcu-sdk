"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const MurderSchema = z.object({
  discord_id: z.string().min(1),
  target_discord_id: z.string().min(1),
  secret: z.boolean().default(false),
  entry_type: z.enum(["execute", "capture", "capture_done"]).default("execute"),
});

export async function listMurderQueue() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM murder_queue ORDER BY id`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createMurderEntry(data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = MurderSchema.safeParse({ ...raw, secret: raw.secret === "on" });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`INSERT INTO murder_queue (discord_id, target_discord_id, secret, entry_type) VALUES (${d.discord_id}, ${d.target_discord_id}, ${d.secret}, ${d.entry_type})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/murder-queue");
}

export async function updateMurderEntry(pk: string, data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = MurderSchema.safeParse({ ...raw, secret: raw.secret === "on" });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`UPDATE murder_queue SET discord_id=${d.discord_id}, target_discord_id=${d.target_discord_id}, secret=${d.secret}, entry_type=${d.entry_type} WHERE id=${parseInt(pk)}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/murder-queue");
}

export async function deleteMurderEntry(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM murder_queue WHERE id=${parseInt(pk)}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/murder-queue");
}
