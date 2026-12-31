"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const ConnectionSchema = z.object({
  province_a: z.string().min(1),
  province_b: z.string().min(1),
  mountain: z.boolean().default(false),
  has_river: z.boolean().default(false),
  has_crossing: z.boolean().default(false),
});

const UpdateConnectionSchema = ConnectionSchema.omit({ province_a: true, province_b: true });

function normalize(a: string, b: string): [string, string] {
  return a <= b ? [a, b] : [b, a];
}

export async function listProvinceConnections() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM province_connections ORDER BY province_a, province_b`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createProvinceConnection(data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = ConnectionSchema.safeParse({
    ...raw,
    mountain: raw.mountain === "on",
    has_river: raw.has_river === "on",
    has_crossing: raw.has_crossing === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const d = parsed.data;
  if (d.province_a === d.province_b) return { error: "Province A and B must be different" };
  const [a, b] = normalize(d.province_a, d.province_b);
  const sql = getDb();
  try {
    await sql`
      INSERT INTO province_connections (province_a, province_b, mountain, has_river, has_crossing)
      VALUES (${a}, ${b}, ${d.mountain}, ${d.has_river}, ${d.has_crossing})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/military/connections");
}

export async function updateProvinceConnection(province_a: string, province_b: string, data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = UpdateConnectionSchema.safeParse({
    mountain: raw.mountain === "on",
    has_river: raw.has_river === "on",
    has_crossing: raw.has_crossing === "on",
  });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const d = parsed.data;
  const sql = getDb();
  try {
    await sql`
      UPDATE province_connections SET
        mountain=${d.mountain}, has_river=${d.has_river}, has_crossing=${d.has_crossing}
      WHERE province_a=${province_a} AND province_b=${province_b}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/military/connections");
}

export async function deleteProvinceConnection(province_a: string, province_b: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM province_connections WHERE province_a=${province_a} AND province_b=${province_b}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/military/connections");
}
