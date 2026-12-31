"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { z } from "zod";
import getDb from "@/lib/db";
import { verifyPassword, hashPassword } from "@/lib/auth.server";
import { signToken, generateTempPassword } from "@/lib/auth";
import type { Role } from "@/lib/roles";

type ActionState = { error: string } | undefined;

const SESSION_COOKIE_OPTIONS = {
  httpOnly: true,
  sameSite: "lax" as const,
  secure: process.env.NODE_ENV === "production",
  maxAge: 60 * 60 * 24 * 7,
  path: "/",
} as const;

// ── Login ──────────────────────────────────────────────────────────────────

const LoginSchema = z.object({
  username: z.string().min(1),
  password: z.string().min(1),
});

export async function login(
  _prev: ActionState,
  formData: FormData
): Promise<ActionState> {
  const parsed = LoginSchema.safeParse({
    username: formData.get("username"),
    password: formData.get("password"),
  });
  if (!parsed.success) return { error: "Username and password are required" };

  const sql = getDb();
  const rows = await sql`
    SELECT id, username, password_hash, role, must_change_pw
    FROM admin_users
    WHERE username = ${parsed.data.username}
  `;

  const user = rows[0];
  if (!user) return { error: "Invalid username or password" };

  const ok = await verifyPassword(parsed.data.password, user.password_hash);
  if (!ok) return { error: "Invalid username or password" };

  const secret = process.env.JWT_SECRET!;
  const token = await signToken(
    {
      userId: user.id,
      username: user.username,
      role: user.role as Role,
      mustChangePw: user.must_change_pw,
    },
    secret
  );

  const cookieStore = await cookies();
  cookieStore.set("session", token, SESSION_COOKIE_OPTIONS);

  redirect(user.must_change_pw ? "/change-password" : "/admin/");
}

// ── Logout ─────────────────────────────────────────────────────────────────

export async function logout() {
  const cookieStore = await cookies();
  cookieStore.delete("session");
  redirect("/login");
}

// ── Register ───────────────────────────────────────────────────────────────

const RegisterSchema = z.object({
  username: z.string().min(3).max(30).regex(/^[a-zA-Z0-9_]+$/),
  password: z.string().min(8),
  inviteCode: z.string().min(1),
});

export async function register(
  _prev: ActionState,
  formData: FormData
): Promise<ActionState> {
  const parsed = RegisterSchema.safeParse({
    username: formData.get("username"),
    password: formData.get("password"),
    inviteCode: formData.get("inviteCode"),
  });
  if (!parsed.success) {
    return { error: parsed.error.errors[0]?.message ?? "Invalid input" };
  }

  const sql = getDb();
  const now = new Date();

  // Validate invite code
  const codes = await sql`
    SELECT code, role, expires_at, used_at
    FROM invite_codes
    WHERE code = ${parsed.data.inviteCode}
  `;
  const code = codes[0];
  if (!code) return { error: "Invalid invite code" };
  if (code.used_at) return { error: "Invite code has already been used" };
  if (code.expires_at && new Date(code.expires_at) < now) {
    return { error: "Invite code has expired" };
  }

  // Check username uniqueness
  const existing = await sql`
    SELECT id FROM admin_users WHERE username = ${parsed.data.username}
  `;
  if (existing.length > 0) return { error: "Username already taken" };

  const hash = await hashPassword(parsed.data.password);

  // Create user + mark code used in a transaction
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [newUser] = await sql.begin(async (tx: any) => {
    const [user] = await tx`
      INSERT INTO admin_users (username, password_hash, role)
      VALUES (${parsed.data.username}, ${hash}, ${code.role})
      RETURNING id, username, role, must_change_pw
    `;
    await tx`
      UPDATE invite_codes
      SET used_by = ${user.id}, used_at = NOW()
      WHERE code = ${parsed.data.inviteCode}
    `;
    return [user];
  });

  const secret = process.env.JWT_SECRET!;
  const token = await signToken(
    {
      userId: newUser.id,
      username: newUser.username,
      role: newUser.role as Role,
      mustChangePw: false,
    },
    secret
  );

  const cookieStore = await cookies();
  cookieStore.set("session", token, SESSION_COOKIE_OPTIONS);

  redirect("/admin/");
}

// ── Change Password ────────────────────────────────────────────────────────

const ChangePasswordSchema = z.object({
  currentPassword: z.string().min(1),
  newPassword: z.string().min(8),
});

export async function changePassword(
  userId: number,
  _prev: ActionState,
  formData: FormData
): Promise<ActionState> {
  const parsed = ChangePasswordSchema.safeParse({
    currentPassword: formData.get("currentPassword"),
    newPassword: formData.get("newPassword"),
  });
  if (!parsed.success) {
    return { error: parsed.error.errors[0]?.message ?? "Invalid input" };
  }

  const sql = getDb();
  const rows = await sql`
    SELECT password_hash FROM admin_users WHERE id = ${userId}
  `;
  if (!rows[0]) return { error: "User not found" };

  const ok = await verifyPassword(
    parsed.data.currentPassword,
    rows[0].password_hash
  );
  if (!ok) return { error: "Current password is incorrect" };

  const hash = await hashPassword(parsed.data.newPassword);
  await sql`
    UPDATE admin_users
    SET password_hash = ${hash}, must_change_pw = FALSE
    WHERE id = ${userId}
  `;

  // Re-issue cookie without mustChangePw flag
  const userRows = await sql`
    SELECT id, username, role FROM admin_users WHERE id = ${userId}
  `;
  const user = userRows[0];
  const secret = process.env.JWT_SECRET!;
  const token = await signToken(
    {
      userId: user.id,
      username: user.username,
      role: user.role as Role,
      mustChangePw: false,
    },
    secret
  );

  const cookieStore = await cookies();
  cookieStore.set("session", token, SESSION_COOKIE_OPTIONS);

  redirect("/admin/");
}

// ── Admin: Reset password ──────────────────────────────────────────────────

export async function resetUserPassword(
  targetUserId: number
): Promise<{ tempPassword: string } | { error: string }> {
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

  return { tempPassword };
}

// ── Admin: Change role ─────────────────────────────────────────────────────

export async function changeUserRole(
  targetUserId: number,
  newRole: Role
): Promise<void> {
  const sql = getDb();
  await sql`
    UPDATE admin_users SET role = ${newRole} WHERE id = ${targetUserId}
  `;
}
