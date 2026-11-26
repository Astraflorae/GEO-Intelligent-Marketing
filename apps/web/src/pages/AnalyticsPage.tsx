import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import { createExperiment, exportUrl, getCharts, getMetrics, type MonitorCharts, type MonitorMetrics } from "../api/monitoring";
import { EmptyState, pct, Toast } from "../components/EmptyState";
import { MetricExplain } from "../components/MetricExplain";
import { MonitorChartsPanel } from "../components/MonitorChartsPanel";
import { rise } from "../motion";

export function AnalyticsPage() {
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [platform, setPlatform] = useState("");
  const [family, setFamily] = useState("");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [charts, setCharts] = useState<MonitorCharts | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    listMerchants({})
      .then((rows) => {
        setMerchants(rows);
        setMerchantId(rows[0]?.id ?? "");
      })
      .catch(() => setError("商家读取失败。"));
  }, []);

  useEffect(() => {
    setMetrics(null);
    setCharts(null);
    getMetrics(merchantId || undefined)
      .then(setMetrics)
      .catch(() => setMetrics(null));
    getCharts({ merchantId: merchantId || undefined, platform: platform || undefined, family: family || undefined })
      .then(setCharts)
      .catch(() => setCharts(null));
  }, [merchantId, platform, family]);

  const empty = !metrics || metrics.valid_n === 0;

  return (
    <motion.div variants={rise} initial="hidden" animate="show">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">ANALYTICS</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">数据分析</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">历史累计监测。筛选商家、平台、问句族。图表只来自数据库。</p>
        </div>
        <div className="flex flex-wrap gap-3">
          <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="border-b border-line bg-transparent py-1 text-sm outline-none">
            <option value="">全部商家</option>
            {merchants.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
          <select value={platform} onChange={(event) => setPlatform(event.target.value)} className="border-b border-line bg-transparent py-1 text-sm outline-none">
            <option value="">全部平台</option>
            <option value="qwen-web-search">千问联网</option>
            <option value="qwen-chat">千问离线</option>
            <option value="deepseek-chat">DeepSeek 离线</option>
          </select>
          <select value={family} onChange={(event) => setFamily(event.target.value)} className="border-b border-line bg-transparent py-1 text-sm outline-none">
            <option value="">全部问句</option>
            <option value="organic">自然问句</option>
            <option value="brand_direct">品牌直问</option>
          </select>
          <a href={exportUrl("csv", merchantId || undefined)} className="pressable rounded-full border border-ink px-4 py-2 text-sm">
            导出 CSV
          </a>
        </div>
      </div>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <Toast text={notice} />

      {empty ? (
        <div className="mt-8">
          <EmptyState title="还没有成功的监测样本。" body="不会用示意数字填可见性。请先跑监测；未配置平台只会留下失败记录。" />
        </div>
      ) : (
        <>
          <div className="mt-8 grid gap-4 md:grid-cols-3">
            <Stat label="历史累计可见性" value={metrics.visibility_score?.toFixed(1) ?? "—"} hint={`valid N=${metrics.valid_n}`} />
            <Stat label="提及率" value={pct(metrics.mention_rate)} />
            <Stat label="正向推荐率" value={pct(metrics.recommend_rate)} />
            <Stat label="首位推荐率" value={pct(metrics.first_recommend_rate ?? metrics.first_place_rate)} hint="不是首次提及" />
            <Stat label="官方引用率" value={pct(metrics.official_cite_rate ?? null)} />
            <Stat label="均位" value={metrics.avg_rank == null ? "—" : String(metrics.avg_rank)} />
            <Stat label="竞品提及" value={pct(metrics.competitor_mention_rate)} />
            <Stat label="联网成功率" value={pct(metrics.success_rate)} />
            <Stat label="均时延" value={metrics.avg_latency_ms == null ? "—" : `${metrics.avg_latency_ms} ms`} />
          </div>
          <MetricExplain metrics={metrics} />
          <section className="mt-8">
            <MonitorChartsPanel charts={charts} />
          </section>
        </>
      )}

      <form
        className="mt-10 rounded-[28px] bg-card p-6"
        onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          createExperiment({
            merchant_id: merchantId || undefined,
            name: String(data.get("name") || ""),
            question_version: String(data.get("question_version") || ""),
            model: String(data.get("model") || ""),
            params: { note: String(data.get("params") || "") },
          })
            .then((row) => setNotice(`已记录实验 ${row.name}。重复跑批时带上 experiment_id。`))
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "实验保存失败。"));
        }}
      >
        <h2 className="text-sm font-semibold">实验</h2>
        <p className="mt-1 text-xs text-muted">记录模型、问题版本、参数与时间。导出含原始 run。</p>
        <div className="mt-4 grid gap-3 md:grid-cols-4">
          <input name="name" placeholder="实验名" className="border-b border-line bg-transparent py-2 text-sm outline-none" />
          <input name="question_version" placeholder="问题版本" className="border-b border-line bg-transparent py-2 text-sm outline-none" />
          <input name="model" placeholder="模型" className="border-b border-line bg-transparent py-2 text-sm outline-none" />
          <input name="params" placeholder="参数备注" className="border-b border-line bg-transparent py-2 text-sm outline-none" />
        </div>
        <button type="submit" className="pressable mt-4 rounded-full bg-ink px-4 py-2 text-sm text-white">
          保存实验元数据
        </button>
      </form>
    </motion.div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <article className="lift rounded-[28px] bg-jade p-5">
      <p className="text-[11px] tracking-[0.14em] text-pine">{label}</p>
      <p className="mt-2 text-3xl font-semibold text-ink">{value}</p>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </article>
  );
}
