import { NextRequest, NextResponse } from "next/server";
import { verifyToken } from "@/lib/auth";
import { canAccess } from "@/lib/roles";

const PUBLIC_EXACT = [
  "/",
  "/map",
  "/changelog",
];

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const token = request.cookies.get("session")?.value;
  const secret = process.env.JWT_SECRET;
  if (!secret) {
    console.error("JWT_SECRET is not set — all sessions will be rejected");
    return NextResponse.redirect(new URL("/login", request.url));
  }

  // Public pages (no auth required)
  if (PUBLIC_EXACT.includes(pathname) || pathname.startsWith("/bot")) {
    return NextResponse.next();
  }

  // Auth pages: redirect already-logged-in users to the admin dashboard
  if (pathname.startsWith("/login") || pathname.startsWith("/register")) {
    if (token && !request.nextUrl.searchParams.has("ended")) {
      const session = await verifyToken(token, secret);
      if (session && !session.mustChangePw) {
        return NextResponse.redirect(new URL("/admin/", request.url));
      }
    }
    return NextResponse.next();
  }

  // All other paths require a session
  const session = token ? await verifyToken(token, secret) : null;
  if (!session) {
    return NextResponse.redirect(new URL("/login", request.url));
  }

  // Force password change before anything else
  if (
    session.mustChangePw &&
    !pathname.startsWith("/change-password") &&
    !pathname.startsWith("/settings")
  ) {
    return NextResponse.redirect(new URL("/change-password", request.url));
  }

  // /change-password and /settings: any authenticated role
  if (pathname.startsWith("/change-password") || pathname.startsWith("/settings")) {
    return NextResponse.next();
  }

  // /admin/ (dashboard): admin + super_admin
  // /admin/users, /admin/invites, etc.: super_admin only
  if (pathname.startsWith("/admin")) {
    const isDashboard = pathname === "/admin" || pathname === "/admin/";
    const requiredGroup = isDashboard ? "protected" : "admin";
    if (!canAccess(session.role, requiredGroup)) {
      return NextResponse.redirect(new URL(isDashboard ? "/settings" : "/admin/", request.url));
    }
    return NextResponse.next();
  }

  // All other protected routes: admin + super_admin
  if (!canAccess(session.role, "protected")) {
    // Players see a stub page (future: redirect to player portal)
    return NextResponse.redirect(new URL("/settings", request.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
