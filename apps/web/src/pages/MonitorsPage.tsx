import { useEffect, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import {
  cancelBatch,
  clearQuestions,
  deleteQuestion,
  generateQuestions,
  getBatch,
  listBatches,
  listPlatforms,
  listQuestions,
  retryBatch,
  runBatch,
  startBatch,
  testConnection,
  updateQuestion,
  type MonitorBatch,
  type MonitorQuestion,
  type MonitoringPlatform,
} from "../api/monitoring";
import { MonitorTasks } from "./MonitorTasks";

const TYPE_LABEL: Record<string, string> = {
  brand: "品牌直问",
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
  const [offline, setOffline] = useState(false);
  const [questions, setQuestions] = useState<MonitorQuestion[]>([]);
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [active, setActive] = useState<MonitorBatch | null>(null);
  const [audience, setAudience] = useState("");
  const [product, setProduct] = useState("");
  const [location, setLocation] = useState("");
  const [editing, setEditing] = useState<string>("");
  const [draftText, setDraftText] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [probe, setProbe] = useState("");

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
        setChosen(platformRows.filter((item) => item.availability === "connected" && item.queue_role === "live").map((item) => item.id));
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
      .then(() => reload())
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "生成失败。"))
      .finally(() => setBusy(false));
  }

  function queue(start: boolean) {
    setBusy(true);
    setError("");
    startBatch({
      merchant_id: merchantId,
      question_ids: questions.map((item) => item.id),
      platforms: chosen,
      include_offline_control: offline,
      start,
    })
      .then((row) => {
        setActive(row);
        reload();
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "未能保存或开跑。"))
      .finally(() => setBusy(false));
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">监测扫描</h1>
          <p className="mt-2 max-w-2xl text-sm text-muted">
            通义联网走 DashScope 原生协议（search_info / 来源 / 角标），不是通义 App，也不是 OpenAI 兼容 enable_search。自然问句不含店名。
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
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">任务</p>
        <p className="mt-2 text-sm text-muted">保存题组与平台名单。密钥只在服务端环境变量。</p>
        <div className="mt-4">
          <MonitorTasks />
        </div>
      </section>

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">问题</p>
        <p className="mt-2 text-sm text-muted">消费者会搜的句子。不用商家知识库。只有品牌直问才写入店名。</p>
        <div className="mt-4 grid gap-3 md:grid-cols-3">
          <label className="text-xs text-muted">
            人群（可空）
            <input value={audience} onChange={(event) => setAudience(event.target.value)} placeholder="例如家庭，不要填未填写" className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
          </label>
          <label className="text-xs text-muted">
            品类（可空，不是知识库）
            <input value={product} onChange={(event) => setProduct(event.target.value)} placeholder="不要填主力产品" className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
          </label>
          <label className="text-xs text-muted">
            地点（可空）
            <input value={location} onChange={(event) => setLocation(event.target.value)} placeholder={merchant?.city && merchant.city !== "未填写" ? merchant.city : "城市可空"} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
          </label>
        </div>
        <div className="mt-5 flex flex-wrap gap-3">
          <button type="button" disabled={busy || !merchantId} onClick={() => generate("organic")} className="rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-50">
            生成自然问句
          </button>
          <button type="button" disabled={busy || !merchantId} onClick={() => generate("brand_direct")} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
            生成品牌直问
          </button>
          <button type="button" disabled={busy || !merchantId} onClick={() => generate("organic", true)} className="text-sm text-pine disabled:opacity-50">
            重新生成
          </button>
          <button
            type="button"
            disabled={busy || !merchantId}
            onClick={() => {
              setBusy(true);
              clearQuestions(merchantId)
                .then(() => reload())
                .finally(() => setBusy(false));
            }}
            className="text-sm text-muted"
          >
            清空题库
          </button>
        </div>
        {questions.length === 0 ? <p className="mt-4 text-sm text-muted">还没有监测问题。</p> : null}
        <ul className="mt-3 space-y-3">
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
                          reload();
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
                <button type="button" onClick={() => deleteQuestion(item.id).then(() => reload())}>
                  删除
                </button>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">平台</p>
        <p className="mt-2 text-sm text-muted">通义 Chat 与通义联网必须同一 DASHSCOPE_MODEL。连接测试默认不发付费请求。</p>
        <div className="mt-4 flex flex-wrap gap-2">
          {platforms.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setChosen((current) => (current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id]))}
              className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-ink text-white" : "bg-white/70 text-muted"}`}
              title={item.note}
            >
              {item.name} · {item.availability_label}
            </button>
          ))}
        </div>
        <label className="mt-4 flex items-center gap-2 text-xs text-muted">
          <input type="checkbox" checked={offline} onChange={(event) => setOffline(event.target.checked)} />
          包含离线对照（通义 Chat / DeepSeek，未开启联网，不算 AI 搜索）
        </label>
        <button
          type="button"
          className="mt-4 rounded-full border border-ink px-4 py-2 text-sm"
          onClick={() => {
            setBusy(true);
            testConnection({ platform: "qwen-web-search", live: false })
              .then((row) => setProbe(row.note + (row.configured ? " 已检测到 DASHSCOPE_API_KEY。" : " 尚未配置 DASHSCOPE_API_KEY。")))
              .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "连接测试失败。"))
              .finally(() => setBusy(false));
          }}
        >
          通义连接检查（不调用）
        </button>
        {probe ? <p className="mt-3 text-xs text-pine">{probe}</p> : null}
      </section>

      <section className="mt-8 rounded-[28px] bg-jade p-6">
        <p className="text-[11px] tracking-[0.18em] text-pine">批次</p>
        <p className="mt-2 text-sm text-muted">保存批次会估价并校验 MONITOR_BUDGET_CNY / MONITOR_MAX_RUNS_PER_BATCH。</p>
        <div className="mt-5 flex flex-wrap gap-3">
          <button type="button" disabled={busy || questions.length === 0} onClick={() => queue(false)} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
            保存批次并估价
          </button>
          <button type="button" disabled={busy || questions.length === 0} onClick={() => queue(true)} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
            批量跑
          </button>
        </div>
        {batches.length === 0 ? <p className="mt-4 text-sm text-muted">暂无历史批次。</p> : null}
        <ul className="mt-3">
          {batches.map((item) => (
            <li key={item.id}>
              <button type="button" onClick={() => getBatch(item.id).then(setActive)} className="flex w-full justify-between border-t border-line py-3 text-left text-sm">
                <span>
                  {item.status_label ?? item.status} · {item.current_step || "批次"}
                  {item.cost?.estimated_cny != null ? ` · 预估 ${item.cost.estimated_cny} 元` : ""}
                </span>
                <span className="text-muted">{item.progress}%</span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="mt-8 rounded-[28px] bg-ink p-6 text-[#e7f0ea]">
        <p className="text-[11px] tracking-[0.18em] text-gold">结果</p>
        {active ? (
          <>
            <p className="mt-3 text-3xl font-semibold text-gold">{active.progress}%</p>
            <p className="mt-1 text-xs text-[#b7c9be]">
              {active.status_label ?? active.status} · {active.current_step} · {active.done}/{active.total}
            </p>
            {active.cost?.estimated_cny != null ? <p className="mt-2 text-xs text-gold">预估 {active.cost.estimated_cny} 元 · {active.cost.saved ? "已保存" : ""}</p> : null}
            <div className="mt-4 flex flex-wrap gap-3">
              {active.status === "queued" ? (
                <button type="button" onClick={() => runBatch(active.id).then(setActive)} className="text-xs text-gold">
                  开始运行
                </button>
              ) : null}
              <button type="button" onClick={() => cancelBatch(active.id).then(setActive)} className="text-xs text-gold">
                取消
              </button>
              <button type="button" onClick={() => retryBatch(active.id).then(setActive)} className="text-xs text-[#b7c9be]">
                重试失败项
              </button>
            </div>
            <ul className="mt-4 max-h-80 space-y-3 overflow-auto text-xs">
              {(active.runs ?? []).map((run) => (
                <li key={run.id} className="border-t border-white/10 pt-2">
                  <p>
                    {run.platform} · {run.model_version || run.model} · {run.status_label ?? run.status} · {run.web_search_label ?? (run.web_search ? "已开启联网" : "未开启联网（离线对照）")}
                  </p>
                  <p className="text-[#b7c9be]">
                    检索请求 {run.search_requested ? "是" : "否"} · 实际检索 {run.search_executed ? "是" : "否"} · 官方引用 {run.official_cite ? "是" : "否"}
                    {run.cost_cny != null ? ` · ${run.cost_cny} 元` : ""}
                  </p>
                  {run.answer ? <p className="mt-1 whitespace-pre-wrap text-[#e7f0ea]">{run.answer}</p> : null}
                  {(run.search_sources ?? []).length ? (
                    <p className="mt-1 text-[#b7c9be]">来源 {JSON.stringify(run.search_sources)}</p>
                  ) : null}
                  {(run.cited_urls ?? []).length ? <p className="text-[#b7c9be]">角标 URL {run.cited_urls?.join(" ")}</p> : null}
                  {run.error_message ? <p className="text-[#e8b4a8]">{run.error_message}</p> : null}
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="mt-6 text-sm text-[#b7c9be]">没有正在查看的批次。无数据保持空态。</p>
        )}
      </section>
    </div>
  );
}
