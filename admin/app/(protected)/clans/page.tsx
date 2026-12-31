import { listClans } from "@/lib/actions/clans";
import ClansClient from "./ClansClient";

export default async function ClansPage() {
  const rows = await listClans();
  return <ClansClient rows={rows} />;
}
