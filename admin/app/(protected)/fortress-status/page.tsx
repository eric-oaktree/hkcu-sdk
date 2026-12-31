import { listFortressStatus } from "@/lib/actions/fortress-status";
import { listUnitTypes } from "@/lib/actions/unit-types";
import FortressClient from "./FortressClient";

export default async function FortressStatusPage() {
  const [rows, unitTypes] = await Promise.all([listFortressStatus(), listUnitTypes()]);
  return <FortressClient rows={rows} unitTypes={unitTypes} />;
}
