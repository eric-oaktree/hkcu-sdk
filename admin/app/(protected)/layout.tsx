import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getSessionFromCookie } from "@/lib/auth";
import { canAccess } from "@/lib/roles";
import { getPackRules } from "@/lib/actions/pack-rules";
import DashboardShell from "@/components/layout/DashboardShell";
import { ToastProvider } from "@/components/ui/Toast";
import { PackProvider } from "@/components/ui/Pack";

export default async function ProtectedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const cookieStore = await cookies();
  const session = await getSessionFromCookie(
    cookieStore.get("session")?.value ?? null
  );
  if (!session) redirect("/login");
  if (!canAccess(session.role, "protected")) redirect("/settings");

  return (
    <PackProvider rules={await getPackRules()}>
      <DashboardShell isSuperAdmin={session.role === "super_admin"}>
        <ToastProvider>{children}</ToastProvider>
      </DashboardShell>
    </PackProvider>
  );
}
