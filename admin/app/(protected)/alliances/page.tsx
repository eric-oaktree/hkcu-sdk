import { listAlliances } from "@/lib/actions/alliances";
import AlliancesClient from "./AlliancesClient";

export default async function AlliancesPage() {
  const rows = await listAlliances();
  return <AlliancesClient rows={rows} />;
}
