"use server";
import getDb from "@/lib/db";
import { requireRole } from "@/lib/session";
import { z } from "zod";
import { revalidatePath } from "next/cache";

const ProvinceSchema = z.object({
  province_name: z.string().min(1),
  province_owner: z.string().default(""),
  province_terrain: z.string().default(""),
  rgo_type: z.string().default(""),
  province_type: z.string().default(""),
  coastal: z.boolean().default(false),
  unit_produced_type: z.string().default(""),
  tax_stockpile_current: z.coerce.number().int().default(0),
  mon_bonus: z.coerce.number().int().default(0),
  tax_regen_per_turn: z.coerce.number().int().default(0),
  tax_stockpile_cap: z.coerce.number().int().default(0),
  manpower_stockpile_current: z.coerce.number().int().default(0),
  levy_bonus: z.coerce.number().int().default(0),
  manpower_regen_per_turn: z.coerce.number().int().default(0),
  manpower_stockpile_cap: z.coerce.number().int().default(0),
  building_cost_reduction: z.coerce.number().int().default(0),
  building_slot_1: z.string().default(""),
  building_slot_2: z.string().default(""),
  building_slot_3: z.string().default(""),
  building_slot_4: z.string().default(""),
  building_slot_5: z.string().default(""),
  controlled_by: z.string().default(""),
  fortress_no_retreat: z.boolean().default(false),
});

const UpdateProvinceSchema = ProvinceSchema.omit({ province_name: true });

export async function listProvinces() {
  await requireRole("protected");
  const sql = getDb();
  const rows = await sql`SELECT * FROM provinces ORDER BY province_name`;
  return rows as unknown as Record<string, unknown>[];
}

export async function createProvince(data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = ProvinceSchema.safeParse({ ...raw, coastal: raw.coastal === "on", fortress_no_retreat: raw.fortress_no_retreat === "on" });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      INSERT INTO provinces (province_name, province_owner, province_terrain, rgo_type, province_type, coastal, unit_produced_type, tax_stockpile_current, mon_bonus, tax_regen_per_turn, tax_stockpile_cap, manpower_stockpile_current, levy_bonus, manpower_regen_per_turn, manpower_stockpile_cap, building_cost_reduction, building_slot_1, building_slot_2, building_slot_3, building_slot_4, building_slot_5, controlled_by, fortress_no_retreat)
      VALUES (${d.province_name}, ${d.province_owner}, ${d.province_terrain}, ${d.rgo_type}, ${d.province_type}, ${d.coastal}, ${d.unit_produced_type}, ${d.tax_stockpile_current}, ${d.mon_bonus}, ${d.tax_regen_per_turn}, ${d.tax_stockpile_cap}, ${d.manpower_stockpile_current}, ${d.levy_bonus}, ${d.manpower_regen_per_turn}, ${d.manpower_stockpile_cap}, ${d.building_cost_reduction}, ${d.building_slot_1}, ${d.building_slot_2}, ${d.building_slot_3}, ${d.building_slot_4}, ${d.building_slot_5}, ${d.controlled_by}, ${d.fortress_no_retreat})
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Insert failed" };
  }
  revalidatePath("/provinces");
}

export async function updateProvince(pk: string, data: FormData) {
  await requireRole("protected");
  const raw = Object.fromEntries(data);
  const parsed = UpdateProvinceSchema.safeParse({ ...raw, coastal: raw.coastal === "on", fortress_no_retreat: raw.fortress_no_retreat === "on" });
  if (!parsed.success) return { error: parsed.error.issues[0].message };
  const sql = getDb();
  const d = parsed.data;
  try {
    await sql`
      UPDATE provinces SET
        province_owner = ${d.province_owner},
        province_terrain = ${d.province_terrain},
        rgo_type = ${d.rgo_type},
        province_type = ${d.province_type},
        coastal = ${d.coastal},
        unit_produced_type = ${d.unit_produced_type},
        tax_stockpile_current = ${d.tax_stockpile_current},
        mon_bonus = ${d.mon_bonus},
        tax_regen_per_turn = ${d.tax_regen_per_turn},
        tax_stockpile_cap = ${d.tax_stockpile_cap},
        manpower_stockpile_current = ${d.manpower_stockpile_current},
        levy_bonus = ${d.levy_bonus},
        manpower_regen_per_turn = ${d.manpower_regen_per_turn},
        manpower_stockpile_cap = ${d.manpower_stockpile_cap},
        building_cost_reduction = ${d.building_cost_reduction},
        building_slot_1 = ${d.building_slot_1},
        building_slot_2 = ${d.building_slot_2},
        building_slot_3 = ${d.building_slot_3},
        building_slot_4 = ${d.building_slot_4},
        building_slot_5 = ${d.building_slot_5},
        controlled_by = ${d.controlled_by},
        fortress_no_retreat = ${d.fortress_no_retreat}
      WHERE province_name = ${pk}
    `;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Update failed" };
  }
  revalidatePath("/provinces");
}

export async function deleteProvince(pk: string) {
  await requireRole("protected");
  const sql = getDb();
  try {
    await sql`DELETE FROM provinces WHERE province_name = ${pk}`;
  } catch (e: unknown) {
    return { error: (e instanceof Error ? e.message : null) ?? "Delete failed" };
  }
  revalidatePath("/provinces");
}
