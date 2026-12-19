import type { EChartsOption } from "echarts";
import type { MonitorCharts } from "../api/monitoring";
import { canDrawTrend as trendAllowed, comparabilityCopy, comparableVersion } from "../monitor/display";
import { EmptyState } from "./EmptyState";
import { lazy, Suspense } from "react";

const Chart = lazy(() => import("./JadeChart").then(({ JadeChart }) => ({ default: JadeChart })));

function JadeChart(props: { option: EChartsOption; label: string }) {
  return (
    <Suspense fallback={<p role="status" className="py-8 text-sm text-muted">图表加载中…</p>}>
      <Chart {...props} />
    </Suspense>
  );
}

function rate(value: number | null | undefined) {
  return value == null ? null : Math.round(value * 1000) / 10;
}

export function MonitorChartsPanel({ charts }: { charts: MonitorCharts | null }) {
  if (!charts || charts.empty) {
    return <EmptyState title="还没有可绘图的成功样本。" body="图表只读数据库里的真实 run，不会填示意数字。" />;
  }
  const dates = charts.trends.map((row) => row.date);
  const canDrawTrend = trendAllowed(charts);
  const version = comparableVersion(charts);
  const trendOption: EChartsOption = {
    grid: { left: 40, right: 12, top: 28, bottom: 28 },
    tooltip: { trigger: "axis" },
    legend: { right: 0, top: 0, textStyle: { color: "#7A877D", fontSize: 12 } },
    xAxis: { type: "category", data: dates, axisLine: { lineStyle: { color: "#E3EAE1" } }, axisLabel: { color: "#7A877D" } },
    yAxis: { type: "value", axisLabel: { color: "#7A877D", formatter: "{value}%" }, splitLine: { lineStyle: { color: "#EEF3EE" } } },
    series: [
      { name: "提及", type: "line", smooth: 0.3, showSymbol: false, data: charts.trends.map((row) => rate(row.mention)), lineStyle: { color: "#557B66" } },
      { name: "推荐", type: "line", smooth: 0.3, showSymbol: false, data: charts.trends.map((row) => rate(row.recommend)), lineStyle: { color: "#C6B184" } },
      { name: "首位推荐", type: "line", smooth: 0.3, showSymbol: false, data: charts.trends.map((row) => rate(row.first_recommend)), lineStyle: { color: "#304A3C" } },
    ],
  };
  const funnel = charts.funnel;
  const traceable = funnel.citation_valid_n ?? funnel.valid_n;
  const funnelOption: EChartsOption = {
    tooltip: { trigger: "item" },
    series: [
      {
        type: "funnel",
        left: "8%",
        top: "8%",
        bottom: "8%",
        width: "84%",
        minSize: "20%",
        label: { position: "inside", color: "#fffdf8", formatter: "{b} {c}", fontSize: 12 },
        labelLine: { show: false },
        data: [
          { name: "有效", value: funnel.valid_n },
          { name: "提及", value: funnel.mention_n },
          { name: "推荐", value: funnel.recommend_n },
          { name: "首位推荐", value: funnel.first_recommend_n },
        ],
        color: ["#557B66", "#8DAF98", "#C6B184", "#304A3C"],
      },
    ],
  };
  const outcomeLabel: Record<string, string> = {
    succeeded: "成功",
    failed: "失败",
    cancelled: "已取消",
    unconfigured: "未开通",
    queued: "排队中",
    running: "进行中",
  };
  const outcomes = Object.entries(charts.outcomes).map(([name, value]) => [outcomeLabel[name] || name, value] as const);
  const outcomeOption: EChartsOption = {
    tooltip: { trigger: "item" },
    series: [
      {
        type: "pie",
        radius: ["42%", "68%"],
        data: outcomes.map(([name, value]) => ({ name, value })),
        color: ["#557B66", "#C6B184", "#9a5a4a", "#8DAF98", "#304A3C"],
      },
    ],
  };
  const domains = charts.citation_domains;
  const domainOption: EChartsOption = {
    grid: { left: 96, right: 16, top: 8, bottom: 24 },
    xAxis: { type: "value", splitLine: { lineStyle: { color: "#EEF3EE" } } },
    yAxis: { type: "category", data: domains.map((row) => row.domain).reverse(), axisLabel: { color: "#7A877D" } },
    series: [{ type: "bar", data: domains.map((row) => row.n).reverse(), itemStyle: { color: "#557B66" } }],
  };
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <article className="lift jade-glass p-5">
        <p className="text-[11px] tracking-[0.16em] text-pine [overflow-wrap:anywhere]">趋势{version && ` · ${version}`}</p>
        {canDrawTrend ? (
          <JadeChart option={trendOption} label="提及推荐趋势" />
        ) : (
          <p className="mt-4 text-sm leading-6 text-muted">
            {!version && funnel.valid_n
              ? "无法确认同一计分版本，不绘制趋势。漏斗仅汇总历史计数。"
              : charts.sparse_note || comparabilityCopy({ comparable: charts.comparable, comparability_reasons: charts.comparability_reasons, kind: charts.comparability_kind })}
            {version && dates.length === 1 && ` 仅 ${dates[0]} 提及 ${rate(charts.trends[0]?.mention) ?? "—"}%，推荐 ${rate(charts.trends[0]?.recommend) ?? "—"}%。`}
          </p>
        )}
      </article>
      <article className="lift jade-glass p-5">
        <p className="text-[11px] tracking-[0.16em] text-pine">曝光漏斗</p>
        <p className="mt-2 text-xs text-muted">
          首位 ⊂ 推荐 ⊂ 提及。官网引用单独统计。
          {!funnel.valid_n ? "尚无联网成功回答。" : !traceable ? "官网引用无法核实。" :
            `含官网引用的回答 ${funnel.official_cite_n} / ${traceable}（仅计可核实记录）。`}
        </p>
        <JadeChart option={funnelOption} label="曝光漏斗" />
      </article>
      <article className="lift jade-glass p-5">
        <p className="text-[11px] tracking-[0.16em] text-pine">全部请求状态（含离线）</p>
        {outcomes.length ? <JadeChart option={outcomeOption} label="成功失败取消" /> : <p className="mt-6 text-sm text-muted">无结果。</p>}
      </article>
      <article className="lift jade-glass p-5">
        <p className="text-[11px] tracking-[0.16em] text-pine">引用域名</p>
        {domains.length ? <JadeChart option={domainOption} label="引用域名" /> : <p className="mt-6 text-sm text-muted">尚无可展示的引用域名。</p>}
        {(charts.source_domains ?? []).length ? (
          <p className="mt-3 text-xs text-muted">检索来源域名 {charts.source_domains?.length} 个（与引用分开计数）。</p>
        ) : (
          <p className="mt-3 text-xs text-muted">尚无检索来源域名。</p>
        )}
      </article>
      <article className="lift rounded-[28px] bg-jade p-5">
        <p className="text-[11px] tracking-[0.16em] text-pine">联网 / 离线</p>
        <p className="mt-3 text-2xl text-ink">
          {charts.web_vs_offline.web_valid_n} / {charts.web_vs_offline.offline_valid_n}
        </p>
        <p className="mt-2 text-xs text-muted">只统计成功回答，联网与离线分开，不混算。</p>
      </article>
      <article className="lift rounded-[28px] bg-jade p-5">
        <p className="text-[11px] tracking-[0.16em] text-pine">时延与费用</p>
        <p className="mt-3 text-2xl text-ink">{charts.latency.avg_ms ?? "—"} ms</p>
        <p className="mt-2 text-xs text-muted">实际费用 {charts.latency.actual_cost_cny ?? 0} 元（库内记录，非估算）。</p>
      </article>
    </div>
  );
}
