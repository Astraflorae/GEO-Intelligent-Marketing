import { useMemo, useState, type ReactNode } from "react";
import { readFxEnabled, supportsWebGL, writeFxEnabled } from "./prefs";
import { VisualContext, type VisualValue } from "./visualContext";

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
