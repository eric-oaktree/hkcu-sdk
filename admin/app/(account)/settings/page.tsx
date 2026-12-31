import { cookies } from "next/headers";
import { getSessionFromCookie } from "@/lib/auth";
import ChangePasswordForm from "@/app/(auth)/change-password/ChangePasswordForm";

export default async function SettingsPage() {
  const cookieStore = await cookies();
  const session = await getSessionFromCookie(
    cookieStore.get("session")?.value ?? null
  );
  if (!session) return null;

  return (
    <div className="min-h-screen flex items-center justify-center bg-base">
      <div className="w-full max-w-sm bg-mantle border border-surface0 rounded-xl p-8">
        <h1 className="text-xl font-semibold text-text mb-1">Settings</h1>
        <p className="text-subtext0 text-sm mb-6">
          Logged in as <span className="text-mauve font-medium">{session.username}</span>
          {" "}({session.role})
        </p>
        <h2 className="text-sm font-medium text-subtext1 mb-3">Change password</h2>
        <ChangePasswordForm userId={session.userId} />
      </div>
    </div>
  );
}
