import { listKnowledge } from "@/lib/actions/knowledge";
import KnowledgeClient from "./KnowledgeClient";

export default async function KnowledgePage() {
  const rows = await listKnowledge();
  return <KnowledgeClient rows={rows} />;
}
