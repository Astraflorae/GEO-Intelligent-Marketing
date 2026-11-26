import assert from "node:assert/strict";
import { asSources, metricLabel, ratesConsistent, WIZARD_STEPS } from "./display.ts";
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
console.log("display.node-test ok");
