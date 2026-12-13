import { useCallback, useState, type ReactNode } from "react";
import { listDegeoTasks, patchDegeoTask, type DegeoJob, type DegeoTask } from "../api/degeo";
import type { Merchant } from "../api/merchants";
import {
  ABC_LABEL, ACTION_LABEL, TASK_STATUS_LABEL, compareTasks, emptyFilters, jobTime, matchesTask, plain,
  questionsOf, scenesOf, snapshotTasks, withLiveStatus,
} from "./copy";
import { Alert, SourceLink, Sources } from "./ui";
import { errorText, useResource } from "./useResource";

type Props = { merchant: Merchant; snapshot?: DegeoJob };

export function TaskBoard({ merchant, snapshot }: Props) {
  const load = useCallback(async () => {
    const rows = await listDegeoTasks(merchant.id, snapshot?.id);
    return rows.filter(row => row.merchant_id === merchant.id);
  }, [merchant.id, snapshot?.id]);
  const live = useResource(load);
  const [filters, setFilters] = useState(emptyFilters);
  const [saving, setSaving] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const byId = new Map(snapshot && live.error ? [] : live.data?.map(row => [row.id, row]));
  const rows = snapshot
    ? snapshotTasks(snapshot.report).filter(row => !row.merchant_id || row.merchant_id === merchant.id)
      .map(row => withLiveStatus(row, byId.get(row.id)))
    : live.data ?? [];
  const tasks = rows.toSorted(compareTasks);
  const filtered = tasks.filter(item => matchesTask(item, filters));
  const scenes = [...new Set(tasks.flatMap(scenesOf))];
  const pending = tasks.filter(row => row.status === "pending" || row.status === "in_progress");

  async function update(item: DegeoTask, status: string) {
    if (saving || status === item.status) return;
    setSaving(item.id);
    setError("");
    setNotice("");
    try {
      const saved = await patchDegeoTask(item.id, status);
      if (saved.id !== item.id || saved.merchant_id !== merchant.id || saved.status !== status) {
        throw new Error("返回的任务或状态与本次请求不符，请刷新核对。");
      }
      live.setData(list => list?.map(row => row.id === saved.id ? saved : row));
      setNotice(`「${plain(item.title)}」已更新为“${TASK_STATUS_LABEL[status]}”。`);
    } catch (err) {
      setError(`未能确认状态更新。${errorText(err)}`);
    } finally {
      setSaving("");
    }
  }

  function select(label: string, key: keyof typeof emptyFilters, options: Record<string, string>) {
    return (
      <label className="dg-field">{label}
        <select value={filters[key]} onChange={event => setFilters({ ...filters, [key]: event.target.value })}>
          <option value="">全部{label}</option>
          {Object.entries(options).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      </label>
    );
  }

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2>{snapshot ? "优先任务与实施方案" : `${merchant.name} · 任务清单`}</h2>
        <button type="button" className="dg-link" disabled={live.loading || !!saving} onClick={() => { setError(""); setNotice(""); live.retry(); }}>
          {live.loading ? "正在同步…" : snapshot ? "刷新处理状态" : "刷新任务"}
        </button>
      </div>
      {live.error && <Alert retry={live.retry}>{snapshot ? "实时状态读取失败，以下仅为快照。" : "任务读取失败。"}{live.error}</Alert>}
      {error && <Alert>{error}</Alert>}
      <div role="status" className="text-pine empty:hidden">{saving ? "正在保存任务状态…" : notice}</div>
      {!tasks.length ? (
        snapshot ? <p>当时未保存可执行任务。请结合未决问题补充资料。</p>
          : !live.loading && !live.error && <p className="dg-panel">还没有优化任务。请先在智能优化分析中生成报告。</p>
      ) : (
        <>
          <div className="rounded-2xl bg-jade/80 p-4">
            <p className="font-semibold">{tasks.length} 项任务 · {pending.length} 项待处理或处理中</p>
            {pending[0] && <p>建议先处理：{plain(pending[0].title)}。{plain(pending[0].priority_reason)}</p>}
            <p className="mt-1 text-xs leading-6">已处理只记录工作进度，不代表 GEO 效果已提升。{snapshot && "仅处理状态与任务清单同步，判断和建议保留报告原貌。"}</p>
          </div>
          <div className="flex flex-wrap items-end gap-3">
            {select("任务类型", "type", ABC_LABEL)}
            {select("优先级", "priority", { 高: "高", 中: "中", 低: "低", 未分级: "未分级" })}
            {select("状态", "status", TASK_STATUS_LABEL)}
            {select("关联场景", "scene", Object.fromEntries(scenes.map(scene => [scene, plain(scene)])))}
            <label className="dg-field grow">搜索
              <input type="search" placeholder="标题、说明或问句" value={filters.search} onChange={event => setFilters({ ...filters, search: event.target.value })} />
            </label>
            <button type="button" className="dg-link py-2" onClick={() => setFilters(emptyFilters)}>重置筛选</button>
          </div>
          <p className="text-xs text-pine" role="status">{filtered.length ? `显示 ${filtered.length} / ${tasks.length} 项，按优先级排序` : "没有符合筛选条件的任务。"}</p>
          <ul className="space-y-4">
            {filtered.map((item, index) => (
              <TaskCard key={item.id || index} item={item} saving={saving === item.id} disabled={!!saving || live.loading || !!live.error}
                editable={!!item.id && byId.has(item.id)} onChange={status => update(item, status)} />
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd>{children || "未记录"}</dd></div>;
}

function TaskCard({ item, editable, disabled, saving, onChange }: {
  item: DegeoTask; editable: boolean; disabled: boolean; saving: boolean; onChange: (status: string) => void;
}) {
  const site = item.abc === "A" ? item.site_change : null;
  const questions = questionsOf(item);
  const scenes = scenesOf(item);
  const platforms = item.unconfigured_platforms ?? item.extra?.unconfigured_platforms ?? [];
  const title = plain(item.title || ACTION_LABEL[item.action_type]) || "待核查事项";
  const type = item.abc === "A" && item.group ? plain(item.group) : ABC_LABEL[item.abc];
  const refs = [...new Set([...(item.evidence_refs ?? []), ...(item.evidence ?? [])])];
  return (
    <li className="dg-panel space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1 basis-52">
          <div className="flex flex-wrap items-center gap-2 text-xs text-pine">
            <span className="dg-tag" data-level={item.priority_label}>{item.priority_label ? `${item.priority_label}优先级` : "未分级"}</span>
            <span>{item.abc} 类 · {type}</span>
            {scenes.length > 0 && <span>{scenes.map(plain).join("、")}</span>}
          </div>
          <h3 className="mt-2 text-base font-semibold">{title}</h3>
        </div>
        {editable ? (
          <label className="dg-field">{saving ? "正在保存…" : "处理状态"}
            <select aria-label={`${title}的处理状态`} disabled={disabled} value={item.status} onChange={event => onChange(event.target.value)}>
              {Object.entries(TASK_STATUS_LABEL).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
            </select>
          </label>
        ) : <span className="text-xs text-pine">快照状态：{TASK_STATUS_LABEL[item.status] || "未记录"}</span>}
      </div>
      {item.description && item.description !== item.title && <p>{plain(item.description)}</p>}
      <p className="text-pine">排序依据：{plain(item.priority_reason) || "原记录未提供分级原因"}</p>
      {item.abc === "B" && <p className="dg-caution">这是内部知识采集、入库或检索修复，不代表外部 AI 推荐率提升。</p>}
      {item.abc === "C" && <p className="dg-caution">请先调查或补充监测，不可直接据此改写官网。</p>}
      {!!platforms.length && <p className="dg-caution">尚未配置：{platforms.map(plain).join("、")}，不计为未推荐。</p>}
      <dl className="dg-rows">
        <Row label="消费者需求">{questions[0] || "未记录"}{questions.length > 1 && `（共 ${questions.length} 个问题，详见证据）`}</Row>
        <Row label="监测结果">{plain(item.monitor_note) || "暂无可核对的监测结果"}</Row>
        <Row label="实施对象">{plain(item.target) || type}</Row>
        {item.abc === "A" && <Row label="目标网页"><SourceLink text={site ? site.target_url : item.target_url} /></Row>}
        <Row label="实施方法">{plain(item.content_instructions || item.suggested_fix || site?.suggested_content) || "需人工确认"}</Row>
        <Row label="预期目标">{plain(item.objective || site?.objective)}</Row>
        <Row label="验收条件">{plain(item.acceptance_criteria || site?.acceptance_criteria)}</Row>
      </dl>
      {site && (
        <div className="rounded-2xl bg-jade/60 p-4">
          <p className="font-medium">官网修改建议 · {plain(site.review_status) || "审核状态未记录"}</p>
          <dl className="dg-rows mt-2">
            <Row label="页面区域">{plain(site.target_region) || "待定位"}</Row>
            <Row label="修改类型">{plain(site.change_type)}</Row>
            <Row label="建议内容">{plain(site.suggested_content)}</Row>
            <Row label="原始事实">{site.original_facts?.join("；") || "待核实"}</Row>
            <Row label="证据来源">{site.evidence_sources?.length ? site.evidence_sources.map((text, i) => <p key={i}><SourceLink text={text} /></p>) : "待补充"}</Row>
            <Row label="实施条件">{plain(site.implementation_conditions)}</Row>
            {site.objective && item.objective && site.objective !== item.objective && <Row label="修改目的">{plain(site.objective)}</Row>}
            {site.acceptance_criteria && item.acceptance_criteria && site.acceptance_criteria !== item.acceptance_criteria && <Row label="修改验收">{plain(site.acceptance_criteria)}</Row>}
          </dl>
        </div>
      )}
      <details className="dg-disclosure">
        <summary>查看关联问题、判断依据与排除原文</summary>
        <div className="mt-3 space-y-3">
          {questions.length > 0 && <p>全部问题：{questions.join("；")}</p>}
          {(item.contributions ?? []).map((part, index) => (
            <article className="space-y-2 border-t border-line pt-3" key={index}>
              <h4 className="font-semibold">{plain(part.scene)} · {part.question}</h4>
              {part.monitor_note && <p>监测：{plain(part.monitor_note)}</p>}
              {part.description && <p>{plain(part.description)}</p>}
              {part.reason && <p>判断依据：{plain(part.reason)}</p>}
              <Sources sources={part.sources ?? []} />
              {!!part.evidence_refs?.length && <p className="text-xs text-muted">证据编号：{part.evidence_refs.join("、")}</p>}
            </article>
          ))}
          {!item.contributions?.length && <p>该记录未保存逐问证据，请对照原报告的证据明细。</p>}
          {refs.length > 0 && <p className="text-xs text-muted">关联证据：{refs.join("、")}</p>}
          <p className="text-xs text-muted">创建 {jobTime(item.created_at)} · 最近更新 {jobTime(item.updated_at)} · 完成 {jobTime(item.finished_at)}</p>
        </div>
      </details>
    </li>
  );
}
