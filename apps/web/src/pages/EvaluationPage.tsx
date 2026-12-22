import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { ClaimReview } from "../components/ClaimReview";
import { PairedReview } from "../components/PairedReview";
import { getCharts, getOverview, type MonitorBatch, type MonitorCharts, type MonitorComparability, type MonitorMetrics } from "../api/monitoring";
import { CaseReplay } from "../components/CaseReplay";
import { CopyReview } from "../components/CopyReview";
import { EvalKindsPanel } from "../components/EvalKindsPanel";
import { MetricExplain } from "../components/MetricExplain";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { recommendHeadline } from "../metrics";
import { batchCaption, comparabilityCopy, comparableVersion, visibilityScore } from "../monitor/display";
import { useMerchant } from "../store";
import { PageFrame } from "../visual/PageFrame";

export function EvaluationPage() {
  const { merchant, merchantId } = useMerchant();
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState("监测历史");
  const checking = params.get("review") === "claims";
  const paired = params.get("review") === "paired";
  const view = checking ? "事实核查" : paired ? "两期对照" : params.get("review") === "copy" ? "副本审核" : tab;
  function setView(label: string) {
    const next = new URLSearchParams(params);
    if (label === "事实核查") next.set("review", "claims");
    else if (label === "两期对照" || label === "副本审核") {
      next.delete("claim_run");
      next.set("review", label === "副本审核" ? "copy" : "paired");
    }
    else {
      next.delete("review");
      next.delete("claim_run");
      setTab(label);
    }
    setParams(next, { replace: true });
  }
  const cases = view === "公开资料复测";
  const review = view === "副本审核";

  return (
    <PageFrame
      kicker="EVALUATION"
      title="效果评估"
      lede={paired ? "从已保存批次选出前后两期，按平台和同一道题比较重复回答。只读取历史数据，不发起新监测。" : checking ? "从联网回答中选一句话，对照商家资料核实事实，再判断每条引用能否支持它。人工核查单独统计。" : review ? "从问题和证据出发，核对一处修改。仅生成可撤销的文本副本，不会改动商家网站或写入监测结果。" : cases
        ? "用同一个问题复测公开资料的中文副本。排名只反映本地 BM25 检索结果，不计入商家监测或 AI 推荐率。"
        : `${merchant ? "" : "全部商家只提供汇总，不跨商家对照。"}仅在商家、题库、模型和统计口径一致时并排查看历史记录。这里不计算改站前后的变化。`}
      actions={
        <div role="group" aria-label="评估方式" className="inline-flex max-w-full flex-wrap rounded-3xl border border-line bg-card p-1">
          {["监测历史", "两期对照", "事实核查", "公开资料复测", "副本审核"].map((label) => (
            <button
              key={label}
              type="button"
              aria-pressed={view === label}
              className="rounded-full px-2.5 py-2.5 text-sm text-pine hover:bg-jade aria-pressed:bg-ink aria-pressed:text-white sm:px-4"
              onClick={() => setView(label)}
            >
              {label}
            </button>
          ))}
        </div>
      }
    >
      {paired ? <PairedReview key={merchantId} merchant={merchantId} />
        : checking ? <ClaimReview key={merchantId + params.get("claim_run")} merchant={merchantId} />
        : review ? <CopyReview key={merchantId} /> : cases ? <CaseReplay /> : <MonitorHistory key={merchantId} />}
    </PageFrame>
  );
}

function MonitorHistory() {
  const { merchantId, merchant, merchants } = useMerchant();
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [comparability, setComparability] = useState<MonitorComparability | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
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
  const verified = metrics && comparableVersion(metrics);
  const comparable = Boolean(comparability?.comparable) && !allMerchants && !!verified;
  const compareNote = verified || allMerchants
    ? comparabilityCopy(comparability, allMerchants)
    : "未能核对为同一计分版本。下列批次只供查阅，不作趋势或增减比较。";
  const nameOf = (id: string) => merchants.find((item) => item.id === id)?.name || merchant?.name || "";

  return (
    <>
      {error ? <p className="text-sm text-[#9a5a4a]">{error}</p> : null}
      {loading ? <p className="text-sm text-muted">正在读取已保存的监测统计。</p> : null}
      {!loading && empty ? <p className="text-sm text-muted">还没有成功的联网监测，不展示 0% 推荐。未开通的平台不是未被推荐。</p> : null}
      {!loading && !empty && metrics ? (
        <div className="space-y-6">
          <section className="jade-glass-report p-5">
            <p className="text-[11px] tracking-[0.16em] text-muted">AI 可见性 · 历史累计</p>
            <p className="mt-2 font-display text-4xl text-ink">{visibilityScore(metrics) ?? "—"}</p>
            <p className="mt-2 text-sm text-muted">
              有效样本 {metrics.valid_n} 条 · 提及 {fmt(metrics.mention_rate)} · {rec.label} {fmt(rec.rate)} · 首位 {fmt(metrics.first_recommend_rate ?? metrics.first_place_rate)} · 官网引用{" "}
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
    </>
  );
}

function fmt(value: number | null | undefined) {
  return value == null ? "—" : `${(value * 100).toFixed(1)}%`;
}
