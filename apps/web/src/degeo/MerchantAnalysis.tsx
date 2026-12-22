import { useCallback, useEffect, useState } from "react";
import { cancelDegeoJob, getDegeoJob, listDegeoJobs, startDegeoJob, type DegeoJob } from "../api/degeo";
import type { Merchant } from "../api/merchants";
import { listBatches } from "../api/monitoring";
import { isRunning, jobRange, jobStatus, jobTime, plain, platformList, scopeOf } from "./copy";
import { EvidencePreview } from "./EvidencePreview";
import { Pipeline, Report } from "./Report";
import { Alert } from "./ui";
import { errorText, useResource } from "./useResource";

export function MerchantAnalysis({ merchant }: { merchant: Merchant }) {
  const loadJobs = useCallback(async () => (await listDegeoJobs(merchant.id)).filter(job => job.merchant_id === merchant.id), [merchant.id]);
  const loadBatches = useCallback(async () => (await listBatches(merchant.id)).filter(row => row.merchant_id === merchant.id), [merchant.id]);
  const history = useResource(loadJobs);
  const batches = useResource(loadBatches);
  const [batchId, setBatchId] = useState("");
  const [selected, setSelected] = useState("");
  const [finished, setFinished] = useState<DegeoJob>();
  const [handoff, setHandoff] = useState<{ question: string; merchantId: string; seq: number }>();
  const currentHandoff = handoff?.merchantId === merchant.id ? handoff : undefined;
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const jobs = history.data ?? [];
  const active = jobs.filter(isRunning);
  const job = jobs.find(row => row.id === selected) ?? active[0] ?? jobs[0];
  const blocked = submitting || history.loading || !!history.error || active.length > 0;
  const { setData } = history;
  const refreshJob = useCallback((fresh: DegeoJob) => {
    if (!isRunning(fresh)) setFinished(fresh);
    setData(list => list?.map(row => {
      if (row.id !== fresh.id || !isRunning(row) || fresh.merchant_id !== row.merchant_id) return row;
      if (row.status === "cancelling" && isRunning(fresh) && fresh.status !== "cancelling") return row;
      return fresh;
    }));
  }, [setData]);

  function checkQuestion(question: string) {
    setHandoff(previous => ({ question, merchantId: merchant.id, seq: (previous?.seq ?? 0) + 1 }));
  }

  async function start(batch: string | null) {
    if (blocked) return;
    setSubmitting(true);
    setFinished(undefined);
    setError("");
    try {
      const created = await startDegeoJob({ merchant_id: merchant.id, batch_id: batch || undefined, wait: false });
      if (!created.id || created.merchant_id !== merchant.id) throw new Error("商家信息不一致。");
      setData(rows => [created, ...(rows ?? []).filter(row => row.id !== created.id)]);
      setSelected(created.id);
    } catch (err) {
      setError(`未能确认分析是否启动。${errorText(err)} 请核对刷新后的分析记录。`);
      history.retry();
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <label className="dg-field">新分析的数据范围
          <select value={batchId} disabled={blocked || batches.loading} onChange={event => setBatchId(event.target.value)}>
            <option value="">全部已存监测</option>
            {batches.data?.map(row => (
              <option key={row.id} value={row.id}>
                {row.label || jobTime(row.created_at)} · {row.status === "completed" && (row.fail ?? 0) > 0 ? "部分成功" : plain(row.status_label || row.status)} · {row.done}/{row.total}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="dg-primary" disabled={blocked} onClick={() => start(batchId)}>
          {submitting ? "正在提交…" : active.length ? "分析进行中" : jobs.length ? "开始新分析" : "开始优化分析"}
        </button>
      </div>
      {error && <Alert>{error}</Alert>}
      {batches.error && <Alert retry={batches.retry}>监测批次加载失败。{batches.error}</Alert>}
      {history.error && <Alert retry={history.retry}>无法确认当前运行状态，已暂停新建分析。{history.error}</Alert>}
      {history.loading && <p role="status">正在恢复分析记录…</p>}
      {active.map(row => (
        <Progress key={row.id} job={row} update={refreshJob} />
      ))}
      {finished && finished.id !== job?.id && (
        <p role="status">
          后台分析：{jobRange(finished)} · {jobStatus(finished)}。
          <button type="button" className="dg-link" onClick={() => setSelected(finished.id)}>查看结果</button>
        </p>
      )}
      <EvidencePreview key={`${merchant.id}:${currentHandoff?.seq ?? 0}`} merchant={merchant} handoff={currentHandoff} />
      {!job && !history.loading && !history.error && (
        <div className="dg-panel space-y-2">
          <h2>还没有分析报告</h2>
          {!batches.loading && !batches.error && !batches.data?.length && <p>尚无监测批次，无法评估 AI 推荐表现。</p>}
          <p>准备好监测问题、官网采集和知识资料后，选择数据范围，点击“开始优化分析”。缺少的证据将标记为待核查。</p>
        </div>
      )}
      {job && (
        <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_17rem]">
          <History jobs={jobs} selected={job.id} onSelect={setSelected} name={merchant.name} />
          <div key={job.id} className="min-w-0 space-y-4 xl:col-start-1 xl:row-start-1">
            {!isRunning(job) && (
              <div className="flex flex-wrap items-center justify-between gap-2" role="status">
                <span className="font-medium">{jobStatus(job)} · {jobRange(job)}</span>
                <button type="button" className="dg-link" disabled={blocked} onClick={() => start(job.batch_id)}>
                  {job.status === "failed" || job.failed > 0 ? "按原范围重试（生成新报告）" : "按原范围重新分析"}
                </button>
              </div>
            )}
            {job.error_message ? <Alert>{plain(job.error_message)}</Alert>
              : job.failed > 0 ? <Alert>{job.failed} 个场景执行失败，结果不能代表全部场景。</Alert>
              : job.status === "failed" && <Alert>分析执行失败，未记录具体原因。请核实数据后重试。</Alert>}
            {job.status === "cancelled" && <p>本次分析已取消，未生成完整报告。</p>}
            {!isRunning(job) && (job.report?.sections || job.report?.merchant_view) ? (
              <Report merchant={merchant} job={job} onCheckQuestion={checkQuestion} />
            ) : job.status === "completed" && <Alert>报告内容未保存，无法展示当时的结论。</Alert>}
            <Pipeline job={job} />
          </div>
        </div>
      )}
    </div>
  );
}

function Progress({ job, update }: { job: DegeoJob; update: (job: DegeoJob) => void }) {
  const [cancelling, setCancelling] = useState(false);
  const [error, setError] = useState("");
  const [pollError, setPollError] = useState("");
  const { id, merchant_id } = job;
  useEffect(() => {
    let current = true;
    let timer: number;
    async function poll() {
      try {
        const row = await getDegeoJob(id);
        if (!current) return;
        if (row.merchant_id !== merchant_id || row.id !== id) throw new Error("报告信息不匹配。");
        setPollError("");
        update(row);
        if (isRunning(row)) timer = window.setTimeout(poll, 1200);
      } catch (err) {
        if (!current) return;
        setPollError(`进度刷新失败，将自动重试。${errorText(err)}`);
        timer = window.setTimeout(poll, 5000);
      }
    }
    timer = window.setTimeout(poll, 1000);
    return () => { current = false; window.clearTimeout(timer); };
  }, [id, merchant_id, update]);

  async function cancel() {
    setCancelling(true);
    setError("");
    try {
      const row = await cancelDegeoJob(id);
      if (row.id !== id || row.merchant_id !== merchant_id) throw new Error("报告信息不匹配。");
      update(row);
    } catch (err) {
      setError(`取消请求失败。${errorText(err)}`);
    } finally {
      setCancelling(false);
    }
  }
  return (
    <section className="dg-panel">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p role="status">{jobRange(job)} · {jobStatus(job)} · {plain(job.current_step)} {job.total > 0 && `（${job.done}/${job.total}）`}</p>
        <button type="button" className="dg-link" disabled={cancelling || job.status === "cancelling"} onClick={cancel}>取消分析</button>
      </div>
      <progress className="mt-3 h-2 w-full accent-pine" aria-label="分析进度" max={job.total || 1} value={job.total ? job.done : undefined} />
      {error && <Alert>{error}</Alert>}
      {pollError && <Alert>{pollError}</Alert>}
    </section>
  );
}

function History({ jobs, selected, name, onSelect }: {
  jobs: DegeoJob[]; selected: string; name: string; onSelect: (id: string) => void;
}) {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [expanded, setExpanded] = useState(false);
  const filtered = jobs.filter(job => {
    const scope = scopeOf(job.report);
    const text = [job.merchant_name || name, jobRange(job), jobTime(job.created_at), jobTime(job.finished_at), platformList(scope), job.engine_version].join(" ");
    return (!status || status === jobStatus(job)) && text.toLowerCase().includes(search.trim().toLowerCase());
  });
  return (
    <aside className="min-w-0 xl:col-start-2">
      <button type="button" className="dg-link xl:hidden" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
        {expanded ? "收起分析记录" : `查看分析记录（${jobs.length}）`}
      </button>
      <div className={`dg-panel space-y-3 ${expanded ? "mt-2" : "hidden"} xl:mt-0 xl:block`}>
      <h2>分析记录</h2>
      <p className="text-xs">最近 {jobs.length} 条 · 点击仅查看，不重新运行</p>
      <div className="flex flex-wrap gap-2">
        <input type="search" className="min-w-0 grow" aria-label="搜索分析记录" placeholder="日期、平台、范围或版本" value={search} onChange={event => setSearch(event.target.value)} />
        <select aria-label="按分析状态筛选" value={status} onChange={event => setStatus(event.target.value)}>
          <option value="">全部状态</option>
          {[...new Set([...jobs.map(jobStatus), status].filter(Boolean))].map(value => <option key={value}>{value}</option>)}
        </select>
      </div>
      {!filtered.length && <p role="status">没有匹配的分析记录。</p>}
      <ul className="grid max-h-48 gap-2 overflow-auto sm:grid-cols-2 xl:max-h-[65vh] xl:grid-cols-1">
        {filtered.map(job => {
          const scope = scopeOf(job.report);
          return (
            <li key={job.id}>
              <button type="button" className="dg-history" aria-pressed={job.id === selected} onClick={() => { onSelect(job.id); setExpanded(false); }}>
                <strong>{job.merchant_name || name} · 智能分析 · {jobStatus(job)}</strong>
                <span>创建 {jobTime(job.created_at)}</span>
                <span>完成 {isRunning(job) ? "尚未完成" : jobTime(job.finished_at)}</span>
                <span>{jobRange(job)} · {platformList(scope)}</span>
                <span>有效样本 {scope.valid_n ?? "—"} · 任务 {isRunning(job) ? "—" : job.task_count ?? "—"}</span>
                <span>算法 {job.engine_version || "未记录"}</span>
              </button>
            </li>
          );
        })}
      </ul>
      </div>
    </aside>
  );
}
