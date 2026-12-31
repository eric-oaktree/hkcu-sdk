"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createProvince, updateProvince, deleteProvince } from "@/lib/actions/provinces";
import { useToast } from "@/components/ui/Toast";
import { T } from "@/components/ui/Pack";

type Province = {
  province_name: string;
  province_owner: string;
  province_terrain: string;
  rgo_type: string;
  province_type: string;
  coastal: boolean;
  unit_produced_type: string;
  tax_stockpile_current: number;
  mon_bonus: number;
  tax_regen_per_turn: number;
  tax_stockpile_cap: number;
  manpower_stockpile_current: number;
  levy_bonus: number;
  manpower_regen_per_turn: number;
  manpower_stockpile_cap: number;
  building_cost_reduction: number;
  building_slot_1: string;
  building_slot_2: string;
  building_slot_3: string;
  building_slot_4: string;
  building_slot_5: string;
  controlled_by: string;
  fortress_no_retreat: boolean;
};

const columns: Column<Province>[] = [
  { key: "province_name", label: "Province", sortable: true },
  { key: "province_owner", label: "Owner", sortable: true },
  { key: "controlled_by", label: "Controlled By", sortable: true },
  { key: "province_terrain", label: "Terrain", sortable: true },
  { key: "coastal", label: "Coastal", render: (r) => r.coastal ? <span className="text-blue text-xs">Yes</span> : <span className="text-subtext0 text-xs">—</span> },
  { key: "tax_stockpile_current", label: "Tax", sortable: true },
  { key: "fortress_no_retreat", label: "No Fortress Retreat", render: (r) => r.fortress_no_retreat ? <span className="text-peach text-xs font-medium">Blocked</span> : <span className="text-subtext0 text-xs">—</span> },
];

function ProvinceForm({ row, onDone }: { row: Province | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateProvince(row.province_name, fd) : await createProvince(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Province updated" : "Province created");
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
        <div><label className={l}>Owner</label><input name="province_owner" defaultValue={row?.province_owner ?? ""} className={f} /></div>
        <div><label className={l}>Controlled By</label><input name="controlled_by" defaultValue={row?.controlled_by ?? ""} className={f} /></div>
        <div><label className={l}>Terrain</label><input name="province_terrain" defaultValue={row?.province_terrain ?? ""} className={f} /></div>
        <div><label className={l}>Province Type</label><input name="province_type" defaultValue={row?.province_type ?? ""} className={f} /></div>
        <div><label className={l}>RGO Type</label><input name="rgo_type" defaultValue={row?.rgo_type ?? ""} className={f} /></div>
        <div><label className={l}>Unit Produced</label><input name="unit_produced_type" defaultValue={row?.unit_produced_type ?? ""} className={f} /></div>
      </div>
      <label className="flex items-center gap-2 text-sm text-text">
        <input name="coastal" type="checkbox" defaultChecked={row?.coastal ?? false} className="h-4 w-4 accent-mauve" />
        Coastal
      </label>
      <label className="flex items-center gap-2 text-sm text-text">
        <input name="fortress_no_retreat" type="checkbox" defaultChecked={row?.fortress_no_retreat ?? false} className="h-4 w-4 accent-peach" />
        No Fortress Retreat
      </label>
      <p className="text-xs font-medium text-overlay0 uppercase tracking-wider pt-2">Tax</p>
      <div className="grid grid-cols-3 gap-3">
        <div><label className={l}>Current</label><input name="tax_stockpile_current" type="number" defaultValue={n(row?.tax_stockpile_current)} className={f} /></div>
        <div><label className={l}>Cap</label><input name="tax_stockpile_cap" type="number" defaultValue={n(row?.tax_stockpile_cap)} className={f} /></div>
        <div><label className={l}>Regen/Turn</label><input name="tax_regen_per_turn" type="number" defaultValue={n(row?.tax_regen_per_turn)} className={f} /></div>
        <div><label className={l}><T>Mon Bonus</T></label><input name="mon_bonus" type="number" defaultValue={n(row?.mon_bonus)} className={f} /></div>
      </div>
      <p className="text-xs font-medium text-overlay0 uppercase tracking-wider pt-2">Manpower</p>
      <div className="grid grid-cols-3 gap-3">
        <div><label className={l}>Current</label><input name="manpower_stockpile_current" type="number" defaultValue={n(row?.manpower_stockpile_current)} className={f} /></div>
        <div><label className={l}>Cap</label><input name="manpower_stockpile_cap" type="number" defaultValue={n(row?.manpower_stockpile_cap)} className={f} /></div>
        <div><label className={l}>Regen/Turn</label><input name="manpower_regen_per_turn" type="number" defaultValue={n(row?.manpower_regen_per_turn)} className={f} /></div>
        <div><label className={l}><T>Levy Bonus</T></label><input name="levy_bonus" type="number" defaultValue={n(row?.levy_bonus)} className={f} /></div>
      </div>
      <div><label className={l}>Building Cost Reduction</label><input name="building_cost_reduction" type="number" defaultValue={n(row?.building_cost_reduction)} className={f} /></div>
      <p className="text-xs font-medium text-overlay0 uppercase tracking-wider pt-2">Building Slots</p>
      <div className="grid grid-cols-1 gap-2">
        {([1,2,3,4,5] as const).map(i => (
          <div key={i}>
            <label className={l}>Slot {i}</label>
            <input name={`building_slot_${i}`} defaultValue={(row as any)?.[`building_slot_${i}`] ?? ""} className={f} />
          </div>
        ))}
      </div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update Province" : "Create Province"}
      </button>
    </form>
  );
}

export default function ProvincesClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Provinces"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="province_name"
      renderForm={(row, onDone) => <ProvinceForm row={row as Province | null} onDone={onDone} />}
      onDelete={deleteProvince}
    />
  );
}
