import type { MonitorMetricSlice, MonitorMetrics } from "./api/monitoring";

export type RecommendHeadline = {
  rate: number | null;
  label: string;
  note: string;
  organic: boolean;
};

export function recommendHeadline(metrics: MonitorMetrics | null | undefined): RecommendHeadline {
  const organic = metrics?.organic as MonitorMetricSlice | undefined;
  if (organic && Object.prototype.hasOwnProperty.call(organic, "recommend_rate")) {
    return {
      rate: organic.recommend_rate ?? null,
      label: "主动推荐（无品牌可评价）",
      note: "只计无品牌可评价问句的联网 succeeded 样本，不含品牌直问或未知题型。",
      organic: true,
    };
  }
  return {
    rate: metrics?.recommend_rate ?? null,
    label: "推荐率（联网 succeeded 全样本）",
    note: "监测问句切片尚未交付。当前沿用原统计 API（getOverview / getCharts）：联网 succeeded 全样本，不能当作无品牌主动推荐。",
    organic: false,
  };
}

export function isForeignReport(ownerId: string | null | undefined, selectedId: string): boolean {
  return Boolean(selectedId && ownerId && ownerId !== selectedId);
}
