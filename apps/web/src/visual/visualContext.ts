import { createContext, useContext } from "react";

export type VisualValue = {
  fx: boolean;
  setFx: (on: boolean) => void;
  webgl: boolean;
};

export const VisualContext = createContext<VisualValue | null>(null);

export function useVisual() {
  const value = useContext(VisualContext);
  if (!value) throw new Error("VisualProvider missing");
  return value;
}
