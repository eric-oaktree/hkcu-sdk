"use client";
import { useActionState } from "react";
import { updateGameState } from "@/lib/actions/game-state";
import Badge from "@/components/ui/Badge";
import { T, usePack } from "@/components/ui/Pack";

type GameState = {
  current_turn: number;
  current_year: number;
  shogun_clan: string;
  locked: boolean;
};

export default function GameStateClient({ state }: { state: GameState }) {
  const { has } = usePack();
  const [result, action, pending] = useActionState(updateGameState, undefined);

  const f = "w-full bg-surface0 border border-surface1 rounded-lg px-3 py-2 text-text text-sm focus:outline-none focus:border-mauve";
  const l = "block text-xs font-medium text-overlay0 mb-1";

  return (
    <div>
      <div className="flex items-center gap-4 mb-6">
        <h1 className="text-2xl font-semibold text-text">Game State</h1>
        <Badge variant={state.locked ? "red" : "green"}>
          {state.locked ? "Locked" : "Open"}
        </Badge>
      </div>

      <div className="bg-mantle border border-surface0 rounded-xl p-6 max-w-md">
        <form action={action} className="space-y-5">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className={l}>Turn</label>
              <input
                name="current_turn"
                type="number"
                defaultValue={state.current_turn}
                min={1}
                className={f}
              />
            </div>
            <div>
              <label className={l}>Year</label>
              <input
                name="current_year"
                type="number"
                defaultValue={state.current_year}
                className={f}
              />
            </div>
          </div>

          <div className={has("supreme") ? undefined : "hidden"}>
            <label className={l}><T>Shogun Clan</T></label>
            <input
              name="shogun_clan"
              defaultValue={state.shogun_clan}
              className={f}
              placeholder="None"
            />
          </div>

          <div className="flex items-center justify-between bg-surface0 border border-surface1 rounded-lg px-3 py-2.5">
            <div>
              <p className="text-sm text-text">Game Locked</p>
              <p className="text-xs text-overlay0">Bot restart required to apply</p>
            </div>
            <label className="relative inline-flex items-center cursor-pointer">
              <input
                name="locked"
                type="checkbox"
                defaultChecked={state.locked}
                className="sr-only peer"
              />
              <div className="w-10 h-5 bg-surface1 peer-focus:outline-none rounded-full peer peer-checked:bg-mauve transition-colors" />
              <div className="absolute left-0.5 top-0.5 bg-white w-4 h-4 rounded-full transition-transform peer-checked:translate-x-5" />
            </label>
          </div>

          {result?.error && (
            <p className="text-red text-sm">{result.error}</p>
          )}

          <button
            type="submit"
            disabled={pending}
            className="w-full bg-mauve text-crust text-sm font-medium py-2 rounded-lg hover:bg-mauve/90 disabled:opacity-50 transition-colors"
          >
            {pending ? "Saving…" : "Save Changes"}
          </button>
        </form>
      </div>
    </div>
  );
}
