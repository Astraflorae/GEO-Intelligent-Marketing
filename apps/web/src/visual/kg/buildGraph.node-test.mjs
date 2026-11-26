import assert from "node:assert/strict";
import { buildGraph, filterGraph } from "./buildGraph.ts";
import { buildMindGraph } from "./buildMind.ts";
import { layoutMind } from "./layoutMind.ts";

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
  item_total: 3,
  manual_count: 0,
  orphan_count: 0,
  processing: true,
  semantic_edges: 0,
  crawl_edges: 3,
  category_edges: 4,
  pages: [
    {
      id: "p1",
      url: "https://www.gongniu.cn/about",
      final_url: "https://www.gongniu.cn/about",
      title: "公牛",
      display_title: "about",
      summary: "插座",
      status: "ok",
      error_message: "",
      extract_mode: "static",
      item_count: 1,
      kinds: { introduction: 1 },
    },
  ],
  conflicts: [],
  categories: [
    { key: "kind:history", title: "品牌历史", count: 1, kind: "history" },
    { key: "section:插座", title: "插座", count: 2, kind: "products" },
  ],
  entities: [
    {
      id: "kind:history|history:1995",
      category_key: "kind:history",
      kind: "history",
      kind_label: "品牌历史",
      label: "1995年创立",
      entity_key: "1995",
      count: 1,
      credibility: 90,
      evidence: [{ item_id: "i0", snippet: "1995年创立", source_url: "https://www.gongniu.cn/about", credibility: 90, section_title: "品牌历史", content: "1995年创立" }],
    },
    {
      id: "section:插座|products:gn",
      category_key: "section:插座",
      kind: "products",
      kind_label: "产品及服务",
      label: "GN-8623K",
      entity_key: "gn",
      count: 2,
      credibility: 80,
      evidence: [
        { item_id: "i1", snippet: "插座", source_url: "https://www.gongniu.cn/p/1", credibility: 80, section_title: "插座", content: "GN-8623K" },
        { item_id: "i2", snippet: "热销", source_url: "https://www.gongniu.cn/p/2", credibility: 70, section_title: "热销", content: "GN-8623K" },
      ],
    },
  ],
};

const collapsed = buildGraph(payload, { pages: new Set(), manual: false, categories: new Set(), entities: new Set() }, {}, []);
assert.equal(collapsed.nodes.some((n) => n.kind === "merchant"), true);
assert.equal(collapsed.nodes.some((n) => n.kind === "item"), false);
assert.equal(collapsed.nodes.some((n) => n.kind === "processing"), true);
assert.equal(collapsed.nodes.find((n) => n.kind === "page")?.label, "about");
assert.equal(collapsed.links.every((l) => l.relation === "crawl" || l.relation === "conflict"), true);

const expanded = buildGraph(
  payload,
  { pages: new Set(["p1"]), manual: false, categories: new Set(), entities: new Set() },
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
        display_label: "可信",
      },
    ],
  },
  [],
);
assert.equal(expanded.nodes.some((n) => n.id === "item:i1"), true);
assert.equal(expanded.nodes.find((n) => n.id === "item:i1")?.label.includes("公牛集团"), true);

const mind = buildMindGraph(payload, { pages: new Set(), manual: false, categories: new Set(), entities: new Set() });
assert.equal(mind.nodes.some((n) => n.kind === "job"), false);
assert.equal(mind.nodes.filter((n) => n.kind === "category").length, 2);
assert.equal(mind.nodes.some((n) => n.kind === "entity"), false);
assert.equal(mind.links.every((l) => l.relation === "category"), true);

const opened = buildMindGraph(payload, {
  pages: new Set(),
  manual: false,
  categories: new Set(["section:插座"]),
  entities: new Set(["section:插座|products:gn"]),
});
assert.equal(opened.nodes.some((n) => n.kind === "entity"), true);
assert.equal(opened.nodes.filter((n) => n.kind === "evidence").length, 2);
assert.equal(opened.links.some((l) => l.relation === "evidence"), true);

layoutMind(opened.nodes, opened.links);
const merchant = opened.nodes.find((n) => n.kind === "merchant");
const cat = opened.nodes.find((n) => n.kind === "category" && n.label === "插座");
assert.ok(merchant && cat);
assert.ok(Math.hypot(cat.x - merchant.x, cat.y - merchant.y) > 40);

const filtered = filterGraph(expanded, { kinds: new Set(["merchant", "job", "page"]), category: "", minCredibility: 0 });
assert.equal(filtered.nodes.some((n) => n.kind === "item"), false);
console.log("buildGraph ok", collapsed.nodes.length, expanded.nodes.length, mind.nodes.length, opened.nodes.length);
