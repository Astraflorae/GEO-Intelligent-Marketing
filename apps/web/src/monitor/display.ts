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

export function hasComparableBatches(batches: { status?: string; done?: number | null; created_at?: string }[]) {
  const days = new Set(
    batches
      .filter((item) => item.status === "completed" && (item.done ?? 0) > 0)
      .map((item) => shanghaiDay(item.created_at))
      .filter(Boolean),
  );
  return days.size >= 2;
}
