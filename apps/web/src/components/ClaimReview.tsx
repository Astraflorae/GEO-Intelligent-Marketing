import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useMerchant } from "../store";
import { EvidencePreview } from "../degeo/EvidencePreview";
import "../degeo/optimize.css";
import { facts, verdicts, loadClaims, saveDecision, type Workspace, type Answer, type Citation, type Decision, type AuditEvent } from "../api/claims";

const input = "mt-1 block w-full min-w-0 max-w-full rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink";
const button = "rounded-full border border-line bg-white px-4 py-2 text-sm text-pine hover:bg-jade disabled:opacity-50";
const status = { active: "计入统计", stale: "依据已变，需复核", superseded: "已有新版", withdrawn: "已撤回" };
const date = (value: string) => new Date(value).toLocaleString("zh-CN", { hour12: false });
const message = (err: unknown) => err instanceof Error ? err.message : "核查记录处理失败。";

// The API counts Unicode code points. String.indexOf and DOM Range offsets use UTF-16.
function findPositions(answer: string, text: string) {
  const positions: number[] = [];
  const length = Array.from(text).length;
  if (length < 2 || length > 600) return positions;
  let previous = 0;
  let offset = 0;
  for (let i = answer.indexOf(text); i >= 0; i = answer.indexOf(text, i + 1)) {
    offset += Array.from(answer.slice(previous, i)).length;
    positions.push(offset);
    previous = i;
  }
  return positions;
}

function Summary({ stats }: { stats: Workspace["summary"] }) {
  const { evidence } = stats;
  return (
    <section className="jade-glass-report space-y-3 p-5" aria-label="人工核查统计">
      <div className="grid gap-4 sm:grid-cols-3">
        {([
          ["回答核查覆盖率", stats.coverage, "核查过至少一句 / 确已联网且有正文的成功回答"],
          ["事实准确率", stats.accuracy, "符合所选资料 / 能判断对错的主张"],
          ["引用支持率", stats.support, "支持 / 能判断的主张与引用配对" + (evidence ? "（部分支持 " + evidence.partial + " 对，仅计入分母）" : "")],
        ] as const).map(([name, fraction, note]) => (
          <div key={name}>
            <h2 className="text-sm text-pine">{name}</h2>
            <p className="my-1 font-display text-2xl text-ink">
              {fraction.rate == null ? "暂无判断" : (fraction.rate * 100).toFixed(1) + "%"}
              <span className="ml-3 font-sans text-sm text-muted">{fraction.n} / {fraction.d}</span>
            </p>
            <p className="text-xs leading-5 text-muted">{note}</p>
          </div>
        ))}
      </div>
      {evidence && <div className="rounded-xl bg-jade/60 px-3 py-2 text-xs leading-5">
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <strong className="text-pine">已关联来源 {evidence.linked_sources} 组</strong>
          <span>至少支持一句 {evidence.any_supported}</span>
          <span>全部支持 {evidence.fully_supported}</span>
          <span>支持与未充分支持并存 {evidence.mixed_sources}</span>
          <span>含待定 {evidence.uncertain_sources}</span>
        </div>
        <p className="text-muted">每份回答内相同网址算一组。只统计人工关联的片段，各项可重叠，不能推及全文。</p>
      </div>}
      <p className="border-t border-line pt-3 text-xs leading-6 text-muted">
        当前商家历次核查共 {stats.claims} 条有效主张 · 事实待定 {stats.facts.unknown ?? 0} · 未关联引用 {stats.no_citation} ·
        引用待定 {stats.citations.unknown ?? 0} · 失效待复核 {stats.stale}。待定不进入相应比率。人工选取的片段只代表已核查部分，不计入 GEO Score。
      </p>
    </section>
  );
}

export function ClaimReview({ merchant }: { merchant: string }) {
  const [params, setParams] = useSearchParams();
  const runId = params.get("claim_run") || "";
  const [data, setData] = useState<Workspace>();
  const [failure, setFailure] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => {
    if (!merchant) return;
    let alive = true;
    loadClaims(merchant, runId).then((result) => {
      if (!alive) return;
      if (result.merchant_id !== merchant || (runId && result.current?.id !== runId) ||
          (result.current && result.queue.filter(row => row.id === result.current?.id).length !== 1)) {
        throw new Error("返回的回答与当前商家或选择不符，请重新载入。");
      }
      setData(result);
    }).catch((err) => { if (alive) setFailure(message(err)); });
    return () => { alive = false; };
  }, [merchant, runId, refresh]);

  function allowChange() {
    if (dirty && !window.confirm("当前判断尚未保存。放弃本次修改并继续吗？")) return false;
    setDirty(false);
    return true;
  }
  function choose(id: string) {
    const next = new URLSearchParams(params);
    if (id) next.set("claim_run", id);
    else next.delete("claim_run");
    setParams(next, { replace: true });
  }
  function reload() {
    setData(undefined);
    setFailure("");
    setRefresh((n) => n + 1);
  }
  if (!merchant) return <p>请先选择一家商家，再核查该商家的回答。</p>;
  if (failure) return <div role="alert">{failure} <button className={button} onClick={() => runId ? choose("") : reload()}>重新载入列表</button></div>;
  if (!data) return <p role="status">正在读取核查记录…</p>;
  const { current, queue } = data;
  const row = queue.find((item) => item.id === current?.id);
  return (
    <div className="min-w-0 space-y-5 text-sm leading-6 [overflow-wrap:anywhere]">
      {row?.platform.startsWith("fixture") && <p className="rounded-2xl border border-line bg-jade p-3 font-medium text-pine">
        虚构练习 · 所有回答、引用和指标均为界面测试数据，未访问真实平台。
      </p>}
      <Summary stats={data.summary} />
      {notice && <p role="status" className="text-pine">{notice}</p>}
      {!current || !row ? (
        <section className="jade-glass-report p-5">
          <h2 className="text-base font-medium">当前没有可核查的联网回答</h2>
          <p className="mt-2 text-muted">这里只接收已执行联网检索并返回正文的成功记录。离线对照、失败和仅请求联网的记录都不计入。可先在「副本审核」用虚构样例练习。</p>
        </section>
      ) : <>
        <section className="jade-glass-report space-y-3 p-5">
          <div className="flex flex-wrap items-end gap-3">
            <label className="min-w-0 flex-1 text-pine">选择监测回答
              <select aria-label="选择监测回答" className={input} value={row.id} disabled={busy} onChange={(e) => { if (allowChange()) choose(e.target.value); }}>
                {queue.map((item, i) => <option key={item.id} value={item.id}>
                  {i + 1} · {item.active ? "已核 " + item.active + " 句" : "待核"} · {item.platform} · {item.prompt} · {date(item.created_at)}
                </option>)}
              </select>
            </label>
            <button className={button} disabled={busy} onClick={() => { if (allowChange()) reload(); }}>刷新记录</button>
          </div>
          <h2 className="text-lg font-medium">{row.prompt}</h2>
          <p className="text-xs text-muted">{row.platform} · {current.model_version || row.model} · {date(row.created_at)} · 批次 {current.batch_id}</p>
          <Editor key={current.id + current.run_hash} run={current} data={data} busy={busy} setBusy={setBusy} allowChange={allowChange} markDirty={() => setDirty(true)} onSaved={(withdrawn) => {
            setDirty(false);
            setNotice(withdrawn ? "已撤回判断，历史记录保留。" : "已保存核查，原回答保持不变。");
            if (!runId) choose(current.id);
            reload();
          }} />
        </section>
      </>}
    </div>
  );
}

function CheckWebsite({ run, data, onReturn }: { run: Answer; data: Workspace; onReturn: () => void }) {
  const { merchant } = useMerchant();
  const [show, setShow] = useState(false);
  const row = data.queue.find(item => item.id === run.id);
  if (!row || !merchant || merchant.id !== data.merchant_id) return null;
  const question = row.prompt.trim();
  const length = Array.from(question).length;
  if (length < 2 || length > 300) return (
    <p className="text-xs text-muted">单题核对仅支持 2 至 300 字的完整问题。这条记录仍可逐句人工核查。</p>
  );
  return (
    <section aria-label="从回答核对网页" className="min-w-0 space-y-3 rounded-2xl border border-line bg-white/50 p-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1 basis-56">
          <h3 className="font-semibold text-pine">官网能回答这个问题吗？</h3>
          <p className="mt-1 text-xs leading-5 text-muted">
            只带入原问题。平台回答和引用不作商家证据，核对结果不改变人工判断。
          </p>
        </div>
        <button type="button" className={button} aria-expanded={show} onClick={() => setShow(!show)}>
          {show ? "结束并清空临时核对" : "用原问题核对网页"}
        </button>
      </div>
      {show && <>
        <div className="dg">
          <EvidencePreview merchant={merchant} answerQuestion={question} />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-muted">切换、刷新或保存回答核查后，临时对照会清空。</p>
          <button type="button" className={button} onClick={onReturn}>返回原句核查</button>
        </div>
      </>}
    </section>
  );
}

function Editor({ run, data, busy, setBusy, onSaved, allowChange, markDirty }: {
  run: Answer; data: Workspace; busy: boolean; setBusy: (value: boolean) => void; onSaved: (withdrawn: boolean) => void;
  allowChange: () => boolean; markDirty: () => void;
}) {
  const [quote, setQuote] = useState("");
  const [quoteStart, setQuoteStart] = useState<number | null>(null);
  const [markerIndex, setMarkerIndex] = useState<number | null>(null);
  const [fact, setFact] = useState<Decision["fact"] | "">("");
  const [reference, setReference] = useState("");
  const [periodChecked, setPeriodChecked] = useState(false);
  const [pairs, setPairs] = useState<Citation[]>([]);
  const [reviewer, setReviewer] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const field = useRef<HTMLTextAreaElement>(null);
  const selected = data.references.find((r) => r.key === reference);
  const occurrences = run.occurrences ?? [];
  const marker = markerIndex == null ? null : occurrences[markerIndex];
  const text = quote.trim();
  const textLength = Array.from(text).length;
  const positions = useMemo(() => findPositions(run.answer, text), [run.answer, text]);
  const characters = useMemo(() => Array.from(run.answer), [run.answer]);
  const located = positions.length === 1 ? quoteStart == null : quoteStart != null && positions.includes(quoteStart);
  const previous = run.history.find((event) => event.quote === text && (event.quote_start ?? null) === quoteStart
    && ["active", "stale"].includes(event.state));

  function changeQuote(value: string, start: number | null = null, index: number | null = null) {
    const next = value.trim();
    // Keep the original quote-only identity for unique passages, even when selected by marker.
    const nextStart = next && start != null && run.answer.indexOf(next) !== run.answer.lastIndexOf(next) ? start : null;
    if (next !== text || nextStart !== quoteStart) {
      if (!allowChange()) return;
      setFact("");
      setReference("");
      setPeriodChecked(false);
      setPairs([]);
      setReason("");
      setError("");
    }
    setQuote(value);
    setQuoteStart(nextStart);
    setMarkerIndex(index);
    if (index != null) field.current?.focus();
  }

  function loadExisting(event: AuditEvent) {
    if (!allowChange()) return;
    setQuote(event.quote);
    setQuoteStart(event.quote_start ?? null);
    setMarkerIndex(null);
    setFact(event.state === "active" ? event.fact : "");
    setReference(event.state === "active" ? event.reference ?? "" : "");
    setPeriodChecked(false);
    setPairs(event.state === "active" ? event.citations : []);
    setReason("");
    setError("");
    field.current?.focus();
  }
  function collectSelection(element: HTMLElement) {
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !element.contains(selection.anchorNode) || !element.contains(selection.focusNode)) return;
    if (busy || !selection.rangeCount) return;
    const range = selection.getRangeAt(0);
    const value = range.toString();
    if (!value.trim()) return;
    const before = range.cloneRange();
    before.selectNodeContents(element);
    before.setEnd(range.startContainer, range.startOffset);
    const start = Array.from(before.toString()).length + Array.from(value).length - Array.from(value.trimStart()).length;
    changeQuote(value.trim(), start);
  }
  async function submit(withdraw = false) {
    if (busy || !identified || (withdraw ? !previous : !canSave)) return;
    setBusy(true);
    setError("");
    try {
      await saveDecision(data.merchant_id, run, {
        quote: text, ...(quoteStart == null ? {} : { quote_start: quoteStart }),
        reviewer, reason, period_checked: !withdraw && periodChecked,
        fact: withdraw ? "withdrawn" : fact as Decision["fact"],
        reference: withdraw ? null : reference || null, citations: withdraw ? [] : pairs,
      });
      onSaved(withdraw);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  const identified = !!reviewer.trim() && Array.from(reason.trim()).length >= 4;
  const canSave = located && fact && (fact === "unknown" || (selected && periodChecked))
    && pairs.every((p) => Array.from(p.locator.trim()).length >= 2);
  return <>
    <blockquote className="max-h-72 overflow-auto whitespace-pre-wrap rounded-xl bg-jade/60 p-4 leading-7"
      onMouseUp={(e) => collectSelection(e.currentTarget)} onTouchEnd={(e) => collectSelection(e.currentTarget)}>
      {run.answer}
    </blockquote>
    <CheckWebsite run={run} data={data} onReturn={() => {
      field.current?.focus({ preventScroll: true });
      field.current?.scrollIntoView({ block: "center" });
    }} />
    <form onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <fieldset className="min-w-0 space-y-4" disabled={busy}>
        {occurrences.length > 0 && <section aria-label="按引用位置核查" className="space-y-2">
          <p className="text-xs leading-5 text-muted">
            <strong className="mr-2 text-sm text-pine">可定位的引用 · {occurrences.length} 处</strong>
            点选角标旁的片段，核对原句后自行关联来源。这里只列出能对应到单一网址的角标。
          </p>
          <div className="grid max-h-56 gap-2 overflow-y-auto p-1 sm:grid-cols-2">
            {occurrences.map((item, index) => (
              <button type="button" key={item.start} aria-label={"核查第 " + (index + 1) + " 处引用"}
                aria-description={[item.marker, item.quote || "请手动划选相邻原句", item.url].join(" · ")}
                aria-pressed={markerIndex === index}
                className="min-w-0 space-y-1 rounded-xl border border-line bg-white/70 px-3 py-2 text-left hover:bg-jade aria-pressed:border-pine aria-pressed:bg-jade"
                onClick={() => changeQuote(item.quote, item.quote_start, index)}>
                <span className="block text-xs font-medium text-pine">第 {index + 1} 处 · {item.marker} · 来源 {run.urls.indexOf(item.url) + 1}</span>
                <span className="line-clamp-2 leading-5">{item.quote || "请手动划选相邻原句"}</span>
                <span className="block truncate text-xs text-muted" title={item.url}>{item.url}</span>
              </button>
            ))}
          </div>
        </section>}
        <div className="grid gap-5 lg:grid-cols-2">
          <section className="min-w-0 space-y-3">
            <h3 className="font-semibold text-pine">1　核实一句事实</h3>
            <label className="block">回答原句
              <textarea ref={field} className={input} placeholder="在上方划选，或粘贴 2 至 600 个字的连续原文"
                value={quote} onChange={(e) => changeQuote(e.target.value, e.target.value.trim() === text ? quoteStart : null)} />
            </label>
            {positions.length > 1 && <label className="block text-xs text-pine">
              这段原文出现 {positions.length} 次，请核对本次位置
              <select className={input} aria-label="选择原句位置" value={located ? quoteStart ?? "" : ""}
                onChange={(e) => changeQuote(quote, e.target.value === "" ? null : Number(e.target.value))}>
                <option value="">请选择原句位置</option>
                {positions.map((start, index) => {
                  const end = start + textLength;
                  return <option key={start} value={start}>
                    第 {index + 1} 处 · 从第 {start + 1} 个字符开始 · {characters.slice(Math.max(0, start - 12), start).join("")}
                    「原句」{characters.slice(end, end + 16).join("")}
                  </option>;
                })}
              </select>
            </label>}
            {previous && !located ? <p className="text-xs text-[#914522]">原位置已变化，可以撤回旧判断。重新核查请先在回答中划选原句。</p>
              : quote && !positions.length ? <p className="text-xs text-[#914522]">请从回答中选取 2 至 600 个字的连续原文。</p> : null}
            {previous && located && <p className="text-pine">这句话已有记录。再次保存会新增一版，统计只采用最新判断。</p>}
            <label className="block">已确认的商家资料
              <select aria-label="已确认的商家资料" className={input} value={reference} onChange={(e) => {
                markDirty();
                setReference(e.target.value);
                setFact("");
                setPeriodChecked(false);
              }}>
                <option value="">未选择资料，仅可记录待定</option>
                {data.references.map((r) => <option key={r.key} value={r.key}>{r.kind} · {r.content.slice(0, 70)}</option>)}
              </select>
            </label>
            {selected ? <div className="space-y-1 rounded-xl bg-white/80 p-3">
              <p>{selected.content}</p><p className="text-xs text-muted">{selected.evidence}</p>
              <p className="text-xs text-muted">{selected.url || "未附网址"} · v{selected.version} · 采集于 {date(selected.extracted_at)} {selected.aging && " · 注意时效"}</p>
              {new Date(selected.updated_at) > new Date(data.queue.find((row) => row.id === run.id)!.created_at) &&
                <p className="text-xs text-[#914522]">资料更新晚于回答，不能仅凭现在的情况判断当时对错。</p>}
              <label className="flex items-start gap-2 pt-2">
                <input type="checkbox" className="mt-1" checked={periodChecked} onChange={(e) => { markDirty(); setPeriodChecked(e.target.checked); }} />
                已核对资料适用于回答当日
              </label>
            </div> : <p className="text-xs text-muted">已排除过期和存在冲突的资料。请核对门店、型号和适用日期。
              <Link to={"/knowledge?merchant_id=" + data.merchant_id} className="text-pine underline">查看知识库</Link></p>}
            <label className="block">事实判断
              <select aria-label="事实判断" className={input} value={fact} onChange={(e) => { markDirty(); setFact(e.target.value as Decision["fact"]); }}>
                <option value="">请选择</option>
                <option value="correct" disabled={!selected}>符合资料</option>
                <option value="incorrect" disabled={!selected}>与资料矛盾</option>
                <option value="unknown">暂无法判断</option>
              </select>
            </label>
          </section>
          <section className="min-w-0 space-y-3" onChange={markDirty}>
            <h3 className="font-semibold text-pine">2　逐条核对引用</h3>
            <p className="text-xs leading-6 text-muted">下列网址来自整篇回答。请先核对原句的角标，只关联对应网址。请自行查看获准查阅的页面，写下章节和依据。系统不会打开外部网址。</p>
            {!run.urls.length && <p>没有可关联的实际引用。</p>}
            {run.urls.map((url, index) => {
              const pair = pairs.find((p) => p.url === url);
              const highlighted = marker?.url === url;
              return <div className={"rounded-xl border p-3 " + (highlighted ? "border-pine bg-jade/60" : "border-line")} key={url}>
                <p className="text-xs font-medium leading-5 text-pine">来源 {index + 1}
                  {highlighted && markerIndex != null && " · 第 " + (markerIndex + 1) + " 处角标指向此来源"}
                </p>
                <p className="text-xs text-muted">{run.markers[url]?.join(" ") || "角标位置待核"}　{url}</p>
                <select className={input} aria-label={"引用判断 " + (index + 1)} value={pair?.verdict ?? ""} onChange={(e) => {
                  const filtered = pairs.filter((p) => p.url !== url);
                  setPairs(e.target.value ? [...filtered, { url, verdict: e.target.value as Citation["verdict"], locator: pair?.locator ?? "" }] : filtered);
                }}>
                  <option value="">未关联这句话</option>
                  {Object.entries(verdicts).map(([key, value]) => <option key={key} value={key}>{value}</option>)}
                </select>
                {pair && <input className={input} aria-label={"引用定位 " + (index + 1)} maxLength={300}
                  placeholder="页面位置和依据，或无法核实的原因" value={pair.locator}
                  onChange={(e) => setPairs(pairs.map((p) => p.url === url ? { ...p, locator: e.target.value } : p))} />}
              </div>;
            })}
            {run.urls.length > 0 && !pairs.length && <p className="text-xs text-muted">当前未关联引用，这句不进入引用支持率。</p>}
          </section>
        </div>
        <div className="grid gap-3 border-t border-line pt-4 sm:grid-cols-[10rem_1fr]">
          <label>核查人代号<input className={input} value={reviewer} maxLength={40} onChange={(e) => setReviewer(e.target.value)} /></label>
          <label>判断或撤回理由<input className={input} placeholder="至少 4 个字，请勿填写个人信息" value={reason} maxLength={500} onChange={(e) => { markDirty(); setReason(e.target.value); }} /></label>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" className="rounded-full bg-ink px-5 py-2 text-white disabled:opacity-50"
            disabled={!identified || !canSave}>
            {previous ? "保存新版判断" : "保存核查"}
          </button>
          {previous && <button type="button" className={button} disabled={!identified} onClick={() => void submit(true)}>撤回这句判断</button>}
          <span className="text-xs text-muted">代号由核查人自填。记录仅供团队内部复核。</span>
        </div>
        {error && <p role="alert" className="text-[#914522]">{error}</p>}
      </fieldset>
    </form>
    {run.history.length > 0 && <section aria-label="核查历史" className="space-y-3 border-t border-line pt-4">
      <h3 className="font-semibold text-pine">核查历史</h3>
      {run.history.map((event) => {
        const ref = data.references.find((r) => r.key === event.reference);
        return <article key={event.revision} className="space-y-1 rounded-xl bg-white/70 p-4">
          <p className="text-xs text-muted">第 {event.revision} 版 · {date(event.created_at)} · {event.reviewer} · {status[event.state]}
            {event.quote_start != null && " · 从第 " + (event.quote_start + 1) + " 个字符开始"}
          </p>
          <p>「{event.quote}」　<strong>{facts[event.fact]}</strong></p>
          {event.reference && <p>核对资料　{ref ? ref.content + " · v" + ref.version : "原版本已不可用"}</p>}
          {event.citations.map((p) => <p key={p.url}>引用{verdicts[p.verdict]}　{p.locator} · {p.url}</p>)}
          <p>理由　{event.reason}</p>
          {(event.state === "active" || event.state === "stale") &&
            <button type="button" disabled={busy} className={button} onClick={() => loadExisting(event)}>复核或撤回</button>}
        </article>;
      })}
    </section>}
  </>;
}
