import { useEffect, useState } from "react";
import type { MonitorBatch } from "../api/monitoring";
import { getBatchReuseHint } from "../api/monitorConfirm";

export function MonitorHistoryReviewPanel({ batch }: { batch: MonitorBatch | null }) {
  return batch?.id ? <BatchReview key={batch.id} batchId={batch.id} /> : null;
}

function BatchReview({ batchId }: { batchId: string }) {
  const [hint, setHint] = useState("正在读取历史批次说明。");
  const [version, setVersion] = useState("");

  useEffect(() => {
    let active = true;
    getBatchReuseHint(batchId)
      .then((row) => {
        if (!active) return;
        if (row.batch_id !== batchId) {
          setHint("返回的批次与当前选择不符，请重新选择。");
          return;
        }
        setHint(row.note);
        setVersion(row.version_label || "");
      })
      .catch(() => {
        if (active) setHint("暂时无法读取说明。查看历史批次不产生新监测调用。");
      });
    return () => { active = false; };
  }, [batchId]);

  return (
    <aside className="mt-4 rounded-2xl border border-white/10 bg-white/5 p-4 text-xs text-[#b7c9be]">
      <p className="text-[11px] tracking-[0.16em] text-gold">核查 · 历史复用</p>
      <p className="mt-2">批次 {batchId.slice(0, 8)}… · 题库 {version || "—"}</p>
      <p className="mt-2 leading-relaxed">{hint}</p>
      <p className="mt-2 text-[#8aa292]">本面板仅说明范围与复用规则，不替代执行按钮。</p>
    </aside>
  );
}
