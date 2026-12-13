import assert from "node:assert/strict";
import { asSources, batchCaption, formatShanghai, hasComparableBatches, metricLabel, ratesConsistent, shanghaiDay, WIZARD_STEPS } from "./display.ts";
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
assert.equal(
  hasComparableBatches([
    { status: "completed", done: 2, created_at: "2026-12-13T13:00:59.708Z" },
    { status: "completed", done: 2, created_at: "2026-12-13T13:00:59.455Z" },
  ]),
  false,
);
assert.equal(
  hasComparableBatches([
    { status: "completed", done: 2, created_at: "2026-12-01T04:00:00Z" },
    { status: "completed", done: 2, created_at: "2026-12-08T04:00:00Z" },
  ]),
  true,
);
console.log("display.node-test ok");
