"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createBuilding, updateBuilding, deleteBuilding } from "@/lib/actions/buildings";
import { useToast } from "@/components/ui/Toast";

type Building = {
  building_key: string;
  name: string;
  effect: string;
  building_type: string;
  resource_locked: string;
  cost: number;
  tech_locked: boolean;
  coastal_locked: boolean;
};

const columns: Column<Building>[] = [
  { key: "building_key", label: "Key", sortable: true },
  { key: "name", label: "Name", sortable: true },
  { key: "building_type", label: "Type", sortable: true },
  { key: "cost", label: "Cost", sortable: true },
  { key: "tech_locked", label: "Tech Locked", render: (r) => r.tech_locked ? <span className="text-peach text-xs">Yes</span> : <span className="text-subtext0 text-xs">—</span> },
  { key: "coastal_locked", label: "Coastal Only", render: (r) => r.coastal_locked ? <span className="text-blue text-xs">Yes</span> : <span className="text-subtext0 text-xs">—</span> },
];

function BuildingForm({ row, onDone }: { row: Building | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateBuilding(row.building_key, fd) : await createBuilding(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Updated" : "Created");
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
        <div><label className={l}>Building Key *</label><input name="building_key" className={f} required /></div>
      )}
      <div><label className={l}>Name</label><input name="name" defaultValue={row?.name ?? ""} className={f} /></div>
      <div><label className={l}>Building Type</label><input name="building_type" defaultValue={row?.building_type ?? ""} className={f} /></div>
      <div><label className={l}>Effect</label><textarea name="effect" defaultValue={row?.effect ?? ""} rows={3} className={f} /></div>
      <div className="grid grid-cols-2 gap-3">
        <div><label className={l}>Resource Locked</label><input name="resource_locked" defaultValue={row?.resource_locked ?? ""} className={f} /></div>
        <div><label className={l}>Cost</label><input name="cost" type="number" defaultValue={row?.cost ?? 0} className={f} /></div>
      </div>
      <div className="flex gap-6">
        <label className="flex items-center gap-2 text-sm text-text">
          <input name="tech_locked" type="checkbox" defaultChecked={row?.tech_locked ?? false} className="h-4 w-4 accent-mauve" />
          Tech Locked
        </label>
        <label className="flex items-center gap-2 text-sm text-text">
          <input name="coastal_locked" type="checkbox" defaultChecked={row?.coastal_locked ?? false} className="h-4 w-4 accent-mauve" />
          Coastal Only
        </label>
      </div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function BuildingsClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Building Types"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="building_key"
      renderForm={(row, onDone) => <BuildingForm row={row as Building | null} onDone={onDone} />}
      onDelete={deleteBuilding}
    />
  );
}
