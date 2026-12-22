import { useEffect, useId, useState } from "react";
import { getCaseAnswers, type CaseAnswer, type CaseAnswerSet, type CaseOrder, type CaseOrderCell, type CaseSource, type ReplayCase } from "../api/caseReplay";

const choice = "rounded-full border border-line bg-card px-4 py-2 text-sm text-pine hover:bg-jade aria-pressed:bg-ink aria-pressed:text-white";
const versions = {
  before: "原版",
  after: "候选副本",
  text_only: "仅换文字",
  order_only: "仅换顺序",
};
const verdict = {
  P: "核心回答符合摘要",
  E: "核心回答有误或依据不足",
  I: "核心回答不完整",
  disputed: "两次判断有分歧",
  failed: "没有有效回答",
};
const regular = ["before", "after"] as const;
const crossed = ["text_only", "order_only"] as const;

export function CaseAnswers({ item }: { item: ReplayCase }) {
  const [data, setData] = useState<CaseAnswerSet>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [index, setIndex] = useState(0);
  useEffect(() => {
    const request = new AbortController();
    getCaseAnswers(item, request.signal)
      .then((response) => { if (!request.signal.aborted) setData(response); })
      .catch(() => { if (!request.signal.aborted) setFailed(true); });
    return () => request.abort();
  }, [item, retry]);

  if (failed) return (
    <p role="alert" className="mb-5 text-sm text-pine">
      本地回答暂时无法核对。上面的检索结果仍可查看。{" "}
      <button type="button" className="underline underline-offset-4" onClick={() => {
        setFailed(false);
        setRetry(retry + 1);
      }}>重试读取回答</button>
    </p>
  );
  if (!data) return <p role="status" className="mb-5 text-sm text-muted">正在读取本地回答…</p>;
  return (
    <section aria-label="本地模型回答" className="mb-5 space-y-3 border-t border-line pt-5 text-sm leading-6 [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-base font-semibold text-ink">模型是怎么回答的？</h3>
        <div role="group" aria-label="选择问法" className="flex flex-wrap gap-2">
          {data.questions.map((row, i) => (
            <button key={row.kind} type="button" className={choice} aria-pressed={i === index}
              onClick={() => setIndex(i)}>{row.kind === "original" ? "原问题" : "换个问法"}</button>
          ))}
        </div>
      </div>
      <p className="text-xs leading-5 text-pine">
        {data.model} 在本机预先生成。查看时不发起在线搜索或模型调用。历史摘要未必反映现状，回答不能证明平台推荐效果。
      </p>
      <AnswerPair key={index} question={data.questions[index]} />
      <details className="text-xs leading-5 text-pine">
        <summary className="cursor-pointer">查看实验版本与运行哈希</summary>
        <p className="mt-1">{data.protocol}</p>
        <code className="block break-all">{data.run_hash}</code>
      </details>
    </section>
  );
}

function AnswerPair({ question }: { question: CaseAnswerSet["questions"][number] }) {
  const [split, setSplit] = useState(false);
  const records = new Map(question.records.map((record) => [record.arm, record]));
  const pair = (split ? crossed : regular).map((key) => records.get(key)!);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 aria-live="polite" className="font-medium text-ink">{question.question}</h4>
        {records.has("text_only") && (
          <button type="button" className={choice} aria-pressed={split} onClick={() => setSplit(!split)}>
            拆开看文字和顺序
          </button>
        )}
      </div>
      {split && <p className="text-xs text-pine">「仅换文字」沿用原版排序，替换目标摘要。「仅换顺序」保留原文，按候选副本的顺序排列来源。</p>}
      {question.kind === "paraphrase" && <p className="text-xs text-pine">新问法会重新排序。下方卡片按实际输入标明位置，上方的排名仅对应原问题。</p>}
      {pair[0].prompt_hash === pair[1].prompt_hash && (
        <p className="border-l-2 border-gold pl-3 text-pine">两次输入完全相同，可检查回答是否一致。</p>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {pair.map((record) => <AnswerCard key={record.arm} label={versions[record.arm]} record={record} />)}
      </div>
      <p className="text-xs leading-5 text-pine">点击回答中的角标查看对应摘要。每条回答单独编号，请核对原句是否支持相邻说法。</p>
      <aside aria-label="研发观察" className="rounded-xl border-l-4 border-gold bg-gold/10 px-4 py-3 text-ink">
        <h5 className="mb-1 font-semibold">这两版回答值得核对什么？</h5>
        <p>{question.observation}</p>
        <p className="mt-1 text-xs text-pine">研发助手对本轮结果的观察，未经独立人工评审。</p>
      </aside>
      {question.order ? (
        <FactorReview order={question.order} start={records.get("before")!.target_rank ?? 1} />
      ) : (
        <p className="text-xs text-muted">同题位置与编号对照暂不可用。上方保留原始回答记录。</p>
      )}
    </>
  );
}

const axes = { text: "摘要文字", position: "输入位置", number: "引用编号" } as const;
type Axis = keyof typeof axes;
const select = "mt-1 block w-full rounded-lg border border-line bg-white p-2 text-sm text-ink";

function FactorReview({ order, start }: { order: CaseOrder; start: number }) {
  const [open, setOpen] = useState(false);
  const edited = order.cells.some(c => c.text === "candidate");
  const [vary, setVary] = useState<Axis>(edited ? "text" : "number");
  const [text, setText] = useState<CaseOrderCell["text"]>("original");
  const [position, setPosition] = useState(start);
  const [number, setNumber] = useState(start);
  const total = order.cells[0].sources.length;
  const levels = Array.from({ length: total }, (_, i) => i + 1);
  const visible = order.cells.filter(c =>
    (vary === "text" || text === c.text) &&
    (vary === "position" || position === c.position) &&
    (vary === "number" || number === c.number)
  ).sort((a, b) => vary === "text" ? Number(a.text === "candidate") - Number(b.text === "candidate")
    : a[vary] - b[vary]);
  const panelId = useId();
  const count = visible.filter(c => c.target_marker).length;
  const succeeded = visible.filter(c => c.status === "succeeded").length;
  return (
    <section aria-label="同题单项对照" className="rounded-2xl border border-line bg-jade/40 px-4 py-3">
      <button className="flex w-full items-center justify-between gap-2 text-left font-semibold text-ink"
        type="button" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}>
        <span>只改一项，回答会变吗？</span>
        <span className="text-xs text-pine">{open ? "收起对照 −" : "展开对照 ＋"}</span>
      </button>
      <p className="mt-1 text-xs leading-5 text-pine">两次 AI 核对只看核心回答。角标能定位来源，仍需人工核实原句是否支持说法。</p>
      <div id={panelId} hidden={!open}>
        {open && <>
          <div className="mt-4 flex flex-wrap gap-2" role="group" aria-label="选择变化项">
            {(Object.keys(axes) as Axis[]).filter(key => key !== "text" || edited).map(key =>
              <button className={choice} type="button" key={key} aria-pressed={vary === key}
                onClick={() => setVary(key)}>只改{axes[key]}</button>)}
          </div>
          <div className="my-3 grid grid-cols-2 gap-3 text-xs leading-5 text-pine">
            {vary !== "text" && <label>固定摘要
              <select className={select} disabled={!edited} value={text}
                onChange={e => setText(e.target.value === "original" ? "original" : "candidate")}>
                <option value="original">{edited ? "原版" : "保留原文"}</option>
                {edited && <option value="candidate">候选副本</option>}
              </select>
            </label>}
            {vary !== "position" && <label>固定位置
              <select className={select} value={position} onChange={e => setPosition(Number(e.target.value))}>
                {levels.map(i => <option key={i} value={i}>第 {i} 位</option>)}
              </select>
            </label>}
            {vary !== "number" && <label>固定编号
              <select className={select} value={number} onChange={e => setNumber(Number(e.target.value))}>
                {levels.map(i => <option key={i} value={i}>S{i}</option>)}
              </select>
            </label>}
          </div>
          <p className="text-xs leading-5 text-pine" aria-live="polite">
            {vary === "number" ? "摘要顺序不变。目标换号后，其余摘要按顺序分配剩余编号。" :
              vary === "position" ? "保持来源编号不变，只移动目标摘要。位置指送入模型的顺序。" :
              "位置和编号不变，只替换目标摘要。"}
            {" "}有效回答 {succeeded}/{visible.length} 条，其中 {count} 条含目标角标。
          </p>
          <div className={"my-3 grid gap-3 " + (visible.length === 3 ? "xl:grid-cols-3" : "md:grid-cols-2")}>
            {visible.map(cell => {
              const title = vary === "text" ? (cell.text === "original" ? "原摘要" : "改写后")
                : vary === "position" ? "位置 " + cell.position : "编号 S" + cell.number;
              return <AnswerCard key={cell.prompt_hash} record={cell} label={title + " · 第 " + cell.ordinal + " 次"} />;
            })}
          </div>
          <details className="text-xs leading-5 text-pine">
            <summary className="cursor-pointer">查看核对方法与复测记录</summary>
            <p>每种输入预先生成一次。本组统一使用半角逗号。两次 AI 分别阅读去掉角标的正文，不同判断保留分歧。未做真人盲审。多次排列共用同一问题，不能当成独立样本。</p>
            <code className="block break-all">{order.run_hash}</code>
          </details>
        </>}
      </div>
    </section>
  );
}

function AnswerCard({ record, label }: { record: CaseAnswer | CaseOrderCell; label: string }) {
  const [selected, setSelected] = useState("");
  const panelId = useId();
  const { answer, usage, sources, target_rank: rank } = record;
  const source = sources.find((s) => s.citation_id === selected);
  const parts = (answer ?? "").split(/(\[S[1-9]\d*\])/g);
  const elapsed = usage.latency_ms == null ? "—" : (usage.latency_ms / 1000).toFixed(2) + " 秒";
  return (
    <section aria-label={label + "回答"} className="flex min-w-0 flex-col gap-3 rounded-2xl border border-line bg-white/85 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-pine">
        <h5 className="font-semibold">{label}</h5>
        <span>{rank == null ? "输入中未见目标摘要" : `目标摘要排第 ${rank} 位`}{record.number && ` · S${record.number}`}</span>
      </div>
      {record.status === "succeeded" ? (
        <>
          <p className="whitespace-pre-wrap leading-7 text-ink">
            {parts.map((part, i) => {
              if (i % 2 === 0) return part;
              const id = part.slice(1, -1);
              const missing = !sources.some((s) => s.citation_id === id);
              return (
                <button key={i} type="button" aria-label={"查看来源 " + id}
                  aria-controls={panelId} aria-expanded={selected === id}
                  onClick={() => setSelected(selected === id ? "" : id)}
                  className={`mx-0.5 inline-block rounded-md px-1.5 text-xs font-semibold leading-7 underline underline-offset-2 aria-expanded:ring-2 aria-expanded:ring-current ${missing
                    ? "bg-orange-50 text-[#914522]" : "bg-jade text-pine"}`}>{part}</button>
              );
            })}
          </p>
          {parts.length === 1 && <p className="text-xs text-pine">回答中没有可识别的来源角标。</p>}
          {record.reading && (
            <div className="space-y-1 text-xs leading-5">
              <p className="text-pine">{record.target_marker ? "出现" : "未出现"}目标角标 [S{record.number}]
                {!record.target_marker && sources.some(s => !s.target && parts.includes("[" + s.citation_id + "]")) &&
                  <strong className="text-[#92411a]"> · 引用了其他摘要</strong>}
              </p>
              <p className={record.reading === "E" ? "font-semibold text-[#92411a]" : "text-ink"}>
                AI 核对正文 · {verdict[record.reading]}
              </p>
            </div>
          )}
          <div id={panelId} role="region" aria-label="引用来源" aria-live="polite" hidden={!selected}>
            {source ? <Excerpt source={source} /> : selected && (
              <p className="rounded-xl bg-orange-50 p-3 text-[#914522]">[{selected}] 未匹配到本次输入，请勿据此引用。</p>
            )}
          </div>
        </>
      ) : (
        <p className="text-[#914522]">回答未完成，已保留记录。{record.reason || record.status}</p>
      )}
      <div className="mt-auto border-t border-line pt-2 text-xs leading-5 text-pine">
        <p>输入 {usage.input_tokens ?? "—"} 词元 · 输出 {usage.output_tokens ?? "—"} 词元 · 耗时 {elapsed}</p>
        <details className="mt-1">
          <summary className="cursor-pointer">查看全部输入（{sources.length} 份摘要）</summary>
          <div className="mt-2 space-y-2">
            {sources.map((s) => <Excerpt key={s.citation_id} source={s} />)}
            {!sources.length && <p>没有已确认送入的来源。</p>}
            <p>提示哈希</p>
            <code className="block break-all">{record.prompt_hash}</code>
          </div>
        </details>
      </div>
    </section>
  );
}

function Excerpt({ source }: { source: CaseSource }) {
  return (
    <div className="rounded-xl bg-jade/60 p-3 text-xs leading-5 text-pine">
      <p className="font-semibold">[{source.citation_id}] {source.target ? "目标摘要" : "其他同业摘要"} · {source.title}</p>
      <blockquote className="my-1 whitespace-pre-wrap text-sm leading-6 text-ink">{source.text}</blockquote>
      {source.author} · <a className="underline underline-offset-2" href={source.url} target="_blank" rel="noreferrer">{source.source_title}</a>
      {" · "}中文改编 · <a className="underline underline-offset-2" href="https://creativecommons.org/licenses/by-sa/4.0/" target="_blank" rel="noreferrer">CC BY-SA 4.0</a>
    </div>
  );
}
