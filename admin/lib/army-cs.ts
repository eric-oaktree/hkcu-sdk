import type { StrengthRules } from "@/lib/pack";
import type { UnitCounts, UnitType } from "@/lib/units";

export type TechLevels = Record<string, number>;

// The same sums as _calculate_army_cs and _calc_leader_cs in bot/cogs/_resolvers_battles.py.

export function reputationTier(score: number, tiers: StrengthRules["tiers"]) {
  return tiers.find((t) => score >= t.from) ?? tiers[tiers.length - 1];
}

/** Total of a tech effect at a faction's levels. */
function tech(rules: StrengthRules, effect: keyof StrengthRules["techs"], levels: TechLevels): number {
  let total = 0;
  for (const [tree, gains] of Object.entries(rules.techs[effect])) {
    for (const [level, amount] of Object.entries(gains)) {
      if (Number(levels[tree] ?? 0) >= Number(level)) total += amount;
    }
  }
  return total;
}

/** Python's round(): halves go to the even number. */
function round(value: number): number {
  const floor = Math.floor(value);
  if (value - floor !== 0.5) return Math.round(value);
  return floor % 2 === 0 ? floor : floor + 1;
}

export function calcArmyCS(
  units: UnitCounts,
  unitTypes: UnitType[],
  rules: StrengthRules,
  levels: TechLevels,
  terrain: string,
  reputationScore = 0
): number {
  const count = (key: string) => Number(units[key] ?? 0);
  const total = (types: UnitType[]) => types.reduce((sum, u) => sum + count(u.unit_key), 0);
  const levies = unitTypes.filter((u) => u.role === "levy");
  const fighters = unitTypes.filter((u) => u.role !== "siege");
  const elites = total(unitTypes.filter((u) => u.role === "elite"));

  let strength = 0;
  for (const u of fighters) {
    strength += count(u.unit_key) * (u.terrain_strength[terrain] ?? u.strength);
    if (u.paired_with) strength += Math.min(count(u.unit_key), count(u.paired_with));
  }

  const rate = rules.combat.elite_support_rate + tech(rules, "elite_support_rate", levels);
  const cap = rules.combat.elite_support_cap + tech(rules, "elite_support_cap", levels);
  const groups = Math.floor(total(levies) / rules.combat.levies_per_support);
  const support = Math.min(groups * rate, elites * cap);

  const tier = reputationTier(reputationScore, rules.tiers);
  // The levy bonus leaves out the default (first) levy.
  const reputation =
    elites * tier.elite_strength + round(total(levies.slice(1)) * tier.levy_strength);

  return round(strength + support + reputation);
}

export function calcLeaderCS(rules: StrengthRules, levels: TechLevels, title: string | null): number {
  return (
    rules.combat.leader_strength +
    tech(rules, "leader_strength", levels) +
    (rules.officers[(title ?? "").trim()] ?? 0)
  );
}
