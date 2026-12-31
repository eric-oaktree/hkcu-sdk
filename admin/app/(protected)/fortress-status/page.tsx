import { listFortressStatus } from "@/lib/actions/fortress-status";
import FortressClient from "./FortressClient";

export default async function FortressStatusPage() {
  const rows = await listFortressStatus();
  return <FortressClient rows={rows} />;
}
