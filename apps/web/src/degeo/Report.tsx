import type { DegeoJob, DegeoMetrics, DegeoReport, MonitorScope, ReportIssue } from "../api/degeo";
import type { Merchant } from "../api/merchants";
import { formatScore, issueSources, jobRange, jobTime, plain, platformList, rate, scopeOf } from "./copy";
import { TaskBoard } from "./TaskBoard";
import { SourceLink, Sources } from "./ui";

function slices(scope: MonitorScope) {
  const platforms = Object.entries(scope.platforms?.by_platform ?? {}).map(([label, data]) => ({ label, ...data }));
  const segments = scope.segments ?? [];
  if (!segments.length && scope.platforms?.offline) return [...platforms, { label: "非联网对照", ...scope.platforms.offline }];
  return [...platforms, ...segments];
}

function MetricsRow({ label, data }: { label: string; data: DegeoMetrics }) {
  return (
    <tr>
      <th scope="row">{plain(label)}</th>
      <td>{data.valid_n ?? "—"}</td>
      <td>{rate(data.mention_rate, data.valid_n)}</td>
      <td>{rate(data.recommend_rate, data.valid_n)}</td>
      <td>{rate(data.official_cite_rate, data.valid_n)}</td>
    </tr>
  );
}

function Performance({ report }: { report: DegeoReport }) {
  const scope = scopeOf(report);
  const sections = report.sections;
  const quality = sections?.geo_overview?.quality;
  const coverage = sections?.site_coverage;
  const n = scope.valid_n;
  const groups = slices(scope);
  const values = [
    ["有效样本", n ?? "—"],
    ["品牌提及率", rate(scope.mention_rate, n)],
    ["推荐率", rate(scope.recommend_rate, n)],
    ["官网引用率", rate(scope.official_cite_rate, n)],
    ["可见性分", n && n > 0 ? scope.visibility_score ?? "—" : "—"],
  ];
  return (
    <section className="dg-panel space-y-4">
      <h2>品牌 GEO 表现</h2>
      <p>联网平台有效回答 · 平台范围：{platformList(scope)}</p>
      {n === 0 ? <p className="dg-caution">没有有效联网样本，无法判断品牌是否被推荐。</p>
        : n == null && <p className="dg-caution">报告未记录有效样本数量，暂不展示比率。</p>}
      {scope.unconfigured_n != null && scope.unconfigured_n > 0 && <p className="dg-caution">{scope.unconfigured_n} 条记录尚未配置，不能视为未推荐。</p>}
      {scope.unlinked_n != null && scope.unlinked_n > 0 && <p className="dg-caution">题目未关联 {scope.unlinked_n} 条：未确认题目编号，即使问句相同也不计入逐题判断。</p>}
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-5">
        {values.map(([label, value]) => (
          <div className="rounded-2xl bg-jade/60 px-4 py-3" key={label}>
            <dt className="text-xs text-pine">{label}</dt>
            <dd className="mt-1 text-2xl font-medium tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
      {groups.length > 0 && (
        <div className="overflow-x-auto" tabIndex={0}>
          <table className="w-full whitespace-nowrap text-right tabular-nums">
            <caption className="pb-2 text-left text-xs text-pine">按平台、问题与非联网对照分列，各组单独统计，不相加。— 表示没有可用指标。</caption>
            <thead><tr><th scope="col">样本分组</th><th scope="col">有效样本</th><th scope="col">提及率</th><th scope="col">推荐率</th><th scope="col">官网引用率</th></tr></thead>
            <tbody>{groups.map((data, i) => <MetricsRow key={i} data={data} label={data.label} />)}</tbody>
          </table>
        </div>
      )}
      <div className="border-t border-line pt-3">
        <p className="font-semibold">网站技术诊断 · {formatScore(quality?.score, quality?.available === true)}</p>
        <p className="text-xs leading-6">{coverage?.status && `官网采集：${plain(coverage.status)}。`}{plain(quality?.note || coverage?.note)} 技术诊断分与 AI 推荐率分开计算。</p>
      </div>
      <details className="dg-disclosure">
        <summary>样本口径与监测回答摘录</summary>
        <p>场景 {scope.question_n ?? "—"} · 联网平台成功 {scope.web_capable_succeeded_n ?? "—"} · 请求搜索 {scope.search_requested_n ?? "—"} · 实际执行搜索 {scope.search_executed_n ?? "—"} · 非联网成功 {scope.offline_succeeded_n ?? "—"}</p>
        <p>未配置 {scope.unconfigured_n ?? "—"} · 题目未关联 {scope.unlinked_n ?? "—"}</p>
        <p>{plain(scope.note)}</p>
        {scope.platforms?.excerpts?.map((row, i) => (
          <div className="mt-3 border-t border-line pt-2" key={row.id || i}>
            <p>{plain(row.platform)} · {row.stub ? "非真实回答，不计入有效样本" : plain(row.status)}</p>
            <blockquote className="whitespace-pre-wrap">{row.answer_excerpt || "未保存回答摘录"}</blockquote>
            {row.cited_urls?.map((url, index) => <p key={index}><SourceLink text={url} /></p>)}
          </div>
        ))}
      </details>
    </section>
  );
}

function yesNo(value: boolean | null | undefined) {
  return value == null ? "未判定" : value ? "是" : "否";
}

type CheckQuestion = (question: string) => void;

function Issue({ issue, full = false, onCheck }: { issue: ReportIssue; full?: boolean; onCheck?: CheckQuestion }) {
  const sources = issueSources(issue);
  const raw = typeof issue.question === "string" ? issue.question : "";
  const question = raw.trim();
  return (
    <li className="border-t border-line py-3 first:border-0">
      <h3 className="font-medium">{plain(issue.scene) || "其他需求"} · {plain(issue.headline || issue.verdict || issue.label) || "待核查"}</h3>
      <p className="text-pine">{issue.question}</p>
      {onCheck && [...question].length >= 2 && [...raw].length <= 300 && (
        <div className="my-2 flex flex-wrap items-center gap-x-3 gap-y-1">
          <button type="button" className="dg-link" onClick={() => onCheck(question)}>带着问题核对</button>
          <span className="text-xs leading-5 text-pine">只带入问题，重置单题核对的草稿和对照。不会提交或修改记录。</span>
        </div>
      )}
      {issue.reason && <p>{plain(issue.reason)}</p>}
      {(issue.related != null || issue.supports_fact != null || issue.sufficient != null) && (
        <p className="mt-1 text-xs leading-6">主题相关：{yesNo(issue.related)} · 支持事实：{yesNo(issue.supports_fact)} · 足以回答：{yesNo(issue.sufficient)}</p>
      )}
      {full ? <Sources sources={sources} /> : sources.length > 0 && (
        <details className="dg-disclosure">
          <summary>展开判断依据及排除原因</summary>
          <Sources sources={sources} />
        </details>
      )}
    </li>
  );
}

export function Pipeline({ job }: { job: DegeoJob }) {
  const steps = job.pipeline?.length ? job.pipeline : job.report?.pipeline;
  if (!steps?.length) return null;
  return (
    <details className="dg-panel dg-disclosure">
      <summary>分析执行日志</summary>
      <ol>
        {steps.map(step => (
          <li key={step.index} className="border-t border-line py-2">
            <span className="mr-2 text-pine">{step.index}. {plain(step.status)}</span>{plain(step.name)}
            {step.detail && <p className="text-xs leading-6">{plain(step.detail)}</p>}
          </li>
        ))}
      </ol>
    </details>
  );
}

export function Report({ job, merchant, onCheckQuestion }: {
  job: DegeoJob; merchant: Merchant; onCheckQuestion?: CheckQuestion;
}) {
  const { sections, merchant_view: view } = job.report;
  const overview = sections?.geo_overview;
  const snapshotId = overview?.merchant?.id;
  const onCheck = job.merchant_id === merchant.id && (snapshotId == null || snapshotId === merchant.id)
    ? onCheckQuestion : undefined;
  const gaps = sections?.knowledge_gaps ?? [];
  const issues = view?.major_issues ?? gaps.filter(row => row.verdict !== "covered");
  const unresolved = view?.unresolved ?? sections?.unresolved ?? [];
  const tech = sections?.site_tech;
  return (
    <div className="space-y-6">
      <section className="jade-glass-report space-y-3 p-5 sm:p-6">
        <p className="text-xs leading-6 text-pine">
          {view ? "历史报告" : "旧版历史报告"} · {overview?.merchant?.name || job.merchant_name || merchant.name} · {jobRange(job)} · 完成于 {jobTime(job.finished_at)}
        </p>
        <h2>主要结论</h2>
        {view?.conclusions?.length ? (
          <ul className="list-disc space-y-1 pl-5 marker:text-pine">
            {view.conclusions.map((line, index) => <li key={index}>{plain(line)}</li>)}
          </ul>
        ) : <p>{plain(overview?.headline) || "当时没有保存结论摘要，请查看下方原始记录。"}</p>}
        <p className="border-t border-line pt-3 text-xs leading-6">
          这是生成时的快照，不是实时分析。算法版本：{job.engine_version || "未记录"}。
          {job.stale_engine && ` 当前版本为 ${job.engine_current || "新版本"}，历史结论未重新计算。`}
        </p>
      </section>
      <Performance report={job.report} />
      <section className="dg-panel">
        <h2>主要问题与原因</h2>
        {issues.length ? <ul>{issues.map((issue, i) => <Issue key={i} issue={issue} onCheck={onCheck} />)}</ul> : <p>本报告未列出主要问题。</p>}
        {gaps.length > 0 && (
          <details className="dg-disclosure">
            <summary>全部场景的证据原文与排除原因（{gaps.length}）</summary>
            <ul>{gaps.map((gap, i) => <Issue key={i} issue={gap} onCheck={onCheck} full />)}</ul>
          </details>
        )}
      </section>
      <TaskBoard merchant={merchant} snapshot={job} />
      <section className="dg-panel">
        <h2>尚未确定的问题</h2>
        {unresolved.length ? <ul>{unresolved.map((item, i) => <Issue key={i} issue={item} onCheck={onCheck} />)}</ul> : <p>没有记录未决问题。</p>}
        <h2 className="mt-4">建议下一步</h2>
        <p>{plain(view?.next_step) || "先核实未决问题，再按任务中的实施方法与验收条件逐项检查。"}</p>
      </section>
      {tech && (
        <details className="dg-panel dg-disclosure">
          <summary>技术诊断明细</summary>
          <p>{plain(tech.note)} 规则版本：{tech.rule_version || "未记录"}</p>
          <ul>{tech.checks?.map(check => (
            <li className="border-t border-line py-2" key={check.id}>
              {check.title} · {plain(check.status)} · {check.score ?? "—"} / {check.max_score ?? "—"}
              {check.suggestion && <p>{plain(check.suggestion)}</p>}
            </li>
          ))}</ul>
        </details>
      )}
    </div>
  );
}
