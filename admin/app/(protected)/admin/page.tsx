import {
  getDashboardStats,
  type MissionLogEntry,
  type ClanLogEntry,
} from "@/lib/actions/game-state";
import StatCard from "@/components/ui/StatCard";
import Badge from "@/components/ui/Badge";
import { T } from "@/components/ui/Pack";
import { getPackRules } from "@/lib/actions/pack-rules";
import { hasSystem, translate } from "@/lib/pack";

export default async function DashboardPage() {
  const [stats, rules] = await Promise.all([getDashboardStats(), getPackRules()]);

  return (
    <div>
      {/* Game state strip */}
      {stats.gameState && (
        <div className="flex items-center gap-6 mb-8 bg-mantle border border-surface0 rounded-xl px-5 py-3">
          <div>
            <span className="text-overlay0 text-xs uppercase tracking-wider">Turn</span>
            <span className="ml-2 text-mauve font-bold">{stats.gameState.current_turn}</span>
          </div>
          <div>
            <span className="text-overlay0 text-xs uppercase tracking-wider">Year</span>
            <span className="ml-2 text-mauve font-bold">{stats.gameState.current_year}</span>
          </div>
          {hasSystem(rules, "supreme") && (
            <div>
              <span className="text-overlay0 text-xs uppercase tracking-wider"><T>Shogun</T></span>
              <span className="ml-2 text-text font-medium">{stats.gameState.shogun_clan || "—"}</span>
            </div>
          )}
          <div className="ml-auto flex items-center gap-2">
            <Badge variant={stats.gameState.locked ? "red" : "green"}>
              {stats.gameState.locked ? "Locked" : "Open"}
            </Badge>
            <span className="text-overlay0 text-xs">
              ⚠ Bot restart required to apply lock changes
            </span>
          </div>
        </div>
      )}

      {/* Stat cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <StatCard label={translate("Clans", rules)} value={stats.clanCount} accent="text-mauve" />
        <StatCard
          label="Characters"
          value={stats.characterCounts.active}
          sub={[
            hasSystem(rules, "captivity") && `${stats.characterCounts.captured} captured`,
            `${stats.characterCounts.dead} dead`,
          ].filter(Boolean).join(" · ")}
          accent="text-green"
        />
        <StatCard label="Provinces" value={stats.provinceCount} accent="text-blue" />
        <StatCard label="Armies" value={stats.armyCount} accent="text-peach" />
      </div>

      {/* Recent activity */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-mantle border border-surface0 rounded-xl p-5">
          <h2 className="text-text font-medium mb-4">Recent Missions</h2>
          {stats.recentMissions.length === 0 ? (
            <p className="text-subtext0 text-sm">No missions logged yet.</p>
          ) : (
            <div className="space-y-2">
              {stats.recentMissions.map((m: MissionLogEntry) => (
                <div key={`${m.character_name}-${m.turn}-${m.year}`} className="flex justify-between text-sm">
                  <div>
                    <span className="text-text">{m.character_name}</span>
                    <span className="text-overlay0 mx-1">·</span>
                    <span className="text-subtext0">{m.mission}</span>
                  </div>
                  <span className="text-overlay0 text-xs">
                    Turn {m.turn} / {m.year}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-mantle border border-surface0 rounded-xl p-5">
          <h2 className="text-text font-medium mb-4"><T>Recent Clan Activity</T></h2>
          {stats.recentClanLog.length === 0 ? (
            <p className="text-subtext0 text-sm"><T>No clan activity logged yet.</T></p>
          ) : (
            <div className="space-y-2">
              {stats.recentClanLog.map((c: ClanLogEntry) => (
                <div key={`${c.clan}-${c.turn}-${c.year}`} className="flex justify-between text-sm">
                  <div>
                    <span className="text-text">{c.clan}</span>
                    <span className="text-overlay0 mx-1">·</span>
                    <span className="text-subtext0">{c.mon} <T>mon</T> · {c.provinces} provinces</span>
                  </div>
                  <span className="text-overlay0 text-xs">
                    Turn {c.turn} / {c.year}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
