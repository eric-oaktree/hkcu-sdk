"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createAlliance, updateAlliance, deleteAlliance } from "@/lib/actions/alliances";
import { useToast } from "@/components/ui/Toast";
import { T } from "@/components/ui/Pack";

type Relation = {
  clan_a: string;
  clan_b: string;
  state: string;
  established_turn: number;
  alliance_milestone_awarded: boolean;
  _key: string;
};

const STATE_COLORS: Record<string, string> = {
  allied: "text-green",
  at_war: "text-red",
};

const columns: Column<Relation>[] = [
  { key: "clan_a", label: "Clan A", sortable: true },
  { key: "clan_b", label: "Clan B", sortable: true },
  {
    key: "state",
    label: "State",
    sortable: true,
    render: (r) => (
      <span className={`text-xs font-semibold uppercase ${STATE_COLORS[r.state] ?? "text-subtext0"}`}>
        {r.state.replace("_", " ")}
      </span>
    ),
  },
  { key: "established_turn", label: "Est. Turn", sortable: true },
  {
    key: "alliance_milestone_awarded",
    label: "Milestone",
    render: (r) => (
      <span className={r.alliance_milestone_awarded ? "text-green text-xs" : "text-overlay0 text-xs"}>
        {r.alliance_milestone_awarded ? "Yes" : "No"}
      </span>
    ),
  },
];

function RelationForm({ row, onDone }: { row: Relation | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row
        ? await updateAlliance(row._key, fd)
        : await createAlliance(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Relation updated" : "Relation created");
        onDone();
      }
    } catch {
      toast("Unexpected error", "error");
    } finally {
      setLoading(false);
    }
  }

  const f = "w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve";
  const l = "block text-xs font-medium text-overlay0 mb-1";

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {!row && (
        <div className="grid grid-cols-2 gap-3">
          <div><label className={l}><T>Clan A *</T></label><input name="clan_a" className={f} required /></div>
          <div><label className={l}><T>Clan B *</T></label><input name="clan_b" className={f} required /></div>
        </div>
      )}
      <div>
        <label className={l}>State *</label>
        <select name="state" defaultValue={row?.state ?? "allied"} className={f}>
          <option value="allied">Allied</option>
          <option value="at_war">At War</option>
        </select>
      </div>
      <div>
        <label className={l}>Established Turn</label>
        <input name="established_turn" type="number" defaultValue={row?.established_turn ?? 0} className={f} />
      </div>
      <div className="flex items-center gap-2">
        <input
          type="checkbox"
          name="alliance_milestone_awarded"
          id="milestone"
          defaultChecked={row?.alliance_milestone_awarded ?? false}
          value="true"
          className="accent-mauve"
        />
        <label htmlFor="milestone" className="text-sm text-subtext1">Alliance milestone awarded</label>
      </div>
      <button
        type="submit"
        disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors"
      >
        {loading ? "Saving…" : row ? "Update Relation" : "Create Relation"}
      </button>
    </form>
  );
}

export default function AlliancesClient({ rows }: { rows: Record<string, unknown>[] }) {
  const keyedRows = rows.map((r) => ({
    ...r,
    _key: `${r.clan_a}|${r.clan_b}`,
  }));
  return (
    <CrudClient
      title="Clan Relations"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={keyedRows}
      rowKey="_key"
      renderForm={(row, onDone) => <RelationForm row={row as Relation | null} onDone={onDone} />}
      onDelete={deleteAlliance}
    />
  );
}
