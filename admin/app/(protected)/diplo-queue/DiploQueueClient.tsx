"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createDiploEntry, updateDiploEntry, deleteDiploEntry } from "@/lib/actions/diplo-queue";
import { useToast } from "@/components/ui/Toast";
import { T } from "@/components/ui/Pack";

type DiploEntry = {
  id: number;
  clan: string;
  target: string;
  change: string;
  action_type: string;
  action_meta: string;
};

const columns: Column<DiploEntry>[] = [
  { key: "id", label: "ID", sortable: true },
  { key: "clan", label: "Clan", sortable: true },
  { key: "target", label: "Target", sortable: true },
  { key: "change", label: "Change", sortable: true },
  { key: "action_type", label: "Action Type", sortable: true },
  { key: "action_meta", label: "Meta" },
];

function DiploForm({ row, onDone }: { row: DiploEntry | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateDiploEntry(String(row.id), fd) : await createDiploEntry(fd);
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
      <div className="grid grid-cols-2 gap-3">
        <div><label className={l}><T>Clan</T></label><input name="clan" defaultValue={row?.clan ?? ""} className={f} /></div>
        <div><label className={l}>Target</label><input name="target" defaultValue={row?.target ?? ""} className={f} /></div>
      </div>
      <div><label className={l}>Change</label><input name="change" defaultValue={row?.change ?? ""} className={f} /></div>
      <div className="grid grid-cols-2 gap-3">
        <div><label className={l}>Action Type</label><input name="action_type" defaultValue={row?.action_type ?? ""} className={f} /></div>
        <div><label className={l}>Action Meta</label><input name="action_meta" defaultValue={row?.action_meta ?? ""} className={f} /></div>
      </div>
      <button type="submit" disabled={loading} className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function DiploQueueClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Diplo Queue"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="id"
      renderForm={(row, onDone) => <DiploForm row={row as DiploEntry | null} onDone={onDone} />}
      onDelete={deleteDiploEntry}
    />
  );
}
