"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createCharacter, updateCharacter, deleteCharacter } from "@/lib/actions/characters";
import { useToast } from "@/components/ui/Toast";

type Character = {
  discord_id: string;
  character_name: string;
  faction: string;
  location: string;
  mission: string;
  authority: number;
  score: number;
  title: string;
  order_meta: string;
  status: string;
  current_location: string;
};

const statusColor = (s: string) =>
  s === "active" ? "text-green" : s === "captured" ? "text-peach" : "text-overlay0";

const columns: Column<Character>[] = [
  { key: "character_name", label: "Name", sortable: true },
  { key: "faction", label: "Faction", sortable: true },
  { key: "status", label: "Status", render: (r) => <span className={`text-xs font-medium ${statusColor(r.status)}`}>{r.status}</span> },
  { key: "location", label: "Location", sortable: true },
  { key: "mission", label: "Mission", sortable: true },
  { key: "authority", label: "Auth", sortable: true },
];

function CharacterForm({ row, onDone }: { row: Character | null; onDone: () => void }) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateCharacter(row.discord_id, fd) : await createCharacter(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(row ? "Character updated" : "Character created");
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
      {!row && (
        <div>
          <label className={l}>Discord ID *</label>
          <input name="discord_id" className={f} required />
        </div>
      )}
      <div>
        <label className={l}>Character Name</label>
        <input name="character_name" defaultValue={row?.character_name ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Faction</label>
        <input name="faction" defaultValue={row?.faction ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Status</label>
        <select name="status" defaultValue={row?.status ?? "active"} className={f}>
          <option value="active">active</option>
          <option value="captured">captured</option>
          <option value="dead">dead</option>
        </select>
      </div>
      <div>
        <label className={l}>Location</label>
        <input name="location" defaultValue={row?.location ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Current Location</label>
        <input name="current_location" defaultValue={row?.current_location ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Mission</label>
        <input name="mission" defaultValue={row?.mission ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Order Meta</label>
        <input name="order_meta" defaultValue={row?.order_meta ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Title</label>
        <input name="title" defaultValue={row?.title ?? ""} className={f} />
      </div>
      <div>
        <label className={l}>Authority</label>
        <input name="authority" type="number" defaultValue={row?.authority ?? 0} className={f} />
      </div>
      <div>
        <label className={l}>Score</label>
        <input name="score" type="number" defaultValue={row?.score ?? 0} className={f} />
      </div>
      <button type="submit" disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors">
        {loading ? "Saving…" : row ? "Update Character" : "Create Character"}
      </button>
    </form>
  );
}

export default function CharactersClient({ rows }: { rows: Record<string, unknown>[] }) {
  return (
    <CrudClient
      title="Characters"
      columns={columns as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="discord_id"
      renderForm={(row, onDone) => <CharacterForm row={row as Character | null} onDone={onDone} />}
      onDelete={deleteCharacter}
    />
  );
}
