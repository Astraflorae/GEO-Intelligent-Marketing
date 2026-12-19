import { useEffect, useState } from "react";
import type { MonitorBatch } from "../api/monitoring";
import { getBatchReuseHint } from "../api/monitorConfirm";

export function MonitorHistoryReviewPanel({ batch }: { batch: MonitorBatch | null }) {
  const [hint, setHint] = useState<string>("");
  const [version, setVersion] = useState<string>("");

  useEffect(() => {
    if (!batch?.id) {
      setHint("");
      setVersion("");
      return;
    }
    getBatchReuseHint(batch.id)
      .then((row) => {
        setHint(row.note);
        setVersion(row.version_label || "");
      })
      .catch(() => {
        setHint("查看历史批次不产生新监测调用。");
        setVersion("");
      });
  }, [batch?.id]);

  if (!batch) return null;
  return (
    <aside className="mt-4 rounded-2xl border border-white/10 bg-white/5 p-4 text-xs text-[#b7c9be]">
      <p className="text-[11px] tracking-[0.16em] text-gold">核查 · 历史复用</p>
      <p className="mt-2">批次 {batch.id.slice(0, 8)}… · 题库 {version || "—"}</p>
      <p className="mt-2 leading-relaxed">{hint}</p>
      <p className="mt-2 text-[#8aa292]">本面板仅说明范围与复用规则，不替代执行按钮。</p>
    </aside>
  );
}
