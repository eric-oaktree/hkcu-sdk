"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const ClanSchema = z.object({
  clan_name: z.string().min(1),
  treasury_mon: z.coerce.number().int().default(0),
  capital: z.string().default(""),
  order_channel_id: z.string().default(""),
  team_chat_id: z.string().default(""),
  fortress_points: z.coerce.number().int().default(0),
  gun_stockpile: z.coerce.number().int().default(0),
  letter_thread_id: z.string().default(""),
  reputation_score: z.coerce.number().int().min(-100).max(100).default(0),
  consecutive_peace_turns: z.coerce.number().int().default(0),
  eliminated: z.preprocess((v) => v === "true" || v === true, z.boolean().default(false)),
});

const UpdateClanSchema = ClanSchema.omit({ clan_name: true });

export async function listClans() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM clans ORDER BY clan_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createClan(data: FormData) {
  await requireRole("protected");
  const parsed = ClanSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO clans (
        clan_name, treasury_mon, capital, order_channel_id, team_chat_id,
        fortress_points, gun_stockpile, letter_thread_id,
        reputation_score, consecutive_peace_turns, eliminated
      ) VALUES (
        ${d.clan_name}, ${d.treasury_mon}, ${d.capital}, ${d.order_channel_id}, ${d.team_chat_id},
        ${d.fortress_points}, ${d.gun_stockpile}, ${d.letter_thread_id},
        ${d.reputation_score}, ${d.consecutive_peace_turns}, ${d.eliminated}
      )
    `;
  } catch (e: unknown) {
    return { error: (e as Error).message ?? "Insert failed" };
  }
  revalidatePath("/clans");
}

export async function updateClan(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = UpdateClanSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE clans SET
        treasury_mon = ${d.treasury_mon},
        capital = ${d.capital},
        order_channel_id = ${d.order_channel_id},
        team_chat_id = ${d.team_chat_id},
        fortress_points = ${d.fortress_points},
        gun_stockpile = ${d.gun_stockpile},
        letter_thread_id = ${d.letter_thread_id},
        reputation_score = ${d.reputation_score},
        consecutive_peace_turns = ${d.consecutive_peace_turns},
        eliminated = ${d.eliminated}
      WHERE clan_name = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e as Error).message ?? "Update failed" };
  }
  revalidatePath("/clans");
}

export async function deleteClan(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM clans WHERE clan_name = ${pk}`;
  } catch (e: unknown) {
    return { error: (e as Error).message ?? "Delete failed" };
  }
  revalidatePath("/clans");
}
