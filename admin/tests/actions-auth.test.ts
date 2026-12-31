import { describe, it, expect, vi, beforeEach } from "vitest";

// Mock the DB module
vi.mock("@/lib/db", () => ({
  default: vi.fn(),
}));

// Mock next/headers (used in server actions for cookies)
vi.mock("next/headers", () => ({
  cookies: vi.fn(async () => ({
    set: vi.fn(),
    delete: vi.fn(),
  })),
}));

// Mock next/navigation
vi.mock("next/navigation", () => ({
  redirect: vi.fn((path: string) => {
    throw new Error(`REDIRECT:${path}`);
  }),
}));

import { login, logout } from "@/lib/actions/auth";
import getDb from "@/lib/db";
import { hashPassword } from "@/lib/auth.server";

describe("login action", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    process.env.JWT_SECRET = "test-secret-at-least-32-chars-long!!";
  });

  it("returns error for unknown user", async () => {
    const mockSql = vi.fn().mockResolvedValue([]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const formData = new FormData();
    formData.set("username", "nobody");
    formData.set("password", "pass");

    const result = await login(undefined, formData);
    expect(result?.error).toBe("Invalid username or password");
  });

  it("returns error for wrong password", async () => {
    const hash = await hashPassword("correctpassword");
    const mockSql = vi.fn().mockResolvedValue([
      {
        id: 1,
        username: "alice",
        password_hash: hash,
        role: "admin",
        must_change_pw: false,
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const formData = new FormData();
    formData.set("username", "alice");
    formData.set("password", "wrongpassword");

    const result = await login(undefined, formData);
    expect(result?.error).toBe("Invalid username or password");
  });

  it("redirects on successful login", async () => {
    const hash = await hashPassword("correctpassword");
    const mockSql = vi.fn().mockResolvedValue([
      {
        id: 1,
        username: "alice",
        password_hash: hash,
        role: "admin",
        must_change_pw: false,
      },
    ]);
    vi.mocked(getDb).mockReturnValue(mockSql as any);

    const formData = new FormData();
    formData.set("username", "alice");
    formData.set("password", "correctpassword");

    await expect(login(undefined, formData)).rejects.toThrow("REDIRECT:/");
  });
});
