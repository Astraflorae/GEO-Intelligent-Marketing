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

export const WIZARD_STEPS = ["选择商家", "设置监测问题", "选择平台", "确认费用", "开始监测", "查看报告"] as const;

export function metricLabel(on: boolean | null | undefined, pending: boolean) {
  if (pending || on == null) return "待检测";
  return on ? "是" : "否";
}

export function ratesConsistent(mention: number, recommend: number, firstRecommend: number) {
  return firstRecommend <= recommend + 1e-9 && recommend <= mention + 1e-9;
}
