import { listMurderQueue } from "@/lib/actions/murder-queue";
import MurderQueueClient from "./MurderQueueClient";

export default async function MurderQueuePage() {
  const rows = await listMurderQueue();
  return <MurderQueueClient rows={rows} />;
}
