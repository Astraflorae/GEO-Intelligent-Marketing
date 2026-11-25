import { asSources, sourceUrl, type SearchSource } from "../monitor/display";
import type { MonitorBatch, MonitorRun } from "../api/monitoring";

function Metric({ label, on, pending }: { label: string; on?: boolean | null; pending?: boolean }) {
  const text = pending || on == null ? "待检测" : on ? "是" : "否";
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
            [{item.index ?? index + 1}] {item.title || item.site_name || "来源"}{" "}
            {sourceUrl(item) ? (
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
  const sources = asSources(run.search_sources);
  const cited = (run.cited_urls ?? []).map((url, index) => ({ index: index + 1, url, title: "实际引用" }));
  const pending = !["succeeded", "failed", "cancelled", "unconfigured"].includes(run.status);
  const incomplete = run.status !== "succeeded";
  return (
    <li className="monitor-run-in border-t border-white/10 pt-3">
      <p className="text-sm text-[#e7f0ea]">{run.prompt_text}</p>
      <p className="mt-1 text-[11px] text-[#b7c9be]">
        {run.platform} · {run.outcome_label ?? run.status_label} · {run.web_search_label}
        {run.family === "brand_direct" ? " · 品牌直问" : run.family === "organic" ? " · 自然问句" : ""}
      </p>
      <div className="mt-2 flex flex-wrap gap-1">
        <Metric label="提及" on={run.mention} pending={incomplete} />
        <Metric label="推荐" on={run.positive} pending={incomplete} />
        <Metric label="首位" on={run.first_place} pending={incomplete} />
        <Metric label="官方引用" on={run.official_cite} pending={incomplete} />
        <Metric label="竞品提及" on={run.competitor_mention} pending={incomplete} />
      </div>
      {run.answer ? (
        <p className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-sm leading-6 text-[#e7f0ea]">{run.answer}</p>
      ) : (
        <p className="mt-2 text-[#8aa292]">{pending ? "等待完整回答。" : "尚无完整回答。"}</p>
      )}
      <Sources title="检索来源（平台返回，不等于引用）" items={sources} />
      <Sources title="实际引用（角标命中）" items={cited} />
      <p className="mt-2 text-[11px] text-[#8aa292]">
        时延 {run.latency_ms || "—"} ms
        {run.cost_cny != null ? ` · 费用 ${run.cost_cny} 元` : ""}
      </p>
      {run.error_message ? <p className="mt-2 text-[#e8b4a8]">{run.error_message}</p> : null}
      {debug && (run.error_code || run.http_status || run.request_id) ? (
        <p className="mt-1 text-[10px] text-[#8aa292]">
          {run.error_code ? `code ${run.error_code}` : ""}
          {run.http_status ? ` · HTTP ${run.http_status}` : ""}
          {run.request_id ? ` · 请求 ${run.request_id}` : ""}
        </p>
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
      <div className="h-2 overflow-hidden rounded-full bg-white/10">
        <div className="monitor-progress-fill h-full rounded-full bg-gold" style={{ width: `${batch.progress}%` }} />
      </div>
      <p className="mt-3 text-xs text-[#b7c9be]">
        完成 {batch.done}/{batch.total} · 进行中 {running} · 等待 {waiting}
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
        <p className="text-[11px] tracking-[0.16em] text-gold">联网样本</p>
        <p className="mt-2 text-xs text-[#b7c9be]">
          有效 {web?.valid_n ?? 0} · 失败 {web?.failed_n ?? 0} · 未完成 {web?.incomplete_n ?? 0}（失败/取消/未完成不计入分母）
        </p>
        <p className="mt-2 text-sm">提及 {pct(web?.mention_rate)} · 推荐 {pct(web?.recommend_rate)} · 首位 {pct(web?.first_place_rate)}</p>
        <p className="mt-1 text-sm">官方引用 {pct(web?.official_cite_rate)} · 均位 {web?.avg_rank ?? "待检测"} · 可见性 {web?.visibility_score ?? "待检测"}</p>
        {web?.visibility_explain ? <p className="mt-2 text-[11px] leading-5 text-[#8aa292]">{web.visibility_explain}</p> : null}
      </article>
      <article className="rounded-2xl bg-white/6 p-4">
        <p className="text-[11px] tracking-[0.16em] text-[#b7c9be]">离线对照</p>
        <p className="mt-2 text-xs text-[#b7c9be]">独立统计，不与联网混算。有效 {offline?.valid_n ?? 0}</p>
        <p className="mt-2 text-sm">提及 {pct(offline?.mention_rate)} · 推荐 {pct(offline?.recommend_rate)}</p>
      </article>
    </div>
  );
}

function pct(value: number | null | undefined) {
  if (value == null) return "待检测";
  return `${(value * 100).toFixed(1)}%`;
}
