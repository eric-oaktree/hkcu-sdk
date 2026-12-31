import getDb from "@/lib/db";
import MapClient from "./MapClient";
import type { MapData } from "./types";

export const metadata = { title: "Map — Hegemon" };
export const dynamic = "force-dynamic";

export default async function MapPage() {
  const sql = getDb();

  const [provinces, connections, fortresses, clans, terrain] = await Promise.all([
    sql`SELECT province_name, province_owner, controlled_by, province_terrain, map_x, map_y FROM provinces`,
    sql`SELECT province_a, province_b, has_river, has_crossing, mountain FROM province_connections`,
    sql`SELECT province_name, fortress_level FROM fortress_status WHERE fortress_level > 0`,
    sql`SELECT clan_name, color FROM clans WHERE color IS NOT NULL`,
    sql`SELECT terrain_name, emoji FROM terrain_types`,
  ]);

  const fortressByProvince = new Map(
    fortresses.map(f => [f.province_name as string, Number(f.fortress_level)])
  );

  const data: MapData = {
    nodes: provinces.map(p => ({
      id: p.province_name as string,
      owner: (p.province_owner as string) ?? "",
      controller: (p.controlled_by as string) ?? "",
      terrain: (p.province_terrain as string) ?? "Plains",
      fortress: fortressByProvince.get(p.province_name as string) ?? 0,
      position:
        p.map_x == null || p.map_y == null ? null : [Number(p.map_x), Number(p.map_y)],
    })),
    links: connections
      .filter(c => c.province_a && c.province_b)
      .map(c => ({
        source: c.province_a as string,
        target: c.province_b as string,
        has_river: Boolean(c.has_river),
        has_crossing: Boolean(c.has_crossing),
        has_mountain: Boolean(c.mountain),
      })),
    terrain_emoji: Object.fromEntries(
      terrain.map(t => [t.terrain_name as string, t.emoji as string])
    ),
    clan_colors: Object.fromEntries(
      clans.map(c => [c.clan_name as string, c.color as string])
    ),
  };

  return (
    <div className="h-[calc(100vh-4rem)] w-full">
      <MapClient data={data} />
    </div>
  );
}
