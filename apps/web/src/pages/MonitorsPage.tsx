import { useEffect, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import {
  cancelBatch,
  generateQuestions,
  getBatch,
  listBatches,
  listPlatforms,
  listQuestions,
  retryBatch,
  startBatch,
  type MonitorBatch,
  type MonitorQuestion,
  type MonitoringPlatform,
} from "../api/monitoring";
import { MonitorTasks } from "./MonitorTasks";

const TYPE_LABEL: Record<string, string> = {
  brand: "品牌",
  industry_rec: "行业推荐",
  geo_rec: "地域推荐",
  product_rec: "产品推荐",
  competitor: "竞品",
  decision: "决策",
};

export function MonitorsPage() {
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [platforms, setPlatforms] = useState<MonitoringPlatform[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [questions, setQuestions] = useState<MonitorQuestion[]>([]);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [audience, setAudience] = useState("家庭");
  const [product, setProduct] = useState("主力产品");
  const [location, setLocation] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  function reload() {
    if (!merchantId) return;
    listQuestions({ merchantId }).then(setQuestions).catch(() => setQuestions([]));
    listBatches(merchantId).then(setBatches).catch(() => setBatches([]));
  }

  useEffect(() => {
    Promise.all([listMerchants({}), listPlatforms()])
      .then(([rows, platformRows]) => {
        setMerchants(rows);
        setPlatforms(platformRows);
        setMerchantId((current) => current || rows[0]?.id || "");
        setChosen(platformRows.filter((item) => !item.paid).map((item) => item.id).slice(0, 2));
      })
      .catch(() => setError("平台或商家读取失败。"));
  }, []);

  useEffect(() => {
    reload();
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

  const merchant = merchants.find((item) => item.id === merchantId);

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">监测扫描</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted">
            只跑官方 API。普通聊天不会标成联网搜索；未配置的付费搜索记未配置，不写假回答。
          </p>
        </div>
        <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="border-b border-line bg-transparent py-1 text-sm outline-none">
          {merchants.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name}
            </option>
          ))}
        </select>
      </div>

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">BATCH</p>
        <div className="mt-4 grid gap-3 md:grid-cols-3">
          <label className="text-xs text-muted">
            人群
            <input value={audience} onChange={(event) => setAudience(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
          </label>
          <label className="text-xs text-muted">
            产品
            <input value={product} onChange={(event) => setProduct(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
          </label>
          <label className="text-xs text-muted">
            地点
            <input value={location} onChange={(event) => setLocation(event.target.value)} placeholder={merchant?.city || "城市"} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
          </label>
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          {platforms.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setChosen((current) => (current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id]))}
              className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-ink text-white" : "bg-white/70 text-muted"}`}
              title={item.note}
            >
              {item.name}
              {item.stub ? " · stub" : ""}
            </button>
          ))}
        </div>
        <div className="mt-5 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={busy || !merchantId}
            onClick={() => {
              setBusy(true);
              setError("");
              generateQuestions({
                merchant_id: merchantId,
                audience,
                product,
                location: location || merchant?.city || "",
                include_brand: false,
              })
                .then(() => reload())
                .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "生成失败。"))
                .finally(() => setBusy(false));
            }}
            className="rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-50"
          >
            生成不含店名的问题
          </button>
          <button
            type="button"
            disabled={busy || !merchantId || chosen.length === 0 || questions.length === 0}
            onClick={() => {
              setBusy(true);
              setError("");
              startBatch({ merchant_id: merchantId, question_ids: questions.map((item) => item.id), platforms: chosen })
                .then((row) => {
                  setActive(row);
                  reload();
                })
                .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "开跑失败。"))
                .finally(() => setBusy(false));
            }}
            className="rounded-full border border-ink px-4 py-2 text-sm"
          >
            批量跑
          </button>
        </div>
        {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
      </section>

      <div className="mt-8 grid gap-6 lg:grid-cols-2">
        <article className="rounded-[28px] bg-card p-6">
          <h2 className="text-sm font-semibold">题库</h2>
          {questions.length === 0 ? <p className="mt-4 text-sm text-muted">还没有监测问题。先生成或在任务里保存。</p> : null}
          <ul className="mt-3 space-y-3">
            {questions.map((item) => (
              <li key={item.id} className="border-t border-line pt-3 text-sm">
                <span className="text-xs text-pine">{TYPE_LABEL[item.question_type] ?? item.question_type}</span>
                <p>{item.text}</p>
              </li>
            ))}
          </ul>
        </article>
        <article className="rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
          <h2 className="text-sm">当前批次</h2>
          {active ? (
            <>
              <p className="mt-3 text-3xl font-semibold text-gold">{active.progress}%</p>
              <p className="mt-1 text-xs text-[#b7c9be]">
                {active.status} · {active.current_step} · {active.done}/{active.total}
              </p>
              <div className="mt-4 flex gap-3">
                <button type="button" onClick={() => cancelBatch(active.id).then(setActive)} className="text-xs text-gold">
                  取消
                </button>
                <button type="button" onClick={() => retryBatch(active.id).then(setActive)} className="text-xs text-[#b7c9be]">
                  重试失败项
                </button>
              </div>
              <ul className="mt-4 max-h-64 space-y-2 overflow-auto text-xs">
                {(active.runs ?? []).map((run) => (
                  <li key={run.id}>
                    {run.platform} · {run.status} · web_search={String(run.web_search)}
                    {run.error_message ? ` · ${run.error_message}` : ""}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="mt-6 text-sm text-[#b7c9be]">没有正在查看的批次。未跑过的商家保持空态，不会播放示意扫描。</p>
          )}
        </article>
      </div>

      <section className="mt-8">
        <h2 className="text-sm font-semibold">历史</h2>
        {batches.length === 0 ? <p className="mt-3 text-sm text-muted">暂无历史批次。</p> : null}
        <ul className="mt-3">
          {batches.map((item) => (
            <li key={item.id}>
              <button type="button" onClick={() => getBatch(item.id).then(setActive)} className="flex w-full justify-between border-t border-line py-3 text-left text-sm">
                <span>
                  {item.status} · {item.current_step || "批次"}
                </span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <div className="mt-12">
        <MonitorTasks />
      </div>
    </div>
  );
}
