import PublicTopbar from "@/components/layout/PublicTopbar";

export default function PublicLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="min-h-screen bg-base">
      <PublicTopbar />
      <main className="max-w-5xl mx-auto px-6 py-10">{children}</main>
    </div>
  );
}
