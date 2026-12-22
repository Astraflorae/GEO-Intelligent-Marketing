import { apiRequest } from "./http";

export type Period = "before" | "after";
export type Batch = {
  id: string; start: string; end: string | null; total: number; questions: number;
  platforms: string[]; status: string; reason: string;
};
export const groups = {
  organic: "自然提问", reference: "自然参照题", brand_fact: "品牌事实", reputation: "口碑", compare: "竞品比较",
};
export type Group = keyof typeof groups;
export const metrics = {
  mention: "提及率", recommend: "正向推荐率", competitor: "竞品获推荐率", citation: "含实际引用的回答",
  accuracy: "事实准确率", support: "引用支持率",
};
export type Metric = keyof typeof metrics;
export const reasons = {
  failed: "请求失败", timeout: "超时", rate_limit: "限流", cancelled: "已取消",
  unconfigured: "未配置", empty: "无正文", no_search: "未确认执行搜索", ok: "有效",
};
export type Fraction = { n: number; d: number; rate: number | null };
// v1 did not retain source groups or partial verdicts. An absent count is unknown.
export type SourceCounts = {
  unclear: number; partial?: number; linked_sources?: number; any_supported?: number;
  fully_supported?: number; mixed_sources?: number; uncertain_sources?: number;
};
export type Counts = SourceCounts & {
  total: number; valid: number; reasons: Partial<Record<keyof typeof reasons, number>>; reviewed: number; stale: number;
  undecided: number; unlinked: number; no_config: number; metrics: Record<Metric, Fraction>;
};
type Change = {
  paired: number; questions: number; gain: number; loss: number; unchanged: number; delta: number | null;
  leave_one_out: number[] | null; missing_bounds: number[] | null;
};
export type Comparison = Record<Period, Counts> & {
  changes: Record<Metric, Change>; series: Record<string, Counts>; questions: Record<string, Record<Period, Counts>>;
};
export type Observation = {
  id: string; batch: string; q: string; model: string; status: keyof typeof reasons;
  outcomes: null | (SourceCounts & { mention: boolean; recommend: boolean; citation: boolean; competitor: boolean;
    correct: number; incorrect: number; supported: number; unsupported: number; undecided: number });
};
type Bundle = {
  sha256: string;
  data: {
    version: "jianyin-paired-observations-v1" | "jianyin-paired-observations-v2";
    origin: "practice" | "monitor"; scoring_version: string; models: Record<string, string | null>;
    vocabulary: string;
    batches: Record<string, { period: Period; start: string; end: string; offline: number; vocabulary: string | null }>;
    repeats: number; units: Observation[]; bank: string | null;
  };
  summary: Record<string, { groups: Partial<Record<Group, Comparison>>; recommendation_gap: number | null }>;
};
type Response = {
  file: string; labels: Record<string, { id: string; text: string; group: Group }>;
  models: Record<string, { platform: string; model: string; version: string }>;
  details: Record<string, { run_id: string; at: string }>; aliases: string[]; competitors: string[];
};
export type Paired = Response & Bundle;
const path = "/api/monitoring/paired";

export function listPeriods(merchant: string) {
  return apiRequest<Batch[]>(path + "?merchant_id=" + encodeURIComponent(merchant), undefined, "读取批次失败。");
}

export async function comparePeriods(merchant_id: string, before: string[], after: string[], reference: string[]): Promise<Paired> {
  const response = await apiRequest<Response>(path, {
    method: "POST", body: JSON.stringify({ merchant_id, before, after, reference }),
  }, "计算未完成。");
  return { ...response, ...JSON.parse(response.file) as Bundle };
}
