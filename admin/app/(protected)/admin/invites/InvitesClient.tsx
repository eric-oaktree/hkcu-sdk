"use client";
import { useState } from "react";
import DataTable, { type Column } from "@/components/ui/DataTable";
import Badge from "@/components/ui/Badge";
import { createInviteCode, revokeInviteCode } from "@/lib/actions/admin";
import { useToast } from "@/components/ui/Toast";
import type { Role } from "@/lib/roles";

type InviteCode = {
  code: string;
  role: string;
  expires_at: string | null;
  used_at: string | null;
  created_at: string;
  created_by_name: string;
  used_by_name: string | null;
};

export default function InvitesClient({
  codes,
  createdByUserId,
}: {
  codes: InviteCode[];
  createdByUserId: number;
}) {
  const { toast } = useToast();
  const [role, setRole] = useState<Role>("admin");
  const [expiresInDays, setExpiresInDays] = useState("");
  const [newCode, setNewCode] = useState<string | null>(null);

  const columns: Column<InviteCode>[] = [
    {
      key: "code",
      label: "Code",
      render: (row) => (
        <code className="font-mono text-xs text-text">{row.code}</code>
      ),
    },
    {
      key: "role",
      label: "Role",
      render: (row) => (
        <Badge variant={row.role === "super_admin" ? "mauve" : row.role === "admin" ? "blue" : "overlay"}>
          {row.role}
        </Badge>
      ),
    },
    {
      key: "used_at",
      label: "Status",
      render: (row) =>
        row.used_at ? (
          <Badge variant="overlay">Used by {row.used_by_name}</Badge>
        ) : row.expires_at && new Date(row.expires_at) < new Date() ? (
          <Badge variant="red">Expired</Badge>
        ) : (
          <Badge variant="green">Active</Badge>
        ),
    },
    {
      key: "expires_at",
      label: "Expires",
      render: (row) =>
        row.expires_at
          ? new Date(row.expires_at).toLocaleDateString()
          : <span className="text-subtext0">Never</span>,
    },
    {
      key: "created_by_name",
      label: "Created by",
      render: (row) => (
        <span className="text-subtext0 text-xs">{row.created_by_name}</span>
      ),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Create form */}
      <div className="bg-mantle border border-surface0 rounded-xl p-5">
        <h2 className="text-text font-medium mb-4">Generate invite code</h2>
        <div className="flex items-end gap-3 flex-wrap">
          <div>
            <label className="block text-xs text-subtext1 mb-1">Role</label>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as Role)}
              className="bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm"
            >
              <option value="player">player</option>
              <option value="admin">admin</option>
              <option value="super_admin">super_admin</option>
            </select>
          </div>
          <div>
            <label className="block text-xs text-subtext1 mb-1">Expires in (days)</label>
            <input
              type="number"
              placeholder="Never"
              value={expiresInDays}
              onChange={(e) => setExpiresInDays(e.target.value)}
              className="w-28 bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm"
            />
          </div>
          <button
            className="px-4 py-2 bg-mauve text-base rounded-lg text-sm font-medium hover:opacity-90 transition-opacity"
            onClick={async () => {
              const result = await createInviteCode({
                role,
                expiresInDays: expiresInDays ? Number(expiresInDays) : undefined,
                createdBy: createdByUserId,
              });
              if ("code" in result) {
                setNewCode(result.code);
                toast("Invite code created");
              }
            }}
          >
            Generate
          </button>
          {newCode && (
            <div className="flex items-center gap-2">
              <code className="font-mono text-sm text-green bg-green/10 px-3 py-2 rounded-lg">
                {newCode}
              </code>
              <button
                className="text-xs text-overlay0 hover:text-text"
                onClick={() => {
                  navigator.clipboard.writeText(newCode);
                  toast("Copied!");
                }}
              >
                Copy
              </button>
            </div>
          )}
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={codes}
        rowKey="code"
        actions={(row) =>
          !row.used_at ? (
            <button
              className="text-xs text-red hover:text-red/80 transition-colors"
              onClick={async () => {
                await revokeInviteCode(row.code);
                toast("Code revoked");
              }}
            >
              Revoke
            </button>
          ) : null
        }
      />
    </div>
  );
}
