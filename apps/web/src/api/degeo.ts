import { apiRequest } from "./http";

export type DegeoGap = {
  category: string;
  target: string;
  slot: string;
  kind?: string;
  description: string;
  label: string;
  verdict?: string;
};

export type DegeoJudge = {
  sufficient: boolean;
  gaps: DegeoGap[];
  evidence_ids: string[];
  uncertainty: { n?: number | null; crawl_bounded?: boolean; reason?: string; embed_skipped?: boolean; no_quality_score?: boolean };
  next_action: string;
  label: string;
  verdict?: string;
  merchant_headline?: string;
  scene?: string;
  scene_kind?: string;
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
  abc?: string;
  abc_label?: string;
  stream?: string;
  cost: number;
  score?: number;
  priority?: number;
  score_breakdown?: Record<string, number>;
  target_ids?: string[];
  human_only?: boolean;
  title?: string;
  scene?: string;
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

export type DegeoDoc = {
  id: string;
  table: string;
  kind: string;
  url: string;
  excerpt?: string;
  fact_supported?: boolean;
  evidence_id?: string;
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
  job_id?: string | null;
  merchant_name?: string;
  question_id: string | null;
  question_text: string;
  question_type?: string;
  scene?: string;
  verdict?: string;
  merchant_headline?: string;
  intent?: { intent_p: string; intent_q: string; intent_note?: string; scene?: string; scene_kind?: string };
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
    quality_available?: boolean;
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
    fact_site?: boolean;
    fact_kb?: boolean;
    scene?: string;
    scene_kind?: string;
    no_supply?: boolean;
    site_doc?: DegeoDoc | null;
    kb_doc?: DegeoDoc | null;
  };
  gaps: DegeoGap[];
  actions: DegeoAction[];
  tasks?: Array<{ type: string; abc?: string; title?: string; claim: string; evidence_ids: string[]; stream?: string; priority?: number; scene?: string }>;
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

export type DegeoTask = {
  id: string;
  merchant_id: string;
  job_id: string | null;
  abc: string;
  abc_label: string;
  action_type: string;
  scene: string;
  title: string;
  description: string;
  consumer_need: string;
  monitor_note: string;
  suggested_fix: string;
  target: string;
  priority: number;
  rationale: string;
  verify_later: string;
  status: string;
  status_label: string;
  evidence: string[];
  geo_uplift: null;
  effect_claimed: boolean;
  group?: string;
  group_label?: string;
  target_url?: string | null;
  content_instructions?: string;
  evidence_refs?: string[];
  objective?: string;
  acceptance_criteria?: string;
  extra?: {
    contributing_questions?: string[];
    contributing_scenes?: string[];
    unconfigured_platforms?: string[];
    monitor_scope?: string;
    [key: string]: unknown;
  };
  contributing_questions?: string[];
  contributing_scenes?: string[];
  unconfigured_platforms?: string[];
};

export type DegeoJob = {
  id: string;
  merchant_id: string;
  merchant_name?: string;
  batch_id: string | null;
  range_label?: string;
  task_count?: number;
  status: string;
  status_label?: string;
  current_step: string;
  pipeline: Array<{ index: number; name: string; status: string; detail: string }>;
  total: number;
  done: number;
  failed: number;
  progress: number;
  report: Record<string, unknown>;
  error_message: string;
  engine_version: string;
  engine_current?: string;
  stale_engine?: boolean;
  snapshot?: boolean;
  historic?: boolean;
  rerun?: boolean;
  presentation_note?: string;
  legacy_report?: boolean;
  created_at?: string;
  started_at?: string;
  finished_at?: string;
  auto_publish: boolean;
  live_api: boolean;
  geo_uplift: null;
  ok?: boolean;
};

function request<T>(path: string, init?: RequestInit) {
  return apiRequest<T>(path, init, "优化引擎请求没有完成。");
}

export function degeoMeta() {
  return request<{
    engine_version: string;
    paper_note: string;
    gap_labels: Array<{ id: string; help: string }>;
    scenes: string[];
    abc: Record<string, string>;
    pipeline: string[];
    auto_publish: boolean;
    live_api: boolean;
    training: boolean;
    reproduction: boolean;
    semantic_edges: number;
    weights_frozen: string;
    default_mode: string;
  }>("/api/degeo/meta");
}

export function runDegeo(body: { merchant_id: string; question_id?: string; question?: string; method?: string }) {
  return request<DegeoSession>("/api/degeo/run", { method: "POST", body: JSON.stringify(body) });
}

export function startDegeoJob(body: { merchant_id: string; batch_id?: string; wait?: boolean }) {
  return request<DegeoJob>("/api/degeo/jobs", { method: "POST", body: JSON.stringify(body) });
}

export function listDegeoJobs(merchantId: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<DegeoJob[]>(`/api/degeo/jobs${query}`);
}

export function getDegeoJob(id: string) {
  return request<DegeoJob>(`/api/degeo/jobs/${id}`);
}

export function cancelDegeoJob(id: string) {
  return request<DegeoJob>(`/api/degeo/jobs/${id}/cancel`, { method: "POST" });
}

export function listDegeoTasks(merchantId: string, jobId?: string) {
  const query = new URLSearchParams({ merchant_id: merchantId });
  if (jobId) query.set("job_id", jobId);
  return request<DegeoTask[]>(`/api/degeo/tasks?${query.toString()}`);
}

export function patchDegeoTask(id: string, status: string) {
  return request<DegeoTask>(`/api/degeo/tasks/${id}`, { method: "PATCH", body: JSON.stringify({ status }) });
}

export function listDegeoRuns(merchantId: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<DegeoRun[]>(`/api/degeo/runs${query}`);
}

export function getDegeoRun(id: string) {
  return request<DegeoRun>(`/api/degeo/runs/${id}`);
}
