import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("@/lib/db", () => ({ default: vi.fn() }));
vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

import { calcArmyCS, calcLeaderCS } from "@/lib/army-cs";
import { listArmyCombatStrength } from "@/lib/actions/armies";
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
const cs = (units: Record<string, number>, piety = 0, terrain = "", rep = 0) =>
  calcArmyCS(units, unitTypes, piety, terrain, rep);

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
    expect(calcArmyCS({ militia: 6, guard: 1, champions: 1, rams: 4, towers: 2 }, own, 0, "")).toBe(16);
  });

  it("gives the honorable levy bonus to all but the first levy", () => {
    // 4*1 + 4*2, support 0 without elites, +25% of 4
    expect(calcArmyCS({ militia: 4, raiders: 4 }, own, 0, "", 90)).toBe(13);
  });
});

describe("calcLeaderCS", () => {
  it("returns 3 as base", () => {
    expect(calcLeaderCS(0, null)).toBe(3);
  });

  it("adds 5 when warfare>=5", () => {
    expect(calcLeaderCS(5, null)).toBe(8);
  });

  it("adds 4 for Hyobu Kyo title", () => {
    expect(calcLeaderCS(0, "Hyobu Kyo")).toBe(7);
  });

  it("adds both bonuses together", () => {
    expect(calcLeaderCS(5, "Hyobu Kyo")).toBe(12);
  });

  it("trims whitespace from title", () => {
    expect(calcLeaderCS(0, "  Hyobu Kyo  ")).toBe(7);
  });
});

describe("listArmyCombatStrength", () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it("computes total_cs = unit_cs + leader_cs for an army with an active leader", async () => {
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValue([
      {
        army_name: "Oda Main",
        clan: "oda",
        location: "Owari",
        units: { spear_levies: 6 },
        leader_name: "Nobunaga",
        leader_title: null,
        leader_status: "active",
        clan_warfare: 0,
        clan_piety: 0,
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
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValue([
      {
        army_name: "Ghost Army",
        clan: "oda",
        location: "Owari",
        units: { spear_levies: 3 },
        leader_name: "Dead Guy",
        leader_title: null,
        leader_status: "dead",
        clan_warfare: 0,
        clan_piety: 0,
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const rows = await listArmyCombatStrength();
    expect(rows[0].leader_cs).toBe(0);
    expect(rows[0].leader_name).toBeNull();
    expect(rows[0].total_cs).toBe(3);
  });

  it("sets leader_cs=0 when no leader assigned", async () => {
    const mockSql = vi.fn().mockResolvedValueOnce(unitTypes).mockResolvedValue([
      {
        army_name: "Leaderless",
        clan: "oda",
        location: "Owari",
        units: { spear_levies: 2 },
        leader_name: null,
        leader_title: null,
        leader_status: null,
        clan_warfare: 3,
        clan_piety: 0,
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const rows = await listArmyCombatStrength();
    expect(rows[0].leader_cs).toBe(0);
    expect(rows[0].total_cs).toBe(2);
  });
});
