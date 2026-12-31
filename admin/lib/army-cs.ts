import type { UnitCounts, UnitType } from "@/lib/units";

export type ReputationTier = "honorable" | "respected" | "neutral" | "dishonorable" | "pariah";

export function reputationTier(score: number): ReputationTier {
  if (score >= 80) return "honorable";
  if (score >= 30) return "respected";
  if (score >= -20) return "neutral";
  if (score >= -61) return "dishonorable";
  return "pariah";
}

export function calcArmyCS(
  units: UnitCounts,
  unitTypes: UnitType[],
  piety: number,
  terrain: string,
  reputationScore = 0
): number {
  const count = (key: string) => Number(units[key] ?? 0);
  const total = (types: UnitType[]) => types.reduce((sum, u) => sum + count(u.unit_key), 0);
  const levies = unitTypes.filter((u) => u.role === "levy");
  const fighters = unitTypes.filter((u) => u.role !== "siege");
  const elites = total(unitTypes.filter((u) => u.role === "elite"));
  const basic_units = total(levies);

  let units_cs = 0;
  for (const u of fighters) {
    units_cs += count(u.unit_key) * (u.terrain_strength[terrain] ?? u.strength);
    if (u.paired_with) units_cs += Math.min(count(u.unit_key), count(u.paired_with));
  }

  let bonus_rate: number;
  let elite_cap: number;
  if (piety >= 6) {
    bonus_rate = 2;
    elite_cap = 6;
  } else if (piety >= 5) {
    bonus_rate = 1;
    elite_cap = 5;
  } else {
    bonus_rate = 1;
    elite_cap = 3;
  }
  const elite_bonus = Math.min(Math.floor(basic_units / 3) * bonus_rate, elites * elite_cap);

  const tier = reputationTier(reputationScore);
  let rep_mod = 0;
  if (tier === "honorable" || tier === "respected") rep_mod = elites;
  else if (tier === "dishonorable" || tier === "pariah") rep_mod = -elites;
  if (tier === "honorable") {
    // Every levy except the default (first) one fights a quarter better.
    rep_mod += Math.round(total(levies.slice(1)) * 0.25);
  }

  return Math.round(units_cs + elite_bonus + rep_mod);
}

export function calcLeaderCS(warfare: number, title: string | null): number {
  let cs = 3;
  if (warfare >= 5) cs += 5;
  if ((title ?? "").trim() === "Hyobu Kyo") cs += 4;
  return cs;
}
