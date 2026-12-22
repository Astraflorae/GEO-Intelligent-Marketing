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

type ControlsProps = {
  merchantId?: string;
  batch: MonitorBatch | null;
  onChange: (row: MonitorBatch) => void;
};

export function MonitorBatchControls({ merchantId, batch, onChange }: ControlsProps) {
  if (!batch || (merchantId && batch.merchant_id !== merchantId)) return null;
  const key = JSON.stringify([batch.merchant_id, batch.id, batch.status, batch.done, batch.fail]);
  return <BatchActions key={key} current={batch} onChange={onChange} />;
}

function BatchActions({ current, onChange }: { current: MonitorBatch; onChange: ControlsProps["onChange"] }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<"run" | "retry" | null>(null);
  const [preview, setPreview] = useState<MonitorConfirmPreview | null>(null);
  const [checked, setChecked] = useState(false);

  const batch = current;

  function reset() {
    setMode(null);
    setPreview(null);
    setChecked(false);
    setError("");
  }

  function apply(row: MonitorBatch) {
    if (row.id !== current.id || row.merchant_id !== current.merchant_id) {
      throw new Error("批次信息不符，请重新查看监测历史。");
    }
    onChange(row);
  }

  async function open(next: "run" | "retry") {
    setBusy(true);
    reset();
    try {
      const row = await (next === "run" ? previewBatchRun : previewBatchRetry)(current.id);
      if (row.batch_id !== current.id || row.merchant_id !== current.merchant_id || row.action !== "batch_" + next) {
        throw new Error("预览与当前批次不一致，请重新预览。");
      }
      setPreview(row);
      setMode(next);
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "无法预览本次范围。");
    } finally {
      setBusy(false);
    }
  }

  async function submitConfirm() {
    if (!preview?.confirmation_token || !checked || !mode || busy) return;
    setBusy(true);
    reset();
    try {
      const fn = mode === "run" ? confirmBatchRun : confirmBatchRetry;
      const row = (await fn(current.id, preview.confirmation_token)) as MonitorBatch;
      apply(row);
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
          <button type="button" disabled={busy} onClick={() => {
            reset();
            setBusy(true);
            cancelBatch(current.id).then(apply).catch(() => setError("无法确认是否已取消，请查看监测历史。"))
              .finally(() => setBusy(false));
          }} className="pressable text-xs text-gold">
            取消
          </button>
        ) : null}
        {["queued", "cancelled", "failed"].includes(batch.status) ? (
          <button type="button" disabled={busy} onClick={() => open("run")} className="pressable text-xs text-[#b7c9be]">
            确认后运行
          </button>
        ) : null}
        {batch.status === "failed" || (batch.fail ?? 0) > 0 ? (
          <button type="button" disabled={busy} onClick={() => open("retry")} className="pressable text-xs text-[#b7c9be]">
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
