"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createKnowledge, updateKnowledge, deleteKnowledge } from "@/lib/actions/knowledge";
import { useToast } from "@/components/ui/Toast";
import { T } from "@/components/ui/Pack";

type Knowledge = {
  clan: string;
  knowledge: number;
  techs_unlocked: number;
  tech_levels: Record<string, number>;
};

// "sea_lore" -> "Sea Lore"
const treeLabel = (tree: string) =>
  tree.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");

const columns: Column<Knowledge>[] = [
  { key: "clan", label: "Clan", sortable: true },
  { key: "knowledge", label: "Knowledge", sortable: true },
  { key: "techs_unlocked", label: "Techs Unlocked", sortable: true },
];

function KnowledgeForm({ row, trees, onDone }: { row: Knowledge | null; trees: string[]; onDone: () => void }) {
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
  const num = (name: string, label: string, value: number | undefined) => (
    <div key={name}><label className={l}>{label}</label><input name={name} type="number" defaultValue={value ?? 0} className={f} /></div>
  );

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {!row && <div><label className={l}><T>Clan *</T></label><input name="clan" className={f} required /></div>}
      <div className="grid grid-cols-2 gap-3">
        {num("knowledge", "Knowledge", row?.knowledge)}
        {num("techs_unlocked", "Techs Unlocked", row?.techs_unlocked)}
      </div>
      <div className="grid grid-cols-2 gap-3">
        {trees.map((t) => num(`tech:${t}`, treeLabel(t), row?.tech_levels?.[t]))}
      </div>
      <button type="submit" disabled={loading} className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function KnowledgeClient({ rows }: { rows: Record<string, unknown>[] }) {
  // Seeding gives every clan a level (0) in each of the pack's trees.
  const trees = [
    ...new Set(rows.flatMap((r) => Object.keys((r as Knowledge).tech_levels ?? {}))),
  ].sort();
  const tableRows: Record<string, unknown>[] = rows.map((r) => ({
    ...r,
    ...Object.fromEntries(trees.map((t) => [`tech:${t}`, (r as Knowledge).tech_levels?.[t] ?? 0])),
  }));
  const allColumns = [
    ...columns,
    ...trees.map((t) => ({ key: `tech:${t}`, label: treeLabel(t), sortable: true })),
  ];
  return (
    <CrudClient
      title="Clan Knowledge"
      columns={allColumns as Column<Record<string, unknown>>[]}
      rows={tableRows}
      rowKey="clan"
      renderForm={(row, onDone) => <KnowledgeForm row={row as Knowledge | null} trees={trees} onDone={onDone} />}
      onDelete={deleteKnowledge}
    />
  );
}
