import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { ComparePanel } from "../components/ComparePanel";
import { useMerchant } from "../store";
import { getBatch, getCompare, listBatches, type MonitorBatch, type PlatformCompare } from "../api/monitoring";
import { HistoryLinkPanel } from "../components/HistoryLinkPanel";
import { MonitorBatchControls } from "../components/MonitorBatchControls";
import { MonitorHistoryReviewPanel } from "../components/MonitorHistoryReviewPanel";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel } from "../components/MonitorRunPanel";
import { batchCaption } from "../monitor/display";
import { rise } from "../motion";

export function MonitorHistoryPage() {
  const { merchantId } = useMerchant();
  return <History key={merchantId} merchantId={merchantId} />;
}

function History({ merchantId }: { merchantId: string }) {
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [selected, setSelected] = useState("");
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [compare, setCompare] = useState<PlatformCompare | null>(null);
  const activeId = active?.id;
  const inProgress = active?.status === "queued" || active?.status === "running";

  useEffect(() => {
    listBatches(merchantId || undefined)
      .then(setBatches)
      .catch(() => setError("历史批次读取失败。"));
  }, [merchantId]);

  useEffect(() => {
    if (!selected) return;
    let alive = true;
    getBatch(selected).then((row) => {
      if (!alive) return;
      if (row.id !== selected || (merchantId && row.merchant_id !== merchantId)) throw new Error();
      setActive(row);
    }).catch(() => {
      if (!alive) return;
      setSelected("");
      setError("批次详情读取失败，请重新选择批次。");
    });
    return () => { alive = false; };
  }, [selected, merchantId]);

  useEffect(() => {
    if (!activeId || activeId !== selected || inProgress) return;
    let alive = true;
    getCompare({ merchantId: merchantId || undefined, batchId: selected })
      .then((row) => { if (alive) setCompare(row); })
      .catch(() => { if (alive) setError("该批次的平台对照暂时无法读取。"); });
    return () => { alive = false; };
  }, [activeId, inProgress, selected, merchantId]);

  useEffect(() => {
    if (!activeId || activeId !== selected || !inProgress) return;
    let alive = true;
    const timer = window.setInterval(() => getBatch(activeId).then((row) => {
      if (!alive || (merchantId && row.merchant_id !== merchantId)) return;
      setError("");
      setActive(row);
    }).catch(() => { if (alive) setError("批次进度刷新失败。"); }), 1200);
    return () => { alive = false; window.clearInterval(timer); };
  }, [activeId, inProgress, selected, merchantId]);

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
      <div className="mt-8 grid gap-6 lg:grid-cols-[280px_1fr]">
        <ul className="max-h-[36rem] overflow-auto rounded-[28px] bg-jade p-4">
          {batches.length === 0 ? <li className="text-sm text-muted">暂无批次。</li> : null}
          {batches.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                aria-pressed={selected === item.id}
                onClick={() => {
                  if (selected === item.id) return;
                  setError("");
                  setActive(null);
                  setCompare(null);
                  setSelected(item.id);
                }}
                className="pressable flex w-full justify-between gap-3 border-t border-line p-3 text-left text-sm first:border-t-0 aria-pressed:rounded-xl aria-pressed:bg-white/70"
              >
                <span>{item.status_label ?? item.status} · {item.id.slice(0, 8)}<span className="mt-1 block text-xs text-muted">{batchCaption(item)}</span></span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
        <section className="min-w-0 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
          {active && active.id === selected ? (
            <>
              <p className="text-[11px] tracking-[0.16em] text-gold">批次监测</p>
              <p className="mt-2 text-3xl font-semibold text-gold">{active.progress}%</p>
              <p className="mt-1 text-xs text-[#b7c9be]">
                {active.status_label} · {active.current_step}
              </p>
              <BatchLiveBar batch={active} />
              <div className="mt-4">
                <MonitorBatchControls merchantId={merchantId} batch={active} onChange={(row) => setActive((prev) => prev?.id === row.id ? row : prev)} />
              </div>
              <HistoryLinkPanel merchantId={merchantId} batchId={active?.id} />
              <MonitorHistoryReviewPanel batch={active} />
              <BatchMetrics batch={active} />
              <input
                value={filter}
                onChange={(event) => setFilter(event.target.value)}
                placeholder="筛选问题"
                className="mt-4 w-full border-b border-white/15 bg-transparent py-2 text-sm outline-none"
              />
              {!inProgress && compare && <div className="mt-4"><ComparePanel compare={compare} /></div>}
              <ul className="mt-4 max-h-[32rem] space-y-3 overflow-auto text-xs">
                {runs.map((run) => (
                  <MonitorRunPanel key={run.id} run={run} />
                ))}
              </ul>
            </>
          ) : (
            <p className="text-sm text-[#b7c9be]">{selected && !error ? "正在读取批次…" : "选择批次查看摘要、原文与证据。"}</p>
          )}
        </section>
      </div>
    </motion.div>
  );
}
