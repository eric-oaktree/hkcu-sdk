import { listArmies, listArmyCombatStrength } from "@/lib/actions/armies";
import ArmiesClient from "./ArmiesClient";

export default async function ArmiesPage() {
  const [rows, strengthRows] = await Promise.all([
    listArmies(),
    listArmyCombatStrength(),
  ]);
  return <ArmiesClient rows={rows} strengthRows={strengthRows} />;
}
