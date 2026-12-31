"use client";
import { useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import DataTable, { type Column } from "./DataTable";
import Drawer from "./Drawer";
import { useToast } from "./Toast";
import { usePack } from "./Pack";

type CrudClientProps<T extends Record<string, unknown>> = {
  title: string;
  columns: Column<T>[];
  rows: T[];
  rowKey: keyof T & string;
  renderForm: (row: T | null, onDone: () => void) => ReactNode;
  onDelete: (pk: string) => Promise<{ error?: string } | void>;
  addLabel?: string;
};

export default function CrudClient<T extends Record<string, unknown>>({
  title: engineTitle,
  columns,
  rows,
  rowKey,
  renderForm,
  onDelete,
  addLabel = "Add",
}: CrudClientProps<T>) {
  const router = useRouter();
  const title = usePack().t(engineTitle);
  const { toast } = useToast();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerMode, setDrawerMode] = useState<"create" | "edit">("create");
  const [selectedRow, setSelectedRow] = useState<T | null>(null);
  const [confirmingId, setConfirmingId] = useState<string | null>(null);

  function openCreate() {
    setSelectedRow(null);
    setDrawerMode("create");
    setDrawerOpen(true);
  }

  function openEdit(row: T) {
    setSelectedRow(row);
    setDrawerMode("edit");
    setDrawerOpen(true);
  }

  function closeDrawer() {
    setDrawerOpen(false);
    setSelectedRow(null);
  }

  function onDone() {
    closeDrawer();
    router.refresh();
  }

  async function handleDelete(pk: string) {
    const result = await onDelete(pk);
    setConfirmingId(null);
    if (result && "error" in result) {
      toast(result.error ?? "Delete failed", "error");
    } else {
      toast("Deleted");
      router.refresh();
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-semibold text-text">{title}</h1>
        <button
          onClick={openCreate}
          className="bg-mauve text-crust text-sm font-medium px-4 py-2 rounded-lg hover:bg-mauve/90 transition-colors"
        >
          {addLabel}
        </button>
      </div>

      <DataTable
        columns={columns}
        rows={rows}
        rowKey={rowKey}
        actions={(row) => {
          const pk = String(row[rowKey]);
          return (
            <div className="flex items-center gap-3 justify-end">
              <button
                onClick={() => openEdit(row)}
                className="text-xs text-blue hover:text-blue/80 transition-colors"
              >
                Edit
              </button>
              {confirmingId === pk ? (
                <>
                  <button
                    onClick={() => handleDelete(pk)}
                    className="text-xs text-red hover:text-red/80 transition-colors font-medium"
                  >
                    Confirm
                  </button>
                  <button
                    onClick={() => setConfirmingId(null)}
                    className="text-xs text-overlay0 hover:text-text transition-colors"
                  >
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  onClick={() => setConfirmingId(pk)}
                  className="text-xs text-red hover:text-red/80 transition-colors"
                >
                  Delete
                </button>
              )}
            </div>
          );
        }}
      />

      <Drawer
        open={drawerOpen}
        onClose={closeDrawer}
        title={drawerMode === "create" ? `New ${title}` : `Edit ${title}`}
      >
        {renderForm(selectedRow, onDone)}
      </Drawer>
    </div>
  );
}
