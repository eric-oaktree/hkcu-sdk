"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createFortressStatus, updateFortressStatus, deleteFortressStatus } from "@/lib/actions/fortress-status";
import { useToast } from "@/components/ui/Toast";

type Fortress = {
  province_name: string;
  fortress_level: number;
  siege_timer: number;
  siege_status: string;
  spear_levies: number;
  sword_levies: number;
  archer_levies: number;
  cavalry: number;
  firearm_levies: number;
  samurai: number;
};

const columns: Column<Fortress>[] = [
  { key: "province_name", label: "Province", sortable: true },
  { key: "fortress_level", label: "Level", sortable: true },
  { key: "siege_status", label: "Siege Status", sortable: true },
  { key: "siege_timer", label: "Siege Timer", sortable: true },
];

function FortressForm({ row, onDone }: { row: Fortress | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateFortressStatus(row.province_name, fd) : await createFortressStatus(fd);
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
  const n = (v: number | undefined) => v ?? 0;

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {!row && (
        <div>
          <label className={l}>Province Name *</label>
          <input name="province_name" className={f} required />
        </div>
      )}
      <div className="grid grid-cols-2 gap-3">
        <div><label className={l}>Fortress Level</label><input name="fortress_level" type="number" defaultValue={n(row?.fortress_level)} className={f} /></div>
        <div><label className={l}>Siege Timer</label><input name="siege_timer" type="number" defaultValue={n(row?.siege_timer)} className={f} /></div>
      </div>
      <div><label className={l}>Siege Status</label><input name="siege_status" defaultValue={row?.siege_status ?? ""} className={f} /></div>
      <p className="text-xs font-medium text-overlay0 uppercase tracking-wider pt-2">Garrison</p>
      <div className="grid grid-cols-3 gap-3">
        <div><label className={l}>Spear</label><input name="spear_levies" type="number" defaultValue={n(row?.spear_levies)} className={f} /></div>
        <div><label className={l}>Sword</label><input name="sword_levies" type="number" defaultValue={n(row?.sword_levies)} className={f} /></div>
        <div><label className={l}>Archer</label><input name="archer_levies" type="number" defaultValue={n(row?.archer_levies)} className={f} /></div>
        <div><label className={l}>Cavalry</label><input name="cavalry" type="number" defaultValue={n(row?.cavalry)} className={f} /></div>
        <div><label className={l}>Firearm</label><input name="firearm_levies" type="number" defaultValue={n(row?.firearm_levies)} className={f} /></div>
        <div><label className={l}>Samurai</label><input name="samurai" type="number" defaultValue={n(row?.samurai)} className={f} /></div>
      </div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function FortressClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Fortress Status"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="province_name"
      renderForm={(row, onDone) => <FortressForm row={row as Fortress | null} onDone={onDone} />}
      onDelete={deleteFortressStatus}
    />
  );
}
