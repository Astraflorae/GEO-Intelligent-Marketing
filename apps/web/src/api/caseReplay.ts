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

export type CaseSource = {
  citation_id: string;
  text: string;
  title: string;
  source_title: string;
  url: string;
  author: string;
  target: boolean;
};

export type CaseAnswer = {
  arm: "before" | "after" | "text_only" | "order_only";
  status: string;
  reason: string;
  answer: string;
  usage: { input_tokens: number | null; output_tokens: number | null; latency_ms: number | null };
  sources: CaseSource[];
  target_rank: number | null;
  prompt_hash: string;
};

export type CaseAnswerSet = {
  model: string;
  protocol: string;
  run_hash: string;
  questions: {
    kind: "original" | "paraphrase";
    observation: string;
    question: string;
    records: CaseAnswer[];
  }[];
};

const endpoint = "/api/research/cases";

export function getCases(signal: AbortSignal) {
  return apiRequest<{ cases: ReplayCase[] }>(endpoint, { signal }, "公开案例暂时无法读取。");
}

export async function getCaseAnswers(item: ReplayCase, signal: AbortSignal) {
  const result = await apiRequest<CaseAnswerSet>(
    `${endpoint}/${encodeURIComponent(item.id)}/answers`, { signal }, "本地回答暂时无法读取。",
  );
  const [original, paraphrase] = result.questions;
  if (result.questions.length !== 2 || original.kind !== "original" || original.question !== item.question
      || paraphrase.kind !== "paraphrase" || !paraphrase.question.trim()) {
    throw new Error("回答与当前案例的问题不符。");
  }
  for (const { records } of result.questions) {
    const arms = new Set(records.map((record) => record.arm));
    if (records.length !== arms.size || !arms.has("before") || !arms.has("after")
        || (arms.size !== 2 && !(arms.size === 4 && arms.has("text_only") && arms.has("order_only")))) {
      throw new Error("回答对照不完整。");
    }
  }
  return result;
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
