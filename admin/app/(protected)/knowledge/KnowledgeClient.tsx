"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createKnowledge, updateKnowledge, deleteKnowledge } from "@/lib/actions/knowledge";
import { useToast } from "@/components/ui/Toast";

type Knowledge = {
  clan: string;
  knowledge: number;
  techs_unlocked: number;
  expansion: number;
  development: number;
  warfare: number;
  piety: number;
  learning: number;
};

const columns: Column<Knowledge>[] = [
  { key: "clan", label: "Clan", sortable: true },
  { key: "knowledge", label: "Knowledge", sortable: true },
  { key: "techs_unlocked", label: "Techs Unlocked", sortable: true },
  { key: "expansion", label: "Expansion", sortable: true },
  { key: "development", label: "Development", sortable: true },
  { key: "warfare", label: "Warfare", sortable: true },
  { key: "piety", label: "Piety", sortable: true },
  { key: "learning", label: "Learning", sortable: true },
];

function KnowledgeForm({ row, onDone }: { row: Knowledge | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateKnowledge(row.clan, fd) : await createKnowledge(fd);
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
  const num = (name: keyof Knowledge, label: string) => (
    <div><label className={l}>{label}</label><input name={name} type="number" defaultValue={row?.[name] ?? 0} className={f} /></div>
  );

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {!row && <div><label className={l}>Clan *</label><input name="clan" className={f} required /></div>}
      <div className="grid grid-cols-2 gap-3">
        {num("knowledge", "Knowledge")}
        {num("techs_unlocked", "Techs Unlocked")}
      </div>
      <div className="grid grid-cols-2 gap-3">
        {num("expansion", "Expansion")}
        {num("development", "Development")}
      </div>
      <div className="grid grid-cols-3 gap-3">
        {num("warfare", "Warfare")}
        {num("piety", "Piety")}
        {num("learning", "Learning")}
      </div>
      <button type="submit" disabled={loading} className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function KnowledgeClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Clan Knowledge"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="clan"
      renderForm={(row, onDone) => <KnowledgeForm row={row as Knowledge | null} onDone={onDone} />}
      onDelete={deleteKnowledge}
    />
  );
}
