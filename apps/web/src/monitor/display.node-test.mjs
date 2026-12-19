import assert from "node:assert/strict";
import {
  asSources, batchCaption, canDrawTrend, citationCount, comparabilityCopy, comparableVersion, familyLabel, formatShanghai,
  mappedUrls, metricLabel, ratesConsistent, sentimentSummary, shanghaiDay, versionWarning, visibilityScore, WIZARD_STEPS,
} from "./display.ts";
// Frontend regression: wizard copy and source shaping.

assert.deepEqual([...WIZARD_STEPS], ["选择商家", "设置监测问题", "选择平台", "确认费用", "开始监测", "查看报告"]);
assert.equal(asSources([{ url: "https://nanshancha.com", title: "南山" }])[0].url, "https://nanshancha.com");
assert.equal(asSources("nope").length, 0);
assert.equal(metricLabel(false, true), "待检测");
assert.equal(metricLabel(false, false), "否");
assert.equal(metricLabel(true, false), "是");
assert.equal(metricLabel(null, false), "未记录");
assert.equal(metricLabel(null, true), "待检测");
assert.equal(familyLabel("compare"), "竞品对比");
assert.equal(familyLabel("unknown"), "待核对");
const stored = { cited_urls: ["https://mapped.test/"], evidence: { citation_urls: ["https://plain-text.test/"] } };
assert.deepEqual(mappedUrls(stored), stored.cited_urls);
assert.deepEqual(mappedUrls({ ...stored, evidence: { citation_urls: [], citation_evidence: { mapped: false } } }), []);
assert.equal(ratesConsistent(0.429, 0, 0.429), false);
assert.equal(ratesConsistent(0.429, 0.429, 0.143), true);
assert.equal(asSources([{ url: "https://nanshancha.com", site_name: "官网" }])[0].site_name, "官网");
assert.equal(formatShanghai("2026-12-13T13:00:59.708Z"), "2026/12/13 21:00:59（上海）");
assert.equal(shanghaiDay("2026-12-13T13:00:59.708Z"), "2026-12-13");
assert.equal(
  batchCaption({ merchant_name: "南山茶事", created_at: "2026-12-13T13:00:59.708Z", done: 2, total: 8 }),
  "南山茶事 · 2026/12/13 21:00:59（上海） · 完成 2/8",
);
assert.equal(canDrawTrend({ draw_trend: true, trends: [{ date: "2026-12-01" }, { date: "2026-12-08" }, { date: "2026-12-13" }] }), false);
assert.equal(canDrawTrend({ draw_trend: true, scope: { merchant_scope: "all" } }), false);
const single = { draw_trend: true, scope: { merchant_id: "m1", merchant_scope: "single" } };
const current = { ...single, scoring_version: "v7.2-entity-citations", valid_n: 3, visibility_score: 0, legacy_n: 0 };
const old = { ...single, scoring_version: "v7.1", valid_n: 2, visibility_score: 35, legacy_n: 2 };
const mixed = { ...single, scoring_version: "mixed", scoring_versions: { "v7.1": 2, [current.scoring_version]: 3, unknown: 1 },
  valid_n: 6, visibility_score: 25, positive_sentiment_n: 1, positive_sentiment_valid_n: 3, positive_sentiment_rate: 0.3333 };
assert.equal(canDrawTrend(current), true);
assert.equal(canDrawTrend({ ...current, draw_trend: false }), false);
assert.equal(canDrawTrend({ ...current, scope: { merchant_scope: "all" } }), false);
assert.equal(canDrawTrend(old), true);
assert.equal(canDrawTrend(single), false);
assert.equal(canDrawTrend({ ...single, scoring_version: "unknown" }), false);
assert.equal(canDrawTrend({ ...current, mixed_versions: true }), false);
assert.equal(canDrawTrend(mixed), false);
assert.equal(comparableVersion({ ...current, scoring_versions: mixed.scoring_versions }), null);
assert.notEqual(comparableVersion(current), comparableVersion(old));
assert.equal(versionWarning(current), "");
assert.match(versionWarning(old), /旧版计分 v7.1（2 条）/);
assert.match(versionWarning(mixed), /v7.1 2 条、v7.2-entity-citations 3 条、版本未知 1 条/);
assert.match(versionWarning({ scoring_version: null }), /计分版本未知/);
assert.equal(visibilityScore(mixed), null);
assert.equal(visibilityScore({ ...current, valid_n: 0 }), null);
assert.equal(visibilityScore(current), 0);
const gaps = { ...current, citation_n: 1, citation_valid_n: 2, citation_unverified_n: 1 };
assert.equal(citationCount(gaps), "1 / 2");
assert.equal(citationCount(gaps, 0), "0 / 2");
assert.equal(citationCount({ ...old, citation_n: 1 }), "1 / 2");
assert.equal(citationCount({ ...gaps, citation_valid_n: 0 }), "—");
assert.equal(visibilityScore(gaps), null);
assert.equal(canDrawTrend(gaps), false);
assert.deepEqual(mappedUrls({ ...stored, citation_verifiable: false }), []);
assert.equal(visibilityScore(old), 35);
assert.equal(sentimentSummary(mixed), "正面评价 33.3%（1 / 3）");
assert.equal(sentimentSummary(old), "正面评价未记录");
assert.equal(sentimentSummary({ ...mixed, positive_sentiment_n: 0, positive_sentiment_rate: 0 }), "正面评价 0.0%（0 / 3）");
assert.match(comparabilityCopy(null, true), /全部商家只提供汇总/);
assert.match(comparabilityCopy({ kind: "all_merchants", comparable: false }), /全部商家/);
assert.match(comparabilityCopy({ comparable: true }), /不能当作增减结论/);
assert.match(
  comparabilityCopy({ comparable: false, reasons: ["题库不同，不能直接比较。"] }),
  /题库不同/,
);
assert.match(comparabilityCopy({ comparable: false }), /无法对齐/);
console.log("display.node-test ok");
