import { apiRequest } from "./http";

export type MonitoringPlatform = {
  id: string;
  name: string;
  kind: string;
  kind_label: string;
  web_search: boolean;
  paid: boolean;
  connected: boolean;
  stub: boolean;
  implemented: boolean;
  live_eligible: boolean;
  offline_control: boolean;
  availability: string;
  availability_label: string;
  queue_role: string;
  queue_role_label: string;
  note: string;
  env_keys?: string[];
};

export type MonitoringTask = {
  id: string;
  merchant_id: string;
  merchant_name: string;
  task_name: string;
  status: string;
  description: string;
  prompts: string[];
  platforms: string[];
  created_at: string;
  updated_at: string;
};

export type MonitoringDraft = {
  merchant_id: string;
  task_name: string;
  description: string;
  prompts: string[];
  platforms: string[];
};

export type MonitorQuestion = {
  id: string;
  merchant_id: string;
  task_id: string | null;
  question_type: string;
  text: string;
  include_brand_name: boolean;
  audience: string;
  product: string;
  location: string;
  version: number;
  intent_p?: string;
  intent_q?: string;
  eval_kind?: string;
  family?: string;
  bank_status?: string;
  bank_version_id?: string | null;
  rationale?: string;
  similar_warning?: string[];
  industry_fit?: string;
};

export type MonitorBatch = {
  id: string;
  merchant_id: string;
  merchant_name?: string;
  task_id: string | null;
  experiment_id: string | null;
  status: string;
  status_label?: string;
  label?: string;
  current_step: string;
  total: number;
  done: number;
  progress: number;
  waiting?: number | null;
  running?: number | null;
  success?: number | null;
  fail?: number | null;
  actual_concurrency?: number | null;
  concurrency_limit?: number | null;
  concurrency_mode?: string;
  concurrency_target?: number;
  elapsed_s?: number | null;
  eta_s?: number | null;
  cancel_warning?: string;
  error_message: string;
  cost?: { estimated_cny?: number; saved?: boolean; runs?: number; question_count?: number; over_budget?: boolean; over_runs?: boolean };
  created_at: string;
  retried?: number;
  runs?: MonitorRun[];
  metrics?: MonitorMetrics;
};

export type MonitorRun = {
  id: string;
  merchant_id?: string;
  batch_id: string;
  prompt_text: string;
  platform: string;
  model: string;
  kind: string;
  web_search: boolean;
  web_search_label?: string;
  status: string;
  status_label?: string;
  outcome?: string;
  outcome_label?: string;
  answer: string;
  citations: unknown[];
  search_sources?: unknown[];
  cited_urls?: string[];
  search_requested?: boolean;
  search_executed?: boolean;
  search_call_count?: number;
  request_params?: Record<string, unknown>;
  model_version?: string;
  evidence: Record<string, unknown>;
  latency_ms: number;
  cost_cny?: number | null;
  official_cite?: boolean;
  first_place?: boolean;
  competitor_mention?: boolean;
  competitor_recommend?: boolean;
  http_status?: number | null;
  error_code?: string;
  request_id?: string;
  error_message: string;
  mention?: boolean;
  positive?: boolean;
  positive_sentiment?: boolean | null;
  negative?: boolean;
  cited?: boolean;
  citation_verifiable?: boolean;
  rank?: number | null;
  mention_rank?: number | null;
  recommend_rank?: number | null;
  first_recommend?: boolean;
  family?: string;
  timing?: { api_ms?: number; extract_ms?: number };
  scoring_version?: string | null;
  brands?: { name: string; role?: string; mention_rank?: number | null; recommend_rank?: number | null; positive?: boolean; positive_sentiment?: boolean; negative?: boolean }[];
};

export type ScoringScope = {
  citation_unverified_n?: number;
  scoring_version?: string | null;
  scoring_versions?: Record<string, number>;
  legacy_n?: number;
  mixed_versions?: boolean;
};

export type MonitorMetricSlice = ScoringScope & {
  total: number;
  valid_n: number;
  failed_n: number;
  success_rate: number | null;
  mention_rate: number | null;
  recommend_rate: number | null;
  positive_sentiment_n?: number;
  positive_sentiment_valid_n?: number;
  positive_sentiment_rate?: number | null;
  first_place_rate: number | null;
  first_recommend_rate?: number | null;
  citation_rate: number | null;
  official_cite_rate: number | null;
  avg_rank: number | null;
  competitor_mention_rate: number | null;
  competitor_recommend_rate: number | null;
  visibility_score: number | null;
  visibility_explain?: string | null;
  visibility_parts?: Record<string, number> | null;
  inconsistent_recommendation_n?: number;
  competitor_gap_n?: number;
  official_cite_n?: number;
  citation_n?: number;
  citation_valid_n?: number;
  incomplete_n?: number;
  note?: string;
  avg_latency_ms?: number | null;
  actual_cost_cny?: number | null;
  estimated_cost_cny?: number | null;
  web_search_success_rate?: number | null;
  mention_n?: number;
  recommend_n?: number;
  first_recommend_n?: number;
  weights?: Record<string, number>;
  scope?: { label?: string; merchant_id?: string | null; batch_id?: string | null; merchant_scope?: string };
};

export type MonitorMetrics = MonitorMetricSlice & {
  web?: MonitorMetricSlice;
  offline?: MonitorMetricSlice;
  organic?: MonitorMetricSlice;
  brand_direct?: MonitorMetricSlice;
  unknown_family?: MonitorMetricSlice;
  mixed?: boolean;
  empty?: boolean;
  official_cite_rate?: number | null;
  label?: string;
  platforms?: Record<string, MonitorMetricSlice>;
  eval_kinds?: Record<string, MonitorMetricSlice & { note?: string; verdict?: string; accuracy?: string; metrics?: Record<string, number | string | null> }>;
};

export type BankVersion = {
  id: string;
  merchant_id: string;
  version_number: number;
  status: string;
  source: string;
  refuse_reason?: string;
  question_ids: string[];
  questions: MonitorQuestion[];
  confirmed_at?: string;
};

export type MonitorComparability = {
  comparable: boolean;
  draw_trend: boolean;
  kind: string;
  reasons: string[];
  day_n?: number;
  batch_n?: number;
};

export type MonitorCharts = ScoringScope & {
  sparse: boolean;
  sparse_note: string;
  empty: boolean;
  comparable?: boolean;
  draw_trend?: boolean;
  comparability_reasons?: string[];
  comparability_kind?: string;
  trends: { date: string; valid_n: number; mention: number | null; recommend: number | null; first_recommend: number | null; official_cite: number | null; visibility: number | null }[];
  platforms: Record<string, MonitorMetricSlice>;
  question_families: Record<string, MonitorMetricSlice>;
  citation_domains: { domain: string; n: number }[];
  source_domains?: { domain: string; n: number }[];
  web_vs_offline: { web_valid_n: number; offline_valid_n: number };
  funnel: { valid_n: number; mention_n: number; recommend_n: number; first_recommend_n: number; official_cite_n: number; citation_valid_n?: number };
  outcomes: Record<string, number>;
  latency: { avg_ms: number | null; actual_cost_cny: number | null };
  scope?: { label?: string; merchant_id?: string | null; batch_id?: string | null; merchant_scope?: string };
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, init, "监测请求没有完成。");
}

function jsonInit(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export function listPlatforms(debug = false) {
  return request<MonitoringPlatform[]>(`/api/monitoring/platforms${debug ? "?debug=true" : ""}`);
}

export function testConnection(body: { platform: string; live?: boolean; debug?: boolean }) {
  return request<{
    ok?: boolean;
    called: boolean;
    live: boolean;
    configured: boolean;
    protocol: string;
    note: string;
    dashscope?: Record<string, unknown>;
  }>("/api/monitoring/connection-test", jsonInit("POST", body));
}

export function listTasks(params: { q?: string; merchantId?: string; status?: string }) {
  const search = new URLSearchParams();
  if (params.q) search.set("q", params.q);
  if (params.merchantId) search.set("merchant_id", params.merchantId);
  if (params.status) search.set("status", params.status);
  const query = search.toString();
  return request<MonitoringTask[]>(`/api/monitoring/tasks${query ? `?${query}` : ""}`);
}

export function createTask(draft: MonitoringDraft) {
  return request<MonitoringTask>("/api/monitoring/tasks", jsonInit("POST", draft));
}

export function updateTask(id: string, draft: MonitoringDraft) {
  return request<MonitoringTask>(`/api/monitoring/tasks/${id}`, jsonInit("PUT", draft));
}

export function deleteTask(id: string) {
  return request<void>(`/api/monitoring/tasks/${id}`, { method: "DELETE" });
}

export function listQuestions(params: { merchantId?: string; taskId?: string }) {
  const search = new URLSearchParams();
  if (params.merchantId) search.set("merchant_id", params.merchantId);
  if (params.taskId) search.set("task_id", params.taskId);
  const query = search.toString();
  return request<MonitorQuestion[]>(`/api/monitoring/questions${query ? `?${query}` : ""}`);
}

export type GenerateQuestionsResult =
  | MonitorQuestion[]
  | {
      ok?: boolean;
      questions?: MonitorQuestion[];
      hint?: string;
      missing?: string[];
      profile?: BusinessProfile;
      refill?: { knowledge?: boolean; human_product?: boolean };
    };

export type BusinessProfile = {
  brand?: string;
  industry?: string;
  city?: string;
  product_classes?: string[];
  scenes?: string[];
  locations?: string[];
  competitors?: string[];
  review?: string;
  unconfirmed_used?: boolean;
  confirmed_item_n?: number;
  auxiliary_item_n?: number;
  notes?: string[];
  missing?: string[];
  hint?: string;
  user_edited?: boolean;
  user_confirmed?: boolean;
};

export function generateQuestions(body: {
  merchant_id: string;
  task_id?: string;
  audience: string;
  product: string;
  location: string;
  include_brand: boolean;
  family?: string;
  replace?: boolean;
  source?: string;
}) {
  return request<GenerateQuestionsResult>("/api/monitoring/questions/generate", jsonInit("POST", body));
}

export function getBusinessProfile(merchantId: string) {
  return request<BusinessProfile>(`/api/monitoring/profile?merchant_id=${encodeURIComponent(merchantId)}`);
}

export function saveBusinessProfile(body: {
  merchant_id: string;
  product_classes?: string[];
  scenes?: string[];
  locations?: string[];
  competitors?: string[];
  confirmed?: boolean;
}) {
  return request<BusinessProfile>("/api/monitoring/profile", jsonInit("POST", body));
}

export function listBankVersions(merchantId: string, status = "") {
  const search = new URLSearchParams({ merchant_id: merchantId });
  if (status) search.set("status", status);
  return request<BankVersion[]>(`/api/monitoring/bank-versions?${search}`);
}

export function getBankVersion(id: string) {
  return request<BankVersion>(`/api/monitoring/bank-versions/${id}`);
}

export function confirmBankVersion(id: string) {
  return request<BankVersion>(`/api/monitoring/bank-versions/${id}/confirm`, { method: "POST" });
}

export function updateQuestion(id: string, body: Partial<MonitorQuestion> & { merchant_id: string; question_type: string; text: string }) {
  return request<MonitorQuestion>(`/api/monitoring/questions/${id}`, jsonInit("PUT", body));
}

export function deleteQuestion(id: string) {
  return request<void>(`/api/monitoring/questions/${id}`, { method: "DELETE" });
}

export function clearQuestions(merchantId: string) {
  return request<{ deleted: number }>(`/api/monitoring/questions/clear?merchant_id=${encodeURIComponent(merchantId)}`, { method: "POST" });
}

export function estimateBatch(body: {
  merchant_id: string;
  question_ids?: string[];
  platforms: string[];
  include_offline_control?: boolean;
}) {
  return request<{
    runs: number;
    estimated_cny: number;
    budget_cny: number;
    max_runs: number;
    question_count: number;
    over_budget: boolean;
    over_runs: boolean;
    note: string;
    live?: string[];
    offline_control?: string[];
  }>("/api/monitoring/batches/estimate", jsonInit("POST", body));
}

export function startBatch(body: {
  merchant_id: string;
  task_id?: string;
  question_ids?: string[];
  platforms: string[];
  experiment_id?: string;
  include_offline_control?: boolean;
  start?: boolean;
  concurrency_mode?: string;
  concurrency_target?: number;
}) {
  return request<MonitorBatch>("/api/monitoring/batches", jsonInit("POST", body));
}

export function runBatch(id: string) {
  return request<MonitorBatch>(`/api/monitoring/batches/${id}/run`, { method: "POST" });
}

export function getBatch(id: string) {
  return request<MonitorBatch>(`/api/monitoring/batches/${id}`);
}

export function listBatches(merchantId?: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<MonitorBatch[]>(`/api/monitoring/batches${query}`);
}

export function cancelBatch(id: string) {
  return request<MonitorBatch>(`/api/monitoring/batches/${id}/cancel`, { method: "POST" });
}

export function retryBatch(id: string) {
  return request<MonitorBatch>(`/api/monitoring/batches/${id}/retry`, { method: "POST" });
}

export function getMetrics(merchantId?: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<MonitorMetrics>(`/api/monitoring/metrics${query}`);
}

export function getOverview(merchantId?: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<{
    metrics: MonitorMetrics;
    historical: { label: string; metrics: MonitorMetrics; valid_n?: number };
    latest_batch: MonitorBatch | null;
    batches: MonitorBatch[];
    platforms: MonitoringPlatform[];
    comparability?: MonitorComparability;
  }>(`/api/monitoring/overview${query}`);
}

export function getCharts(params: { merchantId?: string; batchId?: string; platform?: string; family?: string; since?: string }) {
  const search = new URLSearchParams();
  if (params.merchantId) search.set("merchant_id", params.merchantId);
  if (params.batchId) search.set("batch_id", params.batchId);
  if (params.platform) search.set("platform", params.platform);
  if (params.family) search.set("family", params.family);
  if (params.since) search.set("since", params.since);
  const query = search.toString();
  return request<MonitorCharts>(`/api/monitoring/charts${query ? `?${query}` : ""}`);
}

export function recomputeMetrics(merchantId: string) {
  return request<{ updated: number; skipped: number; called_api: boolean; scoring_version: string; metrics: MonitorMetrics }>(
    `/api/monitoring/recompute?merchant_id=${encodeURIComponent(merchantId)}`,
    { method: "POST" },
  );
}

export function createExperiment(body: { merchant_id?: string; name: string; question_version: string; model: string; params: Record<string, unknown> }) {
  return request<{ id: string; name: string }>("/api/monitoring/experiments", jsonInit("POST", body));
}

export type PlatformCompare = {
  left: string;
  right: string;
  paired_n: number;
  excluded_n?: number;
  empty: boolean;
  note: string;
  left_metrics: MonitorMetricSlice;
  right_metrics: MonitorMetricSlice;
  pairs: {
    question_id?: string;
    prompt_text: string;
    family?: string;
    [platform: string]: unknown;
  }[];
};

export function getCompare(params: { merchantId?: string; batchId?: string; left?: string; right?: string }) {
  const search = new URLSearchParams();
  if (params.merchantId) search.set("merchant_id", params.merchantId);
  if (params.batchId) search.set("batch_id", params.batchId);
  if (params.left) search.set("left", params.left);
  if (params.right) search.set("right", params.right);
  const query = search.toString();
  return request<PlatformCompare>(`/api/monitoring/compare${query ? `?${query}` : ""}`);
}

export function exportUrl(fmt: "json" | "csv", merchantId?: string) {
  const search = new URLSearchParams({ fmt });
  if (merchantId) search.set("merchant_id", merchantId);
  return `/api/monitoring/export?${search.toString()}`;
}
