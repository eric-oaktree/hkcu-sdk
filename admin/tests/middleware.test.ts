import { beforeEach, describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { middleware } from "@/middleware";

const visit = (path: string) =>
  middleware(new NextRequest(new URL(path, "http://localhost")));

describe("middleware without a session", () => {
  beforeEach(() => {
    process.env.JWT_SECRET = "test-secret-that-is-long-enough-for-hs256";
  });

  it.each(["/", "/map", "/bot", "/changelog"])(
    "allows %s",
    async (path) => {
      expect((await visit(path)).headers.get("location")).toBeNull();
    }
  );

  it.each(["/admin", "/armies", "/logs", "/settings"])(
    "sends %s to login",
    async (path) => {
      expect((await visit(path)).headers.get("location")).toBe("http://localhost/login");
    }
  );
});
