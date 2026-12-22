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

type Reading = {
  number: number;
  ordinal: number;
  target_marker: boolean | null;
  reading: "P" | "I" | "E" | "disputed" | "failed";
};

type AnswerBody = {
  status: string;
  reason: string;
  answer: string;
  usage: { input_tokens: number | null; output_tokens: number | null; latency_ms: number | null };
  sources: CaseSource[];
  target_rank: number | null;
  prompt_hash: string;
};

export type CaseAnswer = AnswerBody & Partial<Reading> & {
  arm: "before" | "after" | "text_only" | "order_only";
};

export type CaseOrderCell = AnswerBody & Reading & {
  position: number;
  text: "original" | "candidate";
};

export type CaseOrder = { run_hash: string; cells: CaseOrderCell[] };

export type CaseAnswerSet = {
  model: string;
  protocol: string;
  run_hash: string;
  questions: {
    kind: "original" | "paraphrase";
    observation: string;
    question: string;
    records: CaseAnswer[];
    order?: CaseOrder;
  }[];
};

const endpoint = "/api/research/cases";

function validOrder(order: CaseOrder, item: ReplayCase, records: CaseAnswer[]) {
  const size = item.industry === "餐饮" ? 2 : 3;
  const levels = item.action === "edit" ? ["original", "candidate"] : ["original"];
  const valid = (n: number) => Number.isInteger(n) && n >= 1 && n <= size;
  if (!Array.isArray(order.cells) || order.cells.length !== size * size * levels.length ||
      !/^[0-9a-f]{64}$/.test(order.run_hash)) return false;
  const keys = new Set<string>();
  for (const cell of order.cells) {
    if (!cell || !levels.includes(cell.text) || !valid(cell.position) || !valid(cell.number) ||
        !Array.isArray(cell.sources) || cell.sources.length !== size || cell.target_rank !== cell.position ||
        !cell.sources.every(s => s && /^S[1-3]$/.test(s.citation_id) && valid(Number(s.citation_id.slice(1)))) ||
        cell.sources.filter(s => s.target).length !== 1 ||
        !cell.sources[cell.position - 1].target || cell.sources[cell.position - 1].citation_id !== "S" + cell.number ||
        new Set(cell.sources.map(s => s.citation_id)).size !== size ||
        typeof cell.answer !== "string" || !cell.usage || !/^[0-9a-f]{64}$/.test(cell.prompt_hash) ||
        !Number.isInteger(cell.ordinal) || cell.ordinal < 1 ||
        cell.target_marker !== (cell.status === "succeeded" ? cell.answer.includes("[S" + cell.number + "]") : null) ||
        !["P", "I", "E", "disputed", "failed"].includes(cell.reading)) return false;
    keys.add([cell.text, cell.position, cell.number].join("/"));
  }
  return keys.size === order.cells.length && records.every(record => order.cells.some(cell =>
    cell.prompt_hash === record.prompt_hash && cell.answer === record.answer && cell.reading === record.reading &&
    cell.target_marker === record.target_marker && cell.number === record.number && cell.ordinal === record.ordinal));
}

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
  for (const question of result.questions) {
    const { records } = question;
    const arms = new Set(records.map((record) => record.arm));
    if (records.length !== arms.size || !arms.has("before") || !arms.has("after")
        || (arms.size !== 2 && !(arms.size === 4 && arms.has("text_only") && arms.has("order_only")))) {
      throw new Error("回答对照不完整。");
    }
    if (!question.order || !validOrder(question.order, item, records)) {
      delete question.order;
      for (const record of records) {
        delete record.reading;
        delete record.number;
        delete record.target_marker;
        delete record.ordinal;
      }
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
