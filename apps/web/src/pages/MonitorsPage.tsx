import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listMerchants, type Merchant } from "../api/merchants";
import { getBatch, getOverview, type MonitorBatch, type MonitorMetrics } from "../api/monitoring";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel } from "../components/MonitorRunPanel";

export function MonitorsPage() {
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [metrics, setMetrics] = useState<MonitorMetrics | null>(null);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [error, setError] = useState("");

  function load(id: string) {
    getOverview(id || undefined)
      .then((row) => {
        setMetrics(row.metrics);
        setBatches(row.batches);
        if (row.batches[0]) {
          getBatch(row.batches[0].id).then(setActive).catch(() => setActive(null));
        } else {
          setActive(null);
        }
      })
      .catch(() => setError("监测结果读取失败。"));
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
        setActive(row);
        setBatches((current) => current.map((item) => (item.id === row.id ? row : item)));
      });
    }, 1200);
    return () => window.clearInterval(timer);
  }, [active?.id, active?.status]);

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">监测</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted">查看最新结果与历史报告。新建监测走向导，任务配置和技术调试分开。</p>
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
          <Link to="/monitors/new" className="rounded-full bg-pine px-4 py-2 text-sm text-white">
            新建监测
          </Link>
        </div>
      </div>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}

      <div className="mt-6 flex flex-wrap gap-3 text-xs">
        <Link to="/monitors/history" className="rounded-full bg-jade px-3 py-1 text-ink">
          历史报告
        </Link>
        <Link to="/monitors/tasks" className="rounded-full bg-jade px-3 py-1 text-ink">
          任务管理
        </Link>
        <Link to="/monitors/debug" className="text-muted">
          技术调试
        </Link>
      </div>

      <section className="mt-8 grid gap-4 lg:grid-cols-3">
        <article className="rounded-[28px] bg-jade p-6 lg:col-span-2">
          <p className="text-[11px] tracking-[0.18em] text-pine">联网可见性</p>
          <p className="mt-3 text-6xl font-semibold text-ink">{metrics?.visibility_score ?? "—"}</p>
          <p className="mt-3 text-sm text-muted">
            提及 {pct(metrics?.mention_rate)} · 推荐 {pct(metrics?.recommend_rate)} · 官方引用 {pct(metrics?.official_cite_rate)} · 有效样本 {metrics?.valid_n ?? 0}
          </p>
          <p className="mt-2 text-xs text-muted">失败不进入有效样本。离线对照单独统计。</p>
        </article>
        <article className="rounded-[28px] bg-card p-6">
          <p className="text-[11px] tracking-[0.18em] text-pine">离线对照</p>
          <p className="mt-4 text-sm">提及 {pct(metrics?.offline?.mention_rate)}</p>
          <p className="mt-2 text-sm">推荐 {pct(metrics?.offline?.recommend_rate)}</p>
          <p className="mt-3 text-xs text-muted">有效 {metrics?.offline?.valid_n ?? 0}</p>
        </article>
      </section>

      <section className="mt-8 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[11px] tracking-[0.18em] text-gold">最新结果</p>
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
            <ul className="mt-4 max-h-[28rem] space-y-3 overflow-auto text-xs">
              {(active.runs ?? []).map((run) => (
                <MonitorRunPanel key={run.id} run={run} />
              ))}
            </ul>
          </>
        ) : (
          <p className="mt-6 text-sm text-[#b7c9be]">还没有监测报告。从「新建监测」开始。</p>
        )}
      </section>

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">历史报告</p>
        {batches.length === 0 ? <p className="mt-4 text-sm text-muted">暂无历史批次。</p> : null}
        <ul className="mt-3">
          {batches.map((item) => (
            <li key={item.id}>
              <button type="button" onClick={() => getBatch(item.id).then(setActive)} className="flex w-full justify-between border-t border-line py-3 text-left text-sm">
                <span>
                  {item.status_label ?? item.status} · {item.current_step || "批次"}
                </span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

function pct(value: number | null | undefined) {
  if (value == null) return "—";
  return `${(value * 100).toFixed(1)}%`;
}
