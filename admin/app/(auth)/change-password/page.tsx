import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getSessionFromCookie } from "@/lib/auth";
import ChangePasswordForm from "./ChangePasswordForm";

export default async function ChangePasswordPage() {
  const cookieStore = await cookies();
  const session = await getSessionFromCookie(
    cookieStore.get("session")?.value ?? null
  );
  if (!session) redirect("/login");
  return (
    <div className="min-h-screen flex items-center justify-center bg-base">
      <div className="w-full max-w-sm bg-mantle border border-surface0 rounded-xl p-8">
        <h1 className="text-xl font-semibold text-text mb-1">Change password</h1>
        <p className="text-subtext0 text-sm mb-6">
          You must set a new password before continuing.
        </p>
        <ChangePasswordForm userId={session.userId} />
      </div>
    </div>
  );
}
