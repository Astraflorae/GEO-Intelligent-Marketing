export type CrawlPage = {
  id: string;
  url: string;
  final_url: string;
  redirect_chain: string;
  title: string;
  summary: string;
  status: "ok" | "failed";
  error_message: string;
  extract_mode: string;
  depth: number;
  created_at: string;
};

export type CrawlJob = {
  id: string;
  library_id: string;
  merchant_id: string;
  requested_url: string;
  status: "running" | "completed" | "failed" | "cancelled";
  current_step: string;
  pages_found: number;
  pages_done: number;
  pages_wait?: number;
  pages_running?: number;
  pages_ok?: number;
  pages_fail?: number;
  pages_skipped?: number;
  current_url?: string;
  current_stage?: string;
  concurrency_mode?: string;
  concurrency_limit?: number;
  elapsed_ms?: number;
  eta_ms?: number;
  items_written?: number;
  timings?: Record<string, number>;
  error_message: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  pages: CrawlPage[];
};

export type KnowledgeItem = {
  id: string;
  library_id: string;
  job_id: string | null;
  page_id: string | null;
  kind: string;
  kind_label: string;
  content: string;
  source_url: string;
  evidence: string;
  review_status: "pending" | "confirmed" | "rejected" | "needs_review";
  trust_status: "extracted" | "conflict" | "manual";
  version: number;
  extracted_at: string;
  updated_at: string;
  source_class: string;
  credibility_score: number;
  credibility_reasons: { code: string; delta: number }[];
  freshness_status: string;
  freshness_days: number;
  conflict_group_id: string | null;
  display_label: string;
  section_title?: string;
  section_path?: string;
  entity_key?: string;
  admission_tier?: number;
  admission_label?: string;
};

export type KnowledgeConflict = {
  id: string;
  library_id: string;
  kind: string;
  kind_label: string;
  item_ids: string[];
  normalized_values: string[];
  created_at: string;
  resolved_at: string | null;
};

export type KnowledgeGraphPage = {
  id: string;
  url: string;
  final_url: string;
  title: string;
  display_title?: string;
  summary: string;
  status: string;
  error_message: string;
  extract_mode: string;
  item_count: number;
  kinds: Record<string, number>;
};

export type KnowledgeGraphEvidence = {
  item_id: string;
  snippet: string;
  source_url: string;
  credibility: number;
  section_title: string;
  content: string;
};

export type KnowledgeGraphEntity = {
  id: string;
  category_key: string;
  kind: string;
  kind_label: string;
  label: string;
  entity_key: string;
  count: number;
  credibility: number;
  evidence: KnowledgeGraphEvidence[];
};

export type KnowledgeGraphCategory = {
  key: string;
  title: string;
  count: number;
  kind: string;
};

export type KnowledgeGraphPayload = {
  merchant_id: string;
  merchant_name: string;
  site: string;
  library_id: string | null;
  job_id: string | null;
  job_status: string;
  job_step: string;
  requested_url: string;
  current_url: string;
  current_stage: string;
  pages_found: number;
  pages_done: number;
  pages_running: number;
  pages_ok: number;
  pages_fail: number;
  items_written: number;
  item_total: number;
  manual_count: number;
  orphan_count: number;
  pages: KnowledgeGraphPage[];
  conflicts: KnowledgeConflict[];
  processing: boolean;
  semantic_edges: number;
  crawl_edges: number;
  category_edges?: number;
  categories?: KnowledgeGraphCategory[];
  entities?: KnowledgeGraphEntity[];
};

export type KnowledgeLibrary = {
  merchant_id: string;
  merchant_name: string;
  site: string;
  library_id: string | null;
  updated_at: string | null;
  counts: Record<string, number>;
  kinds: { key: string; title: string; count: number; absent: boolean }[];
  latest_job: CrawlJob | null;
  passage_count: number;
  job_count: number;
};

import { apiRequest } from "./http";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, init, "知识库请求没有完成。");
}

export function getLibrary(merchantId: string) {
  return request<KnowledgeLibrary>(`/api/knowledge/library?merchant_id=${encodeURIComponent(merchantId)}`);
}

export function listJobs(merchantId: string) {
  return request<CrawlJob[]>(`/api/knowledge/jobs?merchant_id=${encodeURIComponent(merchantId)}`);
}

export function getJob(id: string) {
  return request<CrawlJob>(`/api/knowledge/jobs/${id}`);
}

export function startJob(merchantId: string, options?: { concurrency_mode?: string; concurrency_target?: number }) {
  return request<CrawlJob>("/api/knowledge/jobs", {
    method: "POST",
    body: JSON.stringify({
      merchant_id: merchantId,
      concurrency_mode: options?.concurrency_mode ?? "adaptive",
      concurrency_target: options?.concurrency_target ?? 4,
    }),
  });
}

export function cancelJob(id: string) {
  return request<CrawlJob>(`/api/knowledge/jobs/${id}/cancel`, { method: "POST" });
}

export function retryFailedJob(id: string) {
  return request<CrawlJob>(`/api/knowledge/jobs/${id}/retry-failed`, { method: "POST" });
}

export function deleteJob(id: string) {
  return request<void>(`/api/knowledge/jobs/${id}`, { method: "DELETE" });
}

export function getKnowledgeGraph(merchantId: string, jobId?: string) {
  const search = new URLSearchParams({ merchant_id: merchantId });
  if (jobId) search.set("job_id", jobId);
  return request<KnowledgeGraphPayload>(`/api/knowledge/graph?${search.toString()}`);
}

export function listItems(
  merchantId: string,
  filters: {
    item_ids?: string[];
    kind?: string;
    status?: string;
    q?: string;
    attention?: boolean;
    freshness?: string;
    source_class?: string;
    min_credibility?: number;
    section?: string;
    page_id?: string;
    orphans?: boolean;
    tier?: number;
  },
) {
  const search = new URLSearchParams({ merchant_id: merchantId });
  if (filters.item_ids?.length === 0) return Promise.resolve<KnowledgeItem[]>([]);
  filters.item_ids?.forEach((id) => search.append("item_ids", id));
  if (filters.kind) search.set("kind", filters.kind);
  if (filters.status) search.set("status", filters.status);
  if (filters.q) search.set("q", filters.q);
  if (filters.section) search.set("section", filters.section);
  if (filters.attention) search.set("attention", "true");
  if (filters.freshness) search.set("freshness", filters.freshness);
  if (filters.source_class) search.set("source_class", filters.source_class);
  if (filters.min_credibility) search.set("min_credibility", String(filters.min_credibility));
  if (filters.page_id) search.set("page_id", filters.page_id);
  if (filters.orphans) search.set("orphans", "true");
  if (filters.tier) search.set("tier", String(filters.tier));
  return request<KnowledgeItem[]>(`/api/knowledge/items?${search.toString()}`);
}

export function reviewItems(ids: string[], reviewStatus: string, confirm = "") {
  return request<{ updated: number; review_status: string; all_pending_untouched: boolean }>("/api/knowledge/items/batch-review", {
    method: "POST",
    body: JSON.stringify({ item_ids: ids, review_status: reviewStatus, confirm }),
  });
}

export function listConflicts(merchantId: string) {
  return request<KnowledgeConflict[]>(`/api/knowledge/conflicts?merchant_id=${encodeURIComponent(merchantId)}`);
}

export function createItem(input: { merchant_id: string; kind: string; content: string; source_url?: string; evidence?: string }) {
  return request<KnowledgeItem>("/api/knowledge/items", { method: "POST", body: JSON.stringify(input) });
}

export function updateItem(id: string, input: { content?: string; review_status?: string }) {
  return request<KnowledgeItem>(`/api/knowledge/items/${id}`, { method: "PUT", body: JSON.stringify(input) });
}

export function deleteItem(id: string) {
  return request<void>(`/api/knowledge/items/${id}`, { method: "DELETE" });
}

export function deleteItems(ids: string[], confirm = "") {
  return request<{ deleted: number; confirmed: number }>("/api/knowledge/items/batch-delete", {
    method: "POST",
    body: JSON.stringify({ item_ids: ids, confirm }),
  });
}

export function clearLibrary(merchantId: string, scope: "items" | "passages" | "crawls" | "all", confirm: string) {
  return request<{
    scope: string;
    deleted_items: number;
    deleted_passages: number;
    deleted_jobs: number;
    deleted_library: boolean;
    kept_confirmed_items: number;
    note: string;
  }>("/api/knowledge/library/clear", {
    method: "POST",
    body: JSON.stringify({ merchant_id: merchantId, scope, confirm }),
  });
}
