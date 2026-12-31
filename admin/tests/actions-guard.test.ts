/// <reference types="vite/client" />
import { beforeEach, describe, expect, it, vi } from "vitest";

const cookie = vi.hoisted(() => ({ value: undefined as string | undefined }));

vi.mock("@/lib/db", () => ({ default: vi.fn() }));
vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));
vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({
    get: () => (cookie.value ? { value: cookie.value } : undefined),
    set: vi.fn(),
    delete: vi.fn(),
  })),
}));
vi.mock("next/navigation", () => ({
  redirect: vi.fn((path: string) => {
    throw new Error(`REDIRECT:${path}`);
  }),
}));

import getDb from "@/lib/db";
import { signToken } from "@/lib/auth";
import { createInviteCode } from "@/lib/actions/admin";
import { changePassword } from "@/lib/actions/auth";
import type { Role } from "@/lib/roles";

const secret = "test-secret-that-is-long-enough-for-hs256";
const modules = import.meta.glob<Record<string, (...args: unknown[]) => Promise<unknown>>>(
  "../lib/actions/*.ts",
  { eager: true }
);

// These must work without a role: they check a password or an invite code, or only log out.
const OPEN = ["login", "logout", "register", "changePassword"];

const actions = Object.entries(modules).flatMap(([file, module]) =>
  Object.entries(module)
    .filter(([name, value]) => typeof value === "function" && !OPEN.includes(name))
    .map(([name, action]) => ({ name, action, accounts: file.endsWith("/admin.ts") }))
);

/** Sign in with a cookie for one role, while the database holds another. */
async function signIn(cookieRole: Role, dbRole: Role | null = cookieRole, mustChangePw = false) {
  cookie.value = await signToken({ userId: 7, username: "sam", role: cookieRole }, secret);
  const sql = vi.fn(async (strings: TemplateStringsArray, ..._values: unknown[]) =>
    strings.join("").includes("FROM admin_users") && dbRole
      ? [{ id: 7, username: "sam", role: dbRole, must_change_pw: mustChangePw, password_hash: "" }]
      : []
  );
  vi.mocked(getDb).mockReturnValue(sql as never);
  return sql;
}

beforeEach(() => {
  process.env.JWT_SECRET = secret;
  cookie.value = undefined;
  vi.mocked(getDb).mockReset();
});

it("finds the actions", () => {
  expect(actions.length).toBeGreaterThan(70);
});

describe.each(actions)("$name", ({ action }) => {
  it("refuses a visitor without touching the database", async () => {
    await expect(action()).rejects.toThrow("REDIRECT:/login");
    expect(getDb).not.toHaveBeenCalled();
  });

  it("refuses a player after reading only their account", async () => {
    const sql = await signIn("player");
    await expect(action()).rejects.toThrow("REDIRECT:/settings");
    expect(sql).toHaveBeenCalledTimes(1);
  });
});

describe.each(actions.filter((a) => a.accounts))("$name", ({ action }) => {
  it("refuses an admin who isn't a super admin", async () => {
    const sql = await signIn("admin");
    await expect(action()).rejects.toThrow("REDIRECT:/settings");
    expect(sql).toHaveBeenCalledTimes(1);
  });
});

describe("the role check", () => {
  const params = { role: "admin" as const };

  it("lets a super admin through and records them as the creator", async () => {
    const sql = await signIn("super_admin");
    expect(await createInviteCode({ ...params, createdBy: 1 } as never)).toHaveProperty("code");
    expect(sql.mock.calls[1].slice(1)).toContain(7);
  });

  it("uses the role in the database, not the one in the cookie", async () => {
    await signIn("super_admin", "player");
    await expect(createInviteCode(params)).rejects.toThrow("REDIRECT:/settings");
  });

  it("refuses a cookie whose user no longer exists", async () => {
    await signIn("super_admin", null);
    await expect(createInviteCode(params)).rejects.toThrow("REDIRECT:/login?ended=1");
  });

  it("makes someone with a temporary password change it first", async () => {
    await signIn("super_admin", "super_admin", true);
    await expect(createInviteCode(params)).rejects.toThrow("REDIRECT:/change-password");
  });

  it("only lets a signed-in user change a password", async () => {
    await expect(changePassword(undefined, new FormData())).rejects.toThrow("REDIRECT:/login");
  });
});
