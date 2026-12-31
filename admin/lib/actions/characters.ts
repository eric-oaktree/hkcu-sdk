"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const CharacterSchema = z.object({
  discord_id: z.string().regex(/^\d{17,19}$/, "Discord ID must be a 17-19 digit snowflake"),
  character_name: z.string().default(""),
  faction: z.string().default(""),
  location: z.string().default(""),
  mission: z.string().default(""),
  authority: z.coerce.number().int().default(0),
  score: z.coerce.number().int().default(0),
  title: z.string().default(""),
  order_meta: z.string().default(""),
  status: z.string().default("active"),
  current_location: z.string().default(""),
});

const UpdateCharacterSchema = CharacterSchema.omit({ discord_id: true });

export async function listCharacters() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM characters ORDER BY character_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createCharacter(data: FormData) {
  await requireRole("protected");
  const parsed = CharacterSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO characters (discord_id, character_name, faction, location, mission, authority, score, title, order_meta, status, current_location)
      VALUES (${d.discord_id}, ${d.character_name}, ${d.faction}, ${d.location}, ${d.mission}, ${d.authority}, ${d.score}, ${d.title}, ${d.order_meta}, ${d.status}, ${d.current_location})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ??"Insert failed" };
  }
  revalidatePath("/characters");
}

export async function updateCharacter(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = UpdateCharacterSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE characters SET
        character_name = ${d.character_name},
        faction = ${d.faction},
        location = ${d.location},
        mission = ${d.mission},
        authority = ${d.authority},
        score = ${d.score},
        title = ${d.title},
        order_meta = ${d.order_meta},
        status = ${d.status},
        current_location = ${d.current_location},
        capturing_clan = CASE WHEN ${d.status}::text = 'captured' THEN capturing_clan ELSE NULL END,
        jail_thread_id = CASE WHEN ${d.status}::text = 'captured' THEN jail_thread_id ELSE NULL END
      WHERE discord_id = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ??"Update failed" };
  }
  revalidatePath("/characters");
}

export async function deleteCharacter(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM characters WHERE discord_id = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ??"Delete failed" };
  }
  revalidatePath("/characters");
}
