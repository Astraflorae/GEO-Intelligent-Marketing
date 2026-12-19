import { apiRequest } from "./http";

export type ReplayCase = {
  id: string;
  industry: string;
  merchant: string;
  title: string;
  question: string;
  source_title: string;
  source_url: string;
  source_author: string;
  license_url: string;
  original: string;
  candidate: string;
  evidence: string;
  limitation: string;
  action: "edit" | "keep";
  reason: string;
};

export type ReplayResult = {
  version: "original" | "candidate";
  rank: number | null;
  pool_size: number;
  page_hash: string;
  index_hash: string;
  matched_terms: string[];
  ranking: { title: string; rank: number }[];
};

const endpoint = "/api/research/cases";

export function getCases(signal: AbortSignal) {
  return apiRequest<{ cases: ReplayCase[] }>(endpoint, { signal }, "公开案例暂时无法读取。");
}

export async function replayCase(id: string, version: ReplayResult["version"], signal: AbortSignal) {
  const result = await apiRequest<ReplayResult>(
    `${endpoint}/${encodeURIComponent(id)}/replay`,
    { method: "POST", body: JSON.stringify({ version }), signal },
    "复测未完成。",
  );
  if (result.version !== version) throw new Error("服务返回的页面版本与请求不符。");
  return result;
}
