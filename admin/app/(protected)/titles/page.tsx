import { listTitles } from "@/lib/actions/titles";
import TitlesClient from "./TitlesClient";

export default async function TitlesPage() {
  const rows = await listTitles();
  return <TitlesClient rows={rows} />;
}
