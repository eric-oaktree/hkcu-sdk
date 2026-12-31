import type { UnitType } from "@/lib/units";

/** An effect of a tech tree: tree -> level -> amount gained at that level. */
type TechEffect = Record<string, Record<string, number>>;

/**
 * What the admin site needs of the game pack. The bot writes it to pack_rules on startup
 * (admin_rules in bot/game/seed.py).
 */
export type PackRules = {
  /** The engine's words and the pack's words for them. */
  words: Record<string, string>;
  systems: Record<string, boolean>;
  /** Reputation tiers, best first. */
  tiers: { key: string; from: number; elite_strength: number; levy_strength: number }[];
  combat: {
    leader_strength: number;
    levies_per_support: number;
    elite_support_rate: number;
    elite_support_cap: number;
  };
  techs: { leader_strength: TechEffect; elite_support_rate: TechEffect; elite_support_cap: TechEffect };
  /** Title -> strength it adds to a leader. */
  officers: Record<string, number>;
};

export type StrengthRules = Pick<PackRules, "tiers" | "combat" | "techs" | "officers">;
export type { UnitType };

export function hasSystem(rules: PackRules | null, system: string): boolean {
  return rules?.systems[system] ?? true;
}

function matchCase(source: string, target: string): string {
  if (source.length > 1 && source === source.toUpperCase()) return target.toUpperCase();
  if (source[0] === source[0].toUpperCase()) return target[0].toUpperCase() + target.slice(1);
  return source === source.toLowerCase() ? target.toLowerCase() : target;
}

/** Swap the engine's words for the pack's, as the bot does (bot/game/vocab.py). */
export function translate(text: string, rules: PackRules | null): string {
  const lookup = new Map(Object.entries(rules?.words ?? {}).map(([k, v]) => [k.toLowerCase(), v]));
  if (lookup.size === 0) return text;
  const keys = [...lookup.keys()]
    .sort((a, b) => b.length - a.length)
    .map((k) => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("|");
  return text.replace(new RegExp(`(?<!\\w)(${keys})(s?)(?!\\w)`, "gi"), (_, word: string, plural: string) =>
    matchCase(word, lookup.get(word.toLowerCase())!) + plural
  );
}
