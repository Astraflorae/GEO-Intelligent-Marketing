import type { MonitorConfirmPreview } from "../api/monitorConfirm";

export function MonitorConfirmPanel({
  preview,
  checked,
  onChecked,
}: {
  preview: MonitorConfirmPreview | null;
  checked: boolean;
  onChecked: (value: boolean) => void;
}) {
  if (!preview) return null;
  const costText =
    preview.cost_unknown || preview.estimated_cny == null
      ? "费用未知（不虚构金额）"
      : `预估约 ${preview.estimated_cny} 元（非账单）`;
  return (
    <section className="mt-4 rounded-2xl border border-line bg-white/50 p-4 text-sm">
      <p className="text-[11px] tracking-[0.16em] text-pine">付费操作预览</p>
      <p className="mt-2 text-ink">
        商家 {preview.merchant_name || "—"} · 题库 {preview.version_label || "—"}
      </p>
      <p className="mt-1 text-muted">
        问题 {preview.question_count ?? preview.question_ids?.length ?? "—"} 条 · 平台 {(preview.platforms ?? []).join("、") || preview.platform_name || "—"} ·
        每题重复 {preview.repeats ?? 1} 次 · 预计请求 {preview.runs ?? "—"} 次
      </p>
      <p className="mt-1 text-muted">联网搜索：{preview.web_search_enabled ? "是（可能有额外搜索/Token 费用）" : "否"}</p>
      <p className="mt-2 font-medium text-ink">{costText}</p>
      {preview.cost_note ? <p className="mt-1 text-xs text-muted">{preview.cost_note}</p> : null}
      {preview.trial ? <p className="mt-2 text-xs text-pine">试运行：已限制为少量问题与单平台。</p> : null}
      <label className="mt-4 flex items-start gap-2 text-xs text-ink">
        <input type="checkbox" checked={checked} onChange={(event) => onChecked(event.target.checked)} className="mt-0.5" />
        <span>我已阅读上述范围，确认可能产生费用后才继续。</span>
      </label>
      {preview.expires_at ? <p className="mt-2 text-[10px] text-muted">确认有效期至 {preview.expires_at}</p> : null}
    </section>
  );
}
