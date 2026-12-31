"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const RelationSchema = z.object({
  clan_a: z.string().min(1),
  clan_b: z.string().min(1),
  state: z.enum(["allied", "at_war"]),
  established_turn: z.coerce.number().int().default(0),
  alliance_milestone_awarded: z.coerce.boolean().default(false),
});

const UpdateRelationSchema = RelationSchema.omit({ clan_a: true, clan_b: true });

export async function listAlliances() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM clan_relations ORDER BY clan_a, clan_b`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createAlliance(data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = RelationSchema.safeParse(raw);
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const d = parsed.data;
  const [a, b] = [d.clan_a, d.clan_b].sort();
  const sql = getDb();
  try {
    await sql`
      INSERT INTO clan_relations (clan_a, clan_b, state, established_turn, alliance_milestone_awarded)
      VALUES (${a}, ${b}, ${d.state}, ${d.established_turn}, ${d.alliance_milestone_awarded})
      ON CONFLICT (clan_a, clan_b) DO UPDATE
        SET state = EXCLUDED.state,
            established_turn = EXCLUDED.established_turn,
            alliance_milestone_awarded = EXCLUDED.alliance_milestone_awarded
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/alliances");
}

export async function updateAlliance(pk: string, data: FormData) {
  await requireRole("protected");
  const [clan_a, clan_b] = pk.split("|");
  const raw = Object.fromEntries(data);
  const parsed = UpdateRelationSchema.safeParse(raw);
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const d = parsed.data;
  const sql = getDb();
  try {
    await sql`
      UPDATE clan_relations SET
        state = ${d.state},
        established_turn = ${d.established_turn},
        alliance_milestone_awarded = ${d.alliance_milestone_awarded}
      WHERE clan_a = ${clan_a} AND clan_b = ${clan_b}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/alliances");
}

export async function deleteAlliance(pk: string) {
  await requireRole("protected");
  const [clan_a, clan_b] = pk.split("|");
  const sql = getDb();
  try {
    await sql`DELETE FROM clan_relations WHERE clan_a = ${clan_a} AND clan_b = ${clan_b}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/alliances");
}
