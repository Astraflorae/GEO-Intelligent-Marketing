import { useEffect, useState } from "react";
import { Link } from "react-router";
import { estimateBatch, getBatch, runBatch, startBatch, type MonitorBatch } from "../api/monitoring";
import { MonitorBatchControls } from "./MonitorBatchControls";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel } from "./MonitorRunPanel";

type Estimate = {
  estimated_cny: number;
  runs: number;
  note: string;
  over_budget?: boolean;
  over_runs?: boolean;
};

export function MonitorExecution({
  merchantId,
  versionId,
  questionIds,
  platforms,
  includeOffline = false,
  concurrency = "auto",
}: {
  merchantId: string;
  versionId: string;
  questionIds: string[];
  platforms: string[];
  includeOffline?: boolean;
  concurrency?: string;
}) {
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const confirmed = Boolean(versionId && questionIds.length);

  useEffect(() => {
    if (!merchantId || !confirmed || platforms.length === 0) {
      setEstimate(null);
      return;
    }
    setBusy(true);
    estimateBatch({
      merchant_id: merchantId,
      question_ids: questionIds,
      platforms,
      include_offline_control: includeOffline,
    })
      .then(setEstimate)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "费用预估失败。"))
      .finally(() => setBusy(false));
  }, [merchantId, versionId, questionIds.join(","), platforms.join(","), includeOffline]);

  useEffect(() => {
    if (!active || !["queued", "running"].includes(active.status)) return;
    const timer = window.setInterval(() => getBatch(active.id).then(setActive), 1200);
    return () => window.clearInterval(timer);
  }, [active?.id, active?.status]);

  function begin(start: boolean) {
    if (!confirmed) return;
    setBusy(true);
    setError("");
    startBatch({
      merchant_id: merchantId,
      question_ids: questionIds,
      platforms,
      include_offline_control: includeOffline,
      start,
      concurrency_mode: concurrency === "auto" ? "adaptive" : "fixed",
      concurrency_target: concurrency === "auto" ? 8 : Number(concurrency),
    })
      .then((row) => (start ? getBatch(row.id) : row))
      .then(setActive)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "未能保存或开跑。"))
      .finally(() => setBusy(false));
  }

  if (!confirmed) {
    return (
      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-sm text-muted">请先确认题库版本。未确认草稿不会发起付费监测。</p>
      </section>
    );
  }

  if (active) {
    return (
      <section className="mt-8 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
        {error ? <p className="mb-3 text-sm text-[#f0c9c0]">{error}</p> : null}
        <p className="text-[11px] tracking-[0.18em] text-gold">{active.status === "queued" ? "批次已保存" : "报告"}</p>
        <p className="mt-3 text-3xl font-semibold text-gold">{active.progress}%</p>
        <p className="mt-1 text-xs text-[#b7c9be]">
          {active.status_label} · {active.current_step}
        </p>
        <BatchLiveBar batch={active} />
        <div className="mt-4">
          <MonitorBatchControls merchantId={merchantId} batch={active} onChange={setActive} />
        </div>
        <BatchMetrics batch={active} />
        <ul className="mt-4 max-h-[28rem] space-y-3 overflow-auto text-xs">
          {(active.runs ?? []).map((run) => (
            <MonitorRunPanel key={run.id} run={run} />
          ))}
        </ul>
        <Link to="/monitors" className="mt-4 inline-block text-xs text-[#b7c9be]">
          回到监测首页
        </Link>
      </section>
    );
  }

  return (
    <section className="mt-8 rounded-[28px] bg-jade p-6">
      {error ? <p className="mb-3 text-sm text-[#9a5a4a]">{error}</p> : null}
      <p className="text-3xl font-semibold text-ink">{estimate?.estimated_cny ?? "—"} 元</p>
      <p className="mt-2 text-sm text-muted">
        约 {estimate?.runs ?? 0} 次调用 · {questionIds.length} 条已确认问题。预估不是账单。
      </p>
      {estimate?.over_budget || estimate?.over_runs ? <p className="mt-3 text-sm text-[#9a5a4a]">超出上限，请减少问题或平台后再开始。</p> : null}
      <div className="mt-6 flex flex-wrap gap-3">
        <button type="button" disabled={busy} onClick={() => begin(false)} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
          先保存批次
        </button>
        <button type="button" disabled={busy || estimate?.over_budget || estimate?.over_runs} onClick={() => begin(true)} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
          确认并开始监测
        </button>
        {active?.status === "queued" ? (
          <button type="button" onClick={() => runBatch(active.id).then(setActive)} className="text-sm text-pine">
            开始监测
          </button>
        ) : null}
      </div>
    </section>
  );
}
