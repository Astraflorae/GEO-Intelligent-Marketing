import assert from "node:assert/strict";
import { asSources, batchCaption, canDrawTrend, comparabilityCopy, formatShanghai, metricLabel, ratesConsistent, shanghaiDay, WIZARD_STEPS } from "./display.ts";
// Frontend regression: wizard copy and source shaping.

assert.deepEqual([...WIZARD_STEPS], ["选择商家", "设置监测问题", "选择平台", "确认费用", "开始监测", "查看报告"]);
assert.equal(asSources([{ url: "https://nanshancha.com", title: "南山" }])[0].url, "https://nanshancha.com");
assert.equal(asSources("nope").length, 0);
assert.equal(metricLabel(false, true), "待检测");
assert.equal(metricLabel(false, false), "否");
assert.equal(metricLabel(true, false), "是");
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
assert.equal(canDrawTrend({ draw_trend: true, scope: { merchant_id: "m1", merchant_scope: "single" } }), true);
assert.equal(canDrawTrend({ draw_trend: false, scope: { merchant_id: "m1", merchant_scope: "single" } }), false);
assert.match(comparabilityCopy(null, true), /全部商家只提供汇总/);
assert.match(comparabilityCopy({ kind: "all_merchants", comparable: false }), /全部商家/);
assert.match(comparabilityCopy({ comparable: true }), /不能当作增减结论/);
assert.match(
  comparabilityCopy({ comparable: false, reasons: ["题库不同，不能直接比较。"] }),
  /题库不同/,
);
assert.match(comparabilityCopy({ comparable: false }), /无法对齐/);
console.log("display.node-test ok");
