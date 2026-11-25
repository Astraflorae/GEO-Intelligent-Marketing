export type ChatSource = {
  item_id: string | null;
  merchant_name: string;
  kind: string;
  kind_label: string;
  review_status: "pending" | "confirmed" | "rejected" | "needs_review" | string;
  content: string;
  snippet?: string;
  evidence: string;
  source_url: string;
  score: number;
  cited: boolean;
  source_kind?: "item" | "passage" | string;
  credibility_score?: number;
  freshness_status?: string;
  source_class?: string;
  updated_at?: string | null;
};

export type ChatMessage = {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  status: "completed" | "failed" | "unconfigured" | "no_knowledge" | string;
  trust: "grounded" | "unverified" | "not_applicable" | string;
  model_name: string;
  error_message: string;
  refuse_reason?: string;
  provider?: string;
  created_at: string;
  sources: ChatSource[];
};

export type Conversation = {
  id: string;
  merchant_id: string | null;
  title: string;
  created_at: string;
  updated_at: string;
  messages?: ChatMessage[];
};

export type ProviderStatus = {
  configured: boolean;
  model_name: string;
  timeout_seconds: number;
  max_output_tokens: number;
  provider?: string;
};

async function readError(response: Response) {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
  } catch {
    return "问答服务返回了无法识别的结果。";
  }
  return "问答没有完成。";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...init });
  if (!response.ok) throw new Error(await readError(response));
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function getProvider() {
  return request<ProviderStatus>("/api/qa/provider");
}

export function createConversation(merchantId: string | null) {
  return request<Conversation>("/api/qa/conversations", {
    method: "POST",
    body: JSON.stringify({ merchant_id: merchantId }),
  });
}

export function listConversations(merchantId?: string) {
  const query = merchantId ? `?merchant_id=${encodeURIComponent(merchantId)}` : "";
  return request<Conversation[]>(`/api/qa/conversations${query}`);
}

export function getConversation(id: string) {
  return request<Conversation>(`/api/qa/conversations/${id}`);
}

export function deleteConversation(id: string) {
  return request<void>(`/api/qa/conversations/${id}`, { method: "DELETE" });
}

export function batchDeleteConversations(ids: string[]) {
  return request<{ deleted: number }>("/api/qa/conversations/batch-delete", {
    method: "POST",
    body: JSON.stringify({ conversation_ids: ids }),
  });
}

export function clearConversations(confirm: string, merchantId?: string) {
  return request<{ deleted: number }>("/api/qa/conversations/clear", {
    method: "POST",
    body: JSON.stringify({ confirm, merchant_id: merchantId || undefined }),
  });
}

export function deleteMessage(id: string) {
  return request<void>(`/api/qa/messages/${id}`, { method: "DELETE" });
}

export type AskEvent =
  | { event: "sources"; sources: ChatSource[] }
  | { event: "status"; status: string; model_name: string }
  | { event: "token"; text: string }
  | { event: "done"; message: ChatMessage }
  | { event: "error"; message: string };

export async function askQuestion(
  conversationId: string,
  input: { question: string; kind?: string; confirmed_only?: boolean },
  onEvent: (event: AskEvent) => void,
) {
  const response = await fetch(`/api/qa/conversations/${conversationId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw new Error(await readError(response));
  if (!response.body) throw new Error("问答没有返回内容。");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const parsed = parseEvent(block);
      if (parsed) onEvent(parsed);
    }
  }
  const tail = parseEvent(buffer);
  if (tail) onEvent(tail);
}

function parseEvent(block: string): AskEvent | null {
  let name = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) name = line.slice(7);
    if (line.startsWith("data: ")) data = line.slice(6);
  }
  if (!name || !data) return null;
  const payload = JSON.parse(data) as Record<string, unknown>;
  if (name === "sources") return { event: "sources", sources: payload.sources as ChatSource[] };
  if (name === "status") return { event: "status", status: String(payload.status ?? ""), model_name: String(payload.model_name ?? "") };
  if (name === "token") return { event: "token", text: String(payload.text ?? "") };
  if (name === "error") return { event: "error", message: String(payload.message ?? "") };
  if (name === "done") return { event: "done", message: payload as unknown as ChatMessage };
  return null;
}
