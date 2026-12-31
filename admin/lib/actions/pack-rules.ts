"use server";
import { cache } from "react";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import type { PackRules } from "@/lib/pack";

const read = cache(async (): Promise<PackRules | null> => {
  const sql = getDb();
  const rows = await sql`SELECT rules FROM pack_rules`;
  return (rows[0]?.rules as PackRules | undefined) ?? null;
});

/** The running pack's rules, or null until the bot has started once. */
export async function getPackRules(): Promise<PackRules | null> {
  await requireRole("protected");
  return read();
}
