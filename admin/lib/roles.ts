export const ROLES = ["super_admin", "admin", "player"] as const;
export type Role = (typeof ROLES)[number];

export type RouteGroup = "admin" | "protected" | "account";

const PERMISSIONS: Record<RouteGroup, Role[]> = {
  admin: ["super_admin"],
  protected: ["super_admin", "admin"],
  account: ["super_admin", "admin", "player"],
};

export function canAccess(role: Role, group: RouteGroup): boolean {
  return PERMISSIONS[group].includes(role);
}
