import { useEffect, useState } from "react";
import { getCharts, getOverview, type MonitorBatch, type MonitorCharts, type MonitorComparability, type MonitorMetrics } from "../api/monitoring";
import { EvalKindsPanel } from "../components/EvalKindsPanel";
import { MetricExplain } from "../components/MetricExplain";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { recommendHeadline } from "../metrics";
import { batchCaption, comparabilityCopy } from "../monitor/display";
import { useMerchant } from "../store";
import { PageFrame } from "../visual/PageFrame";

export function EvaluationPage() {
  const { merchantId, merchant, merchants } = useMerchant();
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [comparability, setComparability] = useState<MonitorComparability | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    Promise.all([getOverview(merchantId || undefined), getCharts({ merchantId: merchantId || undefined })])
      .then(([row, chart]) => {
        if (!alive) return;
        setMetrics(row.historical?.metrics ?? row.metrics);
        setBatches(row.batches ?? []);
        setCharts(chart);
        setComparability(row.comparability ?? null);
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
  const allMerchants = !merchantId;
  const comparable = Boolean(comparability?.comparable) && !allMerchants;
  const compareNote = comparabilityCopy(comparability, allMerchants);
  const nameOf = (id: string) => merchants.find((item) => item.id === id)?.name || merchant?.name || "";

  return (
    <PageFrame
      kicker="EVALUATION"
      title="效果评估"
      lede={`${merchant ? "" : "全部商家只提供汇总，不跨商家对照。"}比较已保存的监测历史，不是改站前后实验。商家、题库或题目版本、平台模型和统计口径一致时才可并排查看，不计算增减。`}
    >
      {error ? <p className="text-sm text-[#9a5a4a]">{error}</p> : null}
      {loading ? <p className="text-sm text-muted">正在读取已保存的监测统计。</p> : null}
      {!loading && empty ? <p className="text-sm text-muted">还没有成功的联网监测，不展示 0% 推荐。未开通的平台不是未被推荐。</p> : null}
      {!loading && !empty && metrics ? (
        <div className="space-y-6">
          <section className="jade-glass-report p-5">
            <p className="text-[11px] tracking-[0.16em] text-muted">AI 可见性 · 历史累计</p>
            <p className="mt-2 font-display text-4xl text-ink">{metrics.visibility_score ?? "—"}</p>
            <p className="mt-2 text-sm text-muted">
              有效样本 {metrics.valid_n} 条 · 提及 {fmt(metrics.mention_rate)} · {rec.label} {fmt(rec.rate)} · 首位 {fmt(metrics.first_recommend_rate ?? metrics.first_place_rate)} · 官方引用{" "}
              {fmt(metrics.official_cite_rate)}
            </p>
            <p className="mt-2 text-xs leading-6 text-muted">{rec.note}</p>
            <MetricExplain metrics={metrics} />
            <EvalKindsPanel metrics={metrics} />
          </section>
          <section className="jade-glass-report p-5">
            <p className="text-[11px] tracking-[0.16em] text-muted">历史对比</p>
            <p className="mt-2 text-sm leading-6 text-muted">{compareNote}</p>
            {comparable ? (
              <ol className="mt-3 space-y-2">
                {batches
                  .filter((item) => item.status === "completed" && (item.done ?? 0) > 0)
                  .slice(0, 6)
                  .map((item) => (
                    <li key={item.id} className="text-sm text-ink">
                      {batchCaption(item, nameOf(item.merchant_id))}
                    </li>
                  ))}
              </ol>
            ) : batches.length ? (
              <ol className="mt-3 space-y-2">
                {batches.slice(0, 6).map((item) => (
                  <li key={item.id} className="text-sm text-muted">
                    {batchCaption(item, nameOf(item.merchant_id))}
                    <span className="ml-2 text-xs">不可并入对照</span>
                  </li>
                ))}
              </ol>
            ) : null}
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
