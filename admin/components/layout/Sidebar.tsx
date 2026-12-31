"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { logout } from "@/lib/actions/auth";
import { usePack } from "@/components/ui/Pack";

// Pages that only matter with a system of the pack turned on.
const PAGE_SYSTEMS: Record<string, string> = { "/rally-peasants": "rebellion" };

const navGroups = [
  {
    label: "Game",
    items: [
      { label: "Game State", href: "/game-state" },
      { label: "Clans", href: "/clans" },
      { label: "Characters", href: "/characters" },
    ],
  },
  {
    label: "Military",
    items: [
      { label: "Armies", href: "/armies" },
      { label: "Fortress Status", href: "/fortress-status" },
      { label: "Province Connections", href: "/military/connections" },
    ],
  },
  {
    label: "Diplomacy",
    items: [
      { label: "Relations", href: "/alliances" },
      { label: "Diplo Queue", href: "/diplo-queue" },
    ],
  },
  {
    label: "Economy",
    items: [
      { label: "Provinces", href: "/provinces" },
      { label: "Trade Activity", href: "/trade-activity" },
      { label: "Clan Knowledge", href: "/knowledge" },
    ],
  },
  {
    label: "Queues",
    items: [
      { label: "Murder Queue", href: "/murder-queue" },
      { label: "Rally Peasants", href: "/rally-peasants" },
      { label: "Letters", href: "/letters" },
    ],
  },
  {
    label: "Reference",
    items: [
      { label: "Building Types", href: "/buildings" },
      { label: "Terrain Types", href: "/terrain" },
      { label: "Titles", href: "/titles" },
    ],
  },
  {
    label: "Logs",
    items: [
      { label: "Mission Log", href: "/logs#mission" },
      { label: "Character Log", href: "/logs#character" },
      { label: "Clan Log", href: "/logs#clan" },
    ],
  },
];

export default function Sidebar({
  isSuperAdmin,
}: {
  isSuperAdmin: boolean;
}) {
  const pathname = usePathname();
  const { t, has } = usePack();

  return (
    <aside className="w-56 bg-mantle border-r border-surface0 flex flex-col h-screen sticky top-0 overflow-y-auto">
      <Link href="/admin/" className="px-4 py-5 border-b border-surface0 block hover:bg-surface0/50 transition-colors">
        <p className="text-text font-semibold text-sm tracking-wide">HKCU SDK</p>
        <p className="text-overlay0 text-xs">Admin Panel</p>
      </Link>

      <nav className="flex-1 px-2 py-4 space-y-5">
        {navGroups.map((group) => (
          <div key={group.label}>
            <p className="px-2 mb-1 text-overlay0 text-xs font-medium uppercase tracking-wider">
              {group.label}
            </p>
            {group.items.filter((i) => !PAGE_SYSTEMS[i.href] || has(PAGE_SYSTEMS[i.href])).map((item) => {
              const active = pathname === item.href || pathname.startsWith(item.href.split("#")[0] + "/");
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center px-2 py-1.5 rounded-lg text-sm transition-colors ${
                    active
                      ? "bg-surface0 text-mauve font-medium"
                      : "text-subtext1 hover:text-text hover:bg-surface0/50"
                  }`}
                >
                  {t(item.label)}
                </Link>
              );
            })}
          </div>
        ))}

        {isSuperAdmin && (
          <div>
            <p className="px-2 mb-1 text-overlay0 text-xs font-medium uppercase tracking-wider">
              Admin
            </p>
            {[
              { label: "Users", href: "/admin/users" },
              { label: "Invite Codes", href: "/admin/invites" },
            ].map((item) => {
              const active = pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={`flex items-center px-2 py-1.5 rounded-lg text-sm transition-colors ${
                    active
                      ? "bg-surface0 text-mauve font-medium"
                      : "text-subtext1 hover:text-text hover:bg-surface0/50"
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </div>
        )}
      </nav>

      <div className="px-4 py-3 border-t border-surface0 space-y-1">
        <Link
          href="/settings"
          className="block text-sm text-subtext1 hover:text-text py-1"
        >
          Settings
        </Link>
        <form action={logout}>
          <button
            type="submit"
            className="text-sm text-subtext1 hover:text-red transition-colors py-1"
          >
            Sign out
          </button>
        </form>
      </div>
    </aside>
  );
}
