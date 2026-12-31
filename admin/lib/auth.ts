import { SignJWT, jwtVerify } from "jose";
import { z } from "zod";
import { ROLES } from "@/lib/roles";

export interface SessionPayload {
  userId: number;
  username: string;
  role: (typeof ROLES)[number];
  mustChangePw?: boolean;
}

const SessionPayloadSchema = z.object({
  userId: z.number(),
  username: z.string(),
  role: z.enum(ROLES),
  mustChangePw: z.boolean().optional(),
});

export async function signToken(
  payload: SessionPayload,
  secret: string
): Promise<string> {
  const key = new TextEncoder().encode(secret);
  return new SignJWT({ ...payload })
    .setProtectedHeader({ alg: "HS256" })
    .setIssuedAt()
    .setExpirationTime("7d")
    .sign(key);
}

export async function verifyToken(
  token: string,
  secret: string
): Promise<SessionPayload | null> {
  try {
    const key = new TextEncoder().encode(secret);
    const { payload } = await jwtVerify(token, key);
    const parsed = SessionPayloadSchema.safeParse(payload);
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

export function generateTempPassword(): string {
  const chars =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
  const bytes = new Uint8Array(8);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => chars[b % chars.length]).join("");
}

/** Verify a session token value (the raw JWT string from the session cookie). */
export async function getSessionFromCookie(
  tokenValue: string | null
): Promise<SessionPayload | null> {
  if (!tokenValue) return null;
  const secret = process.env.JWT_SECRET;
  if (!secret) return null;
  return verifyToken(tokenValue, secret);
}
