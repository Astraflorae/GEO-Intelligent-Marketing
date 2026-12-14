import { useCallback, useState } from "react";
import { degeoMeta, getDegeoJob, getDegeoRun, listDegeoRuns, listDegeoTasks, runDegeo, type DegeoRun, type DegeoTask } from "../api/degeo";
import type { Merchant } from "../api/merchants";
import { listQuestions } from "../api/monitoring";
import { Drawer } from "../components/Drawer";
import { ACTION_LABEL, GAP_LABEL, NEXT_LABEL, formatScore, gapHeadline, jobTime, layerName, snapshotTasks } from "./copy";
import { Alert, JsonDetails } from "./ui";
import { errorText, useResource } from "./useResource";

function platforms(run: DegeoRun) {
  const names = run.diagnosis?.exposure?.succeeded_platforms;
  return Array.isArray(names) && names.length ? names.join("、") : "未记录";
}

export function Research({ merchant }: { merchant: Merchant }) {
  const meta = useResource(degeoMeta);
  const questions = useResource(useCallback(async () =>
    (await listQuestions({ merchantId: merchant.id })).filter(q => q.merchant_id === merchant.id), [merchant.id]));
  const history = useResource(useCallback(async () =>
    (await listDegeoRuns(merchant.id)).filter(run => run.merchant_id === merchant.id), [merchant.id]));
  const [selected, setSelected] = useState("");
  const [fresh, setFresh] = useState<DegeoRun>();
  const [questionId, setQuestionId] = useState<string>();
  const [text, setText] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const id = questionId ?? questions.data?.[0]?.id ?? "";
  const runs = history.data ?? [];
  const active = runs.find(row => row.id === selected) ?? runs[0];
  const filtered = runs.filter(row => (!status || row.status === status) &&
    [row.question_text, row.scene, row.id, row.method, row.engine_version, platforms(row), jobTime(row.created_at)]
      .join(" ").toLowerCase().includes(search.trim().toLowerCase()));
  const disabled = running || (!id && !text.trim());

  async function run() {
    if (disabled) return;
    setRunning(true);
    setError("");
    setFresh(undefined);
    try {
      const result = await runDegeo({
        merchant_id: merchant.id, method: "degeo",
        ...(id ? { question_id: id } : { question: text.trim() }),
      });
      const row = result.runs[0];
      if (result.auto_publish || result.live_api) throw new Error("返回的执行策略异常，请核查服务配置。");
      if (!row || row.merchant_id !== merchant.id || result.runs.length !== 1 ||
        (id ? row.question_id !== id : row.question_text !== text.trim())) {
        throw new Error("未返回与本次问句一致的单问记录，请核对历史记录。");
      }
      setFresh(row);
      setSelected(row.id);
      history.retry();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="dg-panel space-y-3">
        <label className="dg-field">监测问题
          <select disabled={running} value={id} onChange={event => setQuestionId(event.target.value)}>
            <option value="">自由输入</option>
            {questions.data?.map(item => <option key={item.id} value={item.id}>{item.text}</option>)}
          </select>
        </label>
        {!id && <input type="text" aria-label="自由输入消费者问句" maxLength={400} className="w-full" placeholder="输入一条消费者问句"
          value={text} disabled={running} onChange={event => { setQuestionId(""); setText(event.target.value); }} />}
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className="dg-primary" disabled={disabled} onClick={run}>{running ? "正在运行…" : "运行单问"}</button>
          <span role="status">{running ? "正在分析，请勿重复提交。" : fresh ? "单问已完成，已保存运行记录。研究试验，不计入正式监测表现。" : "运行后会新增一条试验记录，不改写历史，也不计入正式监测。"}</span>
        </div>
        {questions.error && <Alert retry={questions.retry}>题库读取失败。{questions.error}</Alert>}
        {error && <Alert>{error}</Alert>}
        {meta.error && <Alert retry={meta.retry}>引擎信息加载失败。{meta.error}</Alert>}
        {meta.data && <>
          <p className="text-xs leading-6">{meta.data.engine_version} · {meta.data.paper_note}</p>
          <JsonDetails title="当前引擎参数与基线说明（非历史参数）" value={meta.data} />
        </>}
      </div>
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_18rem]">
        <aside className="dg-panel min-w-0 space-y-3 xl:col-start-2">
          <h2>最近运行</h2>
          <input aria-label="搜索运行记录" className="w-full" type="search" placeholder="问题、平台、日期、版本或 ID" value={search} onChange={event => setSearch(event.target.value)} />
          <select aria-label="筛选运行状态" value={status} onChange={event => setStatus(event.target.value)}>
            <option value="">全部状态</option>
            {[...new Set(runs.map(row => row.status))].map(value => <option key={value}>{value}</option>)}
          </select>
          {history.error && <Alert retry={history.retry}>{history.error}</Alert>}
          {history.loading ? <p role="status">正在加载运行记录…</p> : !filtered.length && !history.error && <p>没有匹配的运行记录。</p>}
          <ul className="grid max-h-60 gap-2 overflow-auto sm:grid-cols-2 xl:max-h-[70vh] xl:grid-cols-1">
            {filtered.map(row => (
              <li key={row.id}>
                <button type="button" disabled={running} className="dg-history" aria-pressed={row.id === (fresh?.id ?? active?.id)}
                  onClick={() => { setSelected(row.id); setFresh(undefined); setError(""); }}>
                  <strong>{merchant.name} · {row.question_text}</strong>
                  <span>{row.status} · {row.method} · {row.engine_version}</span>
                  <span>创建 {jobTime(row.created_at)} · {row.latency_ms ?? "—"} ms</span>
                  <span>完成 {jobTime(row.finished_at)}</span>
                  <span>{row.job_id ? "商家分析" : "单问"}{row.trial || row.research_trial || !row.job_id ? " · 研究试验" : ""} · {platforms(row)} · 有效样本 {String(row.diagnosis?.exposure?.valid_n ?? "—")}</span>
                  <span>{row.merchant_headline || row.verdict || row.judge?.label}</span>
                </button>
              </li>
            ))}
          </ul>
        </aside>
        <div className="min-w-0 space-y-5 xl:col-start-1 xl:row-start-1">
          {!running && (fresh ? <Run key={fresh.id} run={fresh} /> : active ? <StoredRun key={active.id} record={active} />
            : !history.loading && !history.error && <p>选择题库问题或自由输入，运行后查看结果。</p>)}
          <Calculations merchantId={merchant.id} />
        </div>
      </div>
    </div>
  );
}

function StoredRun({ record }: { record: DegeoRun }) {
  const detail = useResource(useCallback(async () => {
    const row = await getDegeoRun(record.id);
    if (row.id !== record.id || row.merchant_id !== record.merchant_id) throw new Error("返回的运行记录不匹配。");
    return row;
  }, [record.id, record.merchant_id]));
  return <>
    {detail.error && <Alert retry={detail.retry}>详情读取失败，以下为列表快照。{detail.error}</Alert>}
    {detail.loading ? <p role="status">读取运行详情…</p> : <Run run={detail.data ?? record} historic />}
  </>;
}

function Run({ run, historic }: { run: DegeoRun; historic?: boolean }) {
  const [evidenceId, setEvidenceId] = useState("");
  const evidence = run.evidence?.find(row => row.id === evidenceId);
  const dual = run.dual_evidence;
  const judge = run.judge;
  const exposure = run.diagnosis?.exposure;
  const params = {
    method: run.method, engine_version: run.engine_version, parameters: run.parameters, intent: run.intent,
    dual_evidence: dual, judge, features: run.features, snapshot: run.snapshot,
  };
  function refs(ids?: string[]) {
    return ids?.map(id => run.evidence?.some(row => row.id === id)
      ? <button key={id} type="button" className="dg-link mr-2" onClick={() => setEvidenceId(id)}>{id}</button>
      : <span key={id} className="mr-2">{id}（无原文）</span>);
  }
  return (
    <div className="space-y-5">
      <section className="jade-glass-report space-y-2 p-5">
        <p className="text-pine">{historic ? "历史快照" : "本次结果"} · {run.method} · {run.engine_version} · {run.status}{run.trial || run.research_trial || !run.job_id ? " · 研究试验" : ""}</p>
        {run.trial || run.research_trial || !run.job_id ? <p className="text-xs text-pine">研究试验，不计入正式监测表现，也不生成正式优化任务。</p> : null}
        <h2>{run.question_text}</h2>
        <p>{gapHeadline(judge?.label || "unknown", judge?.uncertainty?.crawl_bounded, run.verdict || judge?.verdict)} · {run.verdict || judge?.label}</p>
        <p>场景 {run.scene || run.intent?.scene || "—"} · P/Q {run.intent?.intent_p || "—"}/{run.intent?.intent_q || "—"} · {NEXT_LABEL[judge?.next_action] || judge?.next_action}</p>
        <p>证据充分性 {String(judge?.sufficient ?? "—")} · {judge?.uncertainty?.reason}</p>
        {run.gaps?.map((gap, i) => <p key={i}>{GAP_LABEL[gap.label] || gap.label} · {gap.slot} · {gap.kind} · {gap.description}</p>)}
        <p className="text-xs">检索 {run.retrieve_calls ?? "—"} 次 · {run.latency_ms ?? "—"} ms · 可见性快照 {run.snapshot?.visibility_before ?? "—"}，不推断提升。</p>
      </section>
      <section className="dg-panel space-y-3">
        <h2>双层分数与参数</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {(["site", "kb"] as const).map(layer => {
            const n = dual?.[`${layer}_n`];
            const doc = dual?.[`${layer}_doc`];
            return (
              <div key={layer} className="rounded-2xl bg-jade/60 p-4">
                <h3>{layerName(layer)} · {formatScore(dual?.[`match_${layer}_score`], !dual?.no_supply && n !== 0)}</h3>
                <p>供给 {n ?? "—"} · τ={dual?.[`tau_${layer}`] ?? "—"} · covered={String(dual?.[`${layer}_covered`] ?? "—")} · fact={String(dual?.[`fact_${layer}`] ?? "—")}</p>
                <p>{doc?.kind} {doc?.excerpt || "无摘录"}</p>
              </div>
            );
          })}
        </div>
        <p>融合分 {formatScore(dual?.match_fused_score, !dual?.no_supply)} {dual?.embed_skipped && "· 已跳过 BGE 向量"}</p>
        <JsonDetails title="实验参数、特征与分数明细" value={params} />
        <JsonDetails title="完整 run JSON" value={run} />
      </section>
      <section className="dg-panel space-y-3">
        <h2>工具轨迹与原始证据</h2>
        {run.traces?.map((trace, i) => (
          <div key={i}>
            <p>{trace.step} · {trace.tool} · {trace.ms} ms　{refs(trace.evidence_ids)}</p>
            {trace.error && <Alert>{trace.error}</Alert>}
            <JsonDetails title="调用参数与输出字段" value={trace} />
          </div>
        ))}
        <p>全部证据：{refs(run.evidence?.map(row => row.id))}</p>
      </section>
      <section className="dg-panel space-y-3">
        <h2>技术诊断与监测输入</h2>
        <p>{run.diagnosis?.disclaimer} 规则 {run.diagnosis?.rule_version} · 基线 {run.diagnosis?.agentgeo_baseline?.stage || "—"}（非复现）</p>
        <p>{String(exposure?.merchant_observation || exposure?.observation || "—")} · 有效样本 {String(exposure?.valid_n ?? "—")} · 未配置 {String(exposure?.unconfigured_n ?? "—")}</p>
        <ul>{run.diagnosis?.checks?.map(check => <li key={check.id}>{check.title} · {check.status} · {check.score ?? "—"}/{check.max_score ?? "—"}</li>)}</ul>
        <JsonDetails title="诊断数据" value={run.diagnosis} />
      </section>
      <section className="dg-panel space-y-3">
        <h2>单问动作与优先级</h2>
        {run.actions?.map((item, i) => (
          <article key={i} className="border-t border-line pt-3">
            <p>{item.abc} · {ACTION_LABEL[item.type] || item.type} · {item.stream} · 优先级 {item.priority ?? "—"} · S={item.score ?? "—"}</p>
            <p>{item.claim} {item.human_only && "需人工发布"} {refs(item.evidence_ids)}</p>
            {item.auto_publish && <Alert>异常：禁止自动改站。</Alert>}
            <JsonDetails title="原始分数、公式与计算过程" value={{ scores: item.scores, score_breakdown: item.score_breakdown, priority: item.priority, score: item.score }} />
          </article>
        ))}
      </section>
      {run.job_id && <Calculations merchantId={run.merchant_id} jobId={run.job_id} />}
      <Drawer open={!!evidence} title={evidence?.id || "证据"} kicker={layerName(evidence?.layer || "")} onClose={() => setEvidenceId("")}>
        {evidence && <><p>{evidence.table} · {evidence.field} · 行 {evidence.row_id}</p><p>{evidence.excerpt || "无摘录"}</p><p>匹配分 {evidence.score ?? "—"}</p></>}
      </Drawer>
    </div>
  );
}

function Calculations({ merchantId, jobId }: { merchantId: string; jobId?: string }) {
  const tasks = useResource(useCallback(async (): Promise<DegeoTask[]> => {
    if (!jobId) return (await listDegeoTasks(merchantId)).filter(row => row.merchant_id === merchantId);
    const job = await getDegeoJob(jobId);
    if (job.id !== jobId || job.merchant_id !== merchantId) throw new Error("关联的商家报告不匹配。");
    return snapshotTasks(job.report).filter(row => !row.merchant_id || row.merchant_id === merchantId);
  }, [merchantId, jobId]));
  return (
    <section className="dg-panel space-y-3">
      <h2>{jobId ? "所属历史报告的任务计算" : "商家当前合并任务计算"}</h2>
      <p>{jobId ? `job_id: ${jobId}` : "当前任务可能关联多次分析，不代表上方单问当时的结果。"}</p>
      {tasks.error && <Alert retry={tasks.retry}>{tasks.error}</Alert>}
      {tasks.loading ? <p role="status">正在加载任务…</p> : !tasks.error && !tasks.data?.length && <p>未记录合并任务。</p>}
      {tasks.data?.map((task, i) => (
        <JsonDetails key={task.id || i} title={`${task.title} · 合并优先级 ${task.priority ?? "—"} · 公式与逐问贡献`}
          value={{ priority: task.priority, priority_detail: task.priority_detail, contributions: task.contributions,
            rationale: task.rationale, id: task.id, job_id: task.job_id, run_id: task.run_id, evidence_refs: task.evidence_refs ?? task.evidence, extra: task.extra }} />
      ))}
    </section>
  );
}
