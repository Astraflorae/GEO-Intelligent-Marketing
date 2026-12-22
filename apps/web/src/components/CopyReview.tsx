import { useEffect, useRef, useState } from "react";
import { decide, getSamples, inspect, prepare, replay, type Decision, type Intake, type Material, type Preview, type Replay } from "../api/copyReview";
import { parseCopyFile, prepareReplay } from "../degeo/copy";
import { CopyIntake } from "./CopyIntake";
import { CopyRetest } from "./CopyRetest";

const titles: Record<string, string> = {
  "jia-family": "青铃小馆 · 周末儿童餐椅",
  "yi-menu": "云芽面屋 · 素食套餐",
  "bing-order": "豆灯粥铺 · 预约取餐",
  "sun-hours": "晴葵茶屋柳影店 · 周末堂食",
  "wood-bluetooth": "木梢 WF-31 · 蓝牙",
  "wood-receiver": "木梢 WF-42 · USB-A 接收器",
  "sun-hours-conflict": "晴葵茶屋杏桥店 · 时间冲突",
  "wood-limited": "木梢 WF-35 · 工程样机限制",
};
const actions = {
  edit: "原文缺少一项有据可查的事实，请核对补充内容。",
  noop: "原文已有依据，保留原文。",
  internal_fix: "优先排查内部处理流程，保留原文。",
  collect: "证据不完整，先补齐来源和处理记录。",
  abstain: "事实或适用范围未通过校验，暂缓修改。",
};
const reasons: Record<string, string> = {
  site_unknown: "请先核实目标页是否写明这项事实。",
  site_evidence_mismatch: "未能在目标页唯一定位该原句，请人工核对。",
  unobserved_layer: "请依次核对知识库、检索结果和回答上下文中的证据。",
  stale_or_disputed_metadata: "资料存在争议、已失效或尚未生效。",
  retrieval_gap: "检索未返回该事实。",
  context_gap: "回答时未收到这条证据。",
  extraction_gap: "知识库没有提取到这条证据。",
  stale_evidence: "证据已过期或尚未生效。",
  entity_mismatch: "商家或产品与证据不一致。",
  unsupported_completion_strategy: "此材料未匹配整数数量、门店时段或鼠标连接方式的核查规则。",
  scope_mismatch: "门店、地区、型号、版本或货号无法一致绑定。",
  unsupported_scope_or_value: "时段、设备条件或连接方式超出了可核对范围。",
  question_scope_mismatch: "复测问题须与同一门店或产品、条件和核查属性完整对应。",
  check_existing_scope: "原文可能已有近义表述、冲突或额外限制，请人工核对全文。",
  noncanonical_evidence: "来源与单句说明、适用对象或原文哈希不符。请保留完整上下文和限制条件，交由人工复核。",
  uncertain_bound_or_negation: "原句带有否定、范围或适用条件限制。",
  unsupported_or_mismatched_atom: "证据与核查目标的值、方向或适用条件不一致。",
  unreviewed_evidence: "请补齐证据的审核和使用许可。",
  possible_existing_claim: "原文可能已说明同一事实或存在冲突，请核对已有表述。",
  qualified_evidence_context: "来源上下文有失效提示、适用限制或数量歧义，请复核完整原文。",
};
const button = "rounded-full border border-pine px-4 py-2 text-sm text-pine hover:bg-white disabled:opacity-50";

function exportFile(name: string, data: unknown) {
  const link = document.createElement("a");
  const json = JSON.stringify(data, (key, value) => key === "acceptance_receipt" ? undefined : value, 2);
  const url = URL.createObjectURL(new Blob([json], { type: "application/json" }));
  link.href = url;
  link.download = name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "材料无法读取，请检查文件格式。";
}

type Selection = { material: Material; preview: Preview; report?: Replay; receipt?: string };

export function CopyReview() {
  const [samples, setSamples] = useState<Material[]>([]);
  const [current, setCurrent] = useState<Selection>();
  const recent = useRef<Decision | undefined>(undefined);
  const [archive, setArchive] = useState<File>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [file, setFile] = useState<File>();
  const [session, setSession] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    getSamples(request.signal).then((rows) => {
      if (!request.signal.aborted) setSamples(rows);
    }).catch((e) => { if (!request.signal.aborted) setError(errorText(e)); });
    return () => request.abort();
  }, []);

  function reset() {
    setCurrent(undefined);
    setError("");
    setFile(undefined);
    setArchive(undefined);
  }

  async function open(input: File | Material | Intake, saved = false) {
    if (busy) return false;
    setCurrent(undefined);
    setError("");
    setBusy(true);
    try {
      if ("practice" in input) {
        setCurrent(await prepare(input));
      } else if (saved && input instanceof File) {
        if (input.size > 8_000_000) throw new Error("记录文件超过 8 MB。");
        const payload = prepareReplay(await input.text(), recent.current);
        const report = await replay(payload);
        const receipt = report.can_undo ? payload.records?.[0]?.acceptance_receipt ?? undefined : undefined;
        setCurrent({ material: report.material, preview: report.preview, report, receipt });
      } else {
        if (input instanceof File && input.size > 512000) throw new Error("副本文件超过 512 KB。");
        const material = input instanceof File ? parseCopyFile(await input.text()) as Material : input;
        const preview = await inspect(material);
        setCurrent({ material, preview });
      }
      setSession((value) => value + 1);
      setFile(undefined);
      setArchive(undefined);
      return true;
    } catch (e) {
      setError(e instanceof SyntaxError ? "请选择有效的 JSON 文件。" : errorText(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  function sampleButton(sample: Material) {
    return (
      <button key={sample.page.document_id} type="button" disabled={busy}
        className={button + " aria-pressed:bg-pine aria-pressed:text-white"}
        aria-pressed={sample === current?.material} onClick={() => open(sample)}>
        {titles[sample.page.document_id] ?? sample.page.document_id}
      </button>
    );
  }
  const scoped = samples.filter((sample) => sample.page.copy_scope);
  return (
    <section aria-label="副本审核" className="max-w-5xl space-y-5">
      <div className="jade-glass-report space-y-3 p-5 text-sm [overflow-wrap:anywhere]">
        <h2 className="font-semibold text-pine">选择待核对的副本</h2>
        <CopyIntake samples={samples} busy={busy} reset={reset} submit={open} />
        <h3 className="border-t border-line pt-3 text-pine">用虚构门店练习</h3>
        <div className="flex flex-wrap gap-2">
          {samples.filter((sample) => !sample.page.copy_scope).map(sampleButton)}
        </div>
        {scoped.length > 0 && <details className="border-t border-line pt-3">
          <summary className="cursor-pointer text-pine">更多虚构练习 · 营业时段与鼠标连接方式</summary>
          <p className="my-3 text-xs leading-6 text-muted">
            对照同一家店的堂食时段，或同一款鼠标的版本、货号与使用条件。遇到原文冲突或额外限制，保留原文。
            这两类练习仅支持固定句式的简短页面和独立成文的单句来源。请勿删减实际来源以匹配样例。
          </p>
          <div className="flex flex-wrap gap-2">{scoped.map(sampleButton)}</div>
        </details>}
        <details className="border-t border-line pt-3">
          <summary className="cursor-pointer text-pine">导入获准副本</summary>
          <p className="my-3 text-xs leading-6 text-muted">
            选择包含页面、证据和问题的 JSON。文件会发给当前见引服务，请先确认拥有研究、保存和改编许可，且当前服务获准处理材料。不要上传个人隐私、密钥或留出题。复核人代号由本人填写，系统不核验身份。
          </p>
          <input type="file" accept=".json,application/json" aria-label="导入副本文件" className="max-w-full"
            disabled={busy} onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = "";
              reset();
              setFile(file);
            }} />
          {file && <p className="my-3 text-xs leading-6 text-pine">
            将向当前服务发送该文件的全部字段。请先检查 {file.name}，移除无关字段、个人信息和签名链接。
            <button type="button" className={button} disabled={busy} onClick={() => open(file)}>确认材料可用并预览</button>
          </p>}
          {!!samples.length && <button className="mt-2 text-xs text-pine underline" type="button"
            onClick={() => exportFile("synthetic-copy.json", samples[0])}>下载练习文件</button>}
          {current && scoped.includes(current.material) && <button className="ml-3 mt-2 text-xs text-pine underline"
            type="button" onClick={() => exportFile("synthetic-scope.json", current.material)}>下载当前练习文件</button>}
        </details>
        <details className="border-t border-line pt-3">
          <summary className="cursor-pointer text-pine">复算已保存的记录</summary>
          <p className="my-3 text-xs leading-6 text-muted">
            选择此前导出的复核或诊断记录（JSON，最大 8 MB）。确认后将把记录中的原文、证据和复核信息发送给当前见引服务。
            只选获准在此服务处理的文件，请先移除隐私、密钥和签名链接。刷新或离开审核页后，记录仅供查看。
          </p>
          <input type="file" accept=".json,application/json" aria-label="选择复核或诊断记录" className="max-w-full"
            disabled={busy} onChange={(event) => {
              reset();
              setArchive(event.currentTarget.files?.[0]);
              event.currentTarget.value = "";
              setError("");
            }} />
          {archive && <div className="mt-3 flex flex-wrap items-center gap-3 text-pine">
            <span>{archive.name}</span>
            <button type="button" className={button} disabled={busy} onClick={() => open(archive, true)}>确认授权并复算</button>
          </div>}
        </details>
      </div>
      {busy && <p role="status">正在核对原文、证据与适用范围…</p>}
      {error && <p role="alert" className="text-sm text-[#9a5a4a]">{error}</p>}
      {current && <Editor key={session} {...current} busy={busy} setBusy={setBusy}
        remember={(result) => { recent.current = result; }} />}
    </section>
  );
}

function Editor({ material, preview, report, receipt, busy, setBusy, remember }: Selection & {
  busy: boolean; setBusy: (state: boolean) => void; remember: (record?: Decision) => void;
}) {
  const [reviewer, setReviewer] = useState(report?.reviewer ?? "");
  const [record, setRecord] = useState<Decision | undefined>(report?.records.at(-1));
  const [accepted, setAccepted] = useState<Decision | undefined>(
    report?.records[0]?.operation === "accept" ? report.records[0] : undefined,
  );
  const [error, setError] = useState("");
  const { action, reason, patch, synthetic } = preview.proposal;
  const evidence = material.case.evidence;
  const intake = material.case.intake;
  const layers = material.case.layers;
  const observed = (value?: boolean | null) => value == null ? "未核实" : value ? "是" : "否";
  const article = useRef<HTMLElement>(null);
  useEffect(() => {
    if (intake) article.current?.scrollIntoView({ block: "start" });
  }, [intake]);
  const canUndo = record?.operation === "accept" && (!report || (report.can_undo && !!receipt));
  async function submit(operation: Decision["operation"]) {
    if (busy || (report && operation !== "undo") || (operation === "undo" && !canUndo)) return;
    setBusy(true);
    setError("");
    try {
      const previous = accepted && receipt ? { ...accepted, acceptance_receipt: receipt } : accepted;
      const result = await decide(material, preview, reviewer, operation, operation === "undo" ? previous : undefined);
      if (operation === "accept") {
        setAccepted(result);
        remember(result);
      }
      if (operation === "undo") remember();
      setRecord(result);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <article ref={article} className="jade-glass-report scroll-mt-4 space-y-4 break-words p-5 text-sm leading-7 [overflow-wrap:anywhere] sm:p-6">
      {report && <section className="rounded-xl border border-line bg-jade/50 p-4" role="status">
        <h3 className="font-semibold text-pine">{report.mode === "diagnosis" ? "诊断记录已复算" : "复核记录已复算"}</h3>
        <p>已核对{report.checks.join("、")}。</p>
        <p>复算不证明复核人身份、记录时间或使用授权。</p>
        {report.reviewer && <p>复核人代号（自报）　{report.reviewer}</p>}
        {(record?.restored && accepted ? [accepted, record] : report.records).map((row) => <p key={row.operation} className="text-xs text-muted">
          {{ accept: "通过", reject: "驳回", undo: "撤销" }[row.operation]}记录时间　<time dateTime={row.recorded_at}>{row.recorded_at}</time>
        </p>)}
        <p className="mt-2 text-xs text-pine">{canUndo
          ? "已核对本页最近一次通过的凭据，可撤销该副本。"
          : "只读记录。仅可在原页面与服务会话内撤销最近一次通过的副本。"}</p>
      </section>}
      <header>
        <p className="text-xs text-pine">{synthetic ? "虚构练习 · 不计入正式审核" : "导入副本 · 许可和身份由团队复核"}</p>
        <h2 className="mt-2 text-lg font-medium">{material.question}</h2>
        <p className="mt-2">本次只核对「{material.case.atom.condition} · {material.case.atom.attribute}」。问题中的其他要求需分别核实。</p>
        <p className="mb-2 text-xs leading-6 text-muted">商家 {intake?.brand ?? material.case.merchant_id} · 对象 {intake
          ? material.case.product_id.slice(0, 12) : material.case.product_id} · 核对日期 {material.case.as_of}</p>
        {intake && <div className="mb-3 rounded-xl border border-line p-3 text-xs leading-6">
          <p>{synthetic ? "模拟登记" : "自报登记"} · {intake.brand} · 核验人 {intake.verifier} · 目标页许可 {intake.page_ref} · 证据页许可 {intake.source_ref}</p>
          {layers && <p>目标页{layers.site === "missing" ? "缺少" : layers.site === "present" ? "已写明" : "未核实"}
           　· 已提取 {observed(layers.kb)} · 已命中 {observed(layers.retrieval)} · 已进入回答上下文 {observed(layers.context)}</p>}
          <p>请另行保管许可原件。登记和后续复核均不计入正式实验。</p>
          <button className="text-pine underline" type="button" onClick={() =>
            exportFile("copy-material-" + preview.preview_id.slice(0, 12) + ".json", material)}>下载含原文的录入材料</button>
        </div>}
        <p className="font-medium text-pine">{actions[action]}{reasons[reason]}</p>
      </header>
      <div className="grid gap-4 sm:grid-cols-2">
        <section>
          <h3 className="font-semibold text-pine">原文</h3>
          <p className="whitespace-pre-wrap">{material.page.text}</p>
          <p className="text-xs text-muted">{material.page.source_url}</p>
        </section>
        <section>
          <h3 className="font-semibold text-pine">证据原句</h3>
          <p>{evidence?.evidence_span?.quote ?? "缺少证据"}</p>
          <p className="text-xs text-muted">{evidence?.source_url}</p>
          {evidence?.source_text && <>
            <p className="mt-2 text-xs text-muted">适用期 {evidence.valid_from} 至 {evidence.valid_until}</p>
            <h3 className="mt-2 font-semibold text-pine">所附来源上下文</h3>
            <p className="whitespace-pre-wrap">{evidence.source_text}</p>
          </>}
        </section>
      </div>
      {patch && (
        <section className="rounded-xl border border-line bg-jade/50 p-4">
          <h3 className="font-semibold text-pine">建议在这句话后补充</h3>
          <p>{patch.before}<ins className="bg-white px-1 text-pine underline-offset-4">{patch.evidence_span.quote}</ins></p>
        </section>
      )}
      {patch && !record && !report && (
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex flex-wrap items-center gap-2 text-pine">复核人代号
            <input className="min-w-0 max-w-full rounded-xl border border-line bg-white px-3 py-1"
              placeholder={synthetic ? "例如 demo-01" : "输入团队代号"} value={reviewer} maxLength={60}
              disabled={busy} onChange={(event) => setReviewer(event.target.value)} />
          </label>
          <button type="button" className="rounded-full bg-ink px-5 py-2 text-white disabled:opacity-50"
            disabled={!reviewer.trim() || busy} onClick={() => submit("accept")}>通过并复测副本</button>
          <button type="button" disabled={!reviewer.trim() || busy} className={button} onClick={() => submit("reject")}>驳回并保留原文</button>
        </div>
      )}
      {error && <p role="alert" className="text-[#9a5a4a]">{error}</p>}
      {record && (
        <section aria-label="审核结果" aria-live="polite" className="space-y-3 border-t border-line pt-4">
          <h3 className="font-semibold text-pine">{record.restored ? "已撤销，原文校验通过" :
            record.operation === "reject" ? "已驳回，保留原文" : "已在副本补充原句"}</h3>
          <p className="whitespace-pre-wrap"><strong>当前副本全文　</strong>{(record.restored ?? record.after).text}</p>
          <div className="grid gap-3 sm:grid-cols-3">
            {[record.before, record.after, record.restored].map((row, i) => row && (
              <section key={i} className="rounded-xl border border-line p-3">
                <h4 className="text-pine">{["原文", "审核后", "撤销后"][i]}</h4>
                <p>命中问题词 {row.matches.length} / {row.terms.length}</p>
                <p>证据原句{row.exact_quote ? "已出现" : "未出现"}</p>
                <p className="text-xs text-muted">版本 {row.hash.slice(0, 12)}</p>
              </section>
            ))}
          </div>
          <p className="text-xs leading-6 text-muted">同题检查中文相邻双字和完整英文词的重合，并查找证据原句。仅反映本地文本变化，不衡量事实准确性或 AI 推荐效果。</p>
          <CopyRetest key={record.operation} material={material} records={record.restored && accepted ? [accepted, record] : [record]}
            busy={busy} setBusy={setBusy} />
          <div className="flex flex-wrap gap-3">
            {canUndo && <button type="button" className={button} disabled={busy}
              onClick={() => submit("undo")}>撤销并核对原文</button>}
            <button type="button" className={button} disabled={busy}
              onClick={() => exportFile("copy-review-" + preview.preview_id.slice(0, 12) + ".json", {
                material, records: record.restored ? [accepted, record] : [record],
              })}>保存含原文的复核记录</button>
          </div>
        </section>
      )}
      {!patch && <button type="button" className={button} onClick={() =>
        exportFile("copy-inspection.json", { material, preview })}>保存含原文的诊断记录</button>}
      <p className="text-xs leading-5 text-muted">仅本次会话有效。选择其他材料或离开前请按需保存。导出文件含原文和证据，请在授权范围内保管。</p>
    </article>
  );
}
