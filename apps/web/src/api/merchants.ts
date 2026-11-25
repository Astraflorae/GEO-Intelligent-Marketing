export type Merchant = {
  id: string;
  name: string;
  industry: string;
  site: string;
  city: string;
  competitors: string[];
};

export type MerchantDraft = {
  name: string;
  industry: string;
  site: string;
  city: string;
  competitors: string[];
};

export function splitCompetitors(value: string) {
  const seen = new Set<string>();
  const names: string[] = [];
  for (const part of value.split(/[、,，;；\n]/)) {
    const name = part.trim();
    if (!name || seen.has(name)) continue;
    seen.add(name);
    names.push(name);
  }
  return names;
}

import { apiRequest } from "./http";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, init, "商家请求没有完成。");
}

export function listMerchants(params: { q?: string; industry?: string }) {
  const search = new URLSearchParams();
  if (params.q) search.set("q", params.q);
  if (params.industry) search.set("industry", params.industry);
  const query = search.toString();
  return request<Merchant[]>(`/api/merchants${query ? `?${query}` : ""}`);
}

export function createMerchant(draft: MerchantDraft) {
  return request<Merchant>("/api/merchants", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
}

export function updateMerchant(id: string, draft: MerchantDraft) {
  return request<Merchant>(`/api/merchants/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(draft),
  });
}

export function merchantCount() {
  return request<{ total: number }>("/api/merchants/count");
}

export type MerchantRelations = {
  merchant_id: string;
  library_id: string | null;
  knowledge_items: number;
  confirmed_items: number;
  trusted_items: number;
  attention_items: number;
  passages: number;
  crawl_jobs: number;
  monitoring_tasks: number;
  diagnosis_reports: number;
  conversations?: number;
  retrieval_queries?: number;
  blockers: string[];
  deleted?: string[];
  kept?: string[];
  detail: string;
};

export type MerchantImpact = {
  merchant_count: number;
  names: string[];
  knowledge_items: number;
  passages: number;
  crawl_jobs: number;
  diagnosis_reports: number;
  monitoring_tasks: number;
  conversations: number;
  retrieval_queries: number;
  deleted: string[];
  kept: string[];
  note: string;
};

export function getMerchantRelations(id: string) {
  return request<MerchantRelations>(`/api/merchants/${id}/relations`);
}

export function deleteMerchant(id: string) {
  return request<void>(`/api/merchants/${id}`, { method: "DELETE" });
}

export function merchantImpact(ids: string[]) {
  return request<MerchantImpact>("/api/merchants/impact", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ merchant_ids: ids }),
  });
}

export function batchDeleteMerchants(ids: string[], confirm: string) {
  return request<{ deleted: number; impact: MerchantImpact }>("/api/merchants/batch-delete", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ merchant_ids: ids, confirm }),
  });
}

export function clearAllMerchants(confirm: string) {
  return request<{ deleted: number; impact: MerchantImpact }>("/api/merchants/clear", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirm }),
  });
}
