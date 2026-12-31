"use client";
import DataTable, { type Column } from "@/components/ui/DataTable";

type TradeRow = {
  discord_id: string;
  character_name: string;
  faction: string;
  mission: string;
  destination: string;
  order_meta: string;
  current_location: string;
};

const MISSION_LABELS: Record<string, { label: string; color: string }> = {
  lead_trade_mission: { label: "Lead Trade", color: "text-yellow" },
  facilitate_foreign_trade: { label: "Facilitate Foreign Trade", color: "text-teal" },
};

const columns: Column<TradeRow>[] = [
  { key: "faction", label: "Clan", sortable: true },
  { key: "character_name", label: "Character", sortable: true },
  {
    key: "mission",
    label: "Mission",
    sortable: true,
    render: (r) => {
      const m = MISSION_LABELS[r.mission] ?? { label: r.mission, color: "text-subtext0" };
      return <span className={`text-xs font-semibold ${m.color}`}>{m.label}</span>;
    },
  },
  { key: "current_location", label: "From", sortable: true },
  { key: "destination", label: "To", sortable: true },
  {
    key: "order_meta",
    label: "Meta",
    render: (r) => <span className="text-subtext0 text-xs">{r.order_meta || "—"}</span>,
  },
];

export default function TradeActivityClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-text">Trade Activity</h1>
          <p className="text-subtext0 text-sm mt-1">
            Characters with active trade orders this turn ({rows.length} active)
          </p>
        </div>
      </div>
      {rows.length === 0 ? (
        <p className="text-subtext0 text-sm">No active trade missions this turn.</p>
      ) : (
        <DataTable
          columns={columns as Column<Record<string, unknown>>[]}
          rows={rows}
          rowKey="discord_id"
        />
      )}
    </div>
  );
}
