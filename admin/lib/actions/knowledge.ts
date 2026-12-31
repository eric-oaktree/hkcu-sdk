"use server";
import getDb from "@/lib/db";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const KnowledgeSchema = z.object({
  clan: z.string().min(1),
  knowledge: z.coerce.number().int().default(0),
  techs_unlocked: z.coerce.number().int().default(0),
  expansion: z.coerce.number().int().default(0),
  development: z.coerce.number().int().default(0),
  warfare: z.coerce.number().int().default(0),
  piety: z.coerce.number().int().default(0),
  learning: z.coerce.number().int().default(0),
});

const UpdateKnowledgeSchema = KnowledgeSchema.omit({ clan: true });

export async function listKnowledge() {
  const sql = getDb();
  const rows = await sql`SELECT * FROM clan_knowledge ORDER BY clan`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createKnowledge(data: FormData) {
  const parsed = KnowledgeSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`INSERT INTO clan_knowledge (clan, knowledge, techs_unlocked, expansion, development, warfare, piety, learning)
      VALUES (${d.clan}, ${d.knowledge}, ${d.techs_unlocked}, ${d.expansion}, ${d.development}, ${d.warfare}, ${d.piety}, ${d.learning})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/knowledge");
}

export async function updateKnowledge(pk: string, data: FormData) {
  const parsed = UpdateKnowledgeSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`UPDATE clan_knowledge SET knowledge=${d.knowledge}, techs_unlocked=${d.techs_unlocked}, expansion=${d.expansion}, development=${d.development}, warfare=${d.warfare}, piety=${d.piety}, learning=${d.learning} WHERE clan=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/knowledge");
}

export async function deleteKnowledge(pk: string) {
  const sql = getDb();
  try {
    await sql`DELETE FROM clan_knowledge WHERE clan=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/knowledge");
}
