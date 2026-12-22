import { apiRequest } from "./http";

export type Intake = {
  kind: "hours" | "mouse" | "quantity"; brand: string; practice: boolean;
  page_url: string; page_text: string; anchor: string;
  source_url: string; source_text: string; quote: string;
  valid_from: string; valid_until: string;
  site: "unknown" | "missing" | "present";
  kb: boolean | null; retrieval: boolean | null; context: boolean | null;
  verifier: string; page_ref: string; source_ref: string;
  page_confirmed: boolean; source_confirmed: boolean; fact_confirmed: boolean;
};

export type Material = {
  page: {
    document_id: string; text: string; source_url: string;
    copy_scope?: { kind: "hours" | "mouse"; brand: string; region: string; branch?: string;
      model?: string; variant?: string; sku?: string };
  };
  case: {
    merchant_id: string; product_id: string; as_of: string;
    intake?: Pick<Intake, "brand" | "verifier" | "page_ref" | "source_ref">;
    anchor?: { text: string };
    layers?: Pick<Intake, "site" | "kb" | "retrieval" | "context">;
    atom: { condition: string; attribute: string };
    evidence?: { source_url: string; evidence_span: { quote: string }; source_text: string; valid_from: string; valid_until: string };
  };
  question: string;
};
export type Preview = {
  preview_id: string;
  proposal: {
    synthetic: boolean;
    action: "edit" | "internal_fix" | "collect" | "noop" | "abstain";
    reason: string;
    patch: null | { before: string; after: string; evidence_span: { quote: string }; source_url: string };
  };
};
type Observation = {
  text: string; hash: string; matches: string[]; terms: string[]; exact_quote: boolean;
};
export type Decision = Preview & {
  operation: "accept" | "reject" | "undo";
  recorded_at: string;
  review: { reviewer_id: string };
  acceptance_receipt?: string | null;
  before: Observation;
  after: Observation;
  restored: Observation | null;
};

export type Archive = { material: Material } & (
  { preview: Preview; records?: never } | { records: Decision[]; preview?: never }
);
export type Replay = {
  material: Material; preview: Preview; records: Decision[];
  mode: "decision" | "diagnosis"; reviewer: string; can_undo: boolean; checks: string[];
};

export type Retest = {
  method: string; question: string;
  rows: {
    stage: "before" | "after" | "restored";
    count: number; ties: number; contains_quote: boolean | null;
    hit: { text: string; start: number; end: number; score: number } | null;
  }[];
};

const root = "/api/research/review";
export const prepare = (input: Intake) => apiRequest<{ material: Material; preview: Preview }>(root + "/prepare", {
  method: "POST", body: JSON.stringify(input),
}, "无法核对所填内容。");

export const retest = (material: Material, records: Decision[]) => apiRequest<Retest>(root + "/retest", {
  method: "POST", body: JSON.stringify({ material, records }, (key, value) =>
    key === "acceptance_receipt" ? undefined : value),
}, "同题检索失败。");

export const replay = (archive: Archive) => apiRequest<Replay>(root + "/replay", {
  method: "POST", body: JSON.stringify(archive),
}, "记录复算失败。");
export const getSamples = (signal: AbortSignal) =>
  apiRequest<Material[]>(root + "/samples?extended=true", { signal }, "无法读取练习材料。");

export const inspect = (material: Material) => apiRequest<Preview>(root + "/preview", {
  method: "POST", body: JSON.stringify(material),
}, "副本预览失败。");

export const decide = (material: Material, preview: Preview, reviewer: string,
  action: Decision["operation"], accepted?: Decision) => apiRequest<Decision>(root + "/decide", {
  method: "POST",
  body: JSON.stringify({ material, preview_id: preview.preview_id, reviewer, action,
    candidate_hash: accepted?.after.hash, candidate_text: accepted?.after.text,
    acceptance_receipt: accepted?.acceptance_receipt }),
}, "复核未完成。");
