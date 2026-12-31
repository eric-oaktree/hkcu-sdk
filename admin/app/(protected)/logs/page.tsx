import { listMissionLog, listCharacterLog, listClanLog } from "@/lib/actions/logs";
import LogsClient from "./LogsClient";

export default async function LogsPage() {
  const [missionRows, characterRows, clanRows] = await Promise.all([
    listMissionLog(),
    listCharacterLog(),
    listClanLog(),
  ]);

  return (
    <LogsClient
      missionRows={missionRows}
      characterRows={characterRows}
      clanRows={clanRows}
    />
  );
}
