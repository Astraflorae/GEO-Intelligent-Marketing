import assert from "node:assert/strict";
import { buildGraph, filterGraph } from "./buildGraph.ts";

const payload = {
  merchant_id: "m1",
  merchant_name: "公牛",
  site: "https://www.gongniu.cn/",
  library_id: "l1",
  job_id: "j1",
  job_status: "running",
  job_step: "抓取",
  requested_url: "https://www.gongniu.cn/",
  current_url: "https://www.gongniu.cn/live",
  current_stage: "http",
  pages_found: 2,
  pages_done: 1,
  pages_running: 1,
  pages_ok: 1,
  pages_fail: 0,
  items_written: 1,
  item_total: 1,
  manual_count: 0,
  orphan_count: 0,
  processing: true,
  semantic_edges: 0,
  crawl_edges: 3,
  pages: [
    {
      id: "p1",
      url: "https://www.gongniu.cn/about",
      final_url: "https://www.gongniu.cn/about",
      title: "关于公牛",
      summary: "插座",
      status: "ok",
      error_message: "",
      extract_mode: "static",
      item_count: 1,
      kinds: { introduction: 1 },
    },
  ],
  conflicts: [],
};

const collapsed = buildGraph(payload, { pages: new Set(), manual: false }, {}, []);
assert.equal(collapsed.nodes.some((n) => n.kind === "merchant"), true);
assert.equal(collapsed.nodes.some((n) => n.kind === "item"), false);
assert.equal(collapsed.nodes.some((n) => n.kind === "processing"), true);
assert.equal(collapsed.links.every((l) => l.relation === "crawl" || l.relation === "conflict"), true);

const expanded = buildGraph(
  payload,
  { pages: new Set(["p1"]), manual: false },
  {
    p1: [
      {
        id: "i1",
        library_id: "l1",
        job_id: "j1",
        page_id: "p1",
        kind: "introduction",
        kind_label: "简介",
        content: "公牛集团",
        source_url: "https://www.gongniu.cn/about",
        evidence: "正文",
        review_status: "pending",
        trust_status: "extracted",
        version: 1,
        extracted_at: "",
        updated_at: "",
        source_class: "official_site",
        credibility_score: 80,
        credibility_reasons: [],
        freshness_status: "fresh",
        freshness_days: 1,
        conflict_group_id: null,
        display_label: "简介",
      },
    ],
  },
  [],
);
assert.equal(expanded.nodes.some((n) => n.id === "item:i1"), true);
assert.equal(expanded.links.some((l) => l.source === "page:p1" && l.target === "item:i1"), true);

const filtered = filterGraph(expanded, { kinds: new Set(["merchant", "job", "page"]), category: "", minCredibility: 0 });
assert.equal(filtered.nodes.some((n) => n.kind === "item"), false);
console.log("buildGraph ok", collapsed.nodes.length, expanded.nodes.length);
