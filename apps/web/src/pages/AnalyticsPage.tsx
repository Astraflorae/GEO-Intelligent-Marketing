import { useEffect, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import { createExperiment, exportUrl, getMetrics, type MonitorMetrics } from "../api/monitoring";

function pct(value: number | null | undefined) {
  if (value == null) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

export function AnalyticsPage() {
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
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
    getMetrics(merchantId || undefined)
      .then(setMetrics)
      .catch(() => setMetrics(null));
  }, [merchantId]);

  const empty = !metrics || metrics.valid_n === 0;

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">ANALYTICS</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">数据分析</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">顶层只统计联网 run。离线对照单独成块，从不混算。失败不记成「未推荐」。</p>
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
          <a href={exportUrl("csv", merchantId || undefined)} className="rounded-full border border-ink px-4 py-2 text-sm">
            导出 CSV
          </a>
          <a href={exportUrl("json", merchantId || undefined)} className="rounded-full bg-ink px-4 py-2 text-sm text-white">
            导出 JSON
          </a>
        </div>
      </div>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      {notice ? <p className="mt-4 text-sm text-pine">{notice}</p> : null}

      {empty ? (
        <article className="mt-8 min-h-[280px] rounded-[28px] bg-jade p-8">
          <p className="text-sm text-pine">还没有成功的监测样本。</p>
          <p className="mt-2 text-sm text-muted">不会用示意数字填可见性。请先在监测页跑官方 API，或接受 stub 的 unconfigured 记录。</p>
        </article>
      ) : (
        <div className="mt-8 grid gap-4 md:grid-cols-3">
          <Stat label="联网可见性" value={metrics.visibility_score?.toFixed(1) ?? "—"} hint="仅 web_search=true" />
          <Stat label="提及率" value={pct(metrics.mention_rate)} hint={`联网 valid N=${metrics.valid_n}`} />
          <Stat label="正向推荐率" value={pct(metrics.recommend_rate)} hint="失败不计入分母" />
          <Stat label="首位率" value={pct(metrics.first_place_rate)} />
          <Stat label="官方引用率" value={pct(metrics.official_cite_rate ?? null)} hint="search_info 角标命中官网/品牌" />
          <Stat label="任意引用率" value={pct(metrics.citation_rate)} />
          <Stat label="均位" value={metrics.avg_rank == null ? "—" : String(metrics.avg_rank)} />
          <Stat label="竞品提及" value={pct(metrics.competitor_mention_rate)} />
          <Stat label="竞品推荐" value={pct(metrics.competitor_recommend_rate)} />
          <Stat label="联网成功率" value={pct(metrics.success_rate)} hint={`失败 ${metrics.failed_n}`} />
          <Stat label="离线提及" value={pct(metrics.offline?.mention_rate ?? null)} hint={`离线 N=${metrics.offline?.valid_n ?? 0}`} />
          <Stat label="离线推荐" value={pct(metrics.offline?.recommend_rate ?? null)} hint="不与联网混算" />
        </div>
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
        <button type="submit" className="mt-4 rounded-full bg-ink px-4 py-2 text-sm text-white">
          保存实验元数据
        </button>
      </form>
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <article className="rounded-[28px] bg-jade p-5">
      <p className="text-[11px] tracking-[0.14em] text-pine">{label}</p>
      <p className="mt-2 text-3xl font-semibold text-ink">{value}</p>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </article>
  );
}
