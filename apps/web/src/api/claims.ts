import { apiRequest } from "./http";

export const facts = { correct: "符合资料", incorrect: "与资料矛盾", unknown: "暂无法判断", withdrawn: "已撤回" };
export const verdicts = { supported: "支持", partial: "部分支持", contradicted: "反驳", irrelevant: "无关", unknown: "无法判断" };
export type Citation = { url: string; verdict: keyof typeof verdicts; locator: string };
export type Decision = {
  quote: string; quote_start?: number | null; fact: keyof typeof facts; reference: string | null; citations: Citation[];
  reviewer: string; reason: string; period_checked: boolean;
};
export type AuditEvent = Decision & {
  revision: number; created_at: string; state: "active" | "stale" | "withdrawn" | "superseded";
};
export type Answer = {
  id: string; run_hash: string; answer: string; urls: string[]; batch_id: string;
  model_version: string; revision: number; history: AuditEvent[]; markers: Record<string, string[]>;
  occurrences?: { start: number; end: number; marker: string; url: string; quote: string; quote_start: number }[];
};
type Fraction = { n: number; d: number; rate: number | null };
export type Workspace = {
  current: Answer | null; merchant_id: string;
  queue: { id: string; platform: string; model: string; prompt: string; created_at: string; active: number }[];
  references: { key: string; version: number; kind: string; content: string; url: string; evidence: string;
    aging: boolean; extracted_at: string; updated_at: string }[];
  summary: {
    coverage: Fraction; accuracy: Fraction; support: Fraction; claims: number; stale: number; no_citation: number;
    facts: Partial<Record<keyof typeof facts, number>>; citations: Partial<Record<keyof typeof verdicts, number>>;
    evidence?: {
      partial: number; linked_sources: number; any_supported: number; fully_supported: number;
      mixed_sources: number; uncertain_sources: number;
    };
  };
};
const path = "/api/monitoring/claims";

export function loadClaims(merchant: string, run: string) {
  const params = new URLSearchParams({ merchant_id: merchant });
  if (run) params.set("run_id", run);
  return apiRequest<Workspace>(path + "?" + params, undefined, "核查记录暂时无法读取。");
}

export function saveDecision(merchant_id: string, run: Answer, decision: Decision) {
  return apiRequest<{ revision: number }>(path, {
    method: "POST",
    body: JSON.stringify({ merchant_id, run_id: run.id, run_hash: run.run_hash, revision: run.revision, ...decision }),
  }, "核查记录未保存。");
}
