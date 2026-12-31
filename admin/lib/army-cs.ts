export type ArmyUnits = {
  spear_levies: number;
  sword_levies: number;
  archer_levies: number;
  cavalry: number;
  firearm_levies: number;
  samurai: number;
};

export type ReputationTier = "honorable" | "respected" | "neutral" | "dishonorable" | "pariah";

export function reputationTier(score: number): ReputationTier {
  if (score >= 80) return "honorable";
  if (score >= 30) return "respected";
  if (score >= -20) return "neutral";
  if (score >= -61) return "dishonorable";
  return "pariah";
}

export function calcArmyCS(army: ArmyUnits, piety: number, plains: boolean, reputationScore = 0): number {
  const { spear_levies: spear, sword_levies: sword, archer_levies: archer, cavalry, firearm_levies: firearm, samurai } = army;
  const archer_bonus = Math.min(archer, sword);
  const basic_units = spear + sword + archer + cavalry + firearm;

  let bonus_rate: number;
  let sam_cap: number;
  if (piety >= 6) {
    bonus_rate = 2;
    sam_cap = 6;
  } else if (piety >= 5) {
    bonus_rate = 1;
    sam_cap = 5;
  } else {
    bonus_rate = 1;
    sam_cap = 3;
  }
  const sam_bonus = Math.min(Math.floor(basic_units / 3) * bonus_rate, samurai * sam_cap);

  const tier = reputationTier(reputationScore);
  let rep_samurai_mod = 0;
  let rep_levy_mod = 0;
  if (tier === "honorable") {
    rep_samurai_mod = samurai;
    rep_levy_mod = Math.round((sword + archer + firearm + cavalry) * 0.25);
  } else if (tier === "respected") {
    rep_samurai_mod = samurai;
  } else if (tier === "dishonorable" || tier === "pariah") {
    rep_samurai_mod = -samurai;
  }

  const cavalry_cs = plains ? cavalry * 2 : cavalry;
  return (
    spear +
    sword +
    archer_bonus +
    archer +
    cavalry_cs +
    firearm * 2 +
    samurai * 2 +
    sam_bonus +
    rep_samurai_mod +
    rep_levy_mod
  );
}

export function calcLeaderCS(warfare: number, title: string | null): number {
  let cs = 3;
  if (warfare >= 5) cs += 5;
  if ((title ?? "").trim() === "Hyobu Kyo") cs += 4;
  return cs;
}
