import { useEffect, useState } from "react";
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

export function MonitorExecution({
  merchantId,
  versionId,
  questionIds,
  platforms,
  includeOffline = false,
  concurrency = "auto",
  trialDefault = false,
}: {
  merchantId: string;
  versionId?: string;
  questionIds: string[];
  platforms?: string[];
  includeOffline?: boolean;
  concurrency?: string;
  trialDefault?: boolean;
}) {
  const [catalog, setCatalog] = useState<MonitoringPlatform[]>([]);
  const [chosen, setChosen] = useState<string[]>(platforms ?? []);
  const [trial, setTrial] = useState(trialDefault);
  const [repeats, setRepeats] = useState(1);
  const [preview, setPreview] = useState<MonitorConfirmPreview | null>(null);
  const [checked, setChecked] = useState(false);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const confirmed = Boolean(versionId && questionIds.length);

  useEffect(() => {
    listPlatforms()
      .then((rows) => {
        setCatalog(rows);
        if (!platforms?.length) {
          setChosen(rows.filter((item) => item.availability === "connected" && item.queue_role === "live").map((item) => item.id));
        }
      })
      .catch(() => setError("平台名单读取失败。"));
  }, []);

  useEffect(() => {
    if (platforms?.length) setChosen(platforms);
  }, [platforms?.join(",")]);

  useEffect(() => {
    setPreview(null);
    setChecked(false);
  }, [chosen.join(","), repeats, trial, includeOffline, versionId, questionIds.join(",")]);

  useEffect(() => {
    if (!active || !["queued", "running"].includes(active.status)) return;
    const timer = window.setInterval(() => getBatch(active.id).then(setActive), 1200);
    return () => window.clearInterval(timer);
  }, [active?.id, active?.status]);

  async function loadPreview() {
    if (!confirmed) return;
    setBusy(true);
    setError("");
    try {
      setPreview(
        await previewBatchEstimate({
          merchant_id: merchantId,
          version_id: versionId || undefined,
          question_ids: questionIds,
          platforms: chosen,
          repeats,
          trial,
          include_offline_control: includeOffline,
          action: "batch_start",
        }),
      );
      setChecked(false);
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "预览失败。");
    } finally {
      setBusy(false);
    }
  }

  async function startConfirmed() {
    if (!preview?.confirmation_token || !checked || !confirmed) return;
    setBusy(true);
    setError("");
    try {
      const row = (await confirmBatchStart(
        {
          merchant_id: merchantId,
          version_id: versionId || undefined,
          question_ids: questionIds,
          platforms: chosen,
          repeats,
          trial,
          include_offline_control: includeOffline,
          concurrency_mode: concurrency === "auto" ? "adaptive" : "fixed",
          concurrency_target: concurrency === "auto" ? 8 : Number(concurrency),
        },
        preview.confirmation_token,
      )) as MonitorBatch;
      setActive(await getBatch(row.id));
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "未能启动监测。");
    } finally {
      setBusy(false);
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
        <MonitorBatchControls merchantId={merchantId} batch={active} onChange={setActive} />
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
      {catalog.length ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {catalog.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setChosen((value) => (value.includes(item.id) ? value.filter((id) => id !== item.id) : [...value, item.id]))}
              className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-ink text-white" : "bg-white/60 text-ink"}`}
            >
              {item.name}
            </button>
          ))}
        </div>
      ) : null}
      <div className="mt-4 flex flex-wrap items-center gap-4 text-xs">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={trial} onChange={(event) => setTrial(event.target.checked)} />
          小规模试运行
        </label>
        <label className="flex items-center gap-2">
          每题重复
          <select value={repeats} onChange={(event) => setRepeats(Number(event.target.value))} className="rounded border border-line bg-white px-2 py-1">
            {[1, 2, 3].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
      <div className="mt-4 flex flex-wrap gap-3">
        <button type="button" disabled={busy || !questionIds.length || !chosen.length} onClick={loadPreview} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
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
