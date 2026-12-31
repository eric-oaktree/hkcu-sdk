import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("@/lib/session", () => ({ requireRole: vi.fn() }));
vi.mock("@/lib/db", () => ({ default: vi.fn() }));
vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

import { calcArmyCS, calcLeaderCS } from "@/lib/army-cs";
import { listArmyCombatStrength } from "@/lib/actions/armies";
import { hasSystem, translate, type PackRules } from "@/lib/pack";
import type { UnitType } from "@/lib/units";
import getDb from "@/lib/db";

const unit = (unit_key: string, role: UnitType["role"], strength: number, more: Partial<UnitType> = {}): UnitType => ({
  unit_key, name: unit_key, role, strength, terrain_strength: {}, paired_with: "", ...more,
});
const unitTypes = [
  unit("spear_levies", "levy", 1),
  unit("sword_levies", "levy", 1),
  unit("archer_levies", "levy", 1, { paired_with: "sword_levies" }),
  unit("cavalry", "levy", 1, { terrain_strength: { Plains: 2 } }),
  unit("firearm_levies", "levy", 2),
  unit("samurai", "elite", 2),
  unit("siege_weapons", "siege", 0),
];
// What the bot writes for tests/packs/reference.
const rules: PackRules = {
  words: { Mon: "Silver", Shogun: "High King", clan: "hold" },
  systems: { guns: false, supreme: true },
  tiers: [
    { key: "honorable", from: 80, elite_strength: 1, levy_strength: 0.25 },
    { key: "respected", from: 30, elite_strength: 1, levy_strength: 0 },
    { key: "neutral", from: -20, elite_strength: 0, levy_strength: 0 },
    { key: "dishonorable", from: -61, elite_strength: -1, levy_strength: 0 },
    { key: "pariah", from: -100, elite_strength: -1, levy_strength: 0 },
  ],
  combat: { leader_strength: 3, levies_per_support: 3, elite_support_rate: 1, elite_support_cap: 3 },
  techs: {
    leader_strength: { warfare: { "5": 5 } },
    elite_support_rate: { piety: { "6": 1 } },
    elite_support_cap: { piety: { "5": 2, "6": 1 } },
  },
  officers: { "Hyobu Kyo": 4 },
};
const cs = (units: Record<string, number>, piety = 0, terrain = "", rep = 0) =>
  calcArmyCS(units, unitTypes, rules, { piety }, terrain, rep);

describe("calcArmyCS", () => {
  it("returns 0 for empty army", () => {
    expect(cs({})).toBe(0);
  });

  it("counts spear 1-for-1", () => {
    expect(cs({ spear_levies: 5 }, 0, "")).toBe(5);
  });

  it("adds archer_bonus = min(archer, sword)", () => {
    // sword=3, archer=2 → archer_bonus=2; total = 3+2+2=7
    expect(cs({ sword_levies: 3, archer_levies: 2 }, 0, "")).toBe(7);
  });

  it("doubles firearm and samurai", () => {
    // firearm=3 → 6; samurai=2 → 4; basic_units=3 → sam_bonus=min(1,6)=1; total=11
    expect(cs({ firearm_levies: 3, samurai: 2 }, 0, "")).toBe(11);
  });

  it("applies samurai bonus capped by basic_units and piety", () => {
    // basic_units=9 (spear), sam_cap=3 (piety<5), samurai=2
    // sam_bonus = min(floor(9/3), 2*3) = min(3,6) = 3
    // unit_cs = 9 + 0 + 0 + 0 + 4 + 3 = 16
    expect(cs({ spear_levies: 9, samurai: 2 }, 0, "")).toBe(16);
  });

  it("uses sam_cap=5 when piety>=5", () => {
    // basic_units=9, sam_cap=5, samurai=2
    // sam_bonus = min(3, 10) = 3 (still capped by basic_units//3)
    expect(cs({ spear_levies: 9, samurai: 2 }, 5, "")).toBe(16);
  });

  it("cavalry counts 1x on non-plains", () => {
    expect(cs({ cavalry: 4 }, 0, "")).toBe(4);
  });

  it("cavalry counts 2x on plains", () => {
    expect(cs({ cavalry: 4 }, 0, "Plains")).toBe(8);
  });
});

describe("calcArmyCS with a pack's own units", () => {
  const own = [
    unit("militia", "levy", 1),
    unit("raiders", "levy", 2),
    unit("guard", "elite", 3),
    unit("champions", "elite", 5),
    unit("rams", "siege", 0),
    unit("towers", "siege", 0),
  ];

  it("adds up every elite and ignores siege units", () => {
    // 6*1 + 3 + 5, support min(6/3, 2*3) = 2
    expect(calcArmyCS({ militia: 6, guard: 1, champions: 1, rams: 4, towers: 2 }, own, rules, {}, "")).toBe(16);
  });

  it("gives the honorable levy bonus to all but the first levy", () => {
    // 4*1 + 4*2, support 0 without elites, +25% of 4
    expect(calcArmyCS({ militia: 4, raiders: 4 }, own, rules, {}, "", 90)).toBe(13);
  });
});

describe("a pack's own rules", () => {
  it("takes support, tiers and techs from the pack", () => {
    const own: PackRules = {
      ...rules,
      combat: { leader_strength: 1, levies_per_support: 2, elite_support_rate: 3, elite_support_cap: 10 },
      tiers: [{ key: "neutral", from: -100, elite_strength: 0, levy_strength: 0 }],
      techs: { ...rules.techs, leader_strength: { runes: { "1": 2, "3": 4 } } },
      officers: { Marshal: 5 },
    };
    // 6 levies + 2 elites at 2, support min(6/2*3, 2*10) = 9; reputation doesn't count
    expect(calcArmyCS({ spear_levies: 6, samurai: 2 }, unitTypes, own, {}, "", 100)).toBe(19);
    expect(calcLeaderCS(own, { runes: 3 }, "Marshal")).toBe(12);
  });

  it("rounds halves to even, like the bot", () => {
    // 2 * 0.25 = 0.5 -> 0; 6 * 0.25 = 1.5 -> 2
    expect(cs({ sword_levies: 2 }, 0, "", 90)).toBe(2);
    expect(cs({ sword_levies: 6 }, 0, "", 90)).toBe(8);
  });
});

describe("wording", () => {
  it("swaps the engine's words, keeping case and plurals", () => {
    expect(translate("Clans", rules)).toBe("Holds");
    expect(translate("Treasury (Mon)", rules)).toBe("Treasury (Silver)");
    expect(translate("3 mon", rules)).toBe("3 silver");
    expect(translate("Monday", rules)).toBe("Monday");
  });

  it("keeps the engine's words and systems until the bot has run", () => {
    expect(translate("Clans", null)).toBe("Clans");
    expect(hasSystem(null, "guns")).toBe(true);
    expect(hasSystem(rules, "guns")).toBe(false);
  });
});

describe("calcLeaderCS", () => {
  it("returns 3 as base", () => {
    expect(calcLeaderCS(rules, {}, null)).toBe(3);
  });

  it("adds 5 when warfare>=5", () => {
    expect(calcLeaderCS(rules, { warfare: 5 }, null)).toBe(8);
  });

  it("adds 4 for Hyobu Kyo title", () => {
    expect(calcLeaderCS(rules, {}, "Hyobu Kyo")).toBe(7);
  });

  it("adds both bonuses together", () => {
    expect(calcLeaderCS(rules, { warfare: 5 }, "Hyobu Kyo")).toBe(12);
  });

  it("trims whitespace from title", () => {
    expect(calcLeaderCS(rules, {}, "  Hyobu Kyo  ")).toBe(7);
  });
});

describe("listArmyCombatStrength", () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it("uses the terrain the army stands on", async () => {
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValueOnce([{ rules }]).mockResolvedValue([
      { army_name: "Riders", clan: "oda", location: "Owari", terrain: "Plains", units: { cavalry: 4 } },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const rows = await listArmyCombatStrength();
    expect(rows[0].terrain).toBe("Plains");
    expect(rows[0].total_cs).toBe(8);
  });

  it("lists nothing until the bot has written the rules", async () => {
    vi.mocked(getDb).mockReturnValue(vi.fn().mockResolvedValue([]) as any);
    expect(await listArmyCombatStrength()).toEqual([]);
  });

  it("computes total_cs = unit_cs + leader_cs for an army with an active leader", async () => {
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValueOnce([{ rules }]).mockResolvedValue([
      {
        army_name: "Oda Main",
        clan: "oda",
        location: "Owari",
        units: { spear_levies: 6 },
        leader_name: "Nobunaga",
        leader_title: null,
        leader_status: "active",
        terrain: "Plains",
        tech_levels: { warfare: 0 },
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const rows = await listArmyCombatStrength();
    expect(rows).toHaveLength(1);
    // unit_cs: spear=6, no bonuses → 6
    expect(rows[0].unit_cs).toBe(6);
    // leader_cs: base 3
    expect(rows[0].leader_cs).toBe(3);
    expect(rows[0].total_cs).toBe(9);
  });

  it("sets leader_cs=0 and leader_name=null for dead leader", async () => {
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValueOnce([{ rules }]).mockResolvedValue([
      {
        army_name: "Ghost Army",
        clan: "oda",
        location: "Owari",
        units: { spear_levies: 3 },
        leader_name: "Dead Guy",
        leader_title: null,
        leader_status: "dead",
        terrain: "Plains",
        tech_levels: { warfare: 0 },
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const rows = await listArmyCombatStrength();
    expect(rows[0].leader_cs).toBe(0);
    expect(rows[0].leader_name).toBeNull();
    expect(rows[0].total_cs).toBe(3);
  });

  it("sets leader_cs=0 when no leader assigned", async () => {
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValueOnce([{ rules }]).mockResolvedValue([
      {
        army_name: "Leaderless",
        clan: "oda",
        location: "Owari",
        units: { spear_levies: 2 },
        leader_name: null,
        leader_title: null,
        leader_status: null,
        terrain: "Plains",
        tech_levels: { warfare: 3 },
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const rows = await listArmyCombatStrength();
    expect(rows[0].leader_cs).toBe(0);
    expect(rows[0].total_cs).toBe(2);
  });
});
