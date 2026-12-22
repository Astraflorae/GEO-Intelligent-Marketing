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
  score_breakdown?: Record<string, unknown>;
  scores?: Record<string, number>;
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
  created_at?: string;
  finished_at?: string;
  features?: Record<string, unknown>;
  parameters?: Record<string, unknown>;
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
    tau_site?: number;
    tau_kb?: number;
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
  snapshot: { visibility_before?: number | null; visibility_after?: number | null; geo_uplift?: number | null; note?: string; valid_n?: number | null };
  retrieve_calls: number;
  latency_ms: number;
  auto_publish: boolean;
  live_api: boolean;
  trial?: boolean;
  research_trial?: boolean;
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

export type DegeoSource = {
  url?: string | null;
  duplicate?: boolean;
  corroborated_only?: boolean;
  excerpt?: string;
  kind?: string;
  reject_reasons?: string[];
  sufficient?: boolean;
  layer?: string;
  // Older reports store one result per layer.
  role?: string;
  reject?: string[];
  supports_claim?: boolean;
  note?: string;
};

export type DegeoContribution = {
  question: string;
  scene: string;
  priority: number;
  score: number | null;
  run_id: string;
  job_id: string | null;
  evidence_refs: string[];
  monitor_note: string;
  reason: string;
  description: string;
  sources: DegeoSource[];
  score_breakdown: Record<string, unknown>;
};

export type DegeoSiteChange = {
  target_url: string | null;
  target_region: string;
  change_type: string;
  suggested_content: string;
  original_facts: string[];
  evidence_sources: string[];
  review_status: string;
  objective: string;
  implementation_conditions: string;
  acceptance_criteria: string;
};

export type DegeoTask = {
  id: string;
  merchant_id: string;
  job_id: string | null;
  run_id?: string | null;
  created_at?: string;
  updated_at?: string;
  finished_at?: string;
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
  priority_label?: "高" | "中" | "低";
  priority_reason?: string;
  priority_detail?: Record<string, unknown>;
  contributions?: DegeoContribution[];
  site_change?: DegeoSiteChange | null;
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
    contributing_run_ids?: string[];
    job_ids?: string[];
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

export type DegeoMetrics = {
  valid_n?: number | null;
  mention_rate?: number | null;
  recommend_rate?: number | null;
  official_cite_rate?: number | null;
  visibility_score?: number | null;
};

type Platforms = {
  web?: DegeoMetrics;
  offline?: DegeoMetrics;
  by_platform?: Record<string, DegeoMetrics>;
  excerpts?: Array<{ id: string; platform: string; answer_excerpt?: string; cited_urls?: string[]; status?: string; stub?: boolean }>;
};

export type MonitorScope = DegeoMetrics & {
  platforms?: Platforms;
  platform_names?: string[];
  segments?: Array<DegeoMetrics & { label: string }>;
  unlinked_n?: number;
  unconfigured_n?: number | null;
  question_n?: number;
  task_n?: number;
  total?: number;
  search_requested_n?: number;
  search_executed_n?: number;
  web_capable_succeeded_n?: number;
  offline_succeeded_n?: number;
  note?: string;
};

export type ReportIssue = {
  question?: string;
  scene?: string;
  headline?: string;
  reason?: string;
  verdict?: string;
  label?: string;
  related?: boolean | null;
  supports_fact?: boolean | null;
  sufficient?: boolean | null;
  candidates?: DegeoSource[];
  evidence?: { site?: DegeoSource; kb?: DegeoSource };
  site_excerpt?: string;
  site_url?: string;
  site_kind?: string;
  site_reject?: string[];
  site_sufficient?: boolean;
  kb_excerpt?: string;
  kb_url?: string;
  kb_kind?: string;
  kb_reject?: string[];
  kb_sufficient?: boolean;
};

export type DegeoReport = {
  merchant_view?: {
    conclusions?: string[];
    monitor_scope?: MonitorScope;
    major_issues?: ReportIssue[];
    recommended_fixes?: Partial<Record<"technology" | "site_content" | "internal_kb" | "investigate", DegeoTask[]>>;
    unresolved?: ReportIssue[];
    next_step?: string;
  };
  sections?: {
    geo_overview?: DegeoMetrics & {
      merchant?: { name?: string; id?: string };
      headline?: string;
      quality?: { available?: boolean; score?: number | null; note?: string };
    };
    site_coverage?: { status?: string; state?: string; note?: string };
    platform_monitor?: Platforms;
    valid_n_scope?: MonitorScope;
    site_tech?: DegeoRun["diagnosis"] & { note?: string };
    knowledge_gaps?: ReportIssue[];
    executable_tasks?: Partial<Record<"A" | "B" | "C", DegeoTask[]>>;
    priorities?: DegeoTask[];
    unresolved?: ReportIssue[];
  };
  pipeline?: DegeoJob["pipeline"];
  task_n?: number;
  [key: string]: unknown;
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
  report: DegeoReport;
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

export type PreviewText = {
  question: string;
  page: string;
  knowledge: string;
};

export type PreviewLayer = {
  sufficient: boolean;
  reasons: string[];
  checks: { label: string; value: string; ok: boolean }[];
};

export type EvidenceResult = {
  merchant_id: string;
  verdict: string;
  title: string;
  explanation: string;
  next_step: string;
  proposes_change: boolean;
  conflict: boolean;
  site: PreviewLayer;
  knowledge: PreviewLayer;
};

export function previewEvidence(body: PreviewText & { merchant_id: string }, signal: AbortSignal) {
  return request<EvidenceResult>("/api/degeo/preview", {
    method: "POST", body: JSON.stringify(body), signal, cache: "no-store",
  });
}

export type PreviewSource = {
  id: string;
  revision: string;
  content: string;
  kind: string;
  version: number | null;
  source_class: "manual" | "official_site" | "same_brand_host";
  section: string;
  url: string;
  collected_at: string;
  updated_at: string;
};

export type PreviewChoices = {
  merchant_id: string;
  layer: "knowledge" | "site";
  items: PreviewSource[];
  next_offset: number | null;
};

export async function previewSources(merchant_id: string, layer: PreviewChoices["layer"], search: string,
  offset: number, signal: AbortSignal) {
  const reply = await request<PreviewChoices>("/api/degeo/preview/sources", {
    method: "POST", body: JSON.stringify({ merchant_id, layer, search, offset }), signal, cache: "no-store",
  });
  if (reply?.merchant_id !== merchant_id || reply.layer !== layer || !Array.isArray(reply.items)
      || !reply.items.every(item => typeof item?.content === "string" && item.content.trim()
          && typeof item.id === "string" && /^[a-f0-9]{64}$/.test(item.revision))) {
    throw new Error("资料列表与当前商家或来源不符，请刷新后重试。");
  }
  return reply;
}

export type LinkedEvidence = EvidenceResult & {
  knowledge_revision: string;
  passage_revision: string | null;
  page_origin: "manual" | "draft" | "captured";
  checked_at: string;
};

export async function previewLinked(merchant_id: string, text: PreviewText, knowledge: PreviewSource,
  passage: PreviewSource | undefined, signal: AbortSignal) {
  const select = ({ id, revision }: PreviewSource) => ({ id, revision });
  const result = await request<LinkedEvidence>("/api/degeo/preview/linked", {
    method: "POST", signal, cache: "no-store",
    body: JSON.stringify({ merchant_id, question: text.question, page: text.page,
      knowledge: select(knowledge), passage: passage ? select(passage) : null }),
  });
  const origin = !passage ? "manual" : text.page.trim() === passage.content.trim() ? "captured" : "draft";
  if (result?.knowledge_revision !== knowledge.revision || result.passage_revision !== (passage?.revision ?? null)
      || result.page_origin !== origin || !Number.isFinite(Date.parse(result.checked_at))) {
    throw new Error("资料版本与本次选择不符，请重新选择。");
  }
  return result;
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
