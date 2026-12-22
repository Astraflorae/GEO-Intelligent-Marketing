import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { listMerchants, type Merchant } from "./api/merchants";
import { readMerchantQuery, readStoredMerchantId, storeMerchantId, writeMerchantQuery } from "./merchant";
import { StoreContext, type StoreValue, type OptimizeRecord } from "./store";

export function StoreProvider({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [records, setRecords] = useState<OptimizeRecord[]>([]);
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const fromUrl = readMerchantQuery(new URLSearchParams(location.search));
  const [picked, setPicked] = useState(() => fromUrl || readStoredMerchantId());
  const merchantId = fromUrl || picked;
  const [merchantsLoading, setMerchantsLoading] = useState(true);

  // Keep the selection across links without a query. A direct URL takes
  // precedence immediately, before child components can load merchant data.
  const [lastQuery, setLastQuery] = useState(fromUrl);
  if (lastQuery !== fromUrl) {
    setLastQuery(fromUrl);
    if (fromUrl) setPicked(fromUrl);
  }

  useEffect(() => {
    let live = true;
    listMerchants({})
      .then((rows) => {
        if (live) setMerchants(rows);
      })
      .catch(() => { if (live) setMerchants([]); })
      .finally(() => { if (live) setMerchantsLoading(false); });
    return () => { live = false; };
  }, [location.pathname]);

  useEffect(() => {
    if (!fromUrl && picked) {
      const params = writeMerchantQuery(new URLSearchParams(location.search), picked);
      navigate(`${location.pathname}?${params}${location.hash}`, { replace: true });
    }
  }, [fromUrl, picked, location.search, location.pathname, location.hash, navigate]);

  const setMerchantId = useCallback(
    (id: string) => {
      setPicked(id);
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
