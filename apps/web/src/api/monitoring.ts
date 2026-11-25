export type MonitoringPlatform = {
  name: string;
  connected: boolean;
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

import { apiRequest } from "./http";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  return apiRequest<T>(path, init, "监测请求没有完成。");
}

function jsonInit(method: string, draft: MonitoringDraft): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(draft) };
}

export function listPlatforms() {
  return request<MonitoringPlatform[]>("/api/monitoring/platforms");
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
