"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createTitle, deleteTitle } from "@/lib/actions/titles";
import { useToast } from "@/components/ui/Toast";

type Title = { title_name: string };

const columns: Column<Title>[] = [
  { key: "title_name", label: "Title", sortable: true },
];

function TitleForm({ row, onDone }: { row: Title | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (row) { onDone(); return; }
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = await createTitle(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast("Title created");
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
      <div>
        <label className={l}>Title Name *</label>
        <input name="title_name" defaultValue={row?.title_name ?? ""} readOnly={!!row} className={f} required />
      </div>
      {!row && (
        <button type="submit" disabled={loading} className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
          {loading ? "Saving…" : "Create Title"}
        </button>
      )}
    </form>
  );
}

export default function TitlesClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Titles"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="title_name"
      renderForm={(row, onDone) => <TitleForm row={row as Title | null} onDone={onDone} />}
      onDelete={deleteTitle}
      addLabel="Add Title"
    />
  );
}
