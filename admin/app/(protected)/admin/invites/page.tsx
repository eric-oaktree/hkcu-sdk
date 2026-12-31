import { listInviteCodes } from "@/lib/actions/admin";
import { cookies } from "next/headers";
import { getSessionFromCookie } from "@/lib/auth";
import InvitesClient from "./InvitesClient";

export default async function InvitesPage() {
  const rawCodes = await listInviteCodes();
  const cookieStore = await cookies();
  const session = await getSessionFromCookie(
    cookieStore.get("session")?.value ?? null
  );
  const codes = rawCodes.map((c: any) => ({
    ...c,
    created_at: c.created_at instanceof Date ? c.created_at.toISOString() : String(c.created_at),
    expires_at: c.expires_at instanceof Date ? c.expires_at.toISOString() : c.expires_at ?? null,
    used_at: c.used_at instanceof Date ? c.used_at.toISOString() : c.used_at ?? null,
  }));
  return (
    <div>
      <h1 className="text-2xl font-semibold text-text mb-6">Invite Codes</h1>
      <InvitesClient codes={codes} createdByUserId={session?.userId ?? 0} />
    </div>
  );
}
