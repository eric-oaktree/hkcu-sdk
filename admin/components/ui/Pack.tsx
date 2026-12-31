"use client";
import { createContext, useContext } from "react";
import { hasSystem, translate, type PackRules } from "@/lib/pack";

const PackContext = createContext<PackRules | null>(null);

export function PackProvider({ rules, children }: { rules: PackRules | null; children: React.ReactNode }) {
  return <PackContext.Provider value={rules}>{children}</PackContext.Provider>;
}

/** The pack's wording (t) and whether it uses a system (has). */
export function usePack() {
  const rules = useContext(PackContext);
  return {
    rules,
    t: (text: string) => translate(text, rules),
    has: (system: string) => hasSystem(rules, system),
  };
}

/** Text in the pack's words. */
export function T({ children }: { children: string }) {
  return <>{usePack().t(children)}</>;
}
