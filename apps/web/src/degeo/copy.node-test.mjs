import assert from "node:assert/strict";
import { ACTION_LABEL, GAP_LABEL, gapHeadline, layerName } from "./copy.ts";

assert.equal(GAP_LABEL.crawl_gap, "采集缺口");
assert.equal(GAP_LABEL.missing_site, "已爬子集未覆盖");
assert.equal(gapHeadline("crawl_gap").includes("整站缺失"), true);
assert.equal(gapHeadline("missing_site", true).includes("10 页"), true);
assert.equal(gapHeadline("missing_site", true).includes("整站没有"), true);
assert.equal(ACTION_LABEL.publish_on_site.includes("人工"), true);
assert.equal(ACTION_LABEL.do_not_act, "本轮不行动");
assert.equal(layerName("site"), "官网层");
assert.equal(layerName("kb"), "知识库层");
console.log("degeo copy.node-test ok");
