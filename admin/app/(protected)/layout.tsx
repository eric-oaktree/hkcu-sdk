import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { getSessionFromCookie } from "@/lib/auth";
import { canAccess } from "@/lib/roles";
import DashboardShell from "@/components/layout/DashboardShell";
import { ToastProvider } from "@/components/ui/Toast";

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
    <DashboardShell isSuperAdmin={session.role === "super_admin"}>
      <ToastProvider>{children}</ToastProvider>
    </DashboardShell>
  );
}
