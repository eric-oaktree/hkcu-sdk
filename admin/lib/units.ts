import { z } from "zod";

/** A unit of the game pack. The bot copies units.yaml to unit_types on startup. */
export type UnitType = {
  unit_key: string;
  name: string;
  role: "levy" | "elite" | "siege";
  strength: number;
  terrain_strength: Record<string, number>;
  paired_with: string;
};

export type UnitCounts = Record<string, number>;

// Unit counts come from forms as "unit:<unit key>" fields.
const UnitCountsSchema = z.record(z.string().regex(/^[a-z][a-z0-9_]*$/), z.coerce.number().int());

export function parseUnits(data: FormData) {
  return UnitCountsSchema.safeParse(
    Object.fromEntries(
      [...data.entries()].filter(([k]) => k.startsWith("unit:")).map(([k, v]) => [k.slice(5), v])
    )
  );
}
