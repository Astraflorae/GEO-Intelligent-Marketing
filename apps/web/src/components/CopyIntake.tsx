import { useMemo, useRef, useState } from "react";
import type { Intake, Material } from "../api/copyReview";
import { checkIntake, emptyIntake, practiceIntake, sentences, unchecked } from "../degeo/intake";

const control = "mt-1 block w-full min-w-0 max-w-full rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink focus:outline-pine";
const button = "rounded-full border border-pine px-3 py-2 text-xs text-pine hover:bg-white disabled:opacity-50";
const group = "grid min-w-0 gap-4 rounded-2xl border border-line p-4";
const two = "grid min-w-0 gap-4 sm:grid-cols-2";
const samplesById: Record<string, string> = {
  "sun-hours": "门店时段", "jia-family": "儿童餐椅", "wood-bluetooth": "鼠标蓝牙", "wood-receiver": "鼠标接收器",
};
const limits = {
  hours: "限中国门店周末或工作日的堂食时段。位置句须写全品牌和分店，来源全文须为一条完整时段说明。",
  quantity: "限周末、工作日、平日或节假日的儿童餐椅或停车位数量。两篇正文须明确同一品牌，原句须写明条件、数量和单位。",
  mouse: "限中国版无线鼠标的蓝牙或配套接收器。位置句须写全品牌、型号、版本和货号，来源全文须为一条含设备条件的说明。",
};
const layerLabels = { kb: "知识库已提取", retrieval: "检索已命中", context: "回答已收到证据" };
const checks = {
  page_confirmed: "我已核对目标页全文，许可覆盖研究、本地保存、副本改编及当前服务处理。",
  source_confirmed: "我已核对证据页全文，许可同样覆盖研究、本地保存、副本改编及当前服务处理。",
  fact_confirmed: "证据来自商家独立的第一方资料。我已核实主体、版本、条件和有效期一致，未发现冲突。",
};

type Change = (fields: Partial<Intake>) => void;

function CopyText({ source, draft, change }: { source: boolean; draft: Intake; change: Change }) {
  const [url, text, choice] = source
    ? ["source_url", "source_text", "quote"] as const : ["page_url", "page_text", "anchor"] as const;
  const name = source ? "证据页" : "目标页";
  const content = draft[text];
  const options = useMemo(() => sentences(content), [content]);
  return (
    <div className="min-w-0 space-y-3">
      <label className="block">{name}网址
        <input aria-label={name + "网址"} type="url" required className={control} value={draft[url]} placeholder="https://…"
          onChange={event => change({ [url]: event.target.value })} />
      </label>
      <label className="block">{name}全文
        <textarea aria-label={name + "全文"} className={control + " min-h-28"} rows={4} required spellCheck={false} value={content}
          onChange={event => change({ [text]: event.target.value, [choice]: "" })} />
      </label>
      <label className="block">{source ? "支持这项事实的原句" : "建议在哪句后补充"}
        <select aria-label={source ? "支持这项事实的原句" : "建议在哪句后补充"}
          className={control} value={draft[choice]} required onChange={event => change({ [choice]: event.target.value })}>
          <option value="">请选择完整原句</option>
          {options.map(sentence => <option key={sentence} value={sentence}>{sentence}</option>)}
        </select>
      </label>
      {content && !options.length && <p className="text-xs text-muted">未找到唯一且以中文句号结束的句子，请保留原文交人工核对。</p>}
      {draft[choice] && <p className="border-l-2 border-pine pl-3 text-xs leading-6 text-pine">{draft[choice]}</p>}
    </div>
  );
}

export function CopyIntake({ samples, busy, reset, submit }: {
  samples: Material[]; busy: boolean; reset: () => void; submit: (data: Intake) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState<Intake>(emptyIntake);
  const [warning, setWarning] = useState("");
  const panel = useRef<HTMLDetailsElement>(null);
  const change: Change = (patch) => {
    reset();
    setWarning("");
    const changedMaterial = ["kind", "brand", "page_text", "page_url", "source_text", "source_url", "quote",
      "valid_from", "valid_until"].some(key => key in patch);
    const observations = changedMaterial ? { site: "unknown" as const, kb: null, retrieval: null, context: null } : {};
    setDraft(prev => ({ ...prev, ...observations, ...patch, ...unchecked }));
  };
  const ready = draft.page_confirmed && draft.source_confirmed && draft.fact_confirmed;
  const practice = draft.practice;
  function field(label: string, key: "brand" | "verifier" | "page_ref" | "source_ref" | "valid_from" | "valid_until") {
    return <label className="block min-w-0">{label}
      <input aria-label={label} type={key.startsWith("valid_") ? "date" : "text"} required maxLength={key === "brand" ? 16 : 60}
        value={draft[key]} className={control} onChange={event => change({ [key]: event.target.value })} />
    </label>;
  }
  return (
    <details ref={panel} className="border-t border-line pt-3">
      <summary className="cursor-pointer font-medium text-pine">直接录入获准副本</summary>
      <form autoComplete="off" onSubmit={async event => {
        event.preventDefault();
        const warning = checkIntake(draft);
        setWarning(warning);
        if (warning || busy) return;
        if (await submit(draft)) {
          if (panel.current) panel.current.open = false;
          setDraft(prev => ({ ...prev, ...unchecked }));
        }
      }}>
        <fieldset disabled={busy} className="mt-3 min-w-0 space-y-4 leading-6">
          <p className="text-xs text-muted">请先确认两份全文均获准在当前服务处理。只粘贴原文，不填个人信息、凭证或留出题。页面不会访问网址。提交预览才会发送内容。</p>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-muted">换用虚构资料练习</span>
            {samples.filter(m => samplesById[m.page.document_id]).map(m =>
              <button key={m.page.document_id} type="button" className={button}
                onClick={() => change(practiceIntake(m))}>{samplesById[m.page.document_id]}</button>)}
            <button type="button" className="px-2 py-1 text-xs text-pine underline" onClick={() => change(emptyIntake)}>清空并填写获准资料</button>
          </div>
          <div className={group}>
            <h3 className="font-semibold text-pine">1　{practice ? "虚构练习 · 不计入正式审核" : "核对品牌和资料范围"}</h3>
            <div className={two}>
              <label>核对事项
                <select className={control} value={draft.kind} onChange={event => change({ kind: event.target.value as Intake["kind"] })}>
                  <option value="hours">门店营业时段</option><option value="quantity">餐椅或车位数量</option>
                  <option value="mouse">鼠标连接方式</option>
                </select>
              </label>
              {field("品牌名", "brand")}
            </div>
            <p className="text-xs text-muted">{limits[draft.kind]}仅支持部分固定句式。请勿为了匹配规则而删改任何一份材料。</p>
          </div>
          <div className={group}>
            <h3 className="font-semibold text-pine">2　选择修改位置与证据</h3>
            <p className="text-xs text-muted">请使用同一网站的两个独立页面。系统按原句生成复测问题，自动记录版本和位置。</p>
            <div className={two}>
              <CopyText source={false} draft={draft} change={change} />
              <CopyText source draft={draft} change={change} />
              {field("证据生效日", "valid_from")}{field("证据有效至", "valid_until")}
            </div>
          </div>
          <div className={group}>
            <h3 className="font-semibold text-pine">3　核对现有处理记录</h3>
            <p className="text-xs text-muted">根据实际记录选择。没有记录就保留「未核实」，系统会提示补证。</p>
            <div className={two}>
              <label>目标页是否已有这项事实
                <select aria-label="目标页是否已有这项事实" className={control} value={draft.site}
                  onChange={event => change({ site: event.target.value as Intake["site"] })}>
                  <option value="unknown">未核实</option><option value="missing">确认缺少</option><option value="present">已经写明</option>
                </select>
              </label>
              {(["kb", "retrieval", "context"] as const).map(key => <label key={key}>{layerLabels[key]}
                <select aria-label={layerLabels[key]} className={control} value={String(draft[key])} onChange={event =>
                  change({ [key]: event.target.value === "null" ? null : event.target.value === "true" })}>
                  <option value="null">未核实</option><option value="true">是</option><option value="false">否</option>
                </select>
              </label>)}
            </div>
          </div>
          <div className={group}>
            <h3 className="font-semibold text-pine">4　{practice ? "模拟核对许可和事实" : "登记许可和事实核验"}</h3>
            <p className="text-xs text-muted">只填代号，凭证原件另行保管。系统不验证身份或授权真伪。修改前面任一项后需重新勾选。</p>
            <div className="grid min-w-0 gap-4 sm:grid-cols-3">
              {field("核验人代号", "verifier")}{field("目标页许可编号", "page_ref")}{field("证据页许可编号", "source_ref")}
            </div>
            {(["page_confirmed", "source_confirmed", "fact_confirmed"] as const).map(key =>
              <label key={key} className="flex cursor-pointer items-start gap-3 text-sm leading-6">
                <input type="checkbox" required checked={draft[key]} className="mt-1 size-4 shrink-0 accent-pine"
                  onChange={event => { reset(); setWarning(""); setDraft({ ...draft, [key]: event.target.checked }); }} />
                <span>{practice && "〔模拟〕"}{checks[key]}</span>
              </label>)}
            {warning && <p role="alert" className="text-sm text-[#9a5a4a]">{warning}</p>}
            <button type="submit" disabled={!ready || busy} className="justify-self-start rounded-full bg-pine px-5 py-2 text-white disabled:opacity-50">
              {practice ? "预览虚构练习" : "发送给当前服务并预览"}
            </button>
          </div>
        </fieldset>
      </form>
    </details>
  );
}
