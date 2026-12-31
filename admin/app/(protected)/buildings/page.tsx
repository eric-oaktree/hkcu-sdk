import { listBuildings } from "@/lib/actions/buildings";
import BuildingsClient from "./BuildingsClient";

export default async function BuildingsPage() {
  const rows = await listBuildings();
  return <BuildingsClient rows={rows} />;
}
