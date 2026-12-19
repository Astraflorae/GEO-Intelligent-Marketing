import { useState } from "react";
import type { MonitorMetrics } from "../api/monitoring";

export function MetricExplain({ metrics }: { metrics?: MonitorMetrics | null }) {
  const [open, setOpen] = useState(false);
  const scope = metrics?.web ?? metrics;
  const weights = scope?.weights;
  const parts = scope?.visibility_parts;
  const rows = [
    ["提及", "mention", scope?.mention_n],
    ["正向推荐", "recommend", scope?.recommend_n],
    ["首位推荐", "first_recommend", scope?.first_recommend_n],
    ["官网引用", "official_cite", scope?.official_cite_n],
    ["竞品空隙", "competitor_gap", scope?.competitor_gap_n],
  ] as const;
  return (
    <div className="mt-3">
      <button type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)} className="pressable text-xs text-pine">
        {open ? "收起指标说明" : "指标说明"}
      </button>
      {open ? (
        <div className="mt-3 space-y-2 text-xs leading-6 text-muted">
          <p className="font-semibold text-ink">GEO 可见性得分</p>
          <p>各比例保留四位小数，乘以权重后相加，再乘 100。只计联网模式下成功返回的回答，搜索是否实际执行另记。没有有效样本时不评分。</p>
          {scope && <p>有效 {scope.valid_n} 条 · 失败或取消 {scope.failed_n} 条 · 未完成 {scope.incomplete_n ?? "—"} 条 · 离线有效 {metrics?.offline?.valid_n ?? "—"} 条</p>}
          {weights && scope ? (
            <table className="w-full max-w-lg text-right tabular-nums">
              <thead className="border-b border-line">
                <tr><th className="text-left">分项</th><th>命中 / 有效</th><th>权重</th><th>得分</th></tr>
              </thead>
              <tbody>
                {rows.map(([name, key, count]) => (
                  <tr key={key}>
                    <th scope="row" className="text-left font-normal text-pine">{name}</th>
                    <td>{count != null && scope.valid_n ? `${count} / ${scope.valid_n}` : "—"}</td>
                    <td>{weights[key] ?? (key === "first_recommend" ? weights.first_place : null) ?? "—"}</td>
                    <td>{parts?.[key]?.toFixed(2) ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p>当前记录未保存权重，无法复算分项。</p>}
          <p>提及只要求品牌出现。正向推荐还要求同一条回答明确推荐该品牌，首位按推荐顺序判断。竞品空隙等于 1 减竞品推荐率，目标品牌从未被提及时按 0 计算。</p>
          <p>官网引用按回答中的实际引用统计。检索来源、引用、引用能否支持主张分别核查。自然问推荐率另按自然问有效回答计算。分项显示到小数点后两位，合计可能有舍入差异。</p>
          {!!scope?.inconsistent_recommendation_n && <p className="text-[#9a5a4a]">有 {scope.inconsistent_recommendation_n} 条回答的标记不一致，已排除缺少提及的推荐或缺少推荐的首位标记。</p>}
          {metrics?.scoring_version ? <p>算法版本 {metrics.scoring_version}</p> : null}
          {metrics?.scope?.label ? (
            <p>
              {metrics.scope.label}
              {metrics.scope.merchant_id ? "" : " · 全部商家"}
              {metrics.scope.batch_id ? ` · 批次 ${metrics.scope.batch_id.slice(0, 8)}` : ""} · 有效样本 {metrics.valid_n} 条
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
