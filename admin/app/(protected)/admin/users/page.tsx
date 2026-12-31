import { listUsers } from "@/lib/actions/admin";
import { cookies } from "next/headers";
import { getSessionFromCookie } from "@/lib/auth";
import UsersClient from "./UsersClient";

export default async function UsersPage() {
  const rawUsers = await listUsers();
  const cookieStore = await cookies();
  const session = await getSessionFromCookie(
    cookieStore.get("session")?.value ?? null
  );
  const users = rawUsers.map((u: any) => ({
    ...u,
    created_at: u.created_at instanceof Date ? u.created_at.toISOString() : String(u.created_at),
    must_change_pw: Boolean(u.must_change_pw),
  }));
  return (
    <div>
      <h1 className="text-2xl font-semibold text-text mb-6">Users</h1>
      <UsersClient users={users} currentUserId={session?.userId ?? 0} />
    </div>
  );
}
