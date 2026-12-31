import { describe, it, expect } from "vitest";
import {
  signToken,
  verifyToken,
  generateTempPassword,
} from "@/lib/auth";
import { hashPassword, verifyPassword } from "@/lib/auth.server";

const TEST_SECRET = "test-secret-at-least-32-chars-long!!";

describe("JWT helpers", () => {
  it("signs and verifies a valid token", async () => {
    const payload = { userId: 1, username: "test", role: "admin" as const };
    const token = await signToken(payload, TEST_SECRET);
    const result = await verifyToken(token, TEST_SECRET);
    expect(result?.userId).toBe(1);
    expect(result?.username).toBe("test");
    expect(result?.role).toBe("admin");
  });

  it("returns null for an invalid token", async () => {
    const result = await verifyToken("not-a-token", TEST_SECRET);
    expect(result).toBeNull();
  });

  it("returns null for a token signed with the wrong secret", async () => {
    const payload = { userId: 1, username: "test", role: "admin" as const };
    const token = await signToken(payload, TEST_SECRET);
    const result = await verifyToken(token, "wrong-secret-at-least-32-chars!!");
    expect(result).toBeNull();
  });
});

describe("password helpers", () => {
  it("hashes and verifies a password", async () => {
    const hash = await hashPassword("mypassword");
    expect(await verifyPassword("mypassword", hash)).toBe(true);
    expect(await verifyPassword("wrongpassword", hash)).toBe(false);
  });
});

describe("generateTempPassword", () => {
  it("generates an 8-char alphanumeric string", () => {
    const pw = generateTempPassword();
    expect(pw).toHaveLength(8);
    expect(/^[A-Za-z0-9]{8}$/.test(pw)).toBe(true);
  });

  it("generates unique values on each call", () => {
    const passwords = new Set(Array.from({ length: 20 }, generateTempPassword));
    expect(passwords.size).toBeGreaterThan(15);
  });
});
