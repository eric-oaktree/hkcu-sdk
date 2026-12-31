export default function StatCard({
  label,
  value,
  sub,
  accent = "text-mauve",
}: {
  label: string;
  value: string | number;
  sub?: string;
  accent?: string;
}) {
  return (
    <div className="bg-mantle border border-surface0 rounded-xl p-5">
      <p className="text-overlay0 text-xs font-medium uppercase tracking-wider mb-1">
        {label}
      </p>
      <p className={`text-2xl font-bold ${accent}`}>{value}</p>
      {sub && <p className="text-subtext0 text-xs mt-1">{sub}</p>}
    </div>
  );
}
