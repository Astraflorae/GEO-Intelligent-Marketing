export type RetrievalHit = {
  rank: number;
  item_id: string;
  merchant_id: string;
  merchant_name: string;
  kind: string;
  kind_label: string;
  content: string;
  review_status: "pending" | "confirmed" | "rejected" | "needs_review";
  trust_status: string;
  source_url: string;
  evidence: string;
  extracted_at: string;
  updated_at: string;
  score: number;
  matched_terms: string[];
  source_kind?: "item" | "passage" | string;
  match_method?: "keyword" | "vector" | "hybrid" | string;
  snippet?: string;
  source_class?: string;
  credibility_score?: number;
  freshness_status?: string;
};

export type RetrievalResult = {
  question: string;
  merchant_hint: string;
  kind_hints: string[];
  keywords: string[];
  result_count: number;
  message: string;
  mode?: string;
  elapsed_ms?: number;
  hits: RetrievalHit[];
  diagnostics?: {
    structured_candidates?: number;
    structured_after_filter?: number;
    keyword_passages?: number;
    vector_passages?: number;
    embed_status?: string;
    dropped?: { item_id?: string; reason?: string }[];
  } | null;
};

export type RetrievalHistory = {
  id: string;
  question: string;
  merchant_id: string | null;
  kind: string;
  confirmed_only: boolean;
  result_count: number;
  created_at: string;
  mode?: string;
};

export type HitDetail = {
  item_id: string;
  source_kind: string;
  content: string;
  evidence: string;
  source_url: string;
  snippet: string;
  credibility_score: number;
  freshness_status: string;
  source_class: string;
  extracted_at: string | null;
  updated_at: string | null;
};

async function readError(response: Response) {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    return "检索服务返回了无法识别的结果。";
  }
  return "检索没有完成。";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!response.ok) throw new Error(await readError(response));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function searchKnowledge(input: {
  question: string;
  merchant_id?: string;
  kind?: string;
  confirmed_only?: boolean;
  mode?: string;
  debug?: boolean;
}) {
  return request<RetrievalResult>("/api/retrieval/search", { method: "POST", body: JSON.stringify(input) });
}

export function getRetrievalHit(id: string, sourceKind: string) {
  return request<HitDetail>(`/api/retrieval/hits/${id}?source_kind=${encodeURIComponent(sourceKind)}`);
}

export function listRetrievalHistory(merchantId?: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<RetrievalHistory[]>(`/api/retrieval/history${query}`);
}

export function deleteRetrievalHistory(id: string) {
  return request<void>(`/api/retrieval/history/${id}`, { method: "DELETE" });
}

export function batchDeleteRetrievalHistory(ids: string[]) {
  return request<{ deleted: number }>("/api/retrieval/history/batch-delete", {
    method: "POST",
    body: JSON.stringify({ query_ids: ids }),
  });
}

export function clearRetrievalHistory(confirm: string, merchantId?: string) {
  return request<{ deleted: number }>("/api/retrieval/history/clear", {
    method: "POST",
    body: JSON.stringify({ confirm, merchant_id: merchantId || undefined }),
  });
}
