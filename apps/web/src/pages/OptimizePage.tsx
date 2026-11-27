import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import { listQuestions, type MonitorQuestion } from "../api/monitoring";
import { degeoMeta, getDegeoRun, listDegeoRuns, runDegeo, type DegeoEvidence, type DegeoRun, type DegeoSession } from "../api/degeo";
import { Drawer } from "../components/Drawer";
import { ACTION_LABEL, GAP_LABEL, gapHeadline, layerName, NEXT_LABEL } from "../degeo/copy";
import { ease, optimizeMotion } from "../motion";
import { PageFrame } from "../visual/PageFrame";

export function OptimizePage() {
  const reduce = useReducedMotion();
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [questions, setQuestions] = useState<MonitorQuestion[]>([]);
  const [questionId, setQuestionId] = useState("");
  const [questionText, setQuestionText] = useState("");
  const [session, setSession] = useState<DegeoSession | null>(null);
  const [history, setHistory] = useState<DegeoRun[]>([]);
  const [active, setActive] = useState<DegeoRun | null>(null);
  const [evidenceId, setEvidenceId] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("未接入自动改站。动作只是建议，需要人工审核。");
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
    if (!merchantId) return;
    listQuestions({ merchantId })
      .then((rows) => {
        setQuestions(rows);
        setQuestionId((current) => current || rows[0]?.id || "");
      })
      .catch(() => setQuestions([]));
    listDegeoRuns(merchantId)
      .then((rows) => {
        setHistory(rows);
        if (rows[0]) setActive(rows[0]);
      })
      .catch(() => setHistory([]));
  }, [merchantId]);

  const run = active || session?.runs[0] || null;
  const evidenceMap = useMemo(() => Object.fromEntries((run?.evidence ?? []).map((item) => [item.id, item])), [run]);
  const selectedEvidence: DegeoEvidence | null = evidenceId ? evidenceMap[evidenceId] ?? null : null;

  async function start() {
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
      setNotice(payload.auto_publish ? "异常：引擎不应发布官网。" : "已生成建议。系统没有改商家网站。");
      const rows = await listDegeoRuns(merchantId);
      setHistory(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "优化引擎没有完成。");
    } finally {
      setRunning(false);
    }
  }

  return (
    <motion.div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_280px]" initial={reduce ? false : "hidden"} animate="show" variants={optimizeMotion}>
      <PageFrame
        kicker="OPTIMIZE · DE-GEO"
        title="智能优化"
        lede="双层证据（官网 / 知识库）加上 sufficiency 门控。诊断 10 项只作输入，不改权重。不是 AgentGEO 数字复现，也不会自动改官网。"
        actions={
          <button type="button" disabled={running || !merchantId} onClick={start} className="rounded-full bg-ink px-4 py-2 text-sm text-white hover:bg-pine disabled:opacity-50">
            {running ? "正在诊断…" : "运行 DE-GEO"}
          </button>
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
        </div>
        <input
          value={questionText}
          onChange={(event) => setQuestionText(event.target.value)}
          placeholder="可选：覆盖题库，输入一条消费者问句"
          className="mt-4 w-full border-b border-line bg-transparent py-2 text-sm outline-none"
        />
        {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : <p className="mt-3 text-sm text-muted">{notice}</p>}
        {metaNote ? <p className="mt-2 text-xs leading-6 text-muted">{metaNote}</p> : null}

        {run ? <Workbench run={run} reduce={reduce} onOpenEvidence={setEvidenceId} /> : <EmptyHint />}
      </PageFrame>

      <aside className="jade-glass h-fit p-5">
        <h2 className="text-sm font-semibold text-ink">最近运行</h2>
        <ul className="mt-4 space-y-3">
          {history.length === 0 ? <li className="text-sm text-muted">运行后出现在这里。</li> : null}
          {history.map((item) => (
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
                  {GAP_LABEL[item.judge?.label] || item.judge?.label} · {item.latency_ms} ms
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

function EmptyHint() {
  return (
    <div className="jade-glass mt-8 p-6 text-sm leading-7 text-muted">
      选择商家后运行。引擎会读取已存诊断、采集状态、知识库和监测，而不会调用未配置的付费搜索，也不会改官网。
    </div>
  );
}

function Workbench({ run, reduce, onOpenEvidence }: { run: DegeoRun; reduce: boolean | null; onOpenEvidence: (id: string) => void }) {
  const dual = run.dual_evidence;
  const exposure = run.diagnosis?.exposure;
  return (
    <div className="mt-8 space-y-8">
      <section className="grid gap-px overflow-hidden rounded-[28px] bg-line md:grid-cols-2">
        <ScoreCard title="官网层" score={dual?.match_site_score} covered={dual?.site_covered} n={dual?.site_n} />
        <ScoreCard title="知识库层" score={dual?.match_kb_score} covered={dual?.kb_covered} n={dual?.kb_n} jade />
      </section>

      <section>
        <p className="text-[11px] tracking-[0.18em] text-pine">JUDGE</p>
        <h2 className="mt-1 text-lg text-ink">{gapHeadline(run.judge?.label || "unknown", run.judge?.uncertainty?.crawl_bounded)}</h2>
        <p className="mt-2 text-sm text-muted">
          {run.judge?.sufficient ? "证据足以支持下一步。" : "证据不足，不会编造建议。"} 下一步：{NEXT_LABEL[run.judge?.next_action] || run.judge?.next_action}
          {run.intent ? ` · ${run.intent.intent_p}/${run.intent.intent_q}` : ""}
        </p>
        <ul className="mt-3 space-y-2 text-sm">
          {(run.gaps || []).map((gap, index) => (
            <li key={`${gap.label}-${index}`} className="text-muted">
              {GAP_LABEL[gap.label] || gap.label} · {gap.slot} · {gap.description}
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
        <p className="mt-2 text-xs text-muted">{run.diagnosis?.disclaimer} 规则 {run.diagnosis?.rule_version}，权重未改。基线 {run.diagnosis?.agentgeo_baseline?.stage || "—"}（非复现）。</p>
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
            监测观察 {String(exposure.observation || "—")} · valid_n={String(exposure.valid_n ?? "—")} · 未配置 {String(exposure.unconfigured_n ?? 0)}（不是未推荐）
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
                  {ACTION_LABEL[item.type] || item.type}
                  <span className="ml-2 text-xs text-muted">{item.layer} · S={item.score ?? "—"}</span>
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

function ScoreCard({ title, score, covered, n, jade }: { title: string; score?: number; covered?: boolean; n?: number; jade?: boolean }) {
  return (
    <div className={`${jade ? "bg-jade" : "bg-card"} p-6`}>
      <p className="text-[11px] tracking-[0.16em] text-muted">{title}</p>
      <p className="mt-3 font-display text-3xl text-ink">{score == null ? "—" : score.toFixed(2)}</p>
      <p className="mt-2 text-sm text-muted">
        {covered ? "过阈值" : "低于阈值"} · 供给 {n ?? 0} 条
      </p>
    </div>
  );
}
