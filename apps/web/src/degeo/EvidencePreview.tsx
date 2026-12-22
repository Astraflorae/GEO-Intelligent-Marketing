import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { previewEvidence, previewLinked, type EvidenceResult, type LinkedEvidence, type PreviewChoices,
  type PreviewLayer, type PreviewSource, type PreviewText } from "../api/degeo";
import { PreviewPicker, SourceStamp } from "./PreviewPicker";
import type { Merchant } from "../api/merchants";
import { Alert } from "./ui";
import { errorText } from "./useResource";

const exercises = ["接听时间", "跨周预约", "资料冲突", "鼠标电池"] as const;
type Mode = typeof exercises[number] | "自行填写" | "知识库核对";

const first: PreviewText = {
  question: "下午几点起能打 0000-2186415 订晚餐？",
  page: "晚餐订位请拨 0000-2186415。晚市十七点半迎客。",
  knowledge: "晚餐订位专线 0000-2186415 每天下午三点起接听。",
};
const initial: Record<Mode, PreviewText> = {
  接听时间: first,
  跨周预约: {
    question: "周五晚上八点打 0000-2186415 订下周的位子，还接电话吗？",
    page: "订位电话 0000-2186415 每天从上午十点接到晚上九点，可预约本周和下周的餐位。",
    knowledge: "堂食预订热线 0000-2186415 接听时间为每日10:00至21:00，受理本周及下一周的预约。",
  },
  资料冲突: { ...first, page: "晚餐订位专线 0000-2186415 每天16:00起接听。" },
  鼠标电池: {
    question: "汀狐 K46 无线鼠标需要几节几号电池？",
    page: "汀狐 K46S 无线鼠标使用一节五号电池。",
    knowledge: "汀狐 K46 无线鼠标由两节七号（AAA）电池供电。",
  },
  自行填写: { question: "", page: "", knowledge: "" },
  知识库核对: { question: "", page: "", knowledge: "" },
};
const fields = [
  { key: "question", label: "顾客问题", hint: "填写顾客的完整问题，至少两个字", limit: 300 },
  { key: "page", label: "网页摘录", hint: "粘贴当前网页上与问题有关的原文", limit: 1500 },
  { key: "knowledge", label: "已核实的知识摘录", hint: "粘贴已核实的服务说明、产品资料或规则原文", limit: 1500 },
] as const;

function validLayer(layer?: PreviewLayer) {
  return typeof layer?.sufficient === "boolean"
    && Array.isArray(layer.reasons) && layer.reasons.every(reason => typeof reason === "string")
    && Array.isArray(layer.checks) && layer.checks.every(check =>
      typeof check?.label === "string" && typeof check.value === "string" && typeof check.ok === "boolean");
}

function SourceReview({ label, text, layer }: { label: string; text: string; layer: PreviewLayer }) {
  return (
    <div className="min-w-0 rounded-2xl border border-line p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-medium">{label}</h4>
        <span className="dg-tag text-xs" data-level={layer.sufficient ? undefined : "中"}>
          {layer.sufficient ? "证据充分" : "证据不足"}
        </span>
      </div>
      <blockquote className="my-3 border-l-2 border-gold pl-3 whitespace-pre-wrap">{text}</blockquote>
      {layer.checks.length > 0 && (
        <dl>
          {layer.checks.map((check, index) => (
            <div className="dg-preview-check" key={index}>
              <dt className="text-pine">{check.label}</dt>
              <dd>{check.value || "—"}</dd>
              <dd className={check.ok ? "text-pine" : "text-[#91411f]"}>{check.ok ? "已核实" : "待核实"}</dd>
            </div>
          ))}
        </dl>
      )}
      {layer.reasons.length > 0 && (
        <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-[#824121]">
          {layer.reasons.map((reason, index) => <li key={index}>{reason}</li>)}
        </ul>
      )}
    </div>
  );
}

type Reference = { text: PreviewText; result: EvidenceResult };

function Comparison({ reference, text, result, restore, cancel }: {
  reference: Reference; text: PreviewText; result?: EvidenceResult; restore: () => void; cancel: () => void;
}) {
  const old = reference.result;
  const checked = result && result !== old;
  const changed = checked && (result.verdict !== old.verdict || result.title !== old.title
    || result.proposes_change !== old.proposes_change || result.conflict !== old.conflict);
  const versions = [
    { name: "对照版", page: reference.text.page, review: old },
    { name: "当前版", page: text.page, review: checked ? result : undefined },
  ];
  return (
    <section aria-label="同题对照" className="space-y-3 rounded-2xl border border-line p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-display text-base font-semibold">同题对照</h3>
        <div className="flex flex-wrap gap-x-4">
          <button type="button" className="dg-link" onClick={restore}>还原对照原文</button>
          <button type="button" className="dg-link" onClick={cancel}>取消对照</button>
        </div>
      </div>
      <p className="text-xs leading-5 text-pine">
        仅在本页临时对照，不代表平台推荐变化。更换商家、练习或修改问题、知识摘录会清除对照。
      </p>
      <p role="status" className="flex flex-wrap gap-2 text-xs">
        <span className="dg-tag">{text.page === reference.text.page ? "网页文字未变化" : "网页文字已变化"}</span>
        {checked && <span className="dg-tag">{changed ? "核对结论已变化" : "核对结论未变化"}</span>}
      </p>
      <div className="grid gap-3 md:grid-cols-2">
        {versions.map(({ name, page, review }) => (
          <div key={name} className="min-w-0 rounded-xl bg-jade/30 p-3">
            <p className="text-xs text-pine">{name}</p>
            <h4 className="font-semibold">{review?.title ?? "待重新核对"}</h4>
            <p className="text-xs leading-5">{review?.explanation ?? "可手动编辑网页摘录，再点“核对这道题”。"}</p>
            <blockquote className="mt-2 border-t border-line pt-2 whitespace-pre-wrap">
              {page || "尚未填写网页摘录"}
            </blockquote>
          </div>
        ))}
      </div>
    </section>
  );
}

function Review({ result, text, scope, onCompare }: {
  result: EvidenceResult; text: PreviewText; scope: string; onCompare?: () => void;
}) {
  const tone = result.conflict ? "conflict" : result.proposes_change ? "change"
    : result.verdict === "covered" ? "covered" : "review";
  return (
    <section aria-label="核对结果" className="space-y-3">
      <div className="dg-preview-decision" data-tone={tone}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs leading-5">{scope} · 核对结果</p>
          {onCompare && <button type="button" className="dg-link rounded-full border border-line bg-card px-3 py-1"
            onClick={onCompare}>设为对照</button>}
        </div>
        <h3 className="mt-1 font-display text-lg font-semibold">{result.title}</h3>
        <p>{result.explanation}</p>
        <p className="mt-2 border-t border-current/15 pt-2"><strong className="mr-3">下一步</strong>{result.next_step}</p>
      </div>
      <p className="font-medium">{text.question}</p>
      <div className="grid items-start gap-3 md:grid-cols-2">
        <SourceReview label="网页原文" text={text.page} layer={result.site} />
        <SourceReview label="知识原文" text={text.knowledge} layer={result.knowledge} />
      </div>
    </section>
  );
}

type PreviewProps = {
  merchant: Merchant;
  answerQuestion?: string;
  handoff?: { question: string; merchantId: string; seq: number };
};

export function EvidencePreview({ merchant, handoff, answerQuestion }: PreviewProps) {
  const [params] = useSearchParams();
  const fixed = answerQuestion !== undefined;
  const carried = answerQuestion ?? (handoff?.merchantId === merchant.id ? handoff.question : "");
  const startOpen = !!carried || params.get("review") === "preview";
  const panel = useRef<HTMLDetailsElement>(null);
  const [mode, setMode] = useState<Mode>(carried ? "知识库核对" : "接听时间");
  const [drafts, setDrafts] = useState(() => carried ? {
    ...initial, 知识库核对: { ...initial.知识库核对, question: carried },
  } : initial);
  const [result, setResult] = useState<EvidenceResult | LinkedEvidence>();
  const [picker, setPicker] = useState<PreviewChoices["layer"]>();
  const [item, setItem] = useState<PreviewSource>();
  const [passage, setPassage] = useState<PreviewSource>();
  const [reference, setReference] = useState<Reference>();
  const output = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  const text = drafts[mode];
  const custom = mode === "自行填写";
  const linked = mode === "知识库核对";
  const edited = text !== initial[mode];
  const scope = linked ? merchant.name + " · 已确认知识第 " + item?.version + " 版"
    : custom ? merchant.name + " · 临时摘录" : (edited ? "改编练习 · " : "虚构练习 · ") + mode;
  const ready = (!fixed || (linked && passage && text.question === answerQuestion))
    && (!linked || (item && text.knowledge === item.content)) && fields.every(({ key, limit }) =>
    [...text[key]].length <= limit && [...text[key].trim()].length >= (key === "question" ? 2 : 1));

  useEffect(() => () => pending.current?.abort(), []);

  useEffect(() => {
    if (!startOpen || !panel.current) return;
    panel.current.open = true;
    panel.current.scrollIntoView({ block: "start" });
  }, [startOpen]);

  useEffect(() => {
    if (result) {
      output.current?.focus({ preventScroll: true });
      output.current?.scrollIntoView({ block: "start" });
    }
  }, [result, reference]);

  function invalidate() {
    pending.current?.abort();
    pending.current = null;
    setResult(undefined);
    setError("");
    setBusy(false);
  }

  function update(next: PreviewText, keepReference = false) {
    invalidate();
    if (!keepReference) setReference(undefined);
    setDrafts({ ...drafts, [mode]: next });
  }

  function select(name: Mode) {
    invalidate();
    setReference(undefined);
    setMode(name);
  }

  function choose(record: PreviewSource) {
    if (picker === "knowledge") {
      setItem(record);
      update({ ...text, knowledge: record.content });
    } else if (picker === "site") {
      setPassage(record);
      update({ ...text, page: record.content });
    }
    setPicker(undefined);
  }

  function reset() {
    if (linked) {
      setItem(undefined);
      setPassage(undefined);
    }
    update(fixed ? { ...initial[mode], question: answerQuestion } : initial[mode]);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!ready || pending.current) return;
    const request = new AbortController();
    pending.current = request;
    setBusy(true);
    setError("");
    setResult(undefined);
    try {
      const response = linked && item
        ? await previewLinked(merchant.id, text, item, passage, request.signal)
        : await previewEvidence({ merchant_id: merchant.id, ...text }, request.signal);
      if (request.signal.aborted) return;
      if (response?.merchant_id !== merchant.id) throw new Error("未能核对当前商家，请重新提交。");
      if (!validLayer(response.site) || !validLayer(response.knowledge)
          || ![response.title, response.explanation, response.next_step, response.verdict].every(s => typeof s === "string")
          || typeof response.conflict !== "boolean" || typeof response.proposes_change !== "boolean") {
        throw new Error("核对结果不完整，请重试。");
      }
      setResult(response);
    } catch (err) {
      if (!request.signal.aborted) {
        if (linked) {
          setReference(undefined);
          setItem(undefined);
          setPassage(undefined);
          setDrafts({ ...drafts, 知识库核对: { ...initial.知识库核对, question: text.question,
            page: passage ? "" : text.page } });
        }
        setError(errorText(err));
      }
    } finally {
      if (pending.current === request) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <details className="dg-panel dg-preview" ref={panel}>
      <summary aria-label="单题核对">
        <span className="font-display text-lg font-semibold">单题核对</span>
        <span className="text-xs leading-5 text-pine">对照网页和已核实的资料，判断能否回答顾客的问题</span>
      </summary>
      <form autoComplete="off" onSubmit={submit} className="mt-4 space-y-3 border-t border-line pt-4">
        {!fixed && <div className="dg-preview-choices" role="group" aria-label="选择核对材料">
          <button type="button" aria-pressed={linked} onClick={() => select("知识库核对")}>知识库核对</button>
          <button type="button" aria-pressed={custom} onClick={() => select("自行填写")}>自行填写</button>
          <span className="text-xs text-pine">虚构练习</span>
          {exercises.map(name => (
            <button key={name} type="button" aria-pressed={mode === name} onClick={() => select(name)}>{name}</button>
          ))}
        </div>}
        <p className="text-xs leading-5 text-pine">
          {fixed && "问题取自这条监测记录。先选网页和知识，再试改网页摘录。"}
          {linked || custom ? "当前商家为" + merchant.name + "。" : "练习内容与当前商家无关。"}
          {linked ? "只核对所选资料，每次提交重新检查版本和时效。更换来源会清除对照。" : ""}
          请仅填写同一商家已获使用许可的摘录，勿输入私人信息。来源、归属和时效需自行核实。
        </p>
        <div className="grid gap-3 md:grid-cols-2">
          {fields.map(({ key, label, hint, limit }) => {
            const count = [...text[key]].length;
            const invalid = count > limit || (count > 0 && [...text[key].trim()].length < (key === "question" ? 2 : 1));
            return (
              <div key={key} className={key === "question" ? "dg-field md:col-span-2" : "dg-field"}>
                <span className="flex flex-wrap items-center justify-between gap-x-2">
                  <label htmlFor={"preview-" + key}>{label}</label>
                  <span className={invalid ? "text-[#91411f]" : ""}>
                    {invalid && (count > limit ? "已超出字数 " : key === "question" ? "至少两个字 " : "请填写原文 ")}
                    {count} / {limit}
                  </span>
                </span>
                {linked && key !== "question" && (
                  <div className="flex min-h-8 flex-wrap items-center gap-x-4 text-sm">
                    <button type="button" className="dg-link" disabled={busy}
                      onClick={() => setPicker(key === "knowledge" ? "knowledge" : "site")}>
                      {key === "knowledge" ? "选择已确认知识" : "选择已采集网页"}
                    </button>
                    {key === "page" && passage && !fixed && (
                      <button type="button" disabled={busy} className="dg-link"
                        onClick={() => { setPassage(undefined); update({ ...text, page: "" }); }}>
                        改为手填
                      </button>
                    )}
                  </div>
                )}
                <textarea id={"preview-" + key} aria-label={label} aria-invalid={invalid} required spellCheck={false}
                  readOnly={(linked && key === "knowledge") || (fixed && (key === "question" || !passage))}
                  className="read-only:bg-jade/35"
                  rows={key === "question" ? 2 : 3} value={text[key]}
                  placeholder={linked && key === "knowledge" ? "请从本商家的已确认资料中选择一条"
                    : fixed && key === "page" && !passage ? "请从本商家已采集网页中选择一段" : hint}
                  onChange={event => update({ ...text, [key]: event.target.value }, key === "page")} />
                {linked && key === "knowledge" && item && <SourceStamp source={item} />}
                {linked && key === "page" && (passage ? (
                  <div className="text-xs leading-5 text-pine">
                    <p>{text.page.trim() === passage.content.trim() ? "已采集原文" : "本页临时改稿，未改变采集记录"}</p>
                    <SourceStamp source={passage} />
                  </div>
                ) : !fixed && <p className="text-xs text-pine">手填网页仅作模拟，系统无法验证其出处。</p>)}
              </div>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button type="submit" className="dg-primary" disabled={!ready || busy}>
            {busy ? "正在核对…" : "核对这道题"}
          </button>
          {edited && <button type="button" className="dg-link" onClick={reset}>
            {fixed ? "清空资料" : custom || linked ? "清空填写" : "恢复原题"}
          </button>}
          <p className="text-xs leading-5 text-pine">仅提交到本服务临时核对，不写入业务库，不自动发布。</p>
        </div>
        {error && <Alert>{error}</Alert>}
        {(result || reference) && (
          <div ref={output} tabIndex={-1} className="scroll-mt-20 space-y-3">
            {linked && result && "checked_at" in result && (
              <p className="text-xs leading-5 text-pine">
                {new Date(result.checked_at).toLocaleString("zh-CN", { hour12: false })} 已复核所选资料。
                {result.page_origin === "captured" ? "网页来自采集原文。" : result.page_origin === "draft"
                  ? "网页为采集原文的临时改稿。" : "网页为手填模拟。"}
                只代表核对当时的状态。
              </p>
            )}
            {reference && <Comparison reference={reference} text={text} result={result}
              restore={() => update(reference.text, true)} cancel={() => setReference(undefined)} />}
            {result && <Review result={result} text={text} scope={scope}
              onCompare={reference ? undefined : () => setReference({ text, result })} />}
          </div>
        )}
      </form>
      {picker && <PreviewPicker merchant={merchant} layer={picker} choose={choose} cancel={() => setPicker(undefined)} />}
    </details>
  );
}
