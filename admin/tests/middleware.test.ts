import { beforeEach, describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { signToken } from "@/lib/auth";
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

describe("middleware with a session", () => {
  const secret = "test-secret-that-is-long-enough-for-hs256";
  const visitAs = async (path: string) => {
    const token = await signToken({ userId: 1, username: "a", role: "admin" }, secret);
    return middleware(
      new NextRequest(new URL(path, "http://localhost"), {
        headers: { cookie: `session=${token}` },
      })
    );
  };

  beforeEach(() => {
    process.env.JWT_SECRET = secret;
  });

  it("skips the login page", async () => {
    expect((await visitAs("/login")).headers.get("location")).toBe("http://localhost/admin/");
  });

  it("shows the login page when the cookie's user no longer exists", async () => {
    expect((await visitAs("/login?ended=1")).headers.get("location")).toBeNull();
  });
});
