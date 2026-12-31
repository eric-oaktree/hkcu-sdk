import { describe, it, expect } from "vitest";
import { canAccess, ROLES, type Role } from "@/lib/roles";

describe("canAccess", () => {
  it("super_admin can access protected routes", () => {
    expect(canAccess("super_admin", "protected")).toBe(true);
  });

  it("admin can access protected routes", () => {
    expect(canAccess("admin", "protected")).toBe(true);
  });

  it("player cannot access protected routes", () => {
    expect(canAccess("player", "protected")).toBe(false);
  });

  it("super_admin can access admin-only routes", () => {
    expect(canAccess("super_admin", "admin")).toBe(true);
  });

  it("admin cannot access admin-only routes", () => {
    expect(canAccess("admin", "admin")).toBe(false);
  });

  it("any authenticated role can access account routes", () => {
    expect(canAccess("player", "account")).toBe(true);
    expect(canAccess("admin", "account")).toBe(true);
    expect(canAccess("super_admin", "account")).toBe(true);
  });
});
