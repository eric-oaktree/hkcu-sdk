"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createMurderEntry, updateMurderEntry, deleteMurderEntry } from "@/lib/actions/murder-queue";
import { useToast } from "@/components/ui/Toast";

type MurderEntry = {
  id: number;
  discord_id: string;
  target_discord_id: string;
  secret: boolean;
  entry_type: string;
};

const typeColor = (t: string) =>
  t === "capture_done" ? "text-overlay0" : t === "capture" ? "text-peach" : "text-red";

const columns: Column<MurderEntry>[] = [
  { key: "id", label: "ID", sortable: true },
  { key: "discord_id", label: "Executor", sortable: true },
  { key: "target_discord_id", label: "Target", sortable: true },
  { key: "entry_type", label: "Type", render: (r) => <span className={`text-xs font-medium ${typeColor(r.entry_type)}`}>{r.entry_type}</span> },
  { key: "secret", label: "Secret", render: (r) => r.secret ? <span className="text-peach text-xs">Yes</span> : <span className="text-subtext0 text-xs">—</span> },
];

function MurderForm({ row, onDone }: { row: MurderEntry | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateMurderEntry(String(row.id), fd) : await createMurderEntry(fd);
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
      <div><label className={l}>Executor Discord ID *</label><input name="discord_id" defaultValue={row?.discord_id ?? ""} className={f} required /></div>
      <div><label className={l}>Target Discord ID *</label><input name="target_discord_id" defaultValue={row?.target_discord_id ?? ""} className={f} required /></div>
      <div>
        <label className={l}>Entry Type</label>
        <select name="entry_type" defaultValue={row?.entry_type ?? "execute"} className={f}>
          <option value="execute">execute</option>
          <option value="capture">capture</option>
          <option value="capture_done">capture_done</option>
        </select>
      </div>
      <label className="flex items-center gap-2 text-sm text-text">
        <input name="secret" type="checkbox" defaultChecked={row?.secret ?? false} className="h-4 w-4 accent-mauve" />
        Secret
      </label>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function MurderQueueClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Murder Queue"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="id"
      renderForm={(row, onDone) => <MurderForm row={row as MurderEntry | null} onDone={onDone} />}
      onDelete={deleteMurderEntry}
    />
  );
}
