import { createContext, useContext, useMemo, useState, type ReactNode } from "react";
import { readFxEnabled, supportsWebGL, writeFxEnabled } from "./prefs";

type VisualValue = {
  fx: boolean;
  setFx: (on: boolean) => void;
  webgl: boolean;
};

const VisualContext = createContext<VisualValue | null>(null);

export function VisualProvider({ children }: { children: ReactNode }) {
  const [fx, setFxState] = useState(readFxEnabled);
  const webgl = useMemo(() => (typeof window === "undefined" ? false : supportsWebGL()), []);

  const value = useMemo<VisualValue>(
    () => ({
      fx,
      webgl,
      setFx: (on) => {
        setFxState(on);
        writeFxEnabled(on);
      },
    }),
    [fx, webgl],
  );

  return <VisualContext.Provider value={value}>{children}</VisualContext.Provider>;
}

export function useVisual() {
  const value = useContext(VisualContext);
  if (!value) throw new Error("VisualProvider missing");
  return value;
}
