"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import DataTable, { type Column } from "@/components/ui/DataTable";
import { createArmy, updateArmy, deleteArmy, type ArmyStrengthRow } from "@/lib/actions/armies";
import { useToast } from "@/components/ui/Toast";

type Army = {
  army_name: string;
  location: string;
  leader_id: string | null;
  clan: string;
  spear_levies: number;
  sword_levies: number;
  archer_levies: number;
  cavalry: number;
  firearm_levies: number;
  samurai: number;
  siege_weapons: number;
  retreated: boolean;
};

const totalUnits = (r: Army) =>
  r.spear_levies + r.sword_levies + r.archer_levies + r.cavalry + r.firearm_levies + r.samurai;

const armyColumns: Column<Army>[] = [
  { key: "army_name", label: "Army", sortable: true },
  { key: "clan", label: "Clan", sortable: true },
  { key: "location", label: "Location", sortable: true },
  { key: "leader_id", label: "Leader ID", render: (r) => <span className="text-subtext0 text-xs">{r.leader_id ?? "—"}</span> },
  { key: "spear_levies", label: "Total Units", render: (r) => <span>{totalUnits(r)}</span>, sortable: false },
  { key: "retreated", label: "Retreated", render: (r) => r.retreated ? <span className="text-peach text-xs">Yes</span> : <span className="text-subtext0 text-xs">—</span> },
];

const strengthColumns: Column<ArmyStrengthRow>[] = [
  { key: "army_name", label: "Army", sortable: true },
  { key: "clan", label: "Clan", sortable: true },
  { key: "location", label: "Location", sortable: true },
  { key: "spear_levies", label: "Spear", sortable: true },
  { key: "sword_levies", label: "Sword", sortable: true },
  { key: "archer_levies", label: "Archer", sortable: true },
  { key: "cavalry", label: "Cavalry", sortable: true },
  { key: "firearm_levies", label: "Firearm", sortable: true },
  { key: "samurai", label: "Samurai", sortable: true },
  { key: "unit_cs", label: "Unit CS", sortable: true },
  { key: "unit_cs_plains", label: "Unit CS (Plains)", sortable: true },
  {
    key: "leader_cs",
    label: "Leader CS",
    sortable: true,
    render: (r) => (
      r.leader_cs > 0
        ? <span>{r.leader_cs} <span className="text-subtext0 text-xs">({r.leader_name})</span></span>
        : <span className="text-subtext0">—</span>
    ),
  },
  { key: "total_cs", label: "Total CS (non-plains)", sortable: true },
];

function ArmyForm({ row, onDone }: { row: Army | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateArmy(row.army_name, fd) : await createArmy(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Army updated" : "Army created");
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
          <label className={l}>Army Name *</label>
          <input name="army_name" className={f} required />
        </div>
      )}
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className={l}>Clan</label>
          <input name="clan" defaultValue={row?.clan ?? ""} className={f} />
        </div>
        <div>
          <label className={l}>Location</label>
          <input name="location" defaultValue={row?.location ?? ""} className={f} />
        </div>
      </div>
      <div>
        <label className={l}>Leader Discord ID</label>
        <input name="leader_id" defaultValue={row?.leader_id ?? ""} className={f} placeholder="leave blank for none" />
      </div>
      <div className="grid grid-cols-3 gap-3">
        <div><label className={l}>Spear</label><input name="spear_levies" type="number" defaultValue={n(row?.spear_levies)} className={f} /></div>
        <div><label className={l}>Sword</label><input name="sword_levies" type="number" defaultValue={n(row?.sword_levies)} className={f} /></div>
        <div><label className={l}>Archer</label><input name="archer_levies" type="number" defaultValue={n(row?.archer_levies)} className={f} /></div>
        <div><label className={l}>Cavalry</label><input name="cavalry" type="number" defaultValue={n(row?.cavalry)} className={f} /></div>
        <div><label className={l}>Firearm</label><input name="firearm_levies" type="number" defaultValue={n(row?.firearm_levies)} className={f} /></div>
        <div><label className={l}>Samurai</label><input name="samurai" type="number" defaultValue={n(row?.samurai)} className={f} /></div>
      </div>
      <div>
        <label className={l}>Siege Weapons</label>
        <input name="siege_weapons" type="number" defaultValue={n(row?.siege_weapons)} className={f} />
      </div>
      <label className="flex items-center gap-2 text-sm text-text">
        <input name="retreated" type="checkbox" defaultChecked={row?.retreated ?? false} className="h-4 w-4 accent-mauve" />
        Retreated
      </label>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update Army" : "Create Army"}
      </button>
    </form>
  );
}

export default function ArmiesClient({
  rows,
  strengthRows,
}: {
  rows: Record<string, unknown>[];
  strengthRows: ArmyStrengthRow[];
}) {
  const [activeTab, setActiveTab] = useState<"armies" | "strength">("armies");

  const tabClass = (tab: "armies" | "strength") =>
    `px-4 py-2 text-sm font-medium rounded-t-lg transition-colors ${
      activeTab === tab
        ? "bg-surface0 text-text border border-b-0 border-surface1"
        : "text-subtext0 hover:text-text"
    }`;

  return (
    <div>
      <div className="flex gap-1 mb-0 border-b border-surface1">
        <button className={tabClass("armies")} onClick={() => setActiveTab("armies")}>
          Armies
        </button>
        <button className={tabClass("strength")} onClick={() => setActiveTab("strength")}>
          Combat Strength
        </button>
      </div>
      <div className="pt-6">
        {activeTab === "armies" ? (
          <CrudClient
            title="Armies"
            columns={armyColumns as Column<Record<string, unknown>>[]}
            rows={rows}
            rowKey="army_name"
            renderForm={(row, onDone) => <ArmyForm row={row as Army | null} onDone={onDone} />}
            onDelete={deleteArmy}
          />
        ) : (
          <div>
            <h1 className="text-2xl font-semibold text-text mb-6">Combat Strength</h1>
            <DataTable
              columns={strengthColumns as Column<Record<string, unknown>>[]}
              rows={strengthRows as unknown as Record<string, unknown>[]}
              rowKey="army_name"
            />
          </div>
        )}
      </div>
    </div>
  );
}
