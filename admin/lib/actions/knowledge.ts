"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const KnowledgeSchema = z.object({
  clan: z.string().min(1),
  knowledge: z.coerce.number().int().default(0),
  techs_unlocked: z.coerce.number().int().default(0),
});

const UpdateKnowledgeSchema = KnowledgeSchema.omit({ clan: true });

// Tech levels come from the form as "tech:<tree key>" fields, one per tree of the pack.
const TechLevelsSchema = z.record(z.string().regex(/^[a-z][a-z0-9_]*$/), z.coerce.number().int());

function techLevels(data: FormData) {
  return TechLevelsSchema.safeParse(
    Object.fromEntries(
      [...data.entries()].filter(([k]) => k.startsWith("tech:")).map(([k, v]) => [k.slice(5), v])
    )
  );
}

export async function listKnowledge() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM clan_knowledge ORDER BY clan`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createKnowledge(data: FormData) {
  await requireRole("protected");
  const parsed = KnowledgeSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const levels = techLevels(data);
  if (!levels.success) return { error: levels.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`INSERT INTO clan_knowledge (clan, knowledge, techs_unlocked, tech_levels)
      VALUES (${d.clan}, ${d.knowledge}, ${d.techs_unlocked}, ${sql.json(levels.data)})`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/knowledge");
}

export async function updateKnowledge(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = UpdateKnowledgeSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const levels = techLevels(data);
  if (!levels.success) return { error: levels.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`UPDATE clan_knowledge SET knowledge=${d.knowledge}, techs_unlocked=${d.techs_unlocked}, tech_levels=tech_levels || ${sql.json(levels.data)} WHERE clan=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/knowledge");
}

export async function deleteKnowledge(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM clan_knowledge WHERE clan=${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/knowledge");
}
