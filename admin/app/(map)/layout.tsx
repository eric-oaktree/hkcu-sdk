import PublicTopbar from "@/components/layout/PublicTopbar";

export default function MapLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-base flex flex-col">
      <PublicTopbar />
      <main className="flex-1 flex flex-col">{children}</main>
    </div>
  );
}
