"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";

export default function PublicTopbar() {
  const pathname = usePathname();

  return (
    <header className="sticky top-0 z-10 bg-mantle border-b border-surface0">
      <div className="max-w-5xl mx-auto px-6 py-3 flex items-center justify-between">
        <span className="text-text font-semibold tracking-wide text-sm">HKCU SDK</span>
        <nav className="flex items-center gap-1">
          <Link
            href="/"
            className={`px-3 py-1.5 rounded-lg text-sm transition-colors ${
              pathname === "/"
                ? "bg-surface0 text-mauve font-medium"
                : "text-subtext1 hover:text-text hover:bg-surface0/50"
            }`}
          >
            Rules
          </Link>
          <Link
            href="/bot"
            className={`px-3 py-1.5 rounded-lg text-sm transition-colors ${
              pathname === "/bot"
                ? "bg-surface0 text-mauve font-medium"
                : "text-subtext1 hover:text-text hover:bg-surface0/50"
            }`}
          >
            Bot Guide
          </Link>
          <Link
            href="/map"
            className={`px-3 py-1.5 rounded-lg text-sm transition-colors ${
              pathname === "/map"
                ? "bg-surface0 text-mauve font-medium"
                : "text-subtext1 hover:text-text hover:bg-surface0/50"
            }`}
          >
            Map
          </Link>
          <Link
            href="/changelog"
            className={`px-3 py-1.5 rounded-lg text-sm transition-colors ${
              pathname === "/changelog"
                ? "bg-surface0 text-mauve font-medium"
                : "text-subtext1 hover:text-text hover:bg-surface0/50"
            }`}
          >
            Changelog
          </Link>
          <Link
            href="/login"
            className="ml-3 px-3 py-1.5 bg-surface0 hover:bg-surface1 text-subtext1 hover:text-text rounded-lg text-sm transition-colors border border-surface1"
          >
            Admin
          </Link>
        </nav>
      </div>
    </header>
  );
}
