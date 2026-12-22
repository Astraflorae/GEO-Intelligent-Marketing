import { useEffect, useRef, useState } from "react";
import { listPlatforms, type MonitoringPlatform } from "../api/monitoring";
import {
  confirmBatchStart,
  previewBatchEstimate,
  type MonitorConfirmPreview,
} from "../api/monitorConfirm";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel } from "./MonitorRunPanel";
import type { MonitorBatch } from "../api/monitoring";
import { getBatch } from "../api/monitoring";
import { MonitorBatchControls } from "./MonitorBatchControls";
import { MonitorConfirmPanel } from "./MonitorConfirmPanel";

type ExecutionProps = {
  merchantId: string;
  versionId?: string;
  questionIds: string[];
  platforms?: string[];
  includeOffline?: boolean;
  concurrency?: string;
  trialDefault?: boolean;
};

export function MonitorExecution(props: ExecutionProps) {
  // New configuration, new owner of all in-flight work. Returning to a previous
  // selection must not restore its confirmation or old batch.
  const key = JSON.stringify([props.merchantId, props.versionId, props.questionIds,
    props.platforms, props.includeOffline, props.concurrency, props.trialDefault]);
  return <Execution key={key} {...props} />;
}

function Execution({
  merchantId,
  versionId,
  questionIds,
  platforms,
  includeOffline = false,
  concurrency = "auto",
  trialDefault = false,
}: ExecutionProps) {
  const [catalog, setCatalog] = useState<MonitoringPlatform[]>([]);
  const [selection, setSelection] = useState(platforms);
  const chosen = selection ?? catalog.filter(item => item.availability === "connected" && item.queue_role === "live").map(item => item.id);
  const [trial, setTrial] = useState(trialDefault);
  const [repeats, setRepeats] = useState(1);
  const [preview, setPreview] = useState<MonitorConfirmPreview | null>(null);
  const [checked, setChecked] = useState(false);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const generation = useRef(0);
  const confirmed = Boolean(merchantId && versionId && questionIds.length);
  const scope = {
    merchant_id: merchantId, version_id: versionId, question_ids: questionIds, platforms: chosen,
    repeats, trial, include_offline_control: includeOffline,
    concurrency_mode: concurrency === "auto" ? "adaptive" : "fixed",
    concurrency_target: concurrency === "auto" ? 8 : Number(concurrency),
  };

  useEffect(() => {
    let current = true;
    listPlatforms().then(rows => { if (current) setCatalog(rows); })
      .catch(() => { if (current) setError("平台名单读取失败。"); });
    return () => { current = false; };
  }, []);

  function invalidate() {
    generation.current++;
    setPreview(null);
    setChecked(false);
    setBusy(false);
    setError("");
  }

  useEffect(() => {
    if (!active || (active.runs && !["queued", "running"].includes(active.status))) return;
    const batch = active;
    let current = true;
    let timer: number;
    async function poll() {
      try {
        const row = await getBatch(batch.id);
        if (!current) return;
        if (row.id !== batch.id || row.merchant_id !== merchantId) throw new Error();
        setActive(previous => previous === batch ? row : previous);
        setError("");
        if (row === batch) timer = window.setTimeout(poll, 1200);
      } catch {
        if (!current) return;
        setError("批次进度刷新失败，将自动重试。");
        timer = window.setTimeout(poll, 3000);
      }
    }
    // Acknowledgements lack run details, even if the batch already finished.
    timer = window.setTimeout(poll, active.runs ? 1200 : 0);
    return () => { current = false; window.clearTimeout(timer); };
  }, [active, merchantId]);

  async function loadPreview() {
    if (!confirmed || busy || !chosen.length) return;
    invalidate();
    const request = generation.current;
    setBusy(true);
    try {
      const result: MonitorConfirmPreview & { include_offline_control?: boolean } =
        await previewBatchEstimate({ ...scope, action: "batch_start" });
      if (request !== generation.current) return;
      // The server sorts IDs. A trial retains up to two questions and
      // the first live platform, along with selected offline controls.
      const ids = result.question_ids ?? [];
      const admitted = result.platforms ?? [];
      const expectedPlatforms = trial
        ? chosen.filter(id => catalog.find(p => p.id === id)?.queue_role === "offline_control")
          .concat(chosen.filter(id => catalog.find(p => p.id === id)?.queue_role === "live").slice(0, 1))
        : chosen;
      if (result.action !== "batch_start" || result.merchant_id !== merchantId || result.version_id !== versionId
          || result.trial !== trial || result.repeats !== repeats || result.include_offline_control !== includeOffline
          || !ids.length || ids.length !== (trial ? Math.min(2, questionIds.length) : questionIds.length)
          || new Set(ids).size !== ids.length || !ids.every(id => questionIds.includes(id))
          || !admitted.length || JSON.stringify([...admitted].sort()) !== JSON.stringify([...expectedPlatforms].sort())) {
        throw new Error("预览范围与当前选择不一致，请重新预览。");
      }
      setPreview(result);
    } catch (reason: unknown) {
      if (request === generation.current) setError(reason instanceof Error ? reason.message : "预览失败。");
    } finally {
      if (request === generation.current) setBusy(false);
    }
  }

  async function startConfirmed() {
    if (!preview?.confirmation_token || !checked || !confirmed || busy) return;
    setBusy(true);
    setError("");
    setChecked(false);
    try {
      const row = (await confirmBatchStart(scope, preview.confirmation_token)) as MonitorBatch;
      if (!row.id || row.merchant_id !== merchantId) throw new Error("批次与当前商家不一致，请核对监测历史。");
      setActive(row);
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "未能启动监测。");
    } finally {
      setBusy(false);
      setPreview(null);
    }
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
        <MonitorBatchControls merchantId={merchantId} batch={active} onChange={row => {
          if (row.id === active.id && row.merchant_id === merchantId) setActive(row);
        }} />
        <BatchMetrics batch={active} />
        <ul className="mt-4 max-h-[28rem] space-y-3 overflow-auto text-xs">
          {(active.runs ?? []).map((run) => (
            <MonitorRunPanel key={run.id} run={run} />
          ))}
        </ul>
      </section>
    );
  }

  return (
    <section className="mt-6 rounded-[28px] bg-jade p-6">
      <p className="text-[11px] tracking-[0.18em] text-pine">监测执行（需确认）</p>
      <p className="mt-2 text-sm text-muted">先预览请求范围与费用，确认后才会发起可能产生费用的调用。费用无法可靠估算时显示未知，不虚构金额。</p>
      <fieldset disabled={busy && !!preview} className="min-w-0">
      {catalog.length ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {catalog.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                invalidate();
                setSelection(chosen.includes(item.id) ? chosen.filter(id => id !== item.id) : [...chosen, item.id]);
              }}
              className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-ink text-white" : "bg-white/60 text-ink"}`}
            >
              {item.name}
            </button>
          ))}
        </div>
      ) : null}
      <div className="mt-4 flex flex-wrap items-center gap-4 text-xs">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={trial} onChange={(event) => { invalidate(); setTrial(event.target.checked); }} />
          小规模试运行
        </label>
        <label className="flex items-center gap-2">
          每题重复
          <select value={repeats} onChange={(event) => { invalidate(); setRepeats(Number(event.target.value)); }} className="rounded border border-line bg-white px-2 py-1">
            {[1, 2, 3].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
      </div>
      </fieldset>
      {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
      <div className="mt-4 flex flex-wrap gap-3">
        <button type="button" disabled={busy || !questionIds.length || !chosen.length || (trial && !catalog.length)} onClick={loadPreview} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
          预览费用与范围
        </button>
        <button type="button" disabled={busy || !checked || !preview?.confirmation_token} onClick={startConfirmed} className="rounded-full bg-gold px-4 py-2 text-sm text-ink disabled:opacity-50">
          确认并开始监测
        </button>
      </div>
      <MonitorConfirmPanel preview={preview} checked={checked} onChecked={setChecked} />
    </section>
  );
}
