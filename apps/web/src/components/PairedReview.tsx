import { useEffect, useState } from "react";
import {
  comparePeriods, groups, listPeriods, metrics, reasons,
  type Batch, type Comparison, type Counts, type Fraction, type Group, type Metric, type Paired, type Period,
  type SourceCounts,
} from "../api/paired";

const card = "jade-glass-report min-w-0 space-y-4 p-4 sm:p-6";
const btn = "rounded-full border border-line bg-white px-4 py-2 text-sm text-pine hover:bg-jade disabled:opacity-50 aria-pressed:bg-ink aria-pressed:text-white";
const primary = "rounded-full bg-ink px-5 py-2 text-sm text-white disabled:opacity-50";
const selector = "min-w-0 max-w-full rounded-xl border border-line bg-white px-3 py-2";
const periods: Period[] = ["before", "after"];
const names = { before: "前期", after: "后期" };
const date = (text: string) => new Date(text).toLocaleString("zh-CN", { hour12: false });
const percent = (n: number | null) => n === null ? "—" : (n * 100).toFixed(1) + "%";
const points = (n: number | null) => n === null ? "不可比" : (n >= 0.0005 ? "+" : "") + (Math.abs(n) < .0005 ? 0 : n * 100).toFixed(1);
const rate = (f: Fraction) => percent(f.rate) + "（" + f.n + "/" + f.d + "）";
const failure = (e: unknown) => e instanceof Error ? e.message : "读取监测时发生错误。";

function download(entry: Paired) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([entry.file], { type: "application/json" }));
  link.download = (entry.data.origin === "practice" ? "虚构练习" : "两期监测") + "-" + entry.sha256.slice(0, 10) + ".json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1500);
}

export function PairedReview({ merchant }: { merchant: string }) {
  const [batches, setBatches] = useState<Batch[]>();
  const [choices, setChoices] = useState<Record<string, Period | "">>({});
  const [report, setReport] = useState<Paired>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const [expanded, setExpanded] = useState(true);
  useEffect(() => {
    if (!merchant) return;
    let alive = true;
    listPeriods(merchant).then((rows) => {
      if (alive) setBatches(rows);
    }).catch((err) => { if (alive) setError(failure(err)); });
    return () => { alive = false; };
  }, [merchant, reload]);

  function reset() {
    setChoices({});
    setBatches(undefined);
    setReport(undefined);
    setError("");
    setExpanded(true);
    setReload((value) => value + 1);
  }
  function select(map: typeof choices) {
    setChoices(map);
    setReport(undefined);
    setError("");
  }
  const available = (batches ?? []).filter((row) => !row.reason);
  const ids = (period: Period) => available.filter((row) => choices[row.id] === period).map((row) => row.id);
  const before = ids("before"), after = ids("after");

  async function compute(reference: string[]) {
    setBusy(true);
    setError("");
    try {
      const result = await comparePeriods(merchant, before, after, reference);
      setReport(result);
      setExpanded(false);
    } catch (err) {
      setError(failure(err));
      setReport(undefined);
      setExpanded(true);
    } finally {
      setBusy(false);
    }
  }

  if (!merchant) return <p>请先选择一家商家。不同商家的回答不能直接配对。</p>;
  return <div className="min-w-0 space-y-5 text-sm leading-6 [overflow-wrap:anywhere]">
    <section className={card}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-medium">选择批次　<span className="text-sm text-muted">前期 {before.length} 批 · 后期 {after.length} 批</span></h2>
        <div className="flex flex-wrap gap-2">
          {report && <button type="button" className={btn} disabled={busy} aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}>{expanded ? "收起批次" : "调整批次"}</button>}
          <button type="button" className={btn} disabled={busy} onClick={reset}>刷新并重选</button>
        </div>
      </header>
      {!batches && !error && <p role="status">正在读取批次…</p>}
      {error && <p role="alert" className="text-[#914522]">{error}</p>}
      {batches && available.length < 2 && <p>还没有两批可用记录。请保留相同的商家、题库快照、模型、联网设置和每题重复次数，每期至少选择一个已结束批次。</p>}
      {batches && batches.length > 0 && expanded && <>
        <p className="text-muted">前期全部结束后，后期才能开始。支持保留了联网执行记录的通义、豆包官方 API 批次，可含离线对照。建议先写下观察时段和参照题，避免根据结果挑选批次。</p>
        {available.length === 4 && available.every((b) => b.platforms.every((p) => p.startsWith("fixture-"))) &&
          <button type="button" className={btn} disabled={busy} onClick={() => select(Object.fromEntries(
            available.map((b, i) => [b.id, i < 2 ? "after" : "before"])))}>
            练习 · 前两批与后两批
          </button>}
        <ol className="max-h-80 divide-y divide-line overflow-auto">
          {batches.map((row) => <li key={row.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <div className="min-w-0">
              <p>{date(row.start)} {row.end && " 至 " + date(row.end)}</p>
              <p className="text-xs text-muted">{row.id.slice(0, 8)} · {row.questions} 题 · 计划 {row.total} 条 · {row.platforms.join(" / ")}</p>
            </div>
            {row.reason ? <span className="text-xs text-muted">{row.reason}</span> :
              <select className={selector} aria-label={"批次分期 " + row.id.slice(0, 8)} disabled={busy}
                value={choices[row.id] ?? ""} onChange={(e) => select({ ...choices, [row.id]: e.target.value as Period | "" })}>
                <option value="">不选</option><option value="before">前期</option><option value="after">后期</option>
              </select>}
          </li>)}
        </ol>
        <button type="button" disabled={busy || !before.length || !after.length} className={primary}
          onClick={() => void compute([])}>核对并计算</button>
      </>}
      {busy && <p role="status">正在检查各批次的题干、版本和有效回答…</p>}
    </section>
    {report && <Analysis key={report.sha256} entry={report} merchant={merchant} busy={busy} compute={compute} />}
  </div>;
}

function SourceNote({ part }: { part: Counts | (SourceCounts & { unsupported: number }) }) {
  const unsupported = "unsupported" in part ? part.unsupported : part.metrics.support.d - part.metrics.support.n;
  return <div className="col-span-full w-full text-xs leading-5 text-muted">
    <p>未充分支持 {unsupported} 对{part.partial != null && "（其中部分支持 " + part.partial + " 对）"} · 引用待定 {part.unclear} 对</p>
    {part.linked_sources == null ? <p>旧版未记录部分支持和来源分组。</p> :
      <div className="flex flex-wrap gap-x-3">
        <strong className="text-pine">已关联来源 {part.linked_sources} 组</strong>
        {part.linked_sources > 0 && <>
          <span>至少支持一句 {part.any_supported}</span>
          <span>全部支持 {part.fully_supported}</span>
          <span>支持与未充分支持并存 {part.mixed_sources}</span>
          <span>含待定 {part.uncertain_sources}</span>
        </>}
      </div>}
  </div>;
}

function CountsNote({ part, name, support }: { part: Counts; name: string; support: boolean }) {
  const failed = Object.entries(part.reasons).map(([key, n]) => reasons[key as keyof typeof reasons] + " " + n).join(" · ");
  return <div className="rounded-2xl bg-white/70 p-4">
    <h3 className="font-medium">{name}有效 {part.valid} / {part.total} 条</h3>
    <p>{failed || "无排除记录"}{part.no_config > 0 && " · 参数未记录 " + part.no_config}</p>
    <p className="text-xs leading-6 text-muted">已核回答 {part.reviewed} · 事实待定 {part.undecided} · 无关联引用 {part.unlinked}{!support && " · 引用待定 " + part.unclear} · 失效判断 {part.stale}</p>
    {support && <SourceNote part={part} />}
  </div>;
}

function Analysis({ entry, merchant, busy, compute }: {
  entry: Paired; merchant: string; busy: boolean; compute: (reference: string[]) => Promise<void>;
}) {
  const [model, setModel] = useState(Object.keys(entry.models)[0]);
  const [current, setCurrent] = useState<Group>("organic");
  const [selected, setSelected] = useState<Metric>("recommend");
  const [refs, setRefs] = useState(Object.values(entry.labels).filter((q) => q.group === "reference").map((q) => q.id));
  const [show, setShow] = useState(false);
  const alternatives = Object.values(entry.labels).filter((q) => ["organic", "reference"].includes(q.group));
  const platform = entry.summary[model];
  const group = platform.groups[current] ? current : Object.keys(platform.groups)[0] as Group;
  const summary = platform.groups[group]!;
  const natural = ["organic", "reference"].includes(group);
  const keys = (Object.keys(metrics) as Metric[]).filter((k) =>
    (natural || !["recommend", "competitor"].includes(k)) && (k !== "competitor" || entry.competitors.length));
  const metric = keys.includes(selected) ? selected : "mention";
  const change = summary.changes[metric];
  const config = entry.models[model];
  const gap = platform.recommendation_gap;
  const offline = Object.values(entry.data.batches).reduce((total, b) => total + b.offline, 0);

  return <div className="space-y-5" aria-busy={busy}>
    <section className={card} aria-label="两期结果">
      {entry.data.origin === "practice" && <p className="rounded-xl bg-jade p-3 font-medium text-pine">虚构对照练习 · 所有批次均为预设样本，未访问真实平台。</p>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-medium">同题变化</h2>
        <button type="button" className={btn} disabled={busy} onClick={() => download(entry)}>导出复算记录</button>
      </div>
      <div role="group" aria-label="对照平台" className="flex flex-wrap gap-2">
        {Object.entries(entry.models).map(([id, m]) => <button type="button" key={id} className={btn}
          aria-pressed={model === id} onClick={() => setModel(id)}>{m.platform}</button>)}
      </div>
      <div className="flex flex-wrap gap-2" role="group" aria-label="对照题型">
        {(Object.keys(groups) as Group[]).filter((g) => platform.groups[g]).map((g) =>
          <button type="button" className={btn} key={g} aria-pressed={group === g} onClick={() => setCurrent(g)}>{groups[g]}</button>)}
      </div>
      <p className="text-xs leading-6 text-muted">模型 {config.model || "未记录"} · 版本 {config.version || "未记录"} · 每批每题 {entry.data.repeats} 次 · 共排除 {offline} 条离线任务。仅统计确认执行搜索且有正文的成功回答。</p>
      <div className="grid gap-3 sm:grid-cols-2">
        {periods.map(p => <CountsNote key={p} part={summary[p]} name={names[p]} support={metric === "support"} />)}
      </div>
      {metric === "support" && <p className="text-xs leading-6 text-muted">引用支持率按主张与引用的配对计算。部分支持只计入分母，待定不计入分母。每份回答内相同网址算一组，跨回答分别计数。来源分组只反映人工关联的片段，各项可重叠。</p>}
      <div className="divide-y divide-line" role="group" aria-label="选择指标查看逐题变化">
        {keys.map((k) => <button type="button" aria-pressed={metric === k} key={k} onClick={() => setSelected(k)}
          className="grid w-full grid-cols-2 gap-1 rounded-xl p-3 text-left hover:bg-jade/40 aria-pressed:bg-jade sm:grid-cols-4 sm:items-center">
          <span className="font-semibold text-pine">{metrics[k]}</span>
          <span className="text-right font-semibold sm:order-last">{points(summary.changes[k].delta)}{summary.changes[k].delta != null && " 个百分点"}</span>
          {periods.map((p) => <span key={p} className="text-xs sm:text-sm">{names[p]} {rate(summary[p].metrics[k])}</span>)}
        </button>)}
      </div>
      <p className="text-xs leading-6 text-muted">点击指标查看每道题。两期各自的比例按有效记录汇总。变化先在同一题内计算，再对两期都有分母的题等权平均。重复次数与失败情况会影响两种算法的差异。— 表示没有可判定的样本。</p>
      <div className="rounded-2xl border border-line p-4" aria-label="变化范围" role="region">
        <h3 className="font-semibold">{metrics[metric]} · 能配对 {change.paired} / {change.questions} 题</h3>
        <p>上升 {change.gain} 题 · 持平 {change.unchanged} 题 · 下降 {change.loss} 题</p>
        <p>{change.leave_one_out ? "轮流去掉一道配对题后，平均变化为 " + change.leave_one_out.map(points).join(" 至 ") + " 个百分点。" : "配对少于两题，无法检查单题对结果的影响。"}</p>
        {change.missing_bounds && (summary.before.valid < summary.before.total || summary.after.valid < summary.after.total) &&
          <p>若将未成功的计划单元全部按最不利或最有利情况计算，所有计划题的变化范围为 {change.missing_bounds.map(points).join(" 至 ")} 个百分点。</p>}
        <p className="text-xs text-muted">上述范围用于检查结果是否依赖个别题目或失败记录。不能据此判断统计显著性或改站效果。</p>
      </div>
      {platform.groups.reference && <p>自然提问的正向推荐率变化减去参照题变化　<strong>{gap == null ? "未完整配对" : points(gap) + " 个百分点"}</strong>。该差值受选题与同期平台变化影响。</p>}
      {alternatives.length > 1 && <details>
        <summary className="cursor-pointer text-pine">设置参照题 · 仅作探索</summary>
        <p className="my-2 text-muted">选取预计不受影响的自然问题，例如未改动的服务。系统会把它们移出观察组，单独比较。事后选择参照题无法证明因果。</p>
        {alternatives.map((q) => <label key={q.id} className="flex items-start gap-2 py-2">
          <input type="checkbox" className="mt-1.5" checked={refs.includes(q.id)} disabled={busy}
            onChange={(e) => setRefs(e.target.checked ? [...refs, q.id] : refs.filter((id) => id !== q.id))} />
          {q.text}
        </label>)}
        <button className={btn} type="button" disabled={busy || refs.length === alternatives.length}
          onClick={() => void compute(refs)}>重新分组计算</button>
        {refs.length === alternatives.length && <span> 请保留至少一道观察题。</span>}
      </details>}
      <details className="text-xs leading-6 text-muted">
        <summary className="cursor-pointer text-sm text-pine">计分范围与导出说明</summary>
        <p>两期都用当前名称与别名（{entry.aliases.join("、")}）及竞品（{entry.competitors.join("、") || "未设置"}）重新识别回答。原始记录保持不变。计分规则 {entry.data.scoring_version}，配置摘要 {entry.data.models[model]?.slice(0, 12) || "无有效返回"}。{entry.data.bank ? "题库版本已核对。" : "对齐批次内保存的题目快照，未绑定正式题库版本。"}</p>
        <p>正向推荐只统计自然提问中出现目标商家并匹配推荐措辞的回答，竞品按是否有至少一个获推荐判断。规则可能误读否定、比较和同一句中的多个对象。点名提问单列。含实际引用指回答至少有一个有效的 HTTP 或 HTTPS 引用地址，与目标页是否支持主张分开统计。</p>
        <p>事实准确率用符合所选资料的主张数除以可判对错的主张数。引用支持率用支持的配对数除以可判断的主张与引用配对数。人工核查选择的内容和范围可能不同，变化仅反映已核样本。</p>
        {Object.values(entry.data.batches).some(b => b.vocabulary !== entry.data.vocabulary) &&
          <p>部分批次的入队词表与当前不同或未留存。保留已有的点名记录，旧批次可能漏掉已删除的别名，请逐题核对。</p>}
        <p>导出格式 {entry.data.version}。保留批次时段、代号、版本摘要和逐条计数，省略商家名、题干、回答、网址及审核人。只供内部复算。摘要可发现文件变化，无法证明来源或人工判定正确。模型版本可能由平台别名回填，无法保证供应商内部模型保持不变。</p>
      </details>
    </section>
    <section className={card}>
      <h2 className="text-lg font-medium">{metrics[metric]} · 各批次</h2>
      {Object.entries(summary.series).map(([id, part]) => {
        const b = entry.data.batches[id], f = part.metrics[metric];
        return <div key={id} className="grid items-center gap-2 sm:grid-cols-[minmax(12rem,1.4fr)_1fr_9rem]">
          <p className="text-xs">{names[b.period]} {id} · {date(b.start)}</p>
          <div className="h-2 rounded-full bg-black/5" aria-hidden="true">{f.rate != null && <div className={"h-full rounded-full " + (b.period === "before" ? "bg-[#917342]" : "bg-pine")} style={{ width: percent(f.rate) }} />}</div>
          <p className="sm:text-right">{rate(f)}</p>
          {metric === "support" && <SourceNote part={part} />}
        </div>;
      })}
      <button type="button" className={btn} aria-expanded={show} onClick={() => setShow(!show)}>{show ? "收起逐题证据" : "查看逐题证据"}</button>
      {show && <Evidence entry={entry} merchant={merchant} model={model} summary={summary} metric={metric} />}
    </section>
  </div>;
}

function Evidence({ entry, merchant, model, summary, metric }: {
  entry: Paired; merchant: string; model: string; summary: Comparison; metric: Metric;
}) {
  return <div className="divide-y divide-line">
    {Object.entries(summary.questions).map(([q, pair]) => <details key={q} className="py-3">
      <summary className="cursor-pointer text-pine">{q}　{entry.labels[q].text}
        <span className="ml-2 text-xs text-muted">{rate(pair.before.metrics[metric])} → {rate(pair.after.metrics[metric])}</span>
      </summary>
      {metric === "support" && <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {periods.map(p => <CountsNote key={p} part={pair[p]} name={names[p]} support />)}
      </div>}
      <ol className="mt-2 divide-y divide-line">
        {entry.data.units.filter((u) => u.model === model && u.q === q).map((u) => {
          const raw = entry.details[u.id], score = u.outcomes;
          const value = !score ? reasons[u.status] : metric === "accuracy" ? score.correct + "/" + (score.correct + score.incorrect)
            : metric === "support" ? score.supported + "/" + (score.supported + score.unsupported) : score[metric] ? "是" : "否";
          return <li key={u.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span>{names[entry.data.batches[u.batch].period]} {u.batch} · {date(raw.at)}</span>
            <span>{metrics[metric]}　{value}</span>
            {score && <a className="text-pine underline underline-offset-4" target="_blank" rel="noreferrer"
              href={"/evaluation?" + new URLSearchParams({ merchant_id: merchant, review: "claims", claim_run: raw.run_id })}>
              核对原回答
            </a>}
            {score && metric === "support" && <SourceNote part={score} />}
          </li>;
        })}
      </ol>
    </details>)}
  </div>;
}
