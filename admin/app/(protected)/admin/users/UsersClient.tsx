"use client";
import { useState } from "react";
import DataTable, { type Column } from "@/components/ui/DataTable";
import Badge from "@/components/ui/Badge";
import { adminResetPassword, adminChangeRole } from "@/lib/actions/admin";
import { useToast } from "@/components/ui/Toast";
import type { Role } from "@/lib/roles";

type User = {
  id: number;
  username: string;
  role: string;
  must_change_pw: boolean;
  created_at: string;
};

const roleBadgeVariant = (role: string) =>
  role === "super_admin" ? "mauve" : role === "admin" ? "blue" : "overlay";

export default function UsersClient({
  users,
  currentUserId,
}: {
  users: User[];
  currentUserId: number;
}) {
  const { toast } = useToast();
  const [tempPasswords, setTempPasswords] = useState<Record<number, string>>({});

  const columns: Column<User>[] = [
    { key: "username", label: "Username", sortable: true },
    {
      key: "role",
      label: "Role",
      render: (row) => <Badge variant={roleBadgeVariant(row.role) as any}>{row.role}</Badge>,
    },
    {
      key: "must_change_pw",
      label: "Must Change PW",
      render: (row) =>
        row.must_change_pw ? (
          <Badge variant="peach">Yes</Badge>
        ) : (
          <span className="text-subtext0 text-xs">—</span>
        ),
    },
    {
      key: "created_at",
      label: "Created",
      render: (row) => (
        <span className="text-subtext0 text-xs">
          {new Date(row.created_at).toLocaleDateString()}
        </span>
      ),
    },
  ];

  return (
    <DataTable
      columns={columns}
      rows={users}
      rowKey="id"
      actions={(row) => (
        <div className="flex items-center gap-3 justify-end">
          {/* Role change */}
          {row.id !== currentUserId && (
            <select
              className="text-xs bg-surface0 border border-surface1 rounded px-2 py-1 text-text"
              value={row.role}
              onChange={async (e) => {
                const result = await adminChangeRole(row.id, e.target.value as Role);
                if (result && "error" in result) {
                  toast(result.error, "error");
                } else {
                  toast(`Role updated for ${row.username}`);
                }
              }}
            >
              <option value="player">player</option>
              <option value="admin">admin</option>
              <option value="super_admin">super_admin</option>
            </select>
          )}
          {/* Reset password */}
          <button
            className="text-xs text-peach hover:text-peach/80 transition-colors"
            onClick={async () => {
              const result = await adminResetPassword(row.id);
              if ("tempPassword" in result) {
                setTempPasswords((p) => ({ ...p, [row.id]: result.tempPassword }));
                toast(`Password reset for ${row.username}`);
              }
            }}
          >
            Reset PW
          </button>
          {/* Show temp password with copy button */}
          {tempPasswords[row.id] && (
            <span className="flex items-center gap-1">
              <code className="text-xs bg-surface0 px-2 py-0.5 rounded font-mono text-green">
                {tempPasswords[row.id]}
              </code>
              <button
                className="text-xs text-overlay0 hover:text-text"
                onClick={() => {
                  navigator.clipboard.writeText(tempPasswords[row.id]);
                  toast("Copied!");
                }}
              >
                Copy
              </button>
            </span>
          )}
        </div>
      )}
    />
  );
}
