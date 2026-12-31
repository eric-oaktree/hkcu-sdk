import { listProvinces } from "@/lib/actions/provinces";
import ProvincesClient from "./ProvincesClient";

export default async function ProvincesPage() {
  const rows = await listProvinces();
  return <ProvincesClient rows={rows} />;
}
