export const MERCHANT_STORAGE_KEY = "jianyin-merchant-id";

export function readMerchantQuery(search: URLSearchParams): string {
  return (search.get("merchant_id") || search.get("merchant") || "").trim();
}

export function writeMerchantQuery(search: URLSearchParams, merchantId: string): URLSearchParams {
  const next = new URLSearchParams(search);
  if (readMerchantQuery(search) !== merchantId) next.delete("claim_run");
  if (merchantId) {
    next.set("merchant_id", merchantId);
    next.set("merchant", merchantId);
  } else {
    next.delete("merchant_id");
    next.delete("merchant");
  }
  return next;
}

export function readStoredMerchantId(): string {
  try {
    return (window.localStorage.getItem(MERCHANT_STORAGE_KEY) || "").trim();
  } catch {
    return "";
  }
}

export function storeMerchantId(merchantId: string): void {
  try {
    if (merchantId) window.localStorage.setItem(MERCHANT_STORAGE_KEY, merchantId);
    else window.localStorage.removeItem(MERCHANT_STORAGE_KEY);
  } catch {
    /* ignore */
  }
}
