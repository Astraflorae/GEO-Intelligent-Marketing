import { useState } from "react";
import { Link } from "react-router";
import { asSources, familyLabel, mappedUrls, metricLabel, sourceUrl, visibilityScore, type SearchSource } from "../monitor/display";
import type { MonitorBatch, MonitorMetrics, MonitorRun } from "../api/monitoring";
import { HighlightAnswer } from "./HighlightAnswer";
import { MetricExplain, MetricSummary } from "./MetricExplain";
import { pct } from "./EmptyState";
import { CountUp } from "./CountUp";
import { DataFlow } from "../visual/DataFlow";

function Metric({ label, on, pending }: { label: string; on?: boolean | null; pending?: boolean }) {
  const text = metricLabel(on, !!pending);
  const tone = pending || on == null ? "bg-white/6 text-[#8aa292]" : on ? "bg-white/12 text-gold" : "bg-white/6 text-[#8aa292]";
  return (
    <span className={`rounded-full px-2 py-0.5 text-[10px] ${tone}`}>
      {label} {text}
    </span>
  );
}

function Sources({ title, items }: { title: string; items: SearchSource[] }) {
  if (!items.length) return <p className="mt-2 text-[#8aa292]">{title}：无</p>;
  return (
    <div className="mt-2">
      <p className="text-[#b7c9be]">{title}</p>
      <ol className="mt-1 space-y-1">
        {items.map((item, index) => (
          <li key={`${sourceUrl(item)}-${index}`}>
            {item.index != null ? `[${item.index}]` : `${index + 1}.`} {item.title || item.site_name || "来源"}{" "}
            {/^https?:\/\/[^\s/@]+(?:[/?#]|$)/i.test(sourceUrl(item)) ? (
              <a href={sourceUrl(item)} className="text-gold underline-offset-2 hover:underline" target="_blank" rel="noreferrer">
                {sourceUrl(item)}
              </a>
            ) : null}
          </li>
        ))}
      </ol>
    </div>
  );
}

export function MonitorRunPanel({ run, debug = false }: { run: MonitorRun; debug?: boolean }) {
  const [open, setOpen] = useState(false);
  const sources = asSources(run.search_sources);
  const cited = mappedUrls(run).map((url) => sources.find((source) => sourceUrl(source) === url) ?? { url, title: "引用网址" });
  const pending = !["succeeded", "failed", "cancelled", "unconfigured"].includes(run.status);
  const incomplete = run.status !== "succeeded";
  const brands = run.brands ?? [];
  const family = familyLabel(run.family);
  return (
    <li className="monitor-run-in border-t border-white/10 pt-3 [overflow-wrap:anywhere]">
      <button type="button" aria-expanded={open} onClick={() => setOpen((value) => !value)} className="pressable w-full text-left">
        <p className="text-sm text-[#e7f0ea]">{run.prompt_text}</p>
        <p className="mt-1 text-[11px] text-[#b7c9be]">
          {run.platform} · {run.outcome_label ?? run.status_label} · {run.web_search_label}
          {family && ` · ${family}`}
          {!incomplete && ` · 计分版本 ${run.scoring_version && run.scoring_version !== "unknown" ? run.scoring_version : "未知"}`}
          {open ? " · 收起证据" : " · 展开证据"}
        </p>
      </button>
      <div className="mt-2 flex flex-wrap gap-1">
        <Metric label="提及" on={run.mention} pending={incomplete} />
        <Metric label="明确推荐" on={run.positive} pending={incomplete} />
        <Metric label="首位推荐" on={run.first_recommend ?? (run.first_place && run.positive)} pending={incomplete} />
        <Metric label="正面评价" on={run.positive_sentiment} pending={incomplete} />
        <Metric label="负向" on={run.negative} pending={incomplete} />
        {run.citation_verifiable === false && !incomplete ? (
          <span className="rounded-lg bg-white/10 px-2 py-1 text-xs text-gold">历史来源不足，引用和官网归属无法核实</span>
        ) : (
          <>
            <Metric label="含引用" on={run.cited} pending={incomplete} />
            <Metric label="官网引用" on={run.official_cite} pending={incomplete} />
          </>
        )}
        <Metric label="竞品提及" on={run.competitor_mention} pending={incomplete} />
      </div>
      {open ? (
        <div className="mt-3 space-y-2">
          {run.answer ? (
            <HighlightAnswer text={run.answer} brands={brands} />
          ) : (
            <p className="text-[#8aa292]">{pending ? "等待完整回答。" : "尚无完整回答。"}</p>
          )}
          {brands.length ? (
            <ol className="text-[11px] text-[#b7c9be]">
              {brands.map((item) => (
                <li key={`${item.name}-${item.mention_rank}`}>
                  {item.role === "self" ? "本品牌" : "竞品"} {item.name} · 提及位 {item.mention_rank ?? "—"} · 推荐位{" "}
                  {item.recommend_rank ?? "无"}
                  {item.positive ? " · 明确推荐" : ""}
                  {item.positive_sentiment ? " · 正面评价" : ""}
                  {item.negative ? " · 负向" : ""}
                </li>
              ))}
            </ol>
          ) : null}
          <Sources title="检索来源（平台返回，不等于引用）" items={sources} />
          {run.citation_verifiable !== false && <Sources title="回答引用的网址（需另行核实是否支持具体说法）" items={cited} />}
          {run.merchant_id && !incomplete && run.web_search && run.search_executed && run.answer?.trim() && (
            <Link className="inline-block text-sm text-gold underline underline-offset-4"
              to={"/evaluation?" + new URLSearchParams({ merchant_id: run.merchant_id, review: "claims", claim_run: run.id })}>
              核查这条回答的事实与引用
            </Link>
          )}
          <p className="text-[11px] text-[#8aa292]">
            时延 {run.latency_ms || "—"} ms
            {run.cost_cny != null ? ` · 费用 ${run.cost_cny} 元` : ""}
            {run.search_call_count != null ? ` · 搜索次数 ${run.search_call_count}` : ""}
          </p>
          {run.error_message ? <p className="text-[#e8b4a8]">{run.error_message}</p> : null}
          {debug && (run.error_code || run.http_status || run.request_id) ? (
            <p className="text-[10px] text-[#8aa292]">
              {run.error_code ? `code ${run.error_code}` : ""}
              {run.http_status ? ` · HTTP ${run.http_status}` : ""}
              {run.request_id ? ` · 请求 ${run.request_id}` : ""}
            </p>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

export function BatchLiveBar({ batch }: { batch: MonitorBatch }) {
  const waiting = batch.waiting ?? Math.max(0, batch.total - batch.done);
  const running = batch.running ?? (batch.status === "running" ? 1 : 0);
  const success = batch.success;
  const fail = batch.fail;
  return (
    <div className="mt-4">
      <DataFlow progress={batch.progress} label={batch.current_step || "批次进度"} />
      <p className="mt-3 text-xs text-[#b7c9be]">
        完成 {batch.done}/{batch.total}
        {["completed", "cancelled", "failed"].includes(batch.status) ? "" : ` · 进行中 ${running} · 等待 ${waiting}`}
        {success != null ? ` · 成功 ${success}` : ""}
        {fail != null ? ` · 失败 ${fail}` : ""}
      </p>
      <p className="mt-1 text-xs text-[#8aa292]">
        实际并发 {batch.actual_concurrency ?? 0}
        {batch.concurrency_limit != null ? ` / ${batch.concurrency_limit}` : ""} · 模式{" "}
        {batch.concurrency_mode === "fixed" ? `固定 ${batch.concurrency_target}` : "自动"}
        {batch.elapsed_s != null ? ` · 已用 ${Math.round(batch.elapsed_s)} 秒` : ""}
        {batch.eta_s != null ? ` · 预计剩余 ${batch.eta_s} 秒` : ""}
      </p>
      {batch.cancel_warning ? <p className="mt-2 text-xs text-[#e8b4a8]">{batch.cancel_warning}</p> : null}
    </div>
  );
}

export function BatchMetrics({ batch }: { batch: MonitorBatch }) {
  const web = batch.metrics?.web;
  const offline = batch.metrics?.offline;
  if (!web && !offline) return null;
  return (
    <div className="mt-4 grid gap-3 sm:grid-cols-2">
      <article className="rounded-2xl bg-white/6 p-4">
        <p className="text-[11px] tracking-[0.16em] text-gold">{batch.label ?? "最新批次监测"}</p>
        <p className="mt-2 text-xs text-[#b7c9be]">
          有效 {web?.valid_n ?? 0} · 失败 {web?.failed_n ?? 0} · 未完成 {web?.incomplete_n ?? 0}（失败/取消/未完成不计入分母）
        </p>
        <p className="mt-2 text-sm">
          提及 {pct(web?.mention_rate)} · 推荐 {pct(web?.recommend_rate)} · 首位推荐 {pct(web?.first_recommend_rate ?? web?.first_place_rate)}
        </p>
        <p className="mt-1 text-sm">
          官网引用 {pct(web?.official_cite_rate)} · 均位 {web?.avg_rank ?? "待检测"} · 可见性 {visibilityScore(web) ?? "—"}
        </p>
        <p className="mt-1 text-xs text-[#8aa292]">
          联网成功率 {pct(web?.web_search_success_rate ?? web?.success_rate)} · 均时延 {web?.avg_latency_ms ?? "—"} ms · 实际费用{" "}
          {web?.actual_cost_cny ?? 0} / 预估 {web?.estimated_cost_cny ?? 0}
        </p>
        <MetricExplain metrics={batch.metrics ?? null} dark />
      </article>
      <article className="rounded-2xl bg-white/6 p-4">
        <p className="text-[11px] tracking-[0.16em] text-[#b7c9be]">离线对照</p>
        <p className="mt-2 text-xs text-[#b7c9be]">独立统计，不与联网混算。有效 {offline?.valid_n ?? 0}</p>
        <p className="mt-2 text-sm">提及 {pct(offline?.mention_rate)} · 推荐 {pct(offline?.recommend_rate)}</p>
        <MetricSummary scope={offline} />
      </article>
    </div>
  );
}

export function VisibilityCard({
  title,
  metrics,
  loading,
}: {
  title: string;
  metrics: MonitorMetrics | null;
  loading?: boolean;
}) {
  const web = metrics?.web ?? metrics;
  const score = visibilityScore(web);
  if (loading) {
    return <article className="skeleton min-h-[180px] rounded-[28px] bg-jade p-6" />;
  }
  return (
    <article className="jade-glass p-6">
      <p className="text-[11px] tracking-[0.18em] text-pine">{title}</p>
      <p className="mt-3 text-6xl font-semibold text-ink">
        {score == null ? "—" : <CountUp value={score} digits={1} />}
      </p>
      <p className="mt-3 text-sm text-muted">
        提及 {pct(web?.mention_rate)} · 推荐 {pct(web?.recommend_rate)} · 首位推荐 {pct(web?.first_recommend_rate ?? web?.first_place_rate)} · 官网引用{" "}
        {pct(web?.official_cite_rate)}
      </p>
      <p className="mt-2 text-xs text-muted">
        有效样本 {web?.valid_n ?? 0} 条
        {metrics?.scope?.merchant_scope === "all" ? " · 全部商家累计" : " · 当前商家"} · 均位 {web?.avg_rank ?? "—"} · 成功率{" "}
        {pct(web?.success_rate)}
      </p>
      <MetricExplain metrics={metrics ?? null} />
    </article>
  );
}
