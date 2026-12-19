import type { MonitorMetrics } from "../api/monitoring";

const KIND_LABEL: Record<string, string> = {
  organic: "自然问",
  compare: "对比",
  brand_fact: "品牌事实",
  reputation: "口碑",
};

const METRIC_LABEL: Record<string, string> = {
  mention: "提及",
  recommend: "推荐",
  first_recommend: "首位",
  competitor: "竞品",
  cite: "引用",
  participation: "参与",
  basis: "依据",
  coverage: "覆盖",
  accuracy: "准确",
  source: "来源",
  scope: "范围",
  freshness: "时效",
  content: "内容",
};

function cell(value: number | string | null | undefined) {
  if (value == null || value === "") return "—";
  if (typeof value === "number") return `${(value * 100).toFixed(1)}%`;
  return String(value);
}

export function EvalKindsPanel({ metrics }: { metrics?: MonitorMetrics | null }) {
  const kinds = metrics?.eval_kinds;
  if (!kinds) return null;
  return (
    <section className="mt-4 rounded-[20px] bg-jade/80 p-4">
      <p className="text-[11px] tracking-[0.16em] text-muted">按题型分别统计联网回答</p>
      {!!kinds.unknown?.valid_n && (
        <p className="mt-2 text-xs text-muted">另有 {kinds.unknown.valid_n} 条有效回答缺少题型，未计入以下四类。</p>
      )}
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        {Object.entries(KIND_LABEL).map(([key, label]) => {
          const slice = kinds[key];
          const fields = slice?.metrics || {
            mention: slice?.mention_rate,
            recommend: slice?.recommend_rate,
            cite: slice?.official_cite_rate,
          };
          return (
            <div key={key} className="border-t border-line pt-3 text-sm">
              <p className="font-medium text-ink">{label} · 有效 {slice?.valid_n ?? "—"} 条</p>
              <p className="mt-1 text-xs leading-6 text-muted">{slice?.note || "暂无该类型有效样本。"}</p>
              <ul className="mt-1 text-xs text-muted">
                {Object.entries(fields).map(([name, value]) => (
                  <li key={name}>
                    {METRIC_LABEL[name] ?? name} {cell(value as number | string | null)}
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
    </section>
  );
}
