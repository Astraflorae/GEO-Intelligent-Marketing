import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import { listBatches, listQuestions, type MonitorBatch, type MonitorQuestion } from "../api/monitoring";
import {
  cancelDegeoJob,
  degeoMeta,
  getDegeoJob,
  getDegeoRun,
  listDegeoJobs,
  listDegeoRuns,
  listDegeoTasks,
  patchDegeoTask,
  runDegeo,
  startDegeoJob,
  type DegeoEvidence,
  type DegeoJob,
  type DegeoRun,
  type DegeoSession,
  type DegeoTask,
} from "../api/degeo";
import { Drawer } from "../components/Drawer";
import { ABC_LABEL, ACTION_LABEL, GAP_LABEL, GROUP_LABEL, JOB_STATUS_LABEL, TASK_STATUS_LABEL, VERDICT_LABEL, evidenceLayerCaption, formatScore, gapHeadline, layerName, NEXT_LABEL } from "../degeo/copy";
import { ease, optimizeMotion } from "../motion";
import { PageFrame } from "../visual/PageFrame";

type Mode = "merchant" | "research";

function readMode(): Mode {
  try {
    return window.localStorage.getItem("jianyin-optimize-mode") === "research" ? "research" : "merchant";
  } catch {
    return "merchant";
  }
}

export function OptimizePage() {
  const reduce = useReducedMotion();
  const [mode, setMode] = useState<Mode>(readMode);
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [questions, setQuestions] = useState<MonitorQuestion[]>([]);
  const [questionId, setQuestionId] = useState("");
  const [questionText, setQuestionText] = useState("");
  const [batches, setBatches] = useState<MonitorBatch[]>([]);
  const [batchId, setBatchId] = useState("");
  const [session, setSession] = useState<DegeoSession | null>(null);
  const [history, setHistory] = useState<DegeoRun[]>([]);
  const [jobs, setJobs] = useState<DegeoJob[]>([]);
  const [job, setJob] = useState<DegeoJob | null>(null);
  const [tasks, setTasks] = useState<DegeoTask[]>([]);
  const [active, setActive] = useState<DegeoRun | null>(null);
  const [evidenceId, setEvidenceId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("选择商家后开始。系统不会改官网，也不会把未配置监测写成未被推荐。");
  const [running, setRunning] = useState(false);
  const [metaNote, setMetaNote] = useState("");

  useEffect(() => {
    listMerchants({})
      .then((rows) => {
        setMerchants(rows);
        setMerchantId((current) => current || rows[0]?.id || "");
      })
      .catch(() => setError("商家目录暂时无法读取。"));
    degeoMeta()
      .then((meta) => setMetaNote(meta.paper_note))
      .catch(() => setMetaNote(""));
  }, []);

  useEffect(() => {
    try {
      window.localStorage.setItem("jianyin-optimize-mode", mode);
    } catch {
      /* ignore */
    }
  }, [mode]);

  useEffect(() => {
    if (!merchantId) return;
    listQuestions({ merchantId })
      .then((rows) => {
        setQuestions(rows);
        setQuestionId((current) => current || rows[0]?.id || "");
      })
      .catch(() => setQuestions([]));
    listBatches(merchantId)
      .then((rows) => setBatches(rows))
      .catch(() => setBatches([]));
    listDegeoRuns(merchantId)
      .then((rows) => {
        setHistory(rows);
        if (rows[0]) setActive(rows[0]);
      })
      .catch(() => setHistory([]));
    listDegeoJobs(merchantId)
      .then((rows) => {
        setJobs(rows);
        if (rows[0]) setJob(rows[0]);
      })
      .catch(() => setJobs([]));
    listDegeoTasks(merchantId)
      .then(setTasks)
      .catch(() => setTasks([]));
  }, [merchantId]);

  useEffect(() => {
    if (!job || !["queued", "running", "cancelling"].includes(job.status)) return;
    const timer = window.setInterval(() => {
      getDegeoJob(job.id)
        .then((fresh) => {
          setJob(fresh);
          setJobs((rows) => [fresh, ...rows.filter((item) => item.id !== fresh.id)]);
          if (["completed", "failed", "cancelled"].includes(fresh.status)) {
            setRunning(false);
            listDegeoTasks(merchantId, fresh.id).then(setTasks).catch(() => undefined);
            listDegeoRuns(merchantId).then(setHistory).catch(() => undefined);
          }
        })
        .catch(() => undefined);
    }, 900);
    return () => window.clearInterval(timer);
  }, [job?.id, job?.status, merchantId]);

  const run = active || session?.runs[0] || null;
  const evidenceMap = useMemo(() => Object.fromEntries((run?.evidence ?? []).map((item) => [item.id, item])), [run]);
  const selectedEvidence: DegeoEvidence | null = evidenceId ? evidenceMap[evidenceId] ?? null : null;
  const report = (job?.report || {}) as { sections?: Record<string, unknown>; pipeline?: unknown; tools_used?: string[] };

  async function startMerchant() {
    if (!merchantId || running) return;
    setRunning(true);
    setError("");
    try {
      const created = await startDegeoJob({ merchant_id: merchantId, batch_id: batchId || undefined, wait: false });
      setJob(created);
      setNotice("正在按商家监测批次自动分析。不会调用未配置的付费接口，也不会改官网。");
    } catch (err) {
      setError(err instanceof Error ? err.message : "优化分析没有完成。");
      setRunning(false);
    }
  }

  async function startResearch() {
    if (!merchantId || running) return;
    setRunning(true);
    setError("");
    try {
      const payload = await runDegeo({
        merchant_id: merchantId,
        question_id: questionId || undefined,
        question: questionText.trim() || undefined,
        method: "degeo",
      });
      setSession(payload);
      setActive(payload.runs[0] ?? null);
      setNotice(payload.auto_publish ? "异常：引擎不应发布官网。" : "研究模式已生成 traces。系统没有改商家网站。");
      setHistory(await listDegeoRuns(merchantId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "优化引擎没有完成。");
    } finally {
      setRunning(false);
    }
  }

  return (
    <motion.div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_280px]" initial={reduce ? false : "hidden"} animate="show" variants={optimizeMotion}>
      <PageFrame
        kicker={mode === "merchant" ? "OPTIMIZE · 商家 GEO" : "OPTIMIZE · RESEARCH"}
        title={mode === "merchant" ? "智能优化" : "算法研究"}
        lede={
          mode === "merchant"
            ? "选择商家和监测批次，系统自动完成双层证据分析并给出可执行任务。技术诊断与知识缺口分开。未配置监测不是未被推荐。尚未采集不是质量为 0。"
            : "单问 DE-GEO：双层分数、阈值、P/Q、工具 traces。不是 AgentGEO 数字复现。"
        }
        actions={
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className={`rounded-full px-3 py-2 text-sm ${mode === "merchant" ? "bg-ink text-white" : "border border-line text-ink"}`}
              onClick={() => setMode("merchant")}
            >
              商家模式
            </button>
            <button
              type="button"
              className={`rounded-full px-3 py-2 text-sm ${mode === "research" ? "bg-ink text-white" : "border border-line text-ink"}`}
              onClick={() => setMode("research")}
            >
              研究模式
            </button>
            {mode === "merchant" ? (
              <>
                <button type="button" disabled={running || !merchantId} onClick={startMerchant} className="rounded-full bg-ink px-4 py-2 text-sm text-white hover:bg-pine disabled:opacity-50">
                  {running ? "分析中…" : "开始优化分析"}
                </button>
                {job && ["queued", "running", "cancelling"].includes(job.status) ? (
                  <button
                    type="button"
                    className="rounded-full border border-line px-4 py-2 text-sm"
                    onClick={() => cancelDegeoJob(job.id).then(setJob)}
                  >
                    取消
                  </button>
                ) : null}
              </>
            ) : (
              <button type="button" disabled={running || !merchantId} onClick={startResearch} className="rounded-full bg-ink px-4 py-2 text-sm text-white hover:bg-pine disabled:opacity-50">
                {running ? "正在诊断…" : "运行单问"}
              </button>
            )}
          </div>
        }
      >
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex flex-col gap-1">
            <span className="text-[11px] tracking-[0.16em] text-muted">商家</span>
            <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="min-w-[180px] border-b border-line bg-transparent py-1 outline-none">
              {merchants.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          {mode === "merchant" ? (
            <label className="flex flex-col gap-1">
              <span className="text-[11px] tracking-[0.16em] text-muted">监测批次</span>
              <select value={batchId} onChange={(event) => setBatchId(event.target.value)} className="min-w-[220px] border-b border-line bg-transparent py-1 outline-none">
                <option value="">全部已存监测</option>
                {batches.map((item) => (
                  <option key={item.id} value={item.id}>
                    {(item.label || "批次")} · {item.status} · {item.done}/{item.total}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <label className="flex flex-col gap-1">
              <span className="text-[11px] tracking-[0.16em] text-muted">监测问题</span>
              <select value={questionId} onChange={(event) => setQuestionId(event.target.value)} className="min-w-[240px] border-b border-line bg-transparent py-1 outline-none">
                <option value="">自由输入</option>
                {questions.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.text}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {mode === "research" ? (
          <input
            value={questionText}
            onChange={(event) => setQuestionText(event.target.value)}
            placeholder="可选：覆盖题库，输入一条消费者问句"
            className="mt-4 w-full border-b border-line bg-transparent py-2 text-sm outline-none"
          />
        ) : null}
        {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : <p className="mt-3 text-sm text-muted">{notice}</p>}
        {mode === "research" && metaNote ? <p className="mt-2 text-xs leading-6 text-muted">{metaNote}</p> : null}

        {mode === "merchant" ? (
          <MerchantWorkbench job={job} report={report} tasks={tasks} reduce={reduce} onStatus={(id, status) => patchDegeoTask(id, status).then((row) => setTasks((list) => list.map((item) => (item.id === row.id ? row : item))))} />
        ) : run ? (
          <Workbench run={run} reduce={reduce} onOpenEvidence={setEvidenceId} />
        ) : (
          <EmptyHint />
        )}
      </PageFrame>

      <aside className="jade-glass-report h-fit p-5">
        <h2 className="text-sm font-semibold text-ink">{mode === "merchant" ? "分析记录" : "最近运行"}</h2>
        <ul className="mt-4 space-y-3">
          {mode === "merchant"
            ? jobs.length === 0
              ? <li className="text-sm text-muted">开始后出现在这里。</li>
              : jobs.map((item) => (
                  <li key={item.id} className="border-t border-gold/70 pt-3 text-sm">
                    <button type="button" className="w-full text-left" onClick={() => { setJob(item); listDegeoTasks(merchantId, item.id).then(setTasks); }}>
                      <p className="text-ink">{item.merchant_name || merchants.find((row) => row.id === item.merchant_id)?.name || "商家"}</p>
                      <p className="mt-1 text-xs text-muted">{formatJobTime(item.created_at)}</p>
                      <p className="mt-1 text-pine">
                        {item.range_label || (item.batch_id ? "选定监测批次" : "全部已存监测")} · 任务 {item.task_count ?? "—"}
                      </p>
                      <p className="mt-1 text-xs text-muted">{item.status_label || JOB_STATUS_LABEL[item.status] || item.status}</p>
                    </button>
                  </li>
                ))
            : history.length === 0
              ? <li className="text-sm text-muted">运行后出现在这里。</li>
              : history.map((item) => (
                  <li key={item.id} className="border-t border-gold/70 pt-3 text-sm">
                    <button
                      type="button"
                      className="w-full text-left"
                      onClick={() => {
                        getDegeoRun(item.id)
                          .then(setActive)
                          .catch(() => setActive(item));
                      }}
                    >
                      <p className="truncate text-ink">{item.question_text || "（无问句）"}</p>
                      <p className="mt-1 text-pine">
                        {item.merchant_headline || GAP_LABEL[item.judge?.label] || item.judge?.label} · {item.latency_ms} ms
                      </p>
                    </button>
                  </li>
                ))}
        </ul>
      </aside>

      <Drawer open={Boolean(selectedEvidence)} title={selectedEvidence?.id || "证据"} kicker={layerName(selectedEvidence?.layer || "")} onClose={() => setEvidenceId("")}>
        {selectedEvidence ? (
          <div className="space-y-3">
            <p>
              {selectedEvidence.table} · {selectedEvidence.field}
            </p>
            <p className="text-ink">{selectedEvidence.excerpt || "无摘录。"}</p>
            <p className="text-xs text-muted">行 {selectedEvidence.row_id}</p>
            {selectedEvidence.score != null ? <p className="text-xs text-muted">匹配分 {selectedEvidence.score}</p> : null}
          </div>
        ) : null}
      </Drawer>
    </motion.div>
  );
}

function formatJobTime(iso?: string) {
  if (!iso) return "时间未知";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", dateStyle: "medium", timeStyle: "short" }).format(date);
}

function EmptyHint() {
  return (
    <div className="jade-glass-report mt-8 p-6 text-sm leading-7 text-muted">
      选择商家后运行。引擎会读取已存诊断、采集状态、知识库和监测，而不会调用未配置的付费搜索，也不会改官网。
    </div>
  );
}

function TaskCard({ item, reduce, onStatus }: { item: DegeoTask; reduce: boolean | null; onStatus: (id: string, status: string) => void }) {
  const extra = item.extra || {};
  const origins = (item.contributing_questions || extra.contributing_questions || []).filter(Boolean);
  const originScenes = (item.contributing_scenes || extra.contributing_scenes || []).filter(Boolean);
  const platforms = (item.unconfigured_platforms || extra.unconfigured_platforms || []).filter(Boolean);
  return (
    <motion.li initial={reduce ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease }} className="jade-glass-report p-4 text-sm">
      <p className="text-ink">
        {item.title}
        <span className="ml-2 text-xs text-muted">优先级 {item.priority}</span>
      </p>
      {item.rationale ? <p className="mt-1 text-xs text-muted">{item.rationale}</p> : null}
      <p className="mt-2 leading-7 text-muted">{item.description}</p>
      {origins.length > 1 ? <p className="mt-1 text-xs text-muted">关联问句：{origins.join("；")}</p> : null}
      {originScenes.length > 1 ? <p className="mt-1 text-xs text-muted">关联场景：{originScenes.join("、")}</p> : null}
      {platforms.length ? <p className="mt-1 text-xs text-muted">未配置平台：{platforms.join("、")}</p> : null}
      {item.target_url ? <p className="mt-2 text-xs text-pine">目标页 {item.target_url}</p> : item.group === "site_content" ? <p className="mt-2 text-xs text-muted">未定位到具体页，不编造网址。</p> : null}
      {item.content_instructions ? <p className="mt-2 text-xs leading-6 text-ink">{item.content_instructions}</p> : null}
      {item.objective ? <p className="mt-2 text-xs text-muted">目标：{item.objective}</p> : null}
      {item.acceptance_criteria ? <p className="mt-1 text-xs text-muted">验收：{item.acceptance_criteria}</p> : null}
      {item.group === "internal_kb" ? <p className="mt-2 text-xs text-muted">这是系统知识库修复，不是曝光提升。</p> : null}
      {item.verify_later ? <p className="mt-2 text-xs text-muted">{item.verify_later}</p> : null}
      {item.id ? (
        <label className="mt-3 flex items-center gap-2 text-xs">
          状态
          <select value={item.status} onChange={(event) => onStatus(item.id, event.target.value)} className="border-b border-line bg-transparent py-1">
            {Object.entries(TASK_STATUS_LABEL).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
    </motion.li>
  );
}

function EvidenceLayerBlock({ name, layer }: { name: string; layer?: Record<string, unknown> }) {
  const ev = layer || {};
  const excerpt = String(ev.excerpt || "").trim();
  const reject = Array.isArray(ev.reject) ? ev.reject.map((item) => String(item)).filter(Boolean) : [];
  const retrieved = Boolean(ev.retrieved) || Boolean(excerpt) || Boolean(ev.kind) || Boolean(ev.url);
  if (!retrieved) {
    return <p className="leading-6 text-muted">{name}：未检索到摘录</p>;
  }
  const supports = ev.supports_claim === true || ev.role === "supports";
  const rejected = !supports || ev.role === "rejected" || reject.length > 0;
  return (
    <div className="leading-6">
      <p className={rejected ? "text-muted" : "text-pine"}>{rejected ? `${name}（已检索，未采纳为支持该结论的证据）` : `${name}（支持该结论）`}</p>
      <p className="mt-1 text-ink">{excerpt}</p>
      {ev.kind || ev.url ? (
        <p className="mt-1 text-muted">
          {ev.kind ? String(ev.kind) : ""}
          {ev.kind && ev.url ? " · " : ""}
          {ev.url ? String(ev.url) : ""}
        </p>
      ) : null}
      {rejected ? (
        <p className="mt-1 text-[#9a5a4a]">未采纳原因：{reject.join("；") || String(ev.note || "不能当作口碑或所需事实。")}</p>
      ) : null}
      <p className="sr-only">{evidenceLayerCaption(ev, name)}</p>
    </div>
  );
}

function MerchantWorkbench({
  job,
  report,
  tasks,
  reduce,
  onStatus,
}: {
  job: DegeoJob | null;
  report: { sections?: Record<string, unknown>; merchant_view?: Record<string, unknown>; pipeline?: unknown; tools_used?: string[] };
  tasks: DegeoTask[];
  reduce: boolean | null;
  onStatus: (id: string, status: string) => void;
}) {
  if (!job) {
    return <EmptyHint />;
  }
  const sections = (report.sections || {}) as Record<string, any>;
  const view = (report.merchant_view || null) as Record<string, any> | null;
  const overview = sections.geo_overview || {};
  const quality = overview.quality || {};
  const tech = sections.site_tech || {};
  const pipeline = (job.pipeline || []) as Array<{ index: number; name: string; status: string; detail: string }>;
  const historic = Boolean(job.historic || job.snapshot);
  const liveById = Object.fromEntries(tasks.map((item) => [item.id, item]));
  const overlay = (item: DegeoTask) => (item.id && liveById[item.id] ? { ...item, ...liveById[item.id] } : item);

  if (!view) {
    const grouped = (sections.executable_tasks || { A: [], B: [], C: [] }) as Record<string, DegeoTask[]>;
    return (
      <div className="mt-8 space-y-8">
        <p className="jade-glass-report p-4 text-sm text-ink">
          {job.presentation_note || "这是当时保存的分析快照，不是重新跑的结果。"} 旧版报告按当时结论展示，不会改写成当前引擎判定。
        </p>
        {(["A", "B", "C"] as const).map((abc) => (
          <section key={abc}>
            <p className="text-[11px] tracking-[0.18em] text-pine">任务 {abc} · {ABC_LABEL[abc]}</p>
            <ul className="mt-3 space-y-3">
              <AnimatePresence initial={false}>
                {(grouped[abc] || tasks.filter((item) => item.abc === abc)).map((item) => (
                  <TaskCard key={item.id || item.title} item={overlay(item)} reduce={reduce} onStatus={onStatus} />
                ))}
              </AnimatePresence>
            </ul>
          </section>
        ))}
        <details className="jade-glass-report p-4 text-sm">
          <summary className="cursor-pointer text-pine">展开当时摘录与执行痕迹</summary>
          <p className="mt-3 text-xs text-muted">诊断分 {quality.available ? formatScore(quality.score) : "暂无可用证据"}。有效监测 {overview.valid_n ?? 0}。</p>
          <ol className="mt-3 space-y-1 text-xs text-muted">
            {pipeline.map((step) => (
              <li key={step.index}>
                {step.index}. {step.name} · {step.status}
                {step.detail ? `（${step.detail}）` : ""}
              </li>
            ))}
          </ol>
        </details>
      </div>
    );
  }

  const conclusions = (view.conclusions || []) as string[];
  const scope = view.monitor_scope || {};
  const issues = (view.major_issues || []) as Array<Record<string, any>>;
  const fixes = view.recommended_fixes || {};
  const unresolved = (view.unresolved || []) as Array<Record<string, any>>;
  const groups = [
    ["technology", GROUP_LABEL.technology],
    ["site_content", GROUP_LABEL.site_content],
    ["internal_kb", GROUP_LABEL.internal_kb],
    ["investigate", GROUP_LABEL.investigate],
  ] as const;

  return (
    <div className="mt-8 space-y-8">
      {historic ? (
        <p className="jade-glass-report p-4 text-sm text-ink">
          {job.presentation_note || "这是当时保存的分析快照，不是重新跑的结果。"}
          {job.stale_engine ? ` 当时引擎 ${job.engine_version}，当前 ${job.engine_current || "jianyin-degeo-v8.0"}。` : ""}
        </p>
      ) : null}

      <section className="jade-glass-report p-5">
        <p className="text-[11px] tracking-[0.18em] text-pine">进度 {job.done}/{job.total || 0} · {job.status_label || JOB_STATUS_LABEL[job.status] || job.status}</p>
        <div className="mt-3 h-1 overflow-hidden rounded-full bg-line">
          <div className="h-full bg-pine" style={{ width: `${Math.min(100, (job.progress || 0) * 100)}%` }} />
        </div>
        <p className="mt-2 text-sm text-muted">{job.current_step} · 失败 {job.failed}</p>
      </section>

      <section className="jade-glass-report p-5">
        <p className="text-[11px] tracking-[0.18em] text-pine">结论</p>
        <ul className="mt-3 space-y-2 text-sm leading-7 text-ink">
          {conclusions.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      </section>

      <section className="grid gap-px overflow-hidden rounded-[28px] bg-line md:grid-cols-2">
        <div className="bg-card p-6">
          <p className="text-[11px] tracking-[0.16em] text-muted">实际监测表现 / 样本范围</p>
          <p className="mt-3 font-display text-2xl text-ink">有效样本 {scope.valid_n ?? overview.valid_n ?? 0}</p>
          <p className="mt-2 text-sm text-muted">
            场景 {scope.question_n ?? job.total ?? 0} · 任务 {scope.task_n ?? job.task_count ?? 0}。可见性{" "}
            {scope.visibility_score == null ? "暂无" : scope.visibility_score}。未配置不是未被推荐。
          </p>
          <p className="mt-2 text-xs text-muted">{scope.note}</p>
        </div>
        <div className="bg-jade p-6">
          <p className="text-[11px] tracking-[0.16em] text-muted">技术诊断（只读）</p>
          <p className="mt-3 font-display text-2xl text-ink">{quality.available ? formatScore(quality.score) : "暂无可用证据"}</p>
          <p className="mt-2 text-sm text-muted">{quality.note || "诊断分不是推荐率。权重未改。"}</p>
        </div>
      </section>

      {groups.map(([key, label]) => {
        const rows = ((fixes[key] || []) as DegeoTask[]).map(overlay);
        return (
          <section key={key}>
            <p className="text-[11px] tracking-[0.18em] text-pine">建议修复 · {label}</p>
            {key === "internal_kb" ? <p className="mt-2 text-xs text-muted">{fixes.internal_kb_note || "系统知识库修复不是曝光提升。"}</p> : null}
            <ul className="mt-3 space-y-3">
              <AnimatePresence initial={false}>
                {rows.length === 0 ? <li className="text-sm text-muted">这一组没有任务。</li> : null}
                {rows.map((item, index) => (
                  <TaskCard key={item.id || `${key}-${index}`} item={item} reduce={reduce} onStatus={onStatus} />
                ))}
              </AnimatePresence>
            </ul>
          </section>
        );
      })}

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">主要问题与原因</p>
        <ul className="mt-3 space-y-3">
          {issues.length === 0 ? <li className="text-sm text-muted">没有需要展开的缺口。</li> : null}
          {issues.map((issue, index) => (
            <li key={`${issue.question}-${index}`} className="jade-glass-report p-4 text-sm">
              <p className="text-ink">{issue.scene || "其他需求"} · {issue.headline || VERDICT_LABEL[issue.verdict] || GAP_LABEL[issue.verdict] || issue.verdict}</p>
              <p className="mt-1 text-muted">{issue.question}</p>
              <p className="mt-2 text-xs leading-6 text-ink">{issue.reason || "见当时摘录。"}</p>
              <p className="mt-2 text-xs text-muted">
                检索到/主题相关：{issue.related ? "是" : "否"} · 支持所需事实：{issue.supports_fact ? "是" : "否"} · 足以回答：{issue.sufficient ? "是" : "否"}
              </p>
              <details className="mt-3 text-xs">
                <summary className="cursor-pointer text-pine">展开当时证据</summary>
                <div className="mt-2 grid gap-3 md:grid-cols-2">
                  <EvidenceLayerBlock name="官网" layer={issue.evidence?.site as Record<string, unknown> | undefined} />
                  <EvidenceLayerBlock name="知识库" layer={issue.evidence?.kb as Record<string, unknown> | undefined} />
                </div>
              </details>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">尚未解决</p>
        <ul className="mt-3 space-y-2 text-sm text-muted">
          {unresolved.length === 0 ? <li>没有未决项。</li> : null}
          {unresolved.map((item, index) => (
            <li key={`${item.question}-${index}`}>
              {item.scene} · {item.headline || item.verdict} · {item.reason || ""}
            </li>
          ))}
        </ul>
      </section>

      <details className="jade-glass-report p-4 text-sm">
        <summary className="cursor-pointer text-pine">展开原始证据、技术项与执行痕迹</summary>
        <p className="mt-3 text-xs text-muted">{tech.note} 规则 {tech.rule_version || "—"}，权重未改。</p>
        <ul className="mt-3 grid gap-2 sm:grid-cols-2">
          {(tech.checks || []).map((check: { id: string; title: string; status: string; score: number; max_score: number }) => (
            <li key={check.id} className="rounded-2xl bg-card px-4 py-3 text-sm">
              <span className="text-ink">{check.title}</span>
              <span className="ml-2 text-muted">
                {check.status} · {check.score}/{check.max_score}
              </span>
            </li>
          ))}
        </ul>
        <ol className="mt-4 space-y-1 text-xs text-muted">
          {pipeline.map((step) => (
            <li key={step.index}>
              {step.index}. {step.name} · {step.status}
              {step.detail ? `（${step.detail}）` : ""}
            </li>
          ))}
        </ol>
      </details>
    </div>
  );
}

function Workbench({ run, reduce, onOpenEvidence }: { run: DegeoRun; reduce: boolean | null; onOpenEvidence: (id: string) => void }) {
  const dual = run.dual_evidence;
  const exposure = run.diagnosis?.exposure;
  const noSupply = Boolean(dual?.no_supply);
  return (
    <div className="mt-8 space-y-8">
      <section className="grid gap-px overflow-hidden rounded-[28px] bg-line md:grid-cols-2">
        <ScoreCard title="官网层" score={dual?.match_site_score} covered={dual?.site_covered} n={dual?.site_n} excerpt={dual?.site_doc?.excerpt} kind={dual?.site_doc?.kind} fact={dual?.fact_site} empty={noSupply || (dual?.site_n || 0) === 0} />
        <ScoreCard title="知识库层" score={dual?.match_kb_score} covered={dual?.kb_covered} n={dual?.kb_n} excerpt={dual?.kb_doc?.excerpt} kind={dual?.kb_doc?.kind} fact={dual?.fact_kb} empty={noSupply || (dual?.kb_n || 0) === 0} jade />
      </section>

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">JUDGE</p>
        <h2 className="mt-1 text-lg text-ink">{gapHeadline(run.judge?.label || "unknown", run.judge?.uncertainty?.crawl_bounded, run.verdict || run.judge?.verdict)}</h2>
        <p className="mt-2 text-sm text-muted">
          场景 {run.scene || run.intent?.scene || "—"}。{run.judge?.sufficient ? "证据足以支持下一步。" : "证据不足，不会编造建议。"} 下一步：{NEXT_LABEL[run.judge?.next_action] || run.judge?.next_action}
          {run.intent ? ` · 研究轴 ${run.intent.intent_p}/${run.intent.intent_q}` : ""}
        </p>
        <ul className="mt-3 space-y-2 text-sm">
          {(run.gaps || []).map((gap, index) => (
            <li key={`${gap.label}-${index}`} className="text-muted">
              {GAP_LABEL[gap.label] || gap.label} · {gap.slot} · {gap.kind || ""} · {gap.description}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">TRACES</p>
        <ol className="mt-3 space-y-2">
          {(run.traces || []).map((item) => (
            <li key={`${item.step}-${item.tool}`} className="flex gap-3 text-sm">
              <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-pine" />
              <span>
                <span className="text-ink">{item.tool}</span>
                <span className="text-muted"> · {item.ms} ms</span>
                {item.evidence_ids?.length ? (
                  <span className="ml-2">
                    {item.evidence_ids.map((eid) => (
                      <button key={eid} type="button" className="mr-1 text-pine" onClick={() => onOpenEvidence(eid)}>
                        {eid}
                      </button>
                    ))}
                  </span>
                ) : null}
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">DIAGNOSIS · 只读输入</p>
        <p className="mt-2 text-xs text-muted">{run.diagnosis?.disclaimer} 规则 {run.diagnosis?.rule_version}，权重未改。基线 {run.diagnosis?.agentgeo_baseline?.stage || "—"}（非复现）。{run.diagnosis?.quality_available ? "" : " 暂无可用技术质量分。"}</p>
        <ul className="mt-3 grid gap-2 sm:grid-cols-2">
          {(run.diagnosis?.checks || []).map((check) => (
            <li key={check.id} className="rounded-2xl bg-card px-4 py-3 text-sm">
              <span className="text-ink">{check.title}</span>
              <span className="ml-2 text-muted">
                {check.status} · {check.score}/{check.max_score}
              </span>
            </li>
          ))}
        </ul>
        {exposure ? (
          <p className="mt-3 text-xs text-muted">
            {String(exposure.merchant_observation || exposure.observation || "—")} · valid_n={String(exposure.valid_n ?? "—")} · 未配置 {String(exposure.unconfigured_n ?? 0)}
          </p>
        ) : null}
      </section>

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">TASKS</p>
        <ul className="mt-3 space-y-3">
          <AnimatePresence initial={false}>
            {(run.actions || []).map((item) => (
              <motion.li
                key={`${item.type}-${item.claim.slice(0, 24)}`}
                initial={reduce ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.35, ease }}
                className="jade-glass p-4 text-sm"
              >
                <p className="text-ink">
                  {item.abc ? `${item.abc} · ` : ""}
                  {ACTION_LABEL[item.type] || item.type}
                  <span className="ml-2 text-xs text-muted">{item.stream} · 优先级 {item.priority ?? "—"} · S={item.score ?? "—"}</span>
                </p>
                <p className="mt-2 leading-7 text-muted">{item.claim}</p>
                <p className="mt-2 text-xs">
                  {(item.evidence_ids || []).map((eid) => (
                    <button key={eid} type="button" className="mr-2 text-pine" onClick={() => onOpenEvidence(eid)}>
                      {eid}
                    </button>
                  ))}
                  {item.human_only ? <span className="text-muted">需人工发布</span> : null}
                  {item.auto_publish ? <span className="text-[#9a5a4a]">异常：禁止自动改站</span> : null}
                </p>
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
      </section>

      <p className="text-xs leading-6 text-muted">
        快照可见性 {run.snapshot?.visibility_before ?? "—"}；after / uplift 留空，不用同批重算冒充 GEO 提升。检索 {run.retrieve_calls} 次 · {run.latency_ms} ms。
        {dual?.embed_skipped ? " 本次跳过 BGE 向量。" : ""}
      </p>
    </div>
  );
}

function ScoreCard({
  title,
  score,
  covered,
  n,
  excerpt,
  kind,
  fact,
  empty,
  jade,
}: {
  title: string;
  score?: number;
  covered?: boolean;
  n?: number;
  excerpt?: string;
  kind?: string;
  fact?: boolean;
  empty?: boolean;
  jade?: boolean;
}) {
  return (
    <div className={`${jade ? "bg-jade" : "bg-card"} p-6`}>
      <p className="text-[11px] tracking-[0.16em] text-muted">{title}</p>
      <p className="mt-3 font-display text-3xl text-ink">{empty ? "暂无可用证据" : formatScore(score)}</p>
      <p className="mt-2 text-sm text-muted">
        {empty ? "尚未采集或没有供给" : covered ? "过阈值" : "低于阈值"} · 供给 {n ?? 0} 条
        {kind ? ` · ${kind}` : ""}
        {fact ? " · 事实可核对" : empty ? "" : " · 主题相近≠事实"}
      </p>
      {excerpt ? <p className="mt-3 text-xs leading-6 text-ink">{excerpt}</p> : <p className="mt-3 text-xs text-muted">无摘录。</p>}
    </div>
  );
}
