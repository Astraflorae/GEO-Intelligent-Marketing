import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listMerchants, type Merchant } from "../api/merchants";
import { getBatch, getCharts, getOverview, recomputeMetrics, type MonitorBatch, type MonitorCharts, type MonitorMetrics } from "../api/monitoring";
import { Skeleton, Toast } from "../components/EmptyState";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel, VisibilityCard } from "../components/MonitorRunPanel";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { rise } from "../motion";

export function MonitorsPage() {
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");

  function load(id: string) {
    setLoading(true);
    setMetrics(null);
    setBatches([]);
    setActive(null);
    setCharts(null);
    Promise.all([getOverview(id || undefined), getCharts({ merchantId: id || undefined })])
      .then(([row, chart]) => {
        setMetrics(row.historical?.metrics ?? row.metrics);
        setBatches(row.batches);
        setCharts(chart);
        const latest = row.latest_batch;
        if (latest && (!id || latest.merchant_id === id)) {
          setActive(latest);
        } else {
          setActive(null);
        }
      })
      .catch(() => setError("监测结果读取失败。"))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    listMerchants({})
      .then((rows) => {
        setMerchants(rows);
        setMerchantId(rows[0]?.id ?? "");
      })
      .catch(() => setError("商家读取失败。"));
  }, []);

  useEffect(() => {
    load(merchantId);
  }, [merchantId]);

  useEffect(() => {
    if (!active || !["queued", "running"].includes(active.status)) return;
    const timer = window.setInterval(() => {
      getBatch(active.id).then((row) => {
        if (merchantId && row.merchant_id !== merchantId) return;
        setActive(row);
        setBatches((current) => current.map((item) => (item.id === row.id ? row : item)));
      });
    }, 1200);
    return () => window.clearInterval(timer);
  }, [active?.id, active?.status, merchantId]);

  const runs = (active?.runs ?? []).filter((run) => !filter || run.prompt_text.includes(filter) || run.platform.includes(filter));

  return (
    <motion.div variants={rise} initial="hidden" animate="show">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">监测</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted">历史累计与最新批次分开。切换商家会清空上一商家的指标与报告。</p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="border-b border-line bg-transparent py-1 text-sm outline-none">
            <option value="">全部商家</option>
            {merchants.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
          {merchantId ? (
            <button
              type="button"
              className="pressable rounded-full border border-line px-3 py-1 text-xs"
              onClick={() =>
                recomputeMetrics(merchantId)
                  .then((row) => {
                    setNotice(`已用保存回答重算 ${row.updated} 条，未调用付费 API。`);
                    load(merchantId);
                  })
                  .catch(() => setError("重算失败。"))
              }
            >
              按原文重算
            </button>
          ) : null}
          <Link to="/monitors/new" className="pressable rounded-full bg-pine px-4 py-2 text-sm text-white">
            新建监测
          </Link>
        </div>
      </div>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <Toast text={notice} />

      <div className="mt-6 flex flex-wrap gap-3 text-xs">
        <Link to="/monitors/history" className="pressable rounded-full bg-jade px-3 py-1 text-ink">
          历史报告
        </Link>
        <Link to="/monitors/tasks" className="pressable rounded-full bg-jade px-3 py-1 text-ink">
          任务管理
        </Link>
        <Link to="/monitors/debug" className="text-muted">
          技术调试
        </Link>
      </div>

      <section className="mt-8 grid gap-4 lg:grid-cols-2">
        {loading ? <Skeleton className="h-52" /> : <VisibilityCard title="历史累计监测" metrics={metrics} />}
        {loading ? (
          <Skeleton className="h-52" />
        ) : (
          <VisibilityCard title="最新批次监测" metrics={active?.metrics ?? null} />
        )}
      </section>

      <section className="mt-8">
        <MonitorChartsPanel charts={charts} />
      </section>

      <section className="mt-8 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[11px] tracking-[0.18em] text-gold">最新批次监测</p>
          <Link to="/monitors/history" className="text-xs text-[#b7c9be]">
            全部报告
          </Link>
        </div>
        {active ? (
          <>
            <p className="mt-3 text-3xl font-semibold text-gold">{active.progress}%</p>
            <p className="mt-1 text-xs text-[#b7c9be]">
              {active.status_label} · {active.current_step}
            </p>
            <BatchLiveBar batch={active} />
            <BatchMetrics batch={active} />
            <input
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder="筛选问题或平台"
              className="mt-4 w-full border-b border-white/15 bg-transparent py-2 text-sm outline-none"
            />
            <ul className="mt-4 max-h-[28rem] space-y-3 overflow-auto text-xs">
              {runs.map((run) => (
                <MonitorRunPanel key={run.id} run={run} />
              ))}
            </ul>
          </>
        ) : (
          <p className="mt-6 text-sm text-[#b7c9be]">还没有该范围内的监测报告。从「新建监测」开始。</p>
        )}
      </section>

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">历史报告</p>
        {batches.length === 0 ? <p className="mt-4 text-sm text-muted">暂无历史批次。</p> : null}
        <ul className="mt-3">
          {batches.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => getBatch(item.id).then((row) => {
                  if (merchantId && row.merchant_id !== merchantId) return;
                  setActive(row);
                })}
                className="pressable flex w-full justify-between border-t border-line py-3 text-left text-sm"
              >
                <span>
                  {item.status_label ?? item.status} · {item.current_step || "批次"}
                </span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </motion.div>
  );
}
