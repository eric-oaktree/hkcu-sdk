import { listRallyPeasants } from "@/lib/actions/rally-peasants";
import RallyPeasantsClient from "./RallyPeasantsClient";

export default async function RallyPeasantsPage() {
  const rows = await listRallyPeasants();
  return <RallyPeasantsClient rows={rows} />;
}
