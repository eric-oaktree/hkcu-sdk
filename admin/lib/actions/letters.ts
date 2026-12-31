"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const LetterSchema = z.object({
  sender_discord_id: z.string().min(1),
  sender_character: z.string().default(""),
  sender_title: z.string().default(""),
  sender_clan: z.string().default(""),
  recipient_clan: z.string().default(""),
  recipient_discord_id: z.string().default(""),
  letter_type: z.enum(["clan", "personal"]).default("clan"),
  content: z.string().default(""),
  status: z.enum(["pending", "sent"]).default("pending"),
});

export async function listLetters() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM letters ORDER BY created_at DESC`;
  return rows.map((r: Record<string, unknown>) => ({
    ...r,
    created_at: r.created_at instanceof Date ? r.created_at.toISOString() : String(r.created_at),
  })) as unknown as Record<string, unknown>[];
}

export async function createLetter(data: FormData) {
  await requireRole("protected");
  const parsed = LetterSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO letters (sender_discord_id, sender_character, sender_title, sender_clan, recipient_clan, recipient_discord_id, letter_type, content, status)
      VALUES (${d.sender_discord_id}, ${d.sender_character}, ${d.sender_title}, ${d.sender_clan}, ${d.recipient_clan}, ${d.recipient_discord_id}, ${d.letter_type}, ${d.content}, ${d.status})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/letters");
}

export async function updateLetter(pk: string, data: FormData) {
  await requireRole("protected");
  const parsed = LetterSchema.safeParse(Object.fromEntries(data));
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE letters SET
        sender_discord_id=${d.sender_discord_id},
        sender_character=${d.sender_character},
        sender_title=${d.sender_title},
        sender_clan=${d.sender_clan},
        recipient_clan=${d.recipient_clan},
        recipient_discord_id=${d.recipient_discord_id},
        letter_type=${d.letter_type},
        content=${d.content},
        status=${d.status}
      WHERE id=${parseInt(pk)}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/letters");
}

export async function deleteLetter(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM letters WHERE id=${parseInt(pk)}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/letters");
}
