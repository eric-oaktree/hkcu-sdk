import type { UnitCounts, UnitType } from "@/lib/units";

/** One number field per unit of the pack, read back with parseUnits(). */
export default function UnitInputs({ unitTypes, counts }: { unitTypes: UnitType[]; counts?: UnitCounts }) {
  return (
    <div className="grid grid-cols-3 gap-3">
      {unitTypes.map((u) => (
        <div key={u.unit_key}>
          <label className="block text-xs font-medium text-overlay0 mb-1">{u.name}</label>
          <input
            name={`unit:${u.unit_key}`}
            type="number"
            defaultValue={counts?.[u.unit_key] ?? 0}
            className="w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve"
          />
        </div>
      ))}
    </div>
  );
}
