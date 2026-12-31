"use client";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import DataTable, { type Column } from "@/components/ui/DataTable";
import Drawer from "@/components/ui/Drawer";
import { useToast } from "@/components/ui/Toast";
import {
  createProvinceConnection,
  updateProvinceConnection,
  deleteProvinceConnection,
} from "@/lib/actions/province-connections";

type Connection = {
  province_a: string;
  province_b: string;
  mountain: boolean;
  has_river: boolean;
  has_crossing: boolean;
  _key?: string;
};

const boolCell = (v: boolean) =>
  v ? <span className="text-peach text-xs">Yes</span> : <span className="text-subtext0 text-xs">—</span>;

const columns: Column<Connection>[] = [
  { key: "province_a", label: "Province A", sortable: true },
  { key: "province_b", label: "Province B", sortable: true },
  { key: "mountain", label: "Mountain", render: (r) => boolCell(r.mountain) },
  { key: "has_river", label: "River", render: (r) => boolCell(r.has_river) },
  { key: "has_crossing", label: "Crossing", render: (r) => boolCell(r.has_crossing) },
];

function ConnectionForm({ row, onDone }: { row: Connection | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row
        ? await updateProvinceConnection(row.province_a, row.province_b, fd)
        : await createProvinceConnection(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Updated" : "Connection created");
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
      {!row ? (
        <div className="grid grid-cols-2 gap-3">
          <div><label className={l}>Province A *</label><input name="province_a" className={f} required /></div>
          <div><label className={l}>Province B *</label><input name="province_b" className={f} required /></div>
        </div>
      ) : (
        <p className="text-sm text-subtext0">{row.province_a} ↔ {row.province_b}</p>
      )}
      <div className="flex flex-col gap-2">
        <label className="flex items-center gap-2 text-sm text-text">
          <input name="mountain" type="checkbox" defaultChecked={row?.mountain ?? false} className="h-4 w-4 accent-mauve" />
          Mountain crossing
        </label>
        <label className="flex items-center gap-2 text-sm text-text">
          <input name="has_river" type="checkbox" defaultChecked={row?.has_river ?? false} className="h-4 w-4 accent-mauve" />
          Has river
        </label>
        <label className="flex items-center gap-2 text-sm text-text">
          <input name="has_crossing" type="checkbox" defaultChecked={row?.has_crossing ?? false} className="h-4 w-4 accent-mauve" />
          Has crossing (bridge/ford)
        </label>
      </div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create Connection"}
      </button>
    </form>
  );
}

export default function ProvinceConnectionsClient({ rows }: { rows: Record<string, unknown>[] }) {
  const router = useRouter();
  const { toast } = useToast();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedRow, setSelectedRow] = useState<Connection | null>(null);
  const [confirmingKey, setConfirmingKey] = useState<string | null>(null);

  const keyedRows = useMemo(
    () => rows.map((r) => ({ ...r, _key: `${r.province_a}|${r.province_b}` })),
    [rows]
  );

  function openCreate() { setSelectedRow(null); setDrawerOpen(true); }
  function openEdit(r: Connection) { setSelectedRow(r); setDrawerOpen(true); }
  function closeDrawer() { setDrawerOpen(false); setSelectedRow(null); }
  function onDone() { closeDrawer(); router.refresh(); }

  async function handleDelete(r: Connection) {
    const result = await deleteProvinceConnection(r.province_a, r.province_b);
    setConfirmingKey(null);
    if (result && "error" in result) {
      toast(result.error ?? "Delete failed", "error");
    } else {
      toast("Connection removed");
      router.refresh();
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-semibold text-text">Province Connections</h1>
        <button onClick={openCreate}
          className="bg-mauve text-crust text-sm font-medium px-4 py-2 rounded-lg hover:bg-mauve/90 transition-colors">
          Add
        </button>
      </div>

      <DataTable
        columns={columns as Column<Record<string, unknown>>[]}
        rows={keyedRows}
        rowKey="_key"
        actions={(row) => {
          const r = row as unknown as Connection;
          const key = `${r.province_a}|${r.province_b}`;
          return (
            <div className="flex items-center gap-3 justify-end">
              <button onClick={() => openEdit(r)} className="text-xs text-blue hover:text-blue/80 transition-colors">Edit</button>
              {confirmingKey === key ? (
                <>
                  <button onClick={() => handleDelete(r)} className="text-xs text-red hover:text-red/80 font-medium transition-colors">Confirm</button>
                  <button onClick={() => setConfirmingKey(null)} className="text-xs text-overlay0 hover:text-text transition-colors">Cancel</button>
                </>
              ) : (
                <button onClick={() => setConfirmingKey(key)} className="text-xs text-red hover:text-red/80 transition-colors">Delete</button>
              )}
            </div>
          );
        }}
      />

      <Drawer
        open={drawerOpen}
        onClose={closeDrawer}
        title={selectedRow ? "Edit Connection" : "New Connection"}
      >
        <ConnectionForm row={selectedRow} onDone={onDone} />
      </Drawer>
    </div>
  );
}
