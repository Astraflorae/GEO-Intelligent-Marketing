import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { listMerchants, type Merchant } from "./api/merchants";
import { readMerchantQuery, readStoredMerchantId, storeMerchantId, writeMerchantQuery } from "./merchant";

export type OptimizeRecord = {
  id: string;
  merchant: string;
  title: string;
  at: string;
};

type StoreValue = {
  records: OptimizeRecord[];
  addRecord: (record: Omit<OptimizeRecord, "id" | "at">) => void;
  merchants: Merchant[];
  merchantId: string;
  merchant: Merchant | null;
  setMerchantId: (id: string) => void;
  merchantsLoading: boolean;
};

const StoreContext = createContext<StoreValue | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [records, setRecords] = useState<OptimizeRecord[]>([]);
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantIdState] = useState("");
  const [merchantsLoading, setMerchantsLoading] = useState(true);

  useEffect(() => {
    listMerchants({})
      .then((rows) => {
        setMerchants(rows);
        const fromUrl = readMerchantQuery(new URLSearchParams(window.location.search));
        const stored = readStoredMerchantId();
        const next = fromUrl || stored || "";
        setMerchantIdState((current) => current || next);
        if (!fromUrl && next) {
          const params = writeMerchantQuery(new URLSearchParams(window.location.search), next);
          const qs = params.toString();
          const href = `${window.location.pathname}${qs ? `?${qs}` : ""}${window.location.hash}`;
          navigate(href, { replace: true });
        }
      })
      .catch(() => setMerchants([]))
      .finally(() => setMerchantsLoading(false));
  }, [navigate]);

  useEffect(() => {
    const fromUrl = readMerchantQuery(new URLSearchParams(location.search));
    if (fromUrl && fromUrl !== merchantId) setMerchantIdState(fromUrl);
  }, [location.search, merchantId]);

  const setMerchantId = useCallback(
    (id: string) => {
      setMerchantIdState(id);
      storeMerchantId(id);
      const next = writeMerchantQuery(new URLSearchParams(location.search), id);
      const qs = next.toString();
      const href = `${location.pathname}${qs ? `?${qs}` : ""}${location.hash}`;
      const current = `${location.pathname}${location.search}${location.hash}`;
      if (href !== current) navigate(href, { replace: true });
    },
    [location.hash, location.pathname, location.search, navigate],
  );

  const merchant = merchants.find((item) => item.id === merchantId) || null;

  const value = useMemo<StoreValue>(
    () => ({
      records,
      addRecord: (record) => {
        const at = new Date().toLocaleString("zh-CN", { hour12: false });
        setRecords((current) => [{ ...record, id: `${Date.now()}`, at }, ...current]);
      },
      merchants,
      merchantId,
      merchant,
      setMerchantId,
      merchantsLoading,
    }),
    [merchant, merchantId, merchants, merchantsLoading, records, setMerchantId],
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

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
