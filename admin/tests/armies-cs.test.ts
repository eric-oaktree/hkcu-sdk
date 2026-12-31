import { describe, it, expect, vi, beforeEach } from "vitest";

vi.mock("@/lib/db", () => ({ default: vi.fn() }));
vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));

import { calcArmyCS, calcLeaderCS } from "@/lib/army-cs";
import { listArmyCombatStrength } from "@/lib/actions/armies";
import getDb from "@/lib/db";

const baseArmy = {
  spear_levies: 0,
  sword_levies: 0,
  archer_levies: 0,
  cavalry: 0,
  firearm_levies: 0,
  samurai: 0,
};

describe("calcArmyCS", () => {
  it("returns 0 for empty army", () => {
    expect(calcArmyCS(baseArmy, 0, false)).toBe(0);
  });

  it("counts spear 1-for-1", () => {
    expect(calcArmyCS({ ...baseArmy, spear_levies: 5 }, 0, false)).toBe(5);
  });

  it("adds archer_bonus = min(archer, sword)", () => {
    // sword=3, archer=2 → archer_bonus=2; total = 3+2+2=7
    expect(calcArmyCS({ ...baseArmy, sword_levies: 3, archer_levies: 2 }, 0, false)).toBe(7);
  });

  it("doubles firearm and samurai", () => {
    // firearm=3 → 6; samurai=2 → 4; basic_units=3 → sam_bonus=min(1,6)=1; total=11
    expect(calcArmyCS({ ...baseArmy, firearm_levies: 3, samurai: 2 }, 0, false)).toBe(11);
  });

  it("applies samurai bonus capped by basic_units and piety", () => {
    // basic_units=9 (spear), sam_cap=3 (piety<5), samurai=2
    // sam_bonus = min(floor(9/3), 2*3) = min(3,6) = 3
    // unit_cs = 9 + 0 + 0 + 0 + 4 + 3 = 16
    expect(calcArmyCS({ ...baseArmy, spear_levies: 9, samurai: 2 }, 0, false)).toBe(16);
  });

  it("uses sam_cap=5 when piety>=5", () => {
    // basic_units=9, sam_cap=5, samurai=2
    // sam_bonus = min(3, 10) = 3 (still capped by basic_units//3)
    expect(calcArmyCS({ ...baseArmy, spear_levies: 9, samurai: 2 }, 5, false)).toBe(16);
  });

  it("cavalry counts 1x on non-plains", () => {
    expect(calcArmyCS({ ...baseArmy, cavalry: 4 }, 0, false)).toBe(4);
  });

  it("cavalry counts 2x on plains", () => {
    expect(calcArmyCS({ ...baseArmy, cavalry: 4 }, 0, true)).toBe(8);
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
    const mockSql = vi.fn().mockResolvedValue([
      {
        army_name: "Oda Main",
        clan: "oda",
        location: "Owari",
        spear_levies: 6,
        sword_levies: 0,
        archer_levies: 0,
        cavalry: 0,
        firearm_levies: 0,
        samurai: 0,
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
    const mockSql = vi.fn().mockResolvedValue([
      {
        army_name: "Ghost Army",
        clan: "oda",
        location: "Owari",
        spear_levies: 3,
        sword_levies: 0,
        archer_levies: 0,
        cavalry: 0,
        firearm_levies: 0,
        samurai: 0,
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
    const mockSql = vi.fn().mockResolvedValue([
      {
        army_name: "Leaderless",
        clan: "oda",
        location: "Owari",
        spear_levies: 2,
        sword_levies: 0,
        archer_levies: 0,
        cavalry: 0,
        firearm_levies: 0,
        samurai: 0,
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
