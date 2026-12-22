import { useEffect, useRef, useState, type FormEvent } from "react";
import { previewEvidence, type EvidenceResult, type PreviewLayer, type PreviewText } from "../api/degeo";
import type { Merchant } from "../api/merchants";
import { Alert } from "./ui";
import { errorText } from "./useResource";

const exercises = ["接听时间", "跨周预约", "资料冲突", "鼠标电池"] as const;
type Mode = typeof exercises[number] | "自行填写";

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

function Review({ result, text, scope }: { result: EvidenceResult; text: PreviewText; scope: string }) {
  const section = useRef<HTMLElement>(null);
  useEffect(() => {
    section.current?.focus({ preventScroll: true });
    section.current?.scrollIntoView({ block: "start" });
  }, []);
  const tone = result.conflict ? "conflict" : result.proposes_change ? "change"
    : result.verdict === "covered" ? "covered" : "review";
  return (
    <section ref={section} tabIndex={-1} aria-label="核对结果" className="scroll-mt-20 space-y-3">
      <div className="dg-preview-decision" data-tone={tone}>
        <p className="text-xs leading-5">{scope} · 核对结果</p>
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

export function EvidencePreview({ merchant }: { merchant: Merchant }) {
  const [mode, setMode] = useState<Mode>("接听时间");
  const [drafts, setDrafts] = useState(initial);
  const [result, setResult] = useState<EvidenceResult>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  const text = drafts[mode];
  const custom = mode === "自行填写";
  const edited = text !== initial[mode];
  const scope = custom ? merchant.name + " · 临时摘录" : (edited ? "改编练习 · " : "虚构练习 · ") + mode;
  const ready = fields.every(({ key, limit }) =>
    [...text[key]].length <= limit && [...text[key].trim()].length >= (key === "question" ? 2 : 1));

  useEffect(() => () => pending.current?.abort(), []);

  function invalidate() {
    pending.current?.abort();
    pending.current = null;
    setResult(undefined);
    setError("");
    setBusy(false);
  }

  function update(next: PreviewText) {
    invalidate();
    setDrafts({ ...drafts, [mode]: next });
  }

  function select(name: Mode) {
    invalidate();
    setMode(name);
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
      const response = await previewEvidence({ merchant_id: merchant.id, ...text }, request.signal);
      if (request.signal.aborted) return;
      if (response?.merchant_id !== merchant.id) throw new Error("未能核对当前商家，请重新提交。");
      if (!validLayer(response.site) || !validLayer(response.knowledge)
          || ![response.title, response.explanation, response.next_step, response.verdict].every(s => typeof s === "string")
          || typeof response.conflict !== "boolean" || typeof response.proposes_change !== "boolean") {
        throw new Error("核对结果不完整，请重试。");
      }
      setResult(response);
    } catch (err) {
      if (!request.signal.aborted) setError(errorText(err));
    } finally {
      if (pending.current === request) {
        pending.current = null;
        setBusy(false);
      }
    }
  }

  return (
    <details className="dg-panel dg-preview">
      <summary aria-label="单题核对">
        <span className="font-display text-lg font-semibold">单题核对</span>
        <span className="text-xs leading-5 text-pine">对照网页和已核实的资料，判断能否回答顾客的问题</span>
      </summary>
      <form autoComplete="off" onSubmit={submit} className="mt-4 space-y-3 border-t border-line pt-4">
        <div className="dg-preview-choices" role="group" aria-label="选择核对材料">
          <button type="button" aria-pressed={custom} onClick={() => select("自行填写")}>自行填写</button>
          <span className="text-xs text-pine">虚构练习</span>
          {exercises.map(name => (
            <button key={name} type="button" aria-pressed={mode === name} onClick={() => select(name)}>{name}</button>
          ))}
        </div>
        <p className="text-xs leading-5 text-pine">
          {custom ? "当前商家为" + merchant.name + "。" : "练习内容与当前商家无关。"}
          请仅填写同一商家已获使用许可的摘录，勿输入私人信息。来源、归属和时效需自行核实。
        </p>
        <div className="grid gap-3 md:grid-cols-2">
          {fields.map(({ key, label, hint, limit }) => {
            const count = [...text[key]].length;
            const invalid = count > limit || (count > 0 && [...text[key].trim()].length < (key === "question" ? 2 : 1));
            return (
              <label key={key} className={key === "question" ? "dg-field md:col-span-2" : "dg-field"}>
                <span className="flex flex-wrap justify-between gap-x-2">
                  <span>{label}</span>
                  <span className={invalid ? "text-[#91411f]" : ""}>
                    {invalid && (count > limit ? "已超出字数 " : key === "question" ? "至少两个字 " : "请填写原文 ")}
                    {count} / {limit}
                  </span>
                </span>
                <textarea aria-label={label} aria-invalid={invalid} required spellCheck={false}
                  rows={key === "question" ? 2 : 3} placeholder={hint} value={text[key]}
                  onChange={event => update({ ...text, [key]: event.target.value })} />
              </label>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <button type="submit" className="dg-primary" disabled={!ready || busy}>
            {busy ? "正在核对…" : "核对这道题"}
          </button>
          {edited && <button type="button" className="dg-link" onClick={() => update(initial[mode])}>
            {custom ? "清空填写" : "恢复原题"}
          </button>}
          <p className="text-xs leading-5 text-pine">仅提交到本服务临时核对，不写入业务库，不自动发布。</p>
        </div>
        {error && <Alert>{error}</Alert>}
        {result && <Review result={result} text={text} scope={scope} />}
      </form>
    </details>
  );
}
