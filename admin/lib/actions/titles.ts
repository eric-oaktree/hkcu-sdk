"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const TitleSchema = z.object({ title_name: z.string().min(1) });

export async function listTitles() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM titles ORDER BY title_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createTitle(data: FormData) {
  await requireRole("protected");
  const parsed = TitleSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  try {
    await sql`INSERT INTO titles (title_name) VALUES (${parsed.data.title_name})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/titles");
}

export async function deleteTitle(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM titles WHERE title_name=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/titles");
}
