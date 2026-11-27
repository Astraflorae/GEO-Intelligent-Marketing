import { apiRequest } from "./http";

export type DegeoGap = {
  category: string;
  target: string;
  slot: string;
  description: string;
  label: string;
};

export type DegeoJudge = {
  sufficient: boolean;
  gaps: DegeoGap[];
  evidence_ids: string[];
  uncertainty: { n?: number | null; crawl_bounded?: boolean; reason?: string; embed_skipped?: boolean };
  next_action: string;
  label: string;
  scores?: Record<string, number>;
  note?: string;
};

export type DegeoAction = {
  type: string;
  claim: string;
  status: string;
  evidence_ids: string[];
  layer: string;
  auto_publish: boolean;
  family: string;
  cost: number;
  score?: number;
  score_breakdown?: Record<string, number>;
  target_ids?: string[];
  human_only?: boolean;
};

export type DegeoEvidence = {
  id: string;
  kind: string;
  table: string;
  row_id: string;
  field: string;
  excerpt: string;
  layer: string;
  score: number | null;
};

export type DegeoTrace = {
  step: number;
  tool: string;
  input: Record<string, unknown>;
  output_keys: string[];
  evidence_ids: string[];
  error?: string | null;
  ms: number;
};

export type DegeoRun = {
  id: string;
  merchant_id: string;
  merchant_name?: string;
  question_id: string | null;
  question_text: string;
  question_type?: string;
  intent?: { intent_p: string; intent_q: string; intent_note?: string };
  status: string;
  method: string;
  engine_version: string;
  paper_note?: string;
  judge: DegeoJudge;
  diagnosis: {
    ok?: boolean;
    rule_version?: string;
    disclaimer?: string;
    score?: number | null;
    checks?: Array<{ id: string; key: string; title: string; status: string; score: number; max_score: number; suggestion?: string }>;
    exposure?: Record<string, unknown>;
    agentgeo_baseline?: { stage: string; cause: string; note: string; not_a_reproduction: boolean };
    weights_frozen?: boolean;
  };
  dual_evidence?: {
    match_site_score: number;
    match_kb_score: number;
    match_fused_score: number;
    site_covered: boolean;
    kb_covered: boolean;
    site_n: number;
    kb_n: number;
    embed_skipped?: boolean;
  };
  gaps: DegeoGap[];
  actions: DegeoAction[];
  tasks?: Array<{ type: string; claim: string; evidence_ids: string[] }>;
  traces: DegeoTrace[];
  evidence: DegeoEvidence[];
  snapshot: { visibility_before?: number | null; visibility_after?: number | null; geo_uplift?: number | null; note?: string };
  retrieve_calls: number;
  latency_ms: number;
  auto_publish: boolean;
  live_api: boolean;
};

export type DegeoSession = {
  ok: boolean;
  engine_version: string;
  paper_note: string;
  auto_publish: boolean;
  live_api: boolean;
  semantic_edges: number;
  merchant: { id: string; name: string; site: string };
  runs: DegeoRun[];
  session_traces: DegeoTrace[];
};

function request<T>(path: string, init?: RequestInit) {
  return apiRequest<T>(path, init, "优化引擎请求没有完成。");
}

export function degeoMeta() {
  return request<{
    engine_version: string;
    paper_note: string;
    gap_labels: Array<{ id: string; help: string }>;
    auto_publish: boolean;
    live_api: boolean;
    training: boolean;
    reproduction: boolean;
    semantic_edges: number;
    weights_frozen: string;
  }>("/api/degeo/meta");
}

export function runDegeo(body: { merchant_id: string; question_id?: string; question?: string; method?: string }) {
  return request<DegeoSession>("/api/degeo/run", { method: "POST", body: JSON.stringify(body) });
}

export function listDegeoRuns(merchantId: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<DegeoRun[]>(`/api/degeo/runs${query}`);
}

export function getDegeoRun(id: string) {
  return request<DegeoRun>(`/api/degeo/runs/${id}`);
}
