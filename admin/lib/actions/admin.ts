"use server";

import { revalidatePath } from "next/cache";
import { z } from "zod";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { generateTempPassword } from "@/lib/auth";
import { hashPassword } from "@/lib/auth.server";
import { ROLES, type Role } from "@/lib/roles";

export async function listUsers() {
  await requireRole("admin");
  const sql = getDb();
  return sql`
    SELECT id, username, role, must_change_pw, created_at
    FROM admin_users
    ORDER BY created_at DESC
  `;
}

export async function adminResetPassword(
  targetUserId: number
): Promise<{ tempPassword: string } | { error: string }> {
  await requireRole("admin");
  const sql = getDb();
  const existing = await sql`SELECT id FROM admin_users WHERE id = ${targetUserId}`;
  if (existing.length === 0) return { error: "User not found" };

  const tempPassword = generateTempPassword();
  const hash = await hashPassword(tempPassword);
  await sql`
    UPDATE admin_users
    SET password_hash = ${hash}, must_change_pw = TRUE
    WHERE id = ${targetUserId}
  `;
  revalidatePath("/admin/users");
  return { tempPassword };
}

export async function adminChangeRole(
  targetUserId: number,
  newRole: Role
): Promise<{ error: string } | void> {
  await requireRole("admin");
  const parsed = z.enum(ROLES).safeParse(newRole);
  if (!parsed.success) return { error: "Invalid role" };

  const sql = getDb();
  await sql`
    UPDATE admin_users SET role = ${newRole} WHERE id = ${targetUserId}
  `;
  revalidatePath("/admin/users");
}

// ── Invite codes ──────────────────────────────────────────────────────────

export async function listInviteCodes() {
  await requireRole("admin");
  const sql = getDb();
  return sql`
    SELECT
      ic.code, ic.role, ic.expires_at, ic.used_at, ic.created_at,
      creator.username AS created_by_name,
      usedby.username  AS used_by_name
    FROM invite_codes ic
    LEFT JOIN admin_users creator ON creator.id = ic.created_by
    LEFT JOIN admin_users usedby  ON usedby.id  = ic.used_by
    ORDER BY ic.created_at DESC
  `;
}

const CreateInviteSchema = z.object({
  role: z.enum(ROLES),
  expiresInDays: z.coerce.number().int().min(1).max(365).optional(),
});

export async function createInviteCode(
  params: z.infer<typeof CreateInviteSchema>
): Promise<{ code: string } | { error: string }> {
  const user = await requireRole("admin");
  const parsed = CreateInviteSchema.safeParse(params);
  if (!parsed.success) return { error: "Invalid parameters" };

  // Generate a random code: 4 groups of 4 uppercase chars
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  const code = Array.from({ length: 4 }, (_, i) =>
    Array.from({ length: 4 }, (_, j) => chars[bytes[i * 4 + j] % chars.length]).join("")
  ).join("-");

  const expiresAt = parsed.data.expiresInDays
    ? new Date(Date.now() + parsed.data.expiresInDays * 86400000)
    : null;

  const sql = getDb();
  await sql`
    INSERT INTO invite_codes (code, role, created_by, expires_at)
    VALUES (${code}, ${parsed.data.role}, ${user.id}, ${expiresAt})
  `;
  revalidatePath("/admin/invites");
  return { code };
}

export async function revokeInviteCode(code: string): Promise<void> {
  await requireRole("admin");
  const sql = getDb();
  await sql`
    DELETE FROM invite_codes WHERE code = ${code} AND used_at IS NULL
  `;
  revalidatePath("/admin/invites");
}
