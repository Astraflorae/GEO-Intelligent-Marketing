import { asSources, sourceUrl, type SearchSource } from "../monitor/display";
import type { MonitorBatch, MonitorRun } from "../api/monitoring";

function Metric({ label, on }: { label: string; on?: boolean | null }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-[10px] ${on ? "bg-white/12 text-gold" : "bg-white/6 text-[#8aa292]"}`}>
      {label}
      {on ? " 是" : " 否"}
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

export function MonitorRunPanel({ run }: { run: MonitorRun }) {
  const sources = asSources(run.search_sources);
  const cited = (run.cited_urls ?? []).map((url, index) => ({ index: index + 1, url, title: "实际引用" }));
  return (
    <li className="border-t border-white/10 pt-3">
      <p className="text-sm text-[#e7f0ea]">
        {run.prompt_text}
      </p>
      <p className="mt-1 text-[11px] text-[#b7c9be]">
        {run.platform} · {run.outcome_label ?? run.status_label} · {run.web_search_label}
      </p>
      <div className="mt-2 flex flex-wrap gap-1">
        <Metric label="提及" on={run.mention} />
        <Metric label="推荐" on={run.positive} />
        <Metric label="首位" on={run.first_place} />
        <Metric label="官方引用" on={run.official_cite} />
        <Metric label="竞品提及" on={run.competitor_mention} />
      </div>
      {run.answer ? <p className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap text-sm leading-6 text-[#e7f0ea]">{run.answer}</p> : <p className="mt-2 text-[#8aa292]">尚无完整回答。</p>}
      <Sources title="检索来源（平台返回）" items={sources} />
      <Sources title="实际引用（角标命中）" items={cited} />
      {run.error_message ? (
        <p className="mt-2 text-[#e8b4a8]">
          {run.error_message}
          {run.error_code ? ` · ${run.error_code}` : ""}
          {run.http_status ? ` · HTTP ${run.http_status}` : ""}
          {run.request_id ? ` · 请求 ${run.request_id}` : ""}
        </p>
      ) : null}
    </li>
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
        <p className="mt-2 text-xs text-[#b7c9be]">有效 {web?.valid_n ?? 0} · 失败 {web?.failed_n ?? 0}（失败不计入分母）</p>
        <p className="mt-2 text-sm">提及 {pct(web?.mention_rate)} · 推荐 {pct(web?.recommend_rate)} · 首位 {pct(web?.first_place_rate)}</p>
        <p className="mt-1 text-sm">官方引用 {pct(web?.official_cite_rate)} · 可见性 {web?.visibility_score ?? "—"}</p>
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
  if (value == null) return "—";
  return `${(value * 100).toFixed(1)}%`;
}
