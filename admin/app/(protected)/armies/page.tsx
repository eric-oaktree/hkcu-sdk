import { listArmies, listArmyCombatStrength } from "@/lib/actions/armies";
import { listUnitTypes } from "@/lib/actions/unit-types";
import ArmiesClient from "./ArmiesClient";

export default async function ArmiesPage() {
  const [rows, strengthRows, unitTypes] = await Promise.all([
    listArmies(),
    listArmyCombatStrength(),
    listUnitTypes(),
  ]);
  return <ArmiesClient rows={rows} strengthRows={strengthRows} unitTypes={unitTypes} />;
}
