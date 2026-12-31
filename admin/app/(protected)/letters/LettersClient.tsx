"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createLetter, updateLetter, deleteLetter } from "@/lib/actions/letters";
import { useToast } from "@/components/ui/Toast";
import { T } from "@/components/ui/Pack";

type Letter = {
  id: number;
  sender_discord_id: string;
  sender_character: string;
  sender_title: string;
  sender_clan: string;
  recipient_clan: string;
  recipient_discord_id: string;
  letter_type: string;
  content: string;
  created_at: string;
  status: string;
};

const columns: Column<Letter>[] = [
  { key: "id", label: "ID", sortable: true },
  { key: "sender_character", label: "Sender", sortable: true },
  { key: "sender_clan", label: "From", sortable: true },
  { key: "recipient_clan", label: "To Clan", sortable: true },
  {
    key: "letter_type",
    label: "Type",
    render: (r) => (
      <span className={`text-xs font-medium ${r.letter_type === "personal" ? "text-mauve" : "text-blue"}`}>
        {r.letter_type}
      </span>
    ),
  },
  {
    key: "status",
    label: "Status",
    render: (r) => (
      <span className={`text-xs font-medium ${r.status === "sent" ? "text-green" : "text-peach"}`}>{r.status}</span>
    ),
  },
  {
    key: "created_at",
    label: "Created",
    render: (r) => <span className="text-subtext0 text-xs">{new Date(r.created_at).toLocaleDateString()}</span>,
  },
];

function LetterForm({ row, onDone }: { row: Letter | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateLetter(String(row.id), fd) : await createLetter(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Updated" : "Created");
        onDone();
      }
    } catch {
      toast("Unexpected error", "error");
    } finally {
      setLoading(false);
    }
  }

  const f = "w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve";
  const l = "block text-xs font-medium text-overlay0 mb-1";

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div><label className={l}>Sender Discord ID *</label><input name="sender_discord_id" defaultValue={row?.sender_discord_id ?? ""} className={f} required /></div>
      <div className="grid grid-cols-2 gap-3">
        <div><label className={l}>Sender Character</label><input name="sender_character" defaultValue={row?.sender_character ?? ""} className={f} /></div>
        <div><label className={l}>Sender Title</label><input name="sender_title" defaultValue={row?.sender_title ?? ""} className={f} /></div>
        <div><label className={l}><T>Sender Clan</T></label><input name="sender_clan" defaultValue={row?.sender_clan ?? ""} className={f} /></div>
        <div><label className={l}><T>Recipient Clan</T></label><input name="recipient_clan" defaultValue={row?.recipient_clan ?? ""} className={f} /></div>
      </div>
      <div>
        <label className={l}>Recipient Discord ID (personal letters)</label>
        <input name="recipient_discord_id" defaultValue={row?.recipient_discord_id ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Letter Type</label>
        <select name="letter_type" defaultValue={row?.letter_type ?? "clan"} className={f}>
          <option value="clan">clan</option>
          <option value="personal">personal</option>
        </select>
      </div>
      <div>
        <label className={l}>Content</label>
        <textarea name="content" defaultValue={row?.content ?? ""} rows={5} className={f} />
      </div>
      <div>
        <label className={l}>Status</label>
        <select name="status" defaultValue={row?.status ?? "pending"} className={f}>
          <option value="pending">pending</option>
          <option value="sent">sent</option>
        </select>
      </div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update" : "Create"}
      </button>
    </form>
  );
}

export default function LettersClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Letters"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="id"
      renderForm={(row, onDone) => <LetterForm row={row as Letter | null} onDone={onDone} />}
      onDelete={deleteLetter}
    />
  );
}
