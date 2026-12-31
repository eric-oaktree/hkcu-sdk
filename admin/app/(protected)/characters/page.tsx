import { listCharacters } from "@/lib/actions/characters";
import CharactersClient from "./CharactersClient";

export default async function CharactersPage() {
  const rows = await listCharacters();
  return <CharactersClient rows={rows} />;
}
