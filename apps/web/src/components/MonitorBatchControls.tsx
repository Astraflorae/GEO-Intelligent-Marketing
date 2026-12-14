import { useState } from "react";
import type { MonitorBatch } from "../api/monitoring";
import { cancelBatch } from "../api/monitoring";
import {
  confirmBatchRetry,
  confirmBatchRun,
  previewBatchRetry,
  previewBatchRun,
  type MonitorConfirmPreview,
} from "../api/monitorConfirm";
import { MonitorConfirmPanel } from "./MonitorConfirmPanel";

export function MonitorBatchControls({
  merchantId,
  batch,
  onChange,
}: {
  merchantId?: string;
  batch: MonitorBatch | null;
  onChange: (row: MonitorBatch) => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"run" | "retry" | null>(null);
  const [preview, setPreview] = useState<MonitorConfirmPreview | null>(null);
  const [checked, setChecked] = useState(false);

  if (!batch || (merchantId && batch.merchant_id !== merchantId)) return null;
  const current = batch;

  function reset() {
    setMode(null);
    setPreview(null);
    setChecked(false);
    setError("");
  }

  async function openRun() {
    setBusy(true);
    setError("");
    try {
      setPreview(await previewBatchRun(current.id));
      setMode("run");
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "无法预览运行范围。");
    } finally {
      setBusy(false);
    }
  }

  async function openRetry() {
    setBusy(true);
    setError("");
    try {
      setPreview(await previewBatchRetry(current.id));
      setMode("retry");
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "无法预览重试范围。");
    } finally {
      setBusy(false);
    }
  }

  async function submitConfirm() {
    if (!preview?.confirmation_token || !checked || !mode) return;
    setBusy(true);
    setError("");
    try {
      const fn = mode === "run" ? confirmBatchRun : confirmBatchRetry;
      const row = (await fn(current.id, preview.confirmation_token)) as MonitorBatch;
      onChange(row);
      reset();
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "确认后未能启动。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-4">
      <div className="flex flex-wrap gap-3">
        {["queued", "running"].includes(batch.status) ? (
          <button type="button" disabled={busy} onClick={() => cancelBatch(current.id).then(onChange)} className="pressable text-xs text-gold">
            取消
          </button>
        ) : null}
        {["queued", "cancelled", "failed"].includes(batch.status) ? (
          <button type="button" disabled={busy} onClick={openRun} className="pressable text-xs text-[#b7c9be]">
            确认后运行
          </button>
        ) : null}
        {batch.status === "failed" || (batch.fail ?? 0) > 0 ? (
          <button type="button" disabled={busy} onClick={openRetry} className="pressable text-xs text-[#b7c9be]">
            确认后只重试失败项
          </button>
        ) : null}
      </div>
      {error ? <p className="mt-2 text-xs text-[#e8b4a8]">{error}</p> : null}
      <MonitorConfirmPanel preview={preview} checked={checked} onChecked={setChecked} />
      {preview && mode ? (
        <button
          type="button"
          disabled={busy || !checked || !preview.confirmation_token}
          onClick={submitConfirm}
          className="mt-3 rounded-full bg-gold px-4 py-2 text-xs text-ink disabled:opacity-50"
        >
          {mode === "run" ? "已确认并开始运行" : "已确认并重试失败项"}
        </button>
      ) : null}
    </div>
  );
}
