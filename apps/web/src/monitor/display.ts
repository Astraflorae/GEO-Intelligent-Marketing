import type { MonitorMetricSlice, MonitorRun, ScoringScope } from "../api/monitoring";

export type SearchSource = {
  index?: number;
  title?: string;
  url?: string;
  site_name?: string;
};

export function asSources(value: unknown): SearchSource[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is SearchSource => typeof item === "object" && item != null);
}

export function sourceUrl(item: SearchSource) {
  return item.url || "";
}

export function mappedUrls(run: MonitorRun) {
  if (run.citation_verifiable === false) return [];
  // Older extraction stored ordinary links alongside citations in evidence.citation_urls.
  const urls = run.evidence?.citation_evidence ? run.evidence.citation_urls : run.cited_urls;
  return Array.isArray(urls) ? urls.filter((url): url is string => typeof url === "string") : [];
}

export const WIZARD_STEPS = ["选择商家", "设置监测问题", "选择平台", "确认费用", "开始监测", "查看报告"] as const;

export function familyLabel(family?: unknown) {
  switch (family) {
    case "organic": return "自然问句";
    case "brand_direct": return "品牌直问";
    case "compare": return "竞品对比";
    case "unknown": return "待核对";
    default: return "";
  }
}

export function metricLabel(on: boolean | null | undefined, pending: boolean) {
  if (pending) return "待检测";
  if (on == null) return "未记录";
  return on ? "是" : "否";
}

export function scoringVersion(scope: ScoringScope) {
  const versions = Object.keys(scope.scoring_versions ?? {});
  if (scope.mixed_versions || versions.length > 1) return "mixed";
  return scope.scoring_version || versions[0] || "unknown";
}

export function comparableVersion(scope: ScoringScope) {
  const version = scoringVersion(scope);
  return version === "mixed" || version === "unknown" ? null : version;
}

export function versionWarning(scope: ScoringScope) {
  const version = scoringVersion(scope);
  if (version === "mixed") {
    const counts = Object.entries(scope.scoring_versions ?? {})
      .map(([key, n]) => `${key === "unknown" ? "版本未知" : key} ${n} 条`).join("、");
    return `计分版本混用${counts ? `（${counts}）` : ""}。仅作历史汇总，不计算综合可见性得分，不跨版本比较。`;
  }
  if (version === "unknown") return "计分版本未知。仅供查阅历史记录，无法核对统计口径。";
  if (scope.legacy_n) return `旧版计分 ${version}（${scope.legacy_n} 条）。仅可与同版记录核对。`;
  return "";
}

export function visibilityScore(scope?: MonitorMetricSlice | null) {
  if (!scope?.valid_n || scope.citation_unverified_n || scoringVersion(scope) === "mixed") return null;
  return scope.visibility_score;
}

export function citationCount(scope: MonitorMetricSlice, count: number | null | undefined = scope.citation_n) {
  const valid = scope.citation_valid_n ?? scope.valid_n;
  return valid && count != null ? `${count} / ${valid}` : "—";
}

export function sentimentSummary(scope: MonitorMetricSlice) {
  const { positive_sentiment_n: count, positive_sentiment_valid_n: valid, positive_sentiment_rate: rate } = scope;
  if (!valid || count == null || rate == null) return "正面评价未记录";
  return `正面评价 ${(rate * 100).toFixed(1)}%（${count} / ${valid}）`;
}

export function ratesConsistent(mention: number, recommend: number, firstRecommend: number) {
  return firstRecommend <= recommend + 1e-9 && recommend <= mention + 1e-9;
}

const SHANGHAI = "Asia/Shanghai";

export function formatShanghai(iso?: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const text = new Intl.DateTimeFormat("zh-CN", {
    timeZone: SHANGHAI,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
  return `${text}（上海）`;
}

export function shanghaiDay(iso?: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("en-CA", { timeZone: SHANGHAI, year: "numeric", month: "2-digit", day: "2-digit" }).format(date);
}

export function batchCaption(
  batch: { merchant_name?: string; created_at?: string; done?: number | null; total?: number | null; status_label?: string; status?: string; label?: string },
  merchantName = "",
) {
  const name = batch.merchant_name || merchantName;
  const time = formatShanghai(batch.created_at);
  const counts = `${batch.done ?? "—"}/${batch.total ?? "—"}`;
  return [name, time, `完成 ${counts}`].filter(Boolean).join(" · ");
}

export type Comparability = {
  comparable?: boolean;
  draw_trend?: boolean;
  kind?: string;
  comparability_reasons?: string[];
  reasons?: string[];
};

export function canDrawTrend(charts?: ScoringScope & { draw_trend?: boolean; scope?: { merchant_id?: string | null; merchant_scope?: string } } | null) {
  if (!charts?.draw_trend || charts.citation_unverified_n || !comparableVersion(charts)) return false;
  if (charts.scope?.merchant_scope === "all") return false;
  if (!charts.scope?.merchant_id) return false;
  return true;
}

export function comparabilityCopy(
  payload?: Comparability | null,
  allMerchants = false,
) {
  if (allMerchants || payload?.kind === "all_merchants") {
    return "全部商家只提供汇总，不把不同商家连成趋势，也不给出增减结论。";
  }
  const reasons = (payload?.comparability_reasons ?? payload?.reasons ?? []).filter(Boolean);
  if (payload?.comparable) {
    return "下列批次的商家、题库或题目版本、平台模型和统计口径一致，可并排查看，不能当作增减结论。";
  }
  return reasons[0] || "题库、平台、商家或统计口径无法对齐，不能直接比较。";
}
