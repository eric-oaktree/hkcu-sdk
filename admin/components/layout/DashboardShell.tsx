import Sidebar from "./Sidebar";

export default function DashboardShell({
  children,
  isSuperAdmin,
}: {
  children: React.ReactNode;
  isSuperAdmin: boolean;
}) {
  return (
    <div className="flex min-h-screen bg-base">
      <Sidebar isSuperAdmin={isSuperAdmin} />
      <main className="flex-1 p-8 overflow-auto">{children}</main>
    </div>
  );
}
