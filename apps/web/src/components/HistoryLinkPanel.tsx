import { useEffect, useState } from "react";

export function HistoryLinkPanel({
  merchantId,
  batchId,
  onChanged,
}: {
  merchantId: string;
  batchId?: string;
  onChanged?: () => void;
}) {
  const [note, setNote] = useState("历史关联由独立模块提供。同文探索不计正式统计。");

  useEffect(() => {
    if (!merchantId) return;
    const query = new URLSearchParams({ merchant_id: merchantId });
    if (batchId) query.set("batch_id", batchId);
    fetch(`/api/history/links?${query}`)
      .then((response) => {
        if (!response.ok) throw new Error("no-links");
        return response.json();
      })
      .then((body) => {
        const count = Array.isArray(body) ? body.length : body?.confirmed_n ?? 0;
        setNote(`已确认关联 ${count} 条。未确认的同文探索不计正式统计。`);
        onChanged?.();
      })
      .catch(() => {
        setNote("本题批次尚未关联到已确认题库版本。同文探索不计正式统计。");
      });
  }, [merchantId, batchId]);

  return (
    <div className="mt-4 rounded-2xl bg-white/8 p-3 text-xs leading-6 text-[#b7c9be]">
      <p className="text-[11px] tracking-[0.16em] text-gold">历史关联</p>
      <p className="mt-1">{note}</p>
    </div>
  );
}
