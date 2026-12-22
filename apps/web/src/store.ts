import { createContext, useContext } from "react";
import type { Merchant } from "./api/merchants";

export type OptimizeRecord = {
  id: string;
  merchant: string;
  title: string;
  at: string;
};

export type StoreValue = {
  records: OptimizeRecord[];
  addRecord: (record: Omit<OptimizeRecord, "id" | "at">) => void;
  merchants: Merchant[];
  merchantId: string;
  merchant: Merchant | null;
  setMerchantId: (id: string) => void;
  merchantsLoading: boolean;
};

export const StoreContext = createContext<StoreValue | null>(null);

export function useStore() {
  const value = useContext(StoreContext);
  if (!value) throw new Error("StoreProvider missing");
  return value;
}

export function useMerchant() {
  const value = useStore();
  return {
    merchants: value.merchants,
    merchantId: value.merchantId,
    merchant: value.merchant,
    setMerchantId: value.setMerchantId,
    loading: value.merchantsLoading,
  };
}
