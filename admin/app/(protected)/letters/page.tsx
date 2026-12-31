import { listLetters } from "@/lib/actions/letters";
import LettersClient from "./LettersClient";

export default async function LettersPage() {
  const rows = await listLetters();
  return <LettersClient rows={rows} />;
}
