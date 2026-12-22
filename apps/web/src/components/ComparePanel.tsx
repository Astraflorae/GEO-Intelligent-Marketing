import { pct } from "../metrics";
import type { PlatformCompare } from "../api/monitoring";
import { comparableVersion, familyLabel } from "../monitor/display";
import { EmptyState } from "./EmptyState";
import { MetricSummary } from "./MetricExplain";
import { MagnetCard } from "../visual/MagnetCard";

const LABELS: Record<string, string> = {
  "qwen-web-search": "通义联网",
  "doubao-web-search": "豆包联网",
  "qwen-chat": "通义离线",
  "doubao-chat": "豆包离线",
};

export function ComparePanel({ compare }: { compare: PlatformCompare | null }) {
  if (!compare || compare.empty) {
    return <EmptyState title="还没有成对成功样本。" body={compare?.note || "同一计分版本下，同一题在两个平台都成功后才会并排对比。"} />;
  }
  const version = comparableVersion(compare.left_metrics);
  if (compare.left_metrics.citation_unverified_n || compare.right_metrics.citation_unverified_n) {
    return <EmptyState title="部分回答的引用记录无法核实。" body="保留原始回答，暂不对比这两组数据。" />;
  }
  if (!version || version !== comparableVersion(compare.right_metrics)) {
    return <EmptyState title="无法核对为同一计分版本。" body="不同版本或缺少版本的回答不做跨平台对照。" />;
  }
  const left = compare.left;
  const right = compare.right;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <SliceCard title={LABELS[left] ?? left} slice={compare.left_metrics} />
        <SliceCard title={LABELS[right] ?? right} slice={compare.right_metrics} />
      </div>
      <p className="text-xs [overflow-wrap:anywhere]">计分版本 {version} · 成对成功 {compare.paired_n} 组，排除 {compare.excluded_n ?? "—"} 条回答。{compare.note}</p>
      <ul className="space-y-4">
        {compare.pairs.map((pair) => {
          const a = pair[left] as Record<string, unknown> | undefined;
          const b = pair[right] as Record<string, unknown> | undefined;
          return (
            <li key={JSON.stringify([pair.merchant_id, pair.batch_id, pair.question_id, pair.prompt_text])} className="jade-glass p-5">
              <p className="text-sm font-medium text-ink">{pair.prompt_text}</p>
              <p className="mt-1 text-[11px] text-muted">{familyLabel(pair.family)}</p>
              <div className="mt-3 grid gap-4 md:grid-cols-2">
                <AnswerCol title={LABELS[left] ?? left} row={a} />
                <AnswerCol title={LABELS[right] ?? right} row={b} />
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function SliceCard({ title, slice }: { title: string; slice: PlatformCompare["left_metrics"] }) {
  return (
    <MagnetCard className="p-5">
      <p className="text-[11px] tracking-[0.14em] text-pine">{title}</p>
      <p className="mt-2 text-3xl font-semibold text-ink">{slice.visibility_score?.toFixed(1) ?? "—"}</p>
      <p className="mt-2 text-xs text-muted">
        配对有效 {slice.valid_n} 条 · 提及 {pct(slice.mention_rate)} · 推荐 {pct(slice.recommend_rate)}
      </p>
      <MetricSummary scope={slice} />
    </MagnetCard>
  );
}

function AnswerCol({ title, row }: { title: string; row?: Record<string, unknown> }) {
  if (!row) return <p className="text-sm text-muted">{title}：无成功样本</p>;
  const cited = Array.isArray(row.cited_urls) ? (row.cited_urls as string[]) : [];
  const sources = Array.isArray(row.search_sources) ? (row.search_sources as { url?: string }[]) : [];
  return (
    <div>
      <p className="text-[11px] tracking-[0.14em] text-pine">{title}</p>
      <p className="mt-2 text-sm text-ink whitespace-pre-wrap">{String(row.answer || "尚无完整回答。")}</p>
      <p className="mt-2 text-[11px] text-muted">
        提及 {flag(row.mention)} · 明确推荐 {flag(row.positive)} · 正面评价 {flag(row.positive_sentiment)} · 含引用 {flag(row.cited)} · 官网引用 {flag(row.official_cite)} · 检索
        {row.search_executed ? "已执行" : "未执行"} · 搜索次数 {String(row.search_call_count ?? 0)} · 时延 {String(row.latency_ms ?? "—")} ms
      </p>
      <p className="mt-1 text-[11px] text-muted">检索来源 {sources.length} · 平台返回的引用网址记录 {cited.length}</p>
    </div>
  );
}

function flag(value: unknown) {
  if (value == null) return "未记录";
  return value ? "是" : "否";
}
