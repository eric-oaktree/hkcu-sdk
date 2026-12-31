"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createTerrain, updateTerrain, deleteTerrain } from "@/lib/actions/terrain";
import { useToast } from "@/components/ui/Toast";

type Terrain = { terrain_name: string; base_attack_power: number; base_defend_power: number };

const columns: Column<Terrain>[] = [
  { key: "terrain_name", label: "Terrain", sortable: true },
  { key: "base_attack_power", label: "Attack Power", sortable: true },
  { key: "base_defend_power", label: "Defend Power", sortable: true },
];

function TerrainForm({ row, onDone }: { row: Terrain | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateTerrain(row.terrain_name, fd) : await createTerrain(fd);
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
      {!row && <div><label className={l}>Terrain Name *</label><input name="terrain_name" className={f} required /></div>}
      <div><label className={l}>Base Attack Power</label><input name="base_attack_power" type="number" defaultValue={row?.base_attack_power ?? 0} className={f} /></div>
      <div><label className={l}>Base Defend Power</label><input name="base_defend_power" type="number" defaultValue={row?.base_defend_power ?? 0} className={f} /></div>
      <button type="submit" disabled={loading} className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function TerrainClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Terrain Types"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="terrain_name"
      renderForm={(row, onDone) => <TerrainForm row={row as Terrain | null} onDone={onDone} />}
      onDelete={deleteTerrain}
    />
  );
}
