import { useEffect, useState } from "react";
import { merchantCount } from "../api/merchants";
import { getOverview, type MonitorBatch, type MonitorMetrics } from "../api/monitoring";
import { CountUp } from "../components/CountUp";

export function DashboardPage() {
  const [directory, setDirectory] = useState<"loading" | "error" | number>("loading");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    merchantCount()
      .then((result) => setDirectory(result.total))
      .catch(() => setDirectory("error"));
    getOverview()
      .then((row) => {
        setMetrics(row.metrics);
        setBatches(row.batches);
      })
      .catch(() => setError("监测总览读取失败。"));
  }, []);

  const empty = !metrics || metrics.valid_n === 0;

  return (
    <div>
      <div className="mb-8">
        <p className="text-[11px] tracking-[0.22em] text-pine">GEO INTELLIGENCE</p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight text-ink">经营总览</h1>
        <p className="mt-2 max-w-xl text-sm leading-6 text-muted">
          {(directory === "loading" ? "正在读取商家目录。" : directory === "error" ? "商家目录暂时无法读取。" : `在管 ${directory} 家商家。`) +
            " 可见性来自真实监测 run；没有成功样本时保持空态。"}
        </p>
      </div>
      {error ? <p className="mb-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      {empty ? (
        <article className="rounded-[28px] bg-jade p-8">
          <p className="text-sm text-pine">还没有可展示的监测可见性。</p>
          <p className="mt-2 text-sm text-muted">不会回退到示意百分比。诊断与知识库仍走 V6 能力。</p>
        </article>
      ) : (
        <section className="grid gap-6 lg:grid-cols-3">
          <article className="rounded-[28px] bg-jade p-6 lg:col-span-2">
            <p className="text-xs tracking-[0.18em] text-muted">VISIBILITY</p>
            <p className="mt-3 text-7xl font-semibold text-ink">
              <CountUp value={metrics.visibility_score ?? 0} digits={1} />
            </p>
            <div className="mt-6 grid grid-cols-2 gap-6">
              <div>
                <p className="text-xs text-muted">提及率</p>
                <p className="text-2xl">{metrics.mention_rate == null ? "—" : `${(metrics.mention_rate * 100).toFixed(1)}%`}</p>
              </div>
              <div>
                <p className="text-xs text-muted">引用率</p>
                <p className="text-2xl">{metrics.citation_rate == null ? "—" : `${(metrics.citation_rate * 100).toFixed(1)}%`}</p>
              </div>
            </div>
            <p className="mt-4 text-xs text-muted">valid N={metrics.valid_n} · 成功率 {metrics.success_rate == null ? "—" : `${(metrics.success_rate * 100).toFixed(1)}%`}</p>
          </article>
          <article className="rounded-[28px] bg-card p-6">
            <h2 className="text-sm font-semibold">最近监测</h2>
            {batches.length === 0 ? <p className="mt-4 text-sm text-muted">暂无批次。</p> : null}
            <ol className="mt-4 space-y-3">
              {batches.map((item) => (
                <li key={item.id} className="text-sm">
                  <p>{item.status}</p>
                  <p className="text-xs text-muted">
                    {item.current_step} · {item.progress}%
                  </p>
                </li>
              ))}
            </ol>
          </article>
        </section>
      )}
    </div>
  );
}
