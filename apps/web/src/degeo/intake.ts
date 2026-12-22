import type { Intake, Material } from "../api/copyReview";

export const unchecked = { page_confirmed: false, source_confirmed: false, fact_confirmed: false };
export const emptyIntake: Intake = {
  kind: "hours", brand: "", practice: false,
  page_url: "", page_text: "", anchor: "", source_url: "", source_text: "", quote: "",
  valid_from: "", valid_until: "", site: "unknown", kb: null, retrieval: null, context: null,
  verifier: "", page_ref: "", source_ref: "", ...unchecked,
};

// Practice cases keep the fixture text and the reserved .test domains.
// Their simulated dates span today so a fixed sample never becomes a real attestation.
export function practiceIntake(sample: Material, today = new Date()): Intake {
  const scope = sample.page.copy_scope;
  const source = sample.case.evidence!;
  const day = (offset: number) => new Date(today.getTime() + offset * 86400000).toISOString().slice(0, 10);
  return {
    ...emptyIntake, ...sample.case.layers, practice: true,
    kind: scope?.kind ?? "quantity", brand: scope?.brand ?? "青铃小馆",
    page_url: sample.page.source_url, page_text: sample.page.text, anchor: sample.case.anchor!.text,
    source_url: source.source_url, source_text: source.source_text, quote: source.evidence_span.quote,
    valid_from: day(-2), valid_until: day(2), verifier: "demo-01", page_ref: "demo-page", source_ref: "demo-note",
  };
}

// Selection always points to an unmodified substring. Ambiguous repetitions are not eligible.
export function sentences(text: string) {
  const seen = new Map<string, number>();
  for (const match of text.matchAll(/[^。！？\n\r]+[。！？\n\r]?/gu)) {
    const sentence = match[0];
    if (sentence.endsWith("。") && sentence.trimStart() === sentence && !/[<>]/.test(sentence))
      seen.set(sentence, (seen.get(sentence) ?? 0) + 1);
  }
  return Array.from(seen.keys()).filter((sentence) => seen.get(sentence) === 1);
}

function checkUrl(raw: string, practice: boolean) {
  let url: URL;
  try { url = new URL(raw); } catch { return; }
  if (!/^https?:\/\//i.test(raw) || /[?#@\\\s]|%(?:23|3f|40|5c)/i.test(raw) || url.username || url.password
    || url.hostname.replace(/\.$/, "").endsWith(".test") !== practice) return;
  return url;
}

function sensitive(value: string) {
  const plain = value.normalize("NFKC");
  return /password|passwd|authorization|api[_ -]?key|cookie|secret|access[_ -]?token|token\s*["']?\s*[:=]|密码|口令|密钥|身份证|private key|Bearer\s|sk-[A-Za-z0-9_-]{8,}/i.test(plain)
    || /https?:\/\/[^\s。]{0,2048}[?#@]|@|(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|(?<!\d)\d{17}[\dX](?!\d)/i.test(plain);
}

export function checkIntake(input: Intake) {
  if (!input.page_confirmed || !input.source_confirmed || !input.fact_confirmed)
    return "请逐项确认两份材料的许可和事实核验情况。";
  const page = checkUrl(input.page_url, input.practice);
  const source = checkUrl(input.source_url, input.practice);
  if (!page || !source) return input.practice
    ? "练习只使用 .test 示例链接，不能带账号、参数或片段。"
    : "请使用原始网页的完整 HTTP 或 HTTPS 地址，移除账号、参数和片段。真实资料不能使用 .test。";
  if (page.hostname !== source.hostname || page.pathname === source.pathname)
    return "两份材料须来自同一主机上的不同页面。请确认来源独立。";
  if (!/^[\u4e00-\u9fff]{2,16}$/u.test(input.brand)) return "本入口支持 2 至 16 个汉字的品牌名。";
  if (![input.page_ref, input.source_ref, input.verifier].every(v => /^[\u4e00-\u9fffA-Za-z0-9_.-]{1,60}$/u.test(v)))
    return "核验代号和许可编号限 1 至 60 个汉字、字母、数字、点、短横线或下划线。";
  if (!input.valid_from || !input.valid_until || input.valid_from > input.valid_until)
    return "请核对证据有效期的起止日期。";
  if (!input.anchor || !input.quote || !input.page_text.includes(input.anchor) || !input.source_text.includes(input.quote))
    return "请选择完整的插入位置和证据原句。不要为通过核对删改正文。";
  if (Object.values(input).some(value => typeof value === "string" && sensitive(value)))
    return "内容可能含联系方式、个人证件、密钥或带参数的链接，尚未发送。请改用已获准且不含敏感信息的完整材料。";
  if (new TextEncoder().encode(JSON.stringify(input)).length > 512000) return "材料超过 512 KB，无法发送。";
  return "";
}
