import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listMerchants, type Merchant } from "../api/merchants";
import { ComparePanel } from "../components/ComparePanel";
import { cancelBatch, getBatch, getCompare, listBatches, retryBatch, type MonitorBatch, type PlatformCompare } from "../api/monitoring";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel } from "../components/MonitorRunPanel";
import { rise } from "../motion";

export function MonitorHistoryPage() {
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [compare, setCompare] = useState<PlatformCompare | null>(null);

  useEffect(() => {
    listMerchants({})
      .then((rows) => {
        setMerchants(rows);
        setMerchantId(rows[0]?.id ?? "");
      })
      .catch(() => setError("商家读取失败。"));
  }, []);

  useEffect(() => {
    setActive(null);
    setBatches([]);
    listBatches(merchantId || undefined)
      .then(setBatches)
      .catch(() => setBatches([]));
  }, [merchantId]);

  useEffect(() => {
    if (!active || !["queued", "running"].includes(active.status)) return;
    const timer = window.setInterval(() => getBatch(active.id).then((row) => {
      if (merchantId && row.merchant_id !== merchantId) return;
      setActive(row);
    }), 1200);
    return () => window.clearInterval(timer);
  }, [active?.id, active?.status, merchantId]);

  const runs = (active?.runs ?? []).filter((run) => !filter || run.prompt_text.includes(filter) || (run.status_label ?? "").includes(filter));

  return (
    <motion.div variants={rise} initial="hidden" animate="show">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">HISTORY</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">历史报告</h1>
          <p className="mt-2 text-sm text-muted">按商家隔离。展开单题查看原文、品牌位次、来源与引用。</p>
        </div>
        <Link to="/monitors" className="text-sm text-pine">
          返回监测
        </Link>
      </div>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="mt-6 border-b border-line bg-transparent py-1 text-sm outline-none">
        <option value="">全部商家</option>
        {merchants.map((item) => (
          <option key={item.id} value={item.id}>
            {item.name}
          </option>
        ))}
      </select>
      <div className="mt-8 grid gap-6 lg:grid-cols-[280px_1fr]">
        <ul className="max-h-[36rem] overflow-auto rounded-[28px] bg-jade p-4">
          {batches.length === 0 ? <li className="text-sm text-muted">暂无批次。</li> : null}
          {batches.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => {
                  getBatch(item.id).then((row) => {
                    if (merchantId && row.merchant_id !== merchantId) return;
                    setActive(row);
                  });
                  getCompare({ merchantId: merchantId || undefined, batchId: item.id })
                    .then(setCompare)
                    .catch(() => setCompare(null));
                }}
                className="pressable flex w-full justify-between border-t border-line py-3 text-left text-sm first:border-t-0"
              >
                <span>{item.status_label}</span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
        <section className="rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
          {active ? (
            <>
              <p className="text-[11px] tracking-[0.16em] text-gold">批次监测</p>
              <p className="mt-2 text-3xl font-semibold text-gold">{active.progress}%</p>
              <p className="mt-1 text-xs text-[#b7c9be]">
                {active.status_label} · {active.current_step}
              </p>
              <BatchLiveBar batch={active} />
              <div className="mt-4 flex gap-3">
                <button type="button" onClick={() => cancelBatch(active.id).then(setActive)} className="pressable text-xs text-gold">
                  取消
                </button>
                <button
                  type="button"
                  onClick={() =>
                    retryBatch(active.id)
                      .then(setActive)
                      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "没有失败项可重试。"))
                  }
                  className="pressable text-xs text-[#b7c9be]"
                >
                  只重试失败项
                </button>
              </div>
              <BatchMetrics batch={active} />
              <input
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
                placeholder="筛选问题"
                className="mt-4 w-full border-b border-white/15 bg-transparent py-2 text-sm outline-none"
              />
              <div className="mt-4">
                <ComparePanel compare={compare} />
              </div>
              <ul className="mt-4 max-h-[32rem] space-y-3 overflow-auto text-xs">
                {runs.map((run) => (
                  <MonitorRunPanel key={run.id} run={run} />
                ))}
              </ul>
            </>
          ) : (
            <p className="text-sm text-[#b7c9be]">选择左侧批次查看摘要、原文与证据。</p>
          )}
        </section>
      </div>
    </motion.div>
  );
}
