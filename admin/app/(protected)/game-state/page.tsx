import { getGameState } from "@/lib/actions/game-state";
import GameStateClient from "./GameStateClient";
import { redirect } from "next/navigation";

export default async function GameStatePage() {
  const state = await getGameState();
  if (!state) redirect("/");
  return <GameStateClient state={state as { current_turn: number; current_year: number; shogun_clan: string; locked: boolean }} />;
}
