import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listMerchants, type Merchant } from "../api/merchants";
import {
  cancelBatch,
  clearQuestions,
  deleteQuestion,
  estimateBatch,
  generateQuestions,
  getBatch,
  listPlatforms,
  listQuestions,
  retryBatch,
  runBatch,
  startBatch,
  updateQuestion,
  type MonitorBatch,
  type MonitorQuestion,
  type MonitoringPlatform,
} from "../api/monitoring";
import { BatchLiveBar, BatchMetrics, MonitorRunPanel } from "../components/MonitorRunPanel";
import { WIZARD_STEPS } from "../monitor/display";

const TYPE_LABEL: Record<string, string> = {
  brand: "品牌直问",
  industry_rec: "行业推荐",
  geo_rec: "地域推荐",
  product_rec: "产品推荐",
  competitor: "竞品",
  decision: "决策",
};

export function MonitorWizardPage() {
  const [step, setStep] = useState(0);
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [platforms, setPlatforms] = useState<MonitoringPlatform[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [offline, setOffline] = useState(false);
  const [questions, setQuestions] = useState<MonitorQuestion[]>([]);
  const [audience, setAudience] = useState("");
  const [product, setProduct] = useState("");
  const [location, setLocation] = useState("");
  const [editing, setEditing] = useState("");
  const [draftText, setDraftText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [estimate, setEstimate] = useState<{ estimated_cny: number; runs: number; note: string; over_budget?: boolean; over_runs?: boolean } | null>(null);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [concurrency, setConcurrency] = useState("auto");

  const merchant = merchants.find((item) => item.id === merchantId);

  function reloadQuestions() {
    if (!merchantId) return;
    listQuestions({ merchantId }).then(setQuestions).catch(() => setQuestions([]));
  }

  useEffect(() => {
    Promise.all([listMerchants({}), listPlatforms()])
      .then(([rows, platformRows]) => {
        setMerchants(rows);
        setPlatforms(platformRows);
        setMerchantId((current) => current || rows[0]?.id || "");
        setChosen(platformRows.filter((item) => item.availability === "connected" && item.queue_role === "live").map((item) => item.id));
      })
      .catch(() => setError("商家或平台读取失败。"));
  }, []);

  useEffect(() => {
    reloadQuestions();
  }, [merchantId]);

  useEffect(() => {
    if (!active || !["queued", "running"].includes(active.status)) return;
    const timer = window.setInterval(() => getBatch(active.id).then(setActive), 1200);
    return () => window.clearInterval(timer);
  }, [active?.id, active?.status]);

  function generate(family: "organic" | "brand_direct", replace = false) {
    setBusy(true);
    setError("");
    generateQuestions({
      merchant_id: merchantId,
      audience,
      product,
      location,
      include_brand: family === "brand_direct",
      family,
      replace,
    })
      .then(() => reloadQuestions())
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "生成失败。"))
      .finally(() => setBusy(false));
  }

  function goCost() {
    setBusy(true);
    setError("");
    estimateBatch({
      merchant_id: merchantId,
      question_ids: questions.map((item) => item.id),
      platforms: chosen,
      include_offline_control: offline,
    })
      .then((row) => {
        setEstimate(row);
        setStep(3);
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "费用预估失败。"))
      .finally(() => setBusy(false));
  }

  function begin(start: boolean) {
    setBusy(true);
    setError("");
    startBatch({
      merchant_id: merchantId,
      question_ids: questions.map((item) => item.id),
      platforms: chosen,
      include_offline_control: offline,
      start,
      concurrency_mode: concurrency === "auto" ? "adaptive" : "fixed",
      concurrency_target: concurrency === "auto" ? 8 : Number(concurrency),
    })
      .then((row) => {
        if (start) {
          return getBatch(row.id);
        }
        return row;
      })
      .then((row) => {
        setActive(row);
        setStep(start ? 5 : 4);
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "未能保存或开跑。"))
      .finally(() => setBusy(false));
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">NEW MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">新建监测</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">按步骤完成：选商家、设问题、选平台、确认费用后开始。不会把未完成的联网任务显示成离线对照。</p>
        </div>
        <Link to="/monitors" className="text-sm text-pine">
          返回结果
        </Link>
      </div>

      <ol className="mt-8 flex flex-wrap gap-2">
        {WIZARD_STEPS.map((label, index) => (
          <li key={label}>
            <button
              type="button"
              onClick={() => {
                if (index <= step) setStep(index);
              }}
              className={`rounded-full px-3 py-1 text-xs ${index === step ? "bg-ink text-white" : index < step ? "bg-jade text-ink" : "text-muted"}`}
            >
              {index + 1} {label}
            </button>
          </li>
        ))}
      </ol>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}

      {step === 0 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-sm text-muted">监测对象是商家，不是知识库注入。</p>
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            {merchants.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setMerchantId(item.id)}
                className={`rounded-2xl p-4 text-left ${merchantId === item.id ? "bg-ink text-white" : "bg-white/70"}`}
              >
                <p className="text-lg font-semibold">{item.name}</p>
                <p className={`mt-1 text-xs ${merchantId === item.id ? "text-[#c5d6cb]" : "text-muted"}`}>{item.city}</p>
              </button>
            ))}
          </div>
          <button type="button" disabled={!merchantId} onClick={() => setStep(1)} className="mt-6 rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
            下一步：设置问题
          </button>
        </section>
      ) : null}

      {step === 1 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-sm text-muted">写消费者会搜的句子。只有品牌直问才写入店名。</p>
          <div className="mt-4 grid gap-3 md:grid-cols-3">
            <label className="text-xs text-muted">
              人群（可空）
              <input value={audience} onChange={(event) => setAudience(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
            </label>
            <label className="text-xs text-muted">
              品类（可空）
              <input value={product} onChange={(event) => setProduct(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
            </label>
            <label className="text-xs text-muted">
              地点（可空）
              <input value={location} onChange={(event) => setLocation(event.target.value)} placeholder={merchant?.city && merchant.city !== "未填写" ? merchant.city : ""} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
            </label>
          </div>
          <div className="mt-5 flex flex-wrap gap-3">
            <button type="button" disabled={busy || !merchantId} onClick={() => generate("organic")} className="rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-50">
              生成自然问句
            </button>
            <button type="button" disabled={busy || !merchantId} onClick={() => generate("brand_direct")} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
              生成品牌直问
            </button>
            <button type="button" disabled={busy} onClick={() => generate("organic", true)} className="text-sm text-pine">
              重新生成
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setBusy(true);
                clearQuestions(merchantId).then(() => reloadQuestions()).finally(() => setBusy(false));
              }}
              className="text-sm text-muted"
            >
              清空题库
            </button>
          </div>
          <ul className="mt-4 space-y-3">
            {questions.map((item) => (
              <li key={item.id} className="border-t border-line pt-3 text-sm">
                <span className="text-xs text-pine">{TYPE_LABEL[item.question_type] ?? item.question_type}</span>
                {editing === item.id ? (
                  <div className="mt-2 flex gap-2">
                    <input value={draftText} onChange={(event) => setDraftText(event.target.value)} className="w-full border-b border-line bg-transparent py-1 outline-none" />
                    <button
                      type="button"
                      onClick={() => {
                        updateQuestion(item.id, { ...item, merchant_id: item.merchant_id, question_type: item.question_type, text: draftText })
                          .then(() => {
                            setEditing("");
                            reloadQuestions();
                          })
                          .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "保存失败。"));
                      }}
                      className="text-xs text-pine"
                    >
                      保存
                    </button>
                  </div>
                ) : (
                  <p>{item.text}</p>
                )}
                <div className="mt-1 flex gap-3 text-xs text-muted">
                  <button
                    type="button"
                    onClick={() => {
                      setEditing(item.id);
                      setDraftText(item.text);
                    }}
                  >
                    编辑
                  </button>
                  <button type="button" onClick={() => deleteQuestion(item.id).then(() => reloadQuestions())}>
                    删除
                  </button>
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-6 flex gap-3">
            <button type="button" onClick={() => setStep(0)} className="text-sm text-muted">
              上一步
            </button>
            <button type="button" disabled={questions.length === 0} onClick={() => setStep(2)} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
              下一步：选择平台
            </button>
          </div>
        </section>
      ) : null}

      {step === 2 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-sm text-muted">只显示业务名称。密钥与接入细节在「技术调试」。</p>
          <div className="mt-4 flex flex-wrap gap-2">
            {platforms.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setChosen((current) => (current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id]))}
                className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-ink text-white" : "bg-white/70 text-muted"}`}
              >
                {item.name} · {item.availability_label}
              </button>
            ))}
          </div>
          <label className="mt-4 flex items-center gap-2 text-xs text-muted">
            <input type="checkbox" checked={offline} onChange={(event) => setOffline(event.target.checked)} />
            同时跑离线对照（同一模型不联网，单独统计）
          </label>
          <div className="mt-6 flex gap-3">
            <button type="button" onClick={() => setStep(1)} className="text-sm text-muted">
              上一步
            </button>
            <button type="button" disabled={busy || chosen.length === 0} onClick={goCost} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
              下一步：确认费用
            </button>
          </div>
        </section>
      ) : null}

      {step === 3 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-3xl font-semibold text-ink">{estimate?.estimated_cny ?? "—"} 元</p>
          <p className="mt-2 text-sm text-muted">
            约 {estimate?.runs ?? 0} 次调用 · {questions.length} 条问题。预估不是账单。
          </p>
          {estimate?.over_budget || estimate?.over_runs ? <p className="mt-3 text-sm text-[#9a5a4a]">超出上限，请减少问题或平台后再开始。</p> : null}
          <details className="mt-5 text-sm text-muted">
            <summary className="cursor-pointer text-pine">高级：并发（普通使用保持自动）</summary>
            <p className="mt-2 text-xs">自动模式从低并发爬升，稳定后最高 16。固定 1 为串行对照。不会提高调用次数或预算上限。</p>
            <select value={concurrency} onChange={(event) => setConcurrency(event.target.value)} className="mt-2 border-b border-line bg-transparent py-1 text-sm text-ink outline-none">
              <option value="auto">自动（目标 8，可升至 16）</option>
              <option value="1">固定 1（串行）</option>
              <option value="4">固定 4</option>
              <option value="8">固定 8</option>
              <option value="16">固定 16</option>
            </select>
          </details>
          <div className="mt-6 flex flex-wrap gap-3">
            <button type="button" onClick={() => setStep(2)} className="text-sm text-muted">
              上一步
            </button>
            <button type="button" disabled={busy} onClick={() => begin(false)} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
              先保存批次
            </button>
            <button type="button" disabled={busy || estimate?.over_budget || estimate?.over_runs} onClick={() => begin(true)} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
              确认并开始监测
            </button>
          </div>
        </section>
      ) : null}

      {step === 4 && active ? (
        <section className="mt-8 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
          <p className="text-[11px] tracking-[0.18em] text-gold">批次已保存</p>
          <p className="mt-3 text-sm">预估 {active.cost?.estimated_cny ?? estimate?.estimated_cny} 元。尚未运行。</p>
          <button type="button" onClick={() => runBatch(active.id).then((row) => { setActive(row); setStep(5); })} className="mt-5 rounded-full bg-gold px-4 py-2 text-sm text-ink">
            开始监测
          </button>
        </section>
      ) : null}

      {step === 5 && active ? (
        <section className="mt-8 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
          <p className="text-[11px] tracking-[0.18em] text-gold">报告</p>
          <p className="mt-3 text-3xl font-semibold text-gold">{active.progress}%</p>
          <p className="mt-1 text-xs text-[#b7c9be]">
            {active.status_label} · {active.current_step}
          </p>
          <BatchLiveBar batch={active} />
          <div className="mt-4 flex flex-wrap gap-3">
            {active.status === "queued" ? (
              <button type="button" onClick={() => runBatch(active.id).then(setActive)} className="text-xs text-gold">
                开始运行
              </button>
            ) : null}
            <button type="button" onClick={() => cancelBatch(active.id).then(setActive)} className="text-xs text-gold">
              取消
            </button>
            <button
              type="button"
              onClick={() =>
                retryBatch(active.id)
                  .then(setActive)
                  .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "没有失败项可重试。"))
              }
              className="text-xs text-[#b7c9be]"
            >
              只重试失败项
            </button>
            <Link to="/monitors" className="text-xs text-[#b7c9be]">
              回到监测首页
            </Link>
          </div>
          <BatchMetrics batch={active} />
          <ul className="mt-4 max-h-[28rem] space-y-3 overflow-auto text-xs">
            {(active.runs ?? []).map((run) => (
              <MonitorRunPanel key={run.id} run={run} />
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
