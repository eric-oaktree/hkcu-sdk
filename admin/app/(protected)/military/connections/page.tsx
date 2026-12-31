import { listProvinceConnections } from "@/lib/actions/province-connections";
import ProvinceConnectionsClient from "./ProvinceConnectionsClient";

export default async function ProvinceConnectionsPage() {
  const rows = await listProvinceConnections();
  return <ProvinceConnectionsClient rows={rows} />;
}
