import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

export type OptimizeRecord = {
  id: string;
  merchant: string;
  title: string;
  at: string;
};

type StoreValue = {
  records: OptimizeRecord[];
  addRecord: (record: Omit<OptimizeRecord, "id" | "at">) => void;
};

const StoreContext = createContext<StoreValue | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [records, setRecords] = useState<OptimizeRecord[]>([]);

  const value = useMemo<StoreValue>(
    () => ({
      records,
      addRecord: (record) => {
        const at = new Date().toLocaleString("zh-CN", { hour12: false });
        setRecords((current) => [{ ...record, id: `${Date.now()}`, at }, ...current]);
      },
    }),
    [records],
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

export function useStore() {
  const value = useContext(StoreContext);
  if (!value) throw new Error("StoreProvider missing");
  return value;
}
