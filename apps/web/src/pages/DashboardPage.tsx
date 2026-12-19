import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listReports, type DiagnosisReport } from "../api/diagnosis";
import { merchantCount } from "../api/merchants";
import { getCharts, getOverview, type MonitorBatch, type MonitorCharts, type MonitorMetrics } from "../api/monitoring";
import { GeoProgress } from "../components/GeoProgress";
import { CountUp } from "../components/CountUp";
import { Skeleton } from "../components/EmptyState";
import { EvalKindsPanel } from "../components/EvalKindsPanel";
import { MetricExplain } from "../components/MetricExplain";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { recommendHeadline } from "../metrics";
import { batchCaption, visibilityScore } from "../monitor/display";
import { useMerchant } from "../store";
import { MagnetCard } from "../visual/MagnetCard";
import { PageFrame } from "../visual/PageFrame";

export function DashboardPage() {
  const { merchantId } = useMerchant();
  const [directory, setDirectory] = useState<"loading" | "error" | number>("loading");
  useEffect(() => {
    merchantCount()
      .then((result) => setDirectory(result.total))
      .catch(() => setDirectory("error"));
  }, []);
  return <DashboardSummary key={merchantId} directory={directory} />;
}

function DashboardSummary({ directory }: { directory: "loading" | "error" | number }) {
  const { merchantId, merchant, merchants } = useMerchant();
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [diagnosis, setDiagnosis] = useState<DiagnosisReport | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    Promise.all([getOverview(merchantId || undefined), getCharts({ merchantId: merchantId || undefined }), merchantId ? listReports(merchantId) : Promise.resolve([])])
      .then(([row, chart, reports]) => {
        if (!alive) return;
        setMetrics(row.historical?.metrics ?? row.metrics);
        setBatches(row.batches);
        setCharts(chart);
        setDiagnosis(reports.find((item) => item.status === "completed") ?? null);
      })
      .catch(() => {
        if (alive) setError("监测总览读取失败。");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [merchantId]);

  const empty = !metrics || metrics.valid_n === 0;
  const rec = recommendHeadline(metrics);
  const score = visibilityScore(metrics);
  const scope = merchant ? merchant.name : "全部商家累计";
  const nameOf = (id: string) => merchants.find((item) => item.id === id)?.name || "";

  return (
    <PageFrame
      kicker="GEO INTELLIGENCE"
      title="经营总览"
      lede={
        (directory === "loading" ? "正在读取商家目录。" : directory === "error" ? "商家目录暂时无法读取。" : `在管 ${directory} 家商家。`) +
        ` 当前范围：${scope}。${merchant ? "" : "全部商家只提供汇总，不跨商家连线或增减。"}没有成功样本时不写 0% 推荐。`
      }
    >
      {error ? <p className="mb-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <MagnetCard className="mb-6 p-5">
        <p className="text-xs tracking-[0.18em] text-muted">业务进度</p>
        <div className="mt-2">
          <GeoProgress merchantId={merchantId} />
        </div>
      </MagnetCard>
      {loading ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-40" />
          <Skeleton className="h-40" />
        </div>
      ) : (
        <>
          <section className="grid gap-4 lg:grid-cols-3">
            <MagnetCard className="p-5 lg:col-span-2">
              <p className="text-xs tracking-[0.18em] text-muted">AI 可见性 · {scope}</p>
              <p className="mt-2 text-6xl font-semibold text-ink">{score == null ? "—" : <CountUp value={score} digits={1} />}</p>
              <p className="mt-2 text-xs text-muted">历史累计联网成功样本的可见性总分，不是官网技术分。</p>
              {merchantId && diagnosis ? (
                <p className="mt-2 text-xs text-muted">
                  官网技术分 {diagnosis.score ?? "—"}（{diagnosis.band_label}），不等于 AI 可见性。
                  <Link to="/diagnosis" className="ml-2 text-pine underline">
                    打开诊断
                  </Link>
                </p>
              ) : merchantId ? (
                <p className="mt-2 text-xs text-muted">
                  还没有完成的官网诊断。
                  <Link to="/diagnosis" className="ml-2 text-pine underline">
                    去诊断官网
                  </Link>
                </p>
              ) : null}
              <div className="mt-5 grid grid-cols-2 gap-5 md:grid-cols-4">
                <Kpi label="提及率" value={empty ? null : metrics.mention_rate} />
                <Kpi label={rec.label} value={empty ? null : rec.rate} />
                <Kpi label="首位推荐" value={empty ? null : metrics.first_recommend_rate ?? metrics.first_place_rate} />
                <Kpi label="官网引用" value={empty ? null : metrics.official_cite_rate ?? null} />
              </div>
              {empty ? (
                <p className="mt-4 text-sm leading-6 text-muted">
                  还没有可展示的监测结果。失败或未开通的平台不会写成未被推荐。
                  {merchantId ? (
                    <Link to="/monitors" className="ml-2 text-pine underline">
                      去运行监测
                    </Link>
                  ) : null}
                </p>
              ) : (
                <>
                  <p className="mt-4 text-xs leading-6 text-muted">
                    有效样本 {metrics.valid_n} 条 · 平均排名 {metrics.avg_rank ?? "—"} · 联网成功率{" "}
                    {metrics.success_rate == null ? "—" : `${(metrics.success_rate * 100).toFixed(1)}%`}
                  </p>
                  <p className="mt-2 text-xs leading-6 text-muted">{rec.note}</p>
                  <MetricExplain metrics={metrics} />
                  <EvalKindsPanel metrics={metrics} />
                </>
              )}
            </MagnetCard>
            <MagnetCard delay={0.08} className="p-5">
              <p className="text-xs tracking-[0.18em] text-muted">最近监测批次</p>
              {batches.length === 0 ? (
                <p className="mt-3 text-sm leading-6 text-muted">还没有监测批次。同一秒写入、没有成功样本的记录不会当作历史对比。</p>
              ) : (
                <ol className="mt-3 space-y-3">
                  {batches.slice(0, 5).map((item) => (
                    <li key={item.id} className="border-t border-line pt-3 text-sm">
                      <p className="text-ink">{batchCaption(item, nameOf(item.merchant_id) || merchant?.name || "")}</p>
                      <p className="mt-1 text-xs text-muted">
                        {item.status_label || item.status}
                        {item.id ? ` · 编号 ${item.id.slice(0, 8)}` : ""}
                      </p>
                    </li>
                  ))}
                </ol>
              )}
              <Link to="/monitors/history" className="mt-4 inline-block text-sm text-pine">
                查看历史监测
              </Link>
            </MagnetCard>
          </section>
          {empty ? null : (
            <section className="mt-6">
              <MonitorChartsPanel charts={charts} />
            </section>
          )}
        </>
      )}
    </PageFrame>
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
