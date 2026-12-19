import { apiRequest } from "./http";

export type MonitorConfirmPreview = {
  action?: string;
  merchant_id?: string;
  merchant_name?: string;
  version_id?: string | null;
  version_label?: string;
  question_ids?: string[];
  question_versions?: Record<string, number>;
  platforms?: string[];
  live_platforms?: string[];
  repeats?: number;
  trial?: boolean;
  runs?: number;
  question_count?: number;
  estimated_cny?: number | null;
  cost_unknown?: boolean;
  cost_note?: string;
  web_search_enabled?: boolean;
  confirmation_token?: string;
  expires_at?: string;
  batch_id?: string;
  platform?: string;
  platform_name?: string;
  note?: string;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, init, "监测确认请求没有完成。");
}

function jsonInit(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

export function previewBatchEstimate(body: Record<string, unknown>) {
  return request<MonitorConfirmPreview>("/api/monitoring/batches/estimate", jsonInit("POST", { ...body, preview: true }));
}

export function previewBatchStart(body: Record<string, unknown>) {
  return request<MonitorConfirmPreview>("/api/monitoring/batches", jsonInit("POST", { ...body, preview: true, start: false }));
}

export function previewBatchRun(batchId: string) {
  return request<MonitorConfirmPreview>(`/api/monitoring/batches/${batchId}/run`, jsonInit("POST", { preview: true }));
}

export function previewBatchRetry(batchId: string) {
  return request<MonitorConfirmPreview>(`/api/monitoring/batches/${batchId}/retry`, jsonInit("POST", { preview: true }));
}

export function previewConnection(platform: string) {
  return request<MonitorConfirmPreview>("/api/monitoring/connection-test", jsonInit("POST", { platform, live: false, preview: true }));
}

export function confirmBatchRun(batchId: string, token: string) {
  return request<unknown>(`/api/monitoring/batches/${batchId}/run`, jsonInit("POST", { preview: false, confirmed: true, confirmation_token: token }));
}

export function confirmBatchRetry(batchId: string, token: string) {
  return request<unknown>(`/api/monitoring/batches/${batchId}/retry`, jsonInit("POST", { preview: false, confirmed: true, confirmation_token: token }));
}

export function confirmBatchStart(body: Record<string, unknown>, token: string) {
  return request<unknown>("/api/monitoring/batches", jsonInit("POST", { ...body, preview: false, confirmed: true, confirmation_token: token, start: true }));
}

export function confirmConnectionLive(platform: string, token: string) {
  return request<unknown>("/api/monitoring/connection-test", jsonInit("POST", { platform, live: true, preview: false, confirmed: true, confirmation_token: token }));
}

export function getBatchReuseHint(batchId: string) {
  return request<{
    batch_id: string;
    succeeded_runs: number;
    total_runs: number;
    view_only: boolean;
    counts_as_new_sample: boolean;
    note: string;
    version_label?: string;
  }>(`/api/monitoring/batches/${batchId}/reuse`);
}
