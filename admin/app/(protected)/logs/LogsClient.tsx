"use client";
import { useState, useEffect } from "react";
import DataTable, { type Column } from "@/components/ui/DataTable";
import { usePack } from "@/components/ui/Pack";

type Tab = "mission" | "character" | "clan";

type MissionRow = Record<string, unknown>;
type CharacterRow = Record<string, unknown>;
type ClanRow = Record<string, unknown>;

const missionColumns: Column<MissionRow>[] = [
  { key: "year", label: "Year", sortable: true },
  { key: "turn", label: "Turn", sortable: true },
  { key: "character_name", label: "Character", sortable: true },
  { key: "faction", label: "Faction", sortable: true },
  { key: "mission", label: "Mission", sortable: true },
  { key: "location", label: "Location", sortable: true },
  { key: "title", label: "Title", sortable: true },
  { key: "order_meta", label: "Meta", sortable: false },
  { key: "discord_id", label: "Discord ID", sortable: false },
];

const characterColumns: Column<CharacterRow>[] = [
  { key: "year", label: "Year", sortable: true },
  { key: "turn", label: "Turn", sortable: true },
  { key: "character_name", label: "Character", sortable: true },
  { key: "authority", label: "Authority", sortable: true },
  { key: "authority_delta", label: "Auth Δ", sortable: true },
  { key: "mon_earned", label: "Mon", sortable: true },
  { key: "buildings_built", label: "Buildings", sortable: true },
  { key: "knowledge_gained", label: "Knowledge", sortable: true },
  { key: "units_killed", label: "Kills", sortable: true },
  { key: "battles_won", label: "Battles Won", sortable: true },
  { key: "units_lost", label: "Lost", sortable: true },
  { key: "battles_lost", label: "Battles Lost", sortable: true },
  { key: "discord_id", label: "Discord ID", sortable: false },
];

const clanColumns: Column<ClanRow>[] = [
  { key: "year", label: "Year", sortable: true },
  { key: "turn", label: "Turn", sortable: true },
  { key: "clan", label: "Clan", sortable: true },
  { key: "mon", label: "Mon", sortable: true },
  { key: "provinces", label: "Provinces", sortable: true },
  { key: "armies", label: "Armies", sortable: true },
  { key: "units", label: "Units", sortable: true },
  { key: "knowledge", label: "Knowledge", sortable: true },
  { key: "battles", label: "Battles", sortable: true },
  { key: "kills", label: "Kills", sortable: true },
  { key: "letters_sent", label: "Letters Sent", sortable: true },
  { key: "letters_received", label: "Letters Rcvd", sortable: true },
  { key: "guns", label: "Guns", sortable: true },
  { key: "murders", label: "Murders", sortable: true },
];

const TABS: { id: Tab; label: string }[] = [
  { id: "mission", label: "Mission Log" },
  { id: "character", label: "Character Log" },
  { id: "clan", label: "Clan Log" },
];

export default function LogsClient({
  missionRows,
  characterRows,
  clanRows,
}: {
  missionRows: MissionRow[];
  characterRows: CharacterRow[];
  clanRows: ClanRow[];
}) {
  const { t } = usePack();
  const [activeTab, setActiveTab] = useState<Tab>("mission");

  // Respect hash on initial load and when navigating via sidebar links
  useEffect(() => {
    const hash = window.location.hash.replace("#", "") as Tab;
    if (hash === "mission" || hash === "character" || hash === "clan") {
      setActiveTab(hash);
    }
  }, []);

  return (
    <div>
      <h1 className="text-2xl font-semibold text-text mb-6">Logs</h1>

      {/* Tab bar */}
      <div className="flex gap-1 mb-6 border-b border-surface0">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => {
              setActiveTab(tab.id);
              window.history.replaceState(null, "", `#${tab.id}`);
            }}
            className={`px-4 py-2 text-sm font-medium transition-colors border-b-2 -mb-px ${
              activeTab === tab.id
                ? "border-mauve text-mauve"
                : "border-transparent text-subtext1 hover:text-text"
            }`}
          >
            {t(tab.label)}
          </button>
        ))}
      </div>

      {activeTab === "mission" && (
        <DataTable
          columns={missionColumns}
          rows={missionRows}
          rowKey="id"
          emptyMessage="No mission log entries."
        />
      )}
      {activeTab === "character" && (
        <DataTable
          columns={characterColumns}
          rows={characterRows}
          rowKey="id"
          emptyMessage="No character log entries."
        />
      )}
      {activeTab === "clan" && (
        <DataTable
          columns={clanColumns}
          rows={clanRows}
          rowKey="id"
          emptyMessage="No clan log entries."
        />
      )}
    </div>
  );
}
