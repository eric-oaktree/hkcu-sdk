import { listDiploQueue } from "@/lib/actions/diplo-queue";
import DiploQueueClient from "./DiploQueueClient";

export default async function DiploQueuePage() {
  const rows = await listDiploQueue();
  return <DiploQueueClient rows={rows} />;
}
