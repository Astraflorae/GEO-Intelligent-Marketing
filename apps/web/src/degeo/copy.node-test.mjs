import assert from "node:assert/strict";
import { ACTION_LABEL, ABC_LABEL, GAP_LABEL, JOB_STATUS_LABEL, VERDICT_LABEL, evidenceLayerCaption, formatScore, gapHeadline, layerName } from "./copy.ts";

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
assert.equal(ABC_LABEL.B, "系统知识库修复");
assert.equal(JOB_STATUS_LABEL.completed, "已完成");
assert.equal(ACTION_LABEL.investigate, "进一步调查");
assert.equal(evidenceLayerCaption({}, "官网"), "官网：未检索到摘录");
const rejectedCaption = evidenceLayerCaption(
  { retrieved: true, role: "rejected", excerpt: "荣获模范集体", reject: ["荣誉或奖项单独出现不是消费者口碑"], supports_claim: false },
  "官网",
);
assert.equal(rejectedCaption.includes("未采纳为支持该结论的证据"), true);
assert.equal(rejectedCaption.includes("荣获模范集体"), true);
assert.equal(rejectedCaption.startsWith("官网（支持该结论）"), false);
assert.equal(evidenceLayerCaption({ retrieved: true, role: "supports", excerpt: "畅销茶饮包括霸气橙子", supports_claim: true }, "官网").startsWith("官网（支持该结论）"), true);
console.log("degeo copy.node-test ok");
