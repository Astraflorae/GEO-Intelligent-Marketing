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

async function readError(response: Response) {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    return "监测服务返回了无法识别的结果。";
  }
  return "请检查商家、任务名称、问题和平台。";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new Error("无法连接监测服务，请稍后重试。");
  }
  if (!response.ok) throw new Error(await readError(response));
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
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
