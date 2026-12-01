import assert from "node:assert/strict";
import { ACTION_LABEL, GAP_LABEL, VERDICT_LABEL, formatScore, gapHeadline, layerName } from "./copy.ts";

assert.equal(GAP_LABEL.crawl_gap, "采集缺口");
assert.equal(GAP_LABEL.missing_site, "已爬子集未覆盖");
assert.equal(GAP_LABEL.unknown, "无供给缺口");
assert.equal(VERDICT_LABEL.covered.includes("官网"), true);
assert.equal(VERDICT_LABEL.crawl_gap, "暂无可用证据");
assert.equal(gapHeadline("crawl_gap").includes("质量为 0"), true);
assert.equal(gapHeadline("missing_site", true).includes("10 页"), true);
assert.equal(gapHeadline("missing_site", true).includes("整站没有"), true);
assert.equal(gapHeadline("unknown", false, "covered"), VERDICT_LABEL.covered);
assert.equal(ACTION_LABEL.publish_on_site.includes("人工"), true);
assert.equal(ACTION_LABEL.do_not_act, "本轮不行动");
assert.equal(layerName("site"), "官网层");
assert.equal(layerName("kb"), "知识库层");
assert.equal(formatScore(null), "暂无可用证据");
assert.equal(formatScore(0, false), "暂无可用证据");
console.log("degeo copy.node-test ok");
