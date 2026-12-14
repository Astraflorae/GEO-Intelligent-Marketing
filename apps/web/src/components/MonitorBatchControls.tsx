import { useState } from "react";
import { cancelBatch, retryBatch, runBatch, type MonitorBatch } from "../api/monitoring";

export function MonitorBatchControls({
  merchantId,
  batch,
  onChange,
}: {
  merchantId: string;
  batch: MonitorBatch | null;
  onChange: (batch: MonitorBatch) => void;
}) {
  const [error, setError] = useState("");
  if (!batch || (merchantId && batch.merchant_id !== merchantId)) return null;
  return (
    <div className="flex flex-wrap gap-3">
      {batch.status === "queued" ? (
        <button type="button" onClick={() => runBatch(batch.id).then(onChange)} className="text-xs text-gold">
          开始运行
        </button>
      ) : null}
      <button type="button" onClick={() => cancelBatch(batch.id).then(onChange)} className="text-xs text-gold">
        取消
      </button>
      <button
        type="button"
        onClick={() =>
          retryBatch(batch.id)
            .then(onChange)
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "没有失败项可重试。"))
        }
        className="text-xs text-[#b7c9be]"
      >
        只重试失败项
      </button>
      {error ? <p className="w-full text-xs text-[#f0c9c0]">{error}</p> : null}
    </div>
  );
}
