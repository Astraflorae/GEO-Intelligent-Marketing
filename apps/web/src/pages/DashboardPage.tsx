import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { merchantCount } from "../api/merchants";
import { getCharts, getOverview, type MonitorBatch, type MonitorCharts, type MonitorMetrics } from "../api/monitoring";
import { CountUp } from "../components/CountUp";
import { EmptyState, Skeleton } from "../components/EmptyState";
import { MetricExplain } from "../components/MetricExplain";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { ScoreRing } from "../components/ScoreRing";
import { rise } from "../motion";

export function DashboardPage() {
  const [directory, setDirectory] = useState<"loading" | "error" | number>("loading");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [latest, setLatest] = useState<MonitorBatch | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    merchantCount()
      .then((result) => setDirectory(result.total))
      .catch(() => setDirectory("error"));
    Promise.all([getOverview(), getCharts({})])
      .then(([row, chart]) => {
        setMetrics(row.historical?.metrics ?? row.metrics);
        setLatest(row.latest_batch);
        setBatches(row.batches);
        setCharts(chart);
      })
      .catch(() => setError("监测总览读取失败。"))
      .finally(() => setLoading(false));
  }, []);

  const empty = !metrics || metrics.valid_n === 0;

  return (
    <motion.div variants={rise} initial="hidden" animate="show">
      <div className="mb-8">
        <p className="text-[11px] tracking-[0.22em] text-pine">GEO INTELLIGENCE</p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight text-ink">经营总览</h1>
        <p className="mt-2 max-w-xl text-sm leading-6 text-muted">
          {(directory === "loading" ? "正在读取商家目录。" : directory === "error" ? "商家目录暂时无法读取。" : `在管 ${directory} 家商家。`) +
            " 历史累计与最新批次分开标注。没有成功样本时保持空态。"}
        </p>
      </div>
      {error ? <p className="mb-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      {loading ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-56" />
          <Skeleton className="h-56" />
        </div>
      ) : empty ? (
        <EmptyState title="还没有可展示的监测可见性。" body="不会回退到示意百分比。诊断与知识库仍走已上线能力。" />
      ) : (
        <>
          <section className="grid gap-6 lg:grid-cols-3">
            <article className="lift rounded-[28px] bg-jade p-6 lg:col-span-2">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <p className="text-xs tracking-[0.18em] text-muted">历史累计监测</p>
                  <p className="mt-3 text-7xl font-semibold text-ink">
                    <CountUp value={metrics.visibility_score ?? 0} digits={1} />
                  </p>
                </div>
                <ScoreRing score={metrics.visibility_score ?? 0} />
              </div>
              <div className="mt-6 grid grid-cols-2 gap-6 md:grid-cols-4">
                <Kpi label="提及率" value={metrics.mention_rate} />
                <Kpi label="推荐率" value={metrics.recommend_rate} />
                <Kpi label="首位推荐" value={metrics.first_recommend_rate ?? metrics.first_place_rate} />
                <Kpi label="官方引用" value={metrics.official_cite_rate ?? null} />
              </div>
              <p className="mt-4 text-xs text-muted">
                valid N={metrics.valid_n} · 全部商家累计 · 均位 {metrics.avg_rank ?? "—"} · 成功率{" "}
                {metrics.success_rate == null ? "—" : `${(metrics.success_rate * 100).toFixed(1)}%`}
              </p>
              <MetricExplain metrics={metrics} />
            </article>
            <article className="lift rounded-[28px] bg-card p-6">
              <p className="text-xs tracking-[0.18em] text-muted">最新批次监测</p>
              {latest ? (
                <>
                  <p className="mt-4 text-3xl font-semibold text-ink">{latest.metrics?.visibility_score ?? "—"}</p>
                  <p className="mt-2 text-sm text-muted">{latest.status_label} · valid_n {latest.metrics?.valid_n ?? 0}</p>
                </>
              ) : (
                <p className="mt-4 text-sm text-muted">暂无批次。</p>
              )}
              <ol className="mt-4 space-y-3">
                {batches.slice(0, 4).map((item) => (
                  <li key={item.id} className="text-sm">
                    <p>{item.status_label ?? item.status}</p>
                    <p className="text-xs text-muted">
                      {item.current_step} · {item.progress}%
                    </p>
                  </li>
                ))}
              </ol>
            </article>
          </section>
          <section className="mt-8">
            <MonitorChartsPanel charts={charts} />
          </section>
        </>
      )}
    </motion.div>
  );
}

function Kpi({ label, value }: { label: string; value: number | null | undefined }) {
  return (
    <div>
      <p className="text-xs text-muted">{label}</p>
      <p className="text-2xl">{value == null ? "—" : `${(value * 100).toFixed(1)}%`}</p>
    </div>
  );
}
