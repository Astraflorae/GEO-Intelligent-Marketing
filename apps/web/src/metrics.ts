import type { MonitorMetricSlice, MonitorMetrics } from "./api/monitoring";

export type RecommendHeadline = {
  rate: number | null;
  label: string;
  note: string;
  organic: boolean;
};

export function recommendHeadline(metrics: MonitorMetrics | null | undefined): RecommendHeadline {
  const organic: MonitorMetricSlice | undefined = metrics?.eval_kinds?.organic ?? metrics?.organic;
  if (organic && Object.prototype.hasOwnProperty.call(organic, "recommend_rate")) {
    return {
      rate: organic.recommend_rate ?? null,
      label: "主动推荐",
      note: `主动推荐只统计不含品牌名的自然问，排除品牌直问和对比题。有效 ${organic.valid_n} 条，正向推荐 ${organic.recommend_n ?? "—"} 条。`,
      organic: true,
    };
  }
  return {
    rate: metrics?.recommend_rate ?? null,
    label: "推荐率",
    note: "统计所有已成功联网的问句，含品牌直问。失败、取消或尚未开通的平台不计入，也不会写成 0% 推荐。",
    organic: false,
  };
}

export function isForeignReport(ownerId: string | null | undefined, selectedId: string): boolean {
  return Boolean(selectedId && ownerId && ownerId !== selectedId);
}

export function pct(value: number | null | undefined) {
  if (value == null) return "待检测";
  return `${(value * 100).toFixed(1)}%`;
}
