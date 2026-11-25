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
};

export type MonitorBatch = {
  id: string;
  merchant_id: string;
  task_id: string | null;
  experiment_id: string | null;
  status: string;
  status_label?: string;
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
  cited?: boolean;
  rank?: number | null;
  family?: string;
  timing?: { api_ms?: number; extract_ms?: number };
};

export type MonitorMetricSlice = {
  total: number;
  valid_n: number;
  failed_n: number;
  success_rate: number | null;
  mention_rate: number | null;
  recommend_rate: number | null;
  first_place_rate: number | null;
  citation_rate: number | null;
  official_cite_rate: number | null;
  avg_rank: number | null;
  competitor_mention_rate: number | null;
  competitor_recommend_rate: number | null;
  visibility_score: number | null;
  visibility_explain?: string | null;
  incomplete_n?: number;
  note?: string;
};

export type MonitorMetrics = MonitorMetricSlice & {
  web?: MonitorMetricSlice;
  offline?: MonitorMetricSlice;
  mixed?: boolean;
  empty?: boolean;
  official_cite_rate?: number | null;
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

export function generateQuestions(body: {
  merchant_id: string;
  task_id?: string;
  audience: string;
  product: string;
  location: string;
  include_brand: boolean;
  family?: string;
  replace?: boolean;
}) {
  return request<MonitorQuestion[]>("/api/monitoring/questions/generate", jsonInit("POST", body));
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
  return request<{ metrics: MonitorMetrics; batches: MonitorBatch[]; platforms: MonitoringPlatform[] }>(`/api/monitoring/overview${query}`);
}

export function createExperiment(body: { merchant_id?: string; name: string; question_version: string; model: string; params: Record<string, unknown> }) {
  return request<{ id: string; name: string }>("/api/monitoring/experiments", jsonInit("POST", body));
}

export function exportUrl(fmt: "json" | "csv", merchantId?: string) {
  const search = new URLSearchParams({ fmt });
  if (merchantId) search.set("merchant_id", merchantId);
  return `/api/monitoring/export?${search.toString()}`;
}
