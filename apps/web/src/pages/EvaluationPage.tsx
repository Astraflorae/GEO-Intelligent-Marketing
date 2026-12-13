import { useEffect, useState } from "react";
import { getCharts, getOverview, type MonitorBatch, type MonitorCharts, type MonitorMetrics } from "../api/monitoring";
import { MetricExplain } from "../components/MetricExplain";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { recommendHeadline } from "../metrics";
import { useMerchant } from "../store";
import { PageFrame } from "../visual/PageFrame";

export function EvaluationPage() {
  const { merchantId, merchant } = useMerchant();
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [latest, setLatest] = useState<MonitorBatch | null>(null);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    Promise.all([getOverview(merchantId || undefined), getCharts({ merchantId: merchantId || undefined })])
      .then(([row, chart]) => {
        if (!alive) return;
        setMetrics(row.historical?.metrics ?? row.metrics);
        setLatest(row.latest_batch);
        setCharts(chart);
        setError("");
      })
      .catch(() => {
        if (alive) setError("监测统计暂时无法读取。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [merchantId]);

  const rec = recommendHeadline(metrics);
  const empty = !metrics || metrics.valid_n === 0;

  return (
    <PageFrame
      kicker="EVALUATION"
      title="效果评估"
      lede={`${merchant ? `当前商家 ${merchant.name}。` : "全部商家累计。"}这里比较已存监测历史口径，不是优化前后对照，也不是 V9 效果验证。`}
    >
      {error ? <p className="text-sm text-[#9a5a4a]">{error}</p> : null}
      {loading ? <p className="text-sm text-muted">正在读取已存监测统计。</p> : null}
      {!loading && empty ? <p className="text-sm text-muted">没有 succeeded 联网样本时不展示 0% 推荐。未配置不是未被推荐。</p> : null}
      {!loading && !empty && metrics ? (
        <div className="space-y-6">
          <section className="jade-glass-report p-5">
            <p className="text-[11px] tracking-[0.16em] text-muted">历史累计 · 联网 succeeded</p>
            <p className="mt-2 font-display text-4xl text-ink">{metrics.visibility_score ?? "—"}</p>
            <p className="mt-2 text-sm text-muted">
              valid_n={metrics.valid_n} · 提及 {fmt(metrics.mention_rate)} · {rec.label} {fmt(rec.rate)} · 首位 {fmt(metrics.first_recommend_rate ?? metrics.first_place_rate)} · 官方引用{" "}
              {fmt(metrics.official_cite_rate)}
            </p>
            <p className="mt-2 text-xs leading-6 text-muted">{rec.note}</p>
            <MetricExplain metrics={metrics} />
          </section>
          <section className="jade-glass-report p-5">
            <p className="text-[11px] tracking-[0.16em] text-muted">最新批次（可比历史，不是实验对照）</p>
            {latest ? (
              <p className="mt-2 text-sm text-ink">
                {latest.status_label || latest.status} · valid_n {latest.metrics?.valid_n ?? 0} · 可见性 {latest.metrics?.visibility_score ?? "—"}
              </p>
            ) : (
              <p className="mt-2 text-sm text-muted">暂无批次。</p>
            )}
          </section>
          <MonitorChartsPanel charts={charts} />
        </div>
      ) : null}
    </PageFrame>
  );
}

function fmt(value: number | null | undefined) {
  return value == null ? "—" : `${(value * 100).toFixed(1)}%`;
}
