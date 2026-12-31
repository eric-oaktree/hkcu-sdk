"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createRallyPeasant, updateRallyPeasant, deleteRallyPeasant } from "@/lib/actions/rally-peasants";
import { useToast } from "@/components/ui/Toast";

type Progress = { discord_id: string; province: string; attempt_count: number };

const columns: Column<Progress>[] = [
  { key: "discord_id", label: "Discord ID", sortable: true },
  { key: "province", label: "Province", sortable: true },
  { key: "attempt_count", label: "Attempts", sortable: true },
];

function ProgressForm({ row, onDone }: { row: Progress | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row
        ? await updateRallyPeasant(row.discord_id, fd)
        : await createRallyPeasant(fd);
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
        <div><label className={l}>Discord ID *</label><input name="discord_id" className={f} required /></div>
      )}
      <div><label className={l}>Province</label><input name="province" defaultValue={row?.province ?? ""} className={f} /></div>
      <div><label className={l}>Attempt Count</label><input name="attempt_count" type="number" min="0" defaultValue={row?.attempt_count ?? 0} className={f} /></div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function RallyPeasantsClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Rally Peasants Progress"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="discord_id"
      renderForm={(row, onDone) => <ProgressForm row={row as Progress | null} onDone={onDone} />}
      onDelete={deleteRallyPeasant}
    />
  );
}
