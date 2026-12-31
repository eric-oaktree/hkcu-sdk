import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";
import getDb from "@/lib/db";
import { getSessionFromCookie } from "@/lib/auth";
import { canAccess, type Role, type RouteGroup } from "@/lib/roles";

export interface CurrentUser {
  id: number;
  username: string;
  role: Role;
  mustChangePw: boolean;
}

/**
 * The signed-in user, or a redirect to /login. The role comes from the database, not the
 * cookie, so a demotion or a password reset counts at once.
 */
export const requireUser = cache(async (): Promise<CurrentUser> => {
  const cookieStore = await cookies();
  const session = await getSessionFromCookie(cookieStore.get("session")?.value ?? null);
  if (!session) redirect("/login");

  const sql = getDb();
  const [user] = await sql`
    SELECT id, username, role, must_change_pw
    FROM admin_users
    WHERE id = ${session.userId}
  `;
  // Without the flag, middleware would send this still-valid cookie straight back here.
  if (!user) redirect("/login?ended=1");
  return {
    id: user.id,
    username: user.username,
    role: user.role as Role,
    mustChangePw: user.must_change_pw,
  };
});

/**
 * Call this first in every server action. Anyone can send a request to an action, so
 * the login check on the page that uses it doesn't protect it.
 */
export async function requireRole(group: RouteGroup): Promise<CurrentUser> {
  const user = await requireUser();
  if (user.mustChangePw) redirect("/change-password");
  if (!canAccess(user.role, group)) redirect("/settings");
  return user;
}
