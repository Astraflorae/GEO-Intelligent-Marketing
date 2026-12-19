import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { getBatch, getCharts, getOverview, recomputeMetrics, type MonitorBatch, type MonitorCharts, type MonitorMetrics } from "../api/monitoring";
import { useMerchant } from "../store";
import { Skeleton, Toast } from "../components/EmptyState";
import { EvalKindsPanel } from "../components/EvalKindsPanel";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel, VisibilityCard } from "../components/MonitorRunPanel";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { batchCaption } from "../monitor/display";
import { monitorMotion } from "../motion";
import { PageFrame } from "../visual/PageFrame";

export function MonitorsPage() {
  const { merchantId } = useMerchant();
  return <MonitorOverview key={merchantId} merchantId={merchantId} />;
}

function MonitorOverview({ merchantId }: { merchantId: string }) {
  const selection = useRef("");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");
  const activeId = active?.id;
  const inProgress = active?.status === "queued" || active?.status === "running";

  function load(id: string) {
    Promise.all([getOverview(id || undefined), getCharts({ merchantId: id || undefined })])
      .then(([row, chart]) => {
        setMetrics(row.historical?.metrics ?? row.metrics);
        setBatches(row.batches);
        setCharts(chart);
        const latest = row.latest_batch;
        if (latest && (!id || latest.merchant_id === id)) {
          selection.current = latest.id;
          setActive(latest);
        } else {
          setActive(null);
        }
      })
      .catch(() => setError("监测结果读取失败。"))
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    load(merchantId);
  }, [merchantId]);

  useEffect(() => {
    if (!activeId || !inProgress) return;
    let alive = true;
    const timer = window.setInterval(() => {
      getBatch(activeId).then((row) => {
        if (!alive || selection.current !== row.id || (merchantId && row.merchant_id !== merchantId)) return;
        setActive(row);
        setBatches((current) => current.map((item) => (item.id === row.id ? row : item)));
      }).catch(() => { if (alive) setError("批次进度刷新失败。"); });
    }, 1200);
    return () => { alive = false; window.clearInterval(timer); };
  }, [activeId, inProgress, merchantId]);

  const runs = (active?.runs ?? []).filter((run) => !filter || run.prompt_text.includes(filter) || run.platform.includes(filter));
  const batchTitle = active && active.id !== batches[0]?.id ? "所选历史批次" : "最新批次监测";

  return (
    <motion.div variants={monitorMotion} initial="hidden" animate="show">
      <PageFrame
        kicker="MONITOR"
        title="监测"
        lede="历史累计与最新批次分开。切换商家会清空上一商家的指标。未开通或失败的平台不计入推荐率。"
        actions={
        <div className="flex flex-wrap items-center gap-3">
          {merchantId ? (
            <button
              type="button"
              className="pressable rounded-full border border-line px-3 py-1 text-xs"
              onClick={() =>
                recomputeMetrics(merchantId)
                  .then((row) => {
                    setNotice(`已按 ${row.scoring_version} 重算 ${row.updated} 条，跳过 ${row.skipped} 条。保留原文，未调用付费 API。`);
                    selection.current = "";
                    setLoading(true);
                    setError("");
                    setMetrics(null);
                    setCharts(null);
                    setBatches([]);
                    setActive(null);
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
        }
      >
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <Toast text={notice} />
      {merchantId && !!metrics?.legacy_n && (
        <p className="mt-3 text-sm leading-6 text-ink">「按原文重算」会根据当前商家配置重新判断该商家已保存的成功回答，更新历史计分标记。原文保留，不会重新请求模型。</p>
      )}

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
          <VisibilityCard title={batchTitle} metrics={active?.metrics ?? null} />
        )}
      </section>
      {!loading ? <EvalKindsPanel metrics={metrics} /> : null}

      <section className="mt-8">
        <MonitorChartsPanel charts={charts} />
      </section>

      <section className="mt-8 rounded-[28px] bg-ink/88 p-6 text-[#e7f0ea] backdrop-blur-md">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[11px] tracking-[0.18em] text-gold">{batchTitle}</p>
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

      <section className="jade-glass mt-8 p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">历史报告</p>
        {batches.length === 0 ? <p className="mt-4 text-sm text-muted">暂无历史批次。</p> : null}
        <ul className="mt-3">
          {batches.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                aria-pressed={active?.id === item.id}
                onClick={() => {
                  selection.current = item.id;
                  setError("");
                  getBatch(item.id).then((row) => {
                    if (selection.current !== row.id || (merchantId && row.merchant_id !== merchantId)) return;
                    setActive(row);
                  }).catch(() => {
                    if (selection.current !== item.id) return;
                    selection.current = active?.id ?? "";
                    setError("批次详情读取失败。");
                  });
                }}
                className="pressable flex w-full justify-between border-t border-line py-3 text-left text-sm"
              >
                <span>
                  {item.status_label ?? item.status} · {item.current_step || "批次"}
                  <span className="mt-1 block text-xs text-muted">{batchCaption(item)} · {item.id.slice(0, 8)}</span>
                </span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
      </PageFrame>
    </motion.div>
  );
}
