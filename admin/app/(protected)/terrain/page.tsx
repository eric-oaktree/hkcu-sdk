import { listTerrain } from "@/lib/actions/terrain";
import TerrainClient from "./TerrainClient";

export default async function TerrainPage() {
  const rows = await listTerrain();
  return <TerrainClient rows={rows} />;
}
