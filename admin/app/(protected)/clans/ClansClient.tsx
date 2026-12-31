"use client";
import { useState } from "react";
import CrudClient from "@/components/ui/CrudClient";
import { type Column } from "@/components/ui/DataTable";
import { createClan, updateClan, deleteClan } from "@/lib/actions/clans";
import { useToast } from "@/components/ui/Toast";
import { T, usePack } from "@/components/ui/Pack";
import { reputationTier } from "@/lib/army-cs";

type Clan = {
  clan_name: string;
  treasury_mon: number;
  capital: string;
  order_channel_id: string;
  team_chat_id: string;
  fortress_points: number;
  gun_stockpile: number;
  letter_thread_id: string;
  reputation_score: number;
  consecutive_peace_turns: number;
  eliminated: boolean;
};

const TIERS: Record<string, { label: string; color: string }> = {
  honorable: { label: "Honorable", color: "text-green" },
  respected: { label: "Respected", color: "text-teal" },
  neutral: { label: "Neutral", color: "text-subtext1" },
  dishonorable: { label: "Dishonorable", color: "text-peach" },
  pariah: { label: "Pariah", color: "text-red" },
};

function Reputation({ score }: { score: number }) {
  const { rules, t } = usePack();
  const tier = rules && TIERS[reputationTier(score, rules.tiers).key];
  return (
    <span>
      <span className="text-text">{score}</span>
      {tier && <span className={`ml-1 text-xs ${tier.color}`}>({t(tier.label)})</span>}
    </span>
  );
}

// Columns and fields that go with a system of the pack.
const SYSTEM_OF: Record<string, string> = { reputation_score: "reputation", gun_stockpile: "guns" };

const columns: Column<Clan>[] = [
  { key: "clan_name", label: "Clan Name", sortable: true },
  { key: "capital", label: "Capital", sortable: true },
  { key: "treasury_mon", label: "Treasury (Mon)", sortable: true },
  {
    key: "reputation_score",
    label: "Reputation",
    sortable: true,
    render: (r) => <Reputation score={r.reputation_score} />,
  },
  { key: "fortress_points", label: "Fortress Pts", sortable: true },
  { key: "gun_stockpile", label: "Guns", sortable: true },
  {
    key: "eliminated",
    label: "Status",
    render: (r) =>
      r.eliminated ? (
        <span className="text-xs text-red font-semibold">Eliminated</span>
      ) : (
        <span className="text-xs text-subtext0">Active</span>
      ),
  },
];

function ClanForm({ row, onDone }: { row: Clan | null; onDone: () => void }) {
  const { toast } = useToast();
  const { t, has } = usePack();
  // The fields of a system that is off keep their values.
  const shown = (field: string) => (has(SYSTEM_OF[field]) ? undefined : "hidden");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      const fd = new FormData(e.currentTarget);
      const result = row ? await updateClan(row.clan_name, fd) : await createClan(fd);
      if (result && "error" in result) {
        toast(result.error ?? "Error", "error");
      } else {
        toast(t(row ? "Clan updated" : "Clan created"));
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
          <label className={l}><T>Clan Name *</T></label>
          <input name="clan_name" className={f} required />
        </div>
      )}
      <div className="grid grid-cols-2 gap-3">
        <div><label className={l}>Capital</label><input name="capital" defaultValue={row?.capital ?? ""} className={f} /></div>
        <div><label className={l}><T>Treasury (Mon)</T></label><input name="treasury_mon" type="number" defaultValue={row?.treasury_mon ?? 0} className={f} /></div>
        <div><label className={l}>Fortress Points</label><input name="fortress_points" type="number" defaultValue={row?.fortress_points ?? 0} className={f} /></div>
        <div className={shown("gun_stockpile")}><label className={l}>Gun Stockpile</label><input name="gun_stockpile" type="number" defaultValue={row?.gun_stockpile ?? 0} className={f} /></div>
        <div className={shown("reputation_score")}><label className={l}><T>Reputation Score (-100–100)</T></label><input name="reputation_score" type="number" min="-100" max="100" defaultValue={row?.reputation_score ?? 0} className={f} /></div>
        <div><label className={l}>Consecutive Peace Turns</label><input name="consecutive_peace_turns" type="number" defaultValue={row?.consecutive_peace_turns ?? 0} className={f} /></div>
      </div>
      <div><label className={l}>Order Channel ID</label><input name="order_channel_id" defaultValue={row?.order_channel_id ?? ""} className={f} /></div>
      <div><label className={l}>Team Chat ID</label><input name="team_chat_id" defaultValue={row?.team_chat_id ?? ""} className={f} /></div>
      <div><label className={l}>Letter Thread ID</label><input name="letter_thread_id" defaultValue={row?.letter_thread_id ?? ""} className={f} /></div>
      <div className="flex gap-4">
        <label className="flex items-center gap-2 text-sm text-subtext1">
          <input type="checkbox" name="eliminated" value="true" defaultChecked={row?.eliminated ?? false} className="accent-mauve" />
          Eliminated
        </label>
      </div>
      <button
        type="submit"
        disabled={loading}
        className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors"
      >
        {loading ? "Saving…" : t(row ? "Update Clan" : "Create Clan")}
      </button>
    </form>
  );
}

export default function ClansClient({ rows }: { rows: Record<string, unknown>[] }) {
  const { has } = usePack();
  const visible = columns.filter((c) => !SYSTEM_OF[String(c.key)] || has(SYSTEM_OF[String(c.key)]));
  return (
    <CrudClient
      title="Clans"
      columns={visible as Column<Record<string, unknown>>[]}
      rows={rows}
      rowKey="clan_name"
      renderForm={(row, onDone) => <ClanForm row={row as Clan | null} onDone={onDone} />}
      onDelete={deleteClan}
    />
  );
}
