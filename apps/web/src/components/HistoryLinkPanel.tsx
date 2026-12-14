import { useCallback, useEffect, useState } from "react";

type HistoryRow = {
  run_id: string;
  prompt_text: string;
  platform?: string;
  model?: string;
  stored_question_id?: string | null;
  candidate_question_id?: string | null;
  candidate_ids?: string[];
  reliability: string;
  eligible_to_confirm?: boolean;
  reasons?: string[];
};

type HistoryInspect = {
  note?: string;
  write?: boolean;
  backfill?: boolean;
  local_windows_connected?: boolean;
  counts?: {
    official_n?: number;
    same_text_n?: number;
    conflict_n?: number;
    unmatched_n?: number;
    eligible_n?: number;
    missing_question_id_n?: number;
    run_n?: number;
  };
  official?: HistoryRow[];
  same_text?: HistoryRow[];
  conflict?: HistoryRow[];
  unmatched?: HistoryRow[];
};

function Column({
  title,
  hint,
  rows,
}: {
  title: string;
  hint: string;
  rows: HistoryRow[];
}) {
  return (
    <section className="min-w-0 rounded-2xl bg-white/8 p-3">
      <p className="text-[11px] tracking-[0.16em] text-gold">
        {title} · {rows.length}
      </p>
      <p className="mt-1 text-[11px] leading-5 text-[#8aa394]">{hint}</p>
      <ul className="mt-2 max-h-48 space-y-2 overflow-auto">
        {rows.length === 0 ? <li className="text-[#8aa394]">无</li> : null}
        {rows.map((row) => (
          <li key={row.run_id} className="border-t border-white/10 pt-2">
            <p className="text-[#e7f0ea]">{row.prompt_text || "（无问句）"}</p>
            <p className="text-[10px] text-[#8aa394]">
              {row.platform || "—"} · {row.model || "—"} · {row.reliability}
              {row.eligible_to_confirm ? " · 可确认" : ""}
            </p>
            {(row.reasons ?? []).slice(0, 2).map((reason) => (
              <p key={reason} className="text-[10px] text-[#8aa394]">
                {reason}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function HistoryLinkPanel({
  merchantId,
  batchId,
  onChanged,
}: {
  merchantId: string;
  batchId?: string;
  onChanged?: () => void;
}) {
  const [body, setBody] = useState<HistoryInspect | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const reload = useCallback(() => {
    if (!merchantId) return;
    const query = new URLSearchParams({ merchant_id: merchantId });
    if (batchId) query.set("batch_id", batchId);
    fetch(`/api/history/inspect?${query}`)
      .then((response) => {
        if (!response.ok) throw new Error("inspect-failed");
        return response.json() as Promise<HistoryInspect>;
      })
      .then((next) => {
        setBody(next);
        setError("");
        onChanged?.();
      })
      .catch(() => {
        setError("历史核查不可用。");
      });
  }, [merchantId, batchId, onChanged]);

  useEffect(() => {
    reload();
  }, [reload]);

  async function post(path: string, extra: Record<string, unknown> = {}) {
    setBusy(path);
    setError("");
    try {
      const response = await fetch(`/api/history/${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ merchant_id: merchantId, batch_id: batchId || null, ...extra }),
      });
      const next = (await response.json()) as HistoryInspect & { detail?: string };
      if (!response.ok) {
        setError(typeof next.detail === "string" ? next.detail : "操作未完成。");
        return;
      }
      setBody(next);
      onChanged?.();
    } catch {
      setError("操作未完成。");
    } finally {
      setBusy("");
    }
  }

  const counts = body?.counts ?? {};
  const eligible = body?.same_text?.filter((row) => row.eligible_to_confirm) ?? [];

  return (
    <div className="mt-4 rounded-2xl bg-white/8 p-3 text-xs leading-6 text-[#b7c9be]">
      <p className="text-[11px] tracking-[0.16em] text-gold">历史关联</p>
      <p className="mt-1">{body?.note || "只读预览。同文探索不计正式统计。用户确认后才写入关联。"}</p>
      <p className="text-[11px] text-[#8aa394]">
        本机 Windows 未连接。导出材料只读，默认不回填。正式 {counts.official_n ?? 0} · 同文 {counts.same_text_n ?? 0} · 冲突{" "}
        {counts.conflict_n ?? 0} · 未匹配 {counts.unmatched_n ?? 0} · 可确认 {counts.eligible_n ?? 0}
      </p>
      {error ? <p className="text-[#d7a39a]">{error}</p> : null}
      <div className="mt-3 grid gap-2 md:grid-cols-3">
        <Column title="正式统计" hint="已可靠确认或运行自带有效编号。计入 effective_question_ids。" rows={body?.official ?? []} />
        <Column title="同文探索" hint="完整问句相同但历史题目身份未确认。不得当正式编号。" rows={body?.same_text ?? []} />
        <Column
          title="无法关联 / 冲突"
          hint="无唯一匹配、商家不一致或题目冲突。"
          rows={[...(body?.conflict ?? []), ...(body?.unmatched ?? [])]}
        />
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          disabled={Boolean(busy) || !merchantId}
          onClick={() => post("preview")}
          className="rounded-full border border-white/20 px-3 py-1 text-[11px] text-[#e7f0ea] disabled:opacity-40"
        >
          {busy === "preview" ? "写入预览…" : "写入预览（不确认）"}
        </button>
        <button
          type="button"
          disabled={Boolean(busy) || eligible.length === 0}
          onClick={() =>
            post("confirm", {
              confirmed: true,
              run_ids: eligible.map((row) => row.run_id),
            })
          }
          className="rounded-full bg-gold px-3 py-1 text-[11px] text-ink disabled:opacity-40"
        >
          {busy === "confirm" ? "确认中…" : `确认 ${eligible.length} 条合格项`}
        </button>
        <button
          type="button"
          disabled={Boolean(busy) || !merchantId}
          onClick={() => post("rollback")}
          className="rounded-full border border-white/20 px-3 py-1 text-[11px] text-[#e7f0ea] disabled:opacity-40"
        >
          {busy === "rollback" ? "回滚中…" : "回滚已确认关联"}
        </button>
      </div>
    </div>
  );
}
