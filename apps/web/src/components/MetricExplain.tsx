import { useState } from "react";
import type { MonitorMetricSlice, MonitorMetrics } from "../api/monitoring";
import { citationCount, scoringVersion, sentimentSummary, versionWarning } from "../monitor/display";

export function MetricSummary({ scope }: { scope?: MonitorMetricSlice | null }) {
  if (!scope?.valid_n) return null;
  const warning = versionWarning(scope);
  return (
    <div className="space-y-1 text-xs leading-6 [overflow-wrap:anywhere]">
      {warning && <p role="note" className="rounded-xl bg-[#fff2d8] px-3 py-2 text-[#78471d]">{warning}</p>}
      <p>{sentimentSummary(scope)} · 含引用的回答 {citationCount(scope)}</p>
      {!!scope.citation_unverified_n && (
        <p role="note" className="rounded-xl bg-[#fff2d8] px-3 py-2 text-[#78471d]">
          {scope.citation_unverified_n} 条历史回答缺少可核对的来源记录，已从引用和官网引用的分母中排除。暂不显示综合分。
        </p>
      )}
    </div>
  );
}

export function MetricExplain({ metrics, dark = false }: { metrics?: MonitorMetrics | null; dark?: boolean }) {
  const [open, setOpen] = useState(false);
  const scope = metrics?.web ?? metrics;
  const weights = scope?.weights;
  const parts = scope?.visibility_parts;
  const mixed = !!scope && (scoringVersion(scope) === "mixed" || !!scope.citation_unverified_n);
  const rows = [
    ["提及", "mention", scope?.mention_n],
    ["正向推荐", "recommend", scope?.recommend_n],
    ["首位推荐", "first_recommend", scope?.first_recommend_n],
    ["官网引用", "official_cite", scope?.official_cite_n],
    ["竞品空隙", "competitor_gap", scope?.competitor_gap_n],
  ] as const;
  return (
    <div className="mt-3">
      <MetricSummary scope={scope} />
      <button type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)} className={`pressable mt-1 text-xs ${dark ? "text-gold" : "text-pine"}`}>
        {open ? "收起指标说明" : "指标说明"}
      </button>
      {open ? (
        <div className={`mt-3 space-y-2 text-xs leading-6 text-ink [overflow-wrap:anywhere] ${dark ? "rounded-xl bg-card p-3" : ""}`}>
          <p className="font-semibold">{mixed ? "历史命中计数" : "GEO 可见性得分"}</p>
          <p>只计联网模式下成功返回的回答，搜索是否实际执行另记。没有有效样本时不评分。</p>
          {scope && <p>有效 {scope.valid_n} 条 · 失败或取消 {scope.failed_n} 条 · 未完成 {scope.incomplete_n ?? "—"} 条 · 离线有效 {metrics?.offline?.valid_n ?? "—"} 条</p>}
          {scope && (mixed || weights) ? (
            <table className="w-full max-w-lg text-right tabular-nums">
              <thead className="border-b border-line">
                <tr><th className="text-left">分项</th><th>命中 / 有效</th>{!mixed && <><th>权重</th><th>得分</th></>}</tr>
              </thead>
              <tbody>
                {rows.map(([name, key, count]) => (
                  <tr key={key}>
                    <th scope="row" className="text-left font-normal text-pine">{name}</th>
                    <td>{key === "official_cite" ? citationCount(scope, count ?? null) :
                      count != null && scope.valid_n ? `${count} / ${scope.valid_n}` : "—"}</td>
                    {!mixed && <>
                      <td>{weights?.[key] ?? (key === "first_recommend" ? weights?.first_place : null) ?? "—"}</td>
                      <td>{parts?.[key]?.toFixed(2) ?? "—"}</td>
                    </>}
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p>当前记录未保存权重，无法复算分项。</p>}
          {!mixed && <p>各比例保留四位小数，乘以权重后相加，再乘 100。分项显示到小数点后两位，合计可能有舍入差异。</p>}
          <p>按当前规则，提及只要求品牌出现。正向推荐要求回答明确推荐该品牌，首位按推荐顺序判断。主动推荐只统计自然问。竞品空隙等于 1 减竞品推荐率，目标品牌从未被提及时按 0 计算。</p>
          <p>正面评价单独识别「口碑好」等表述，与明确推荐分别计数。分母只含记录了这项判断的成功回答，缺失的旧记录不计入。正面评价率不参与可见性评分。</p>
          <p>当前规则将至少一处引用能对应到有效 HTTP 或 HTTPS 网址的回答计为含引用。官网引用仅计其中指向已配置官网主机或其子域名的回答。单纯检索到的页面不算引用，引用能否支持具体说法需另行核查。</p>
          {!!scope?.inconsistent_recommendation_n && <p className="text-[#9a5a4a]">有 {scope.inconsistent_recommendation_n} 条回答的标记不一致，已排除缺少提及的推荐或缺少推荐的首位标记。</p>}
          {scope?.valid_n && !mixed && scope.scoring_version && scope.scoring_version !== "unknown" ? <p>计分版本 {scope.scoring_version}</p> : null}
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
