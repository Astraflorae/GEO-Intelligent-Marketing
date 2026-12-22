import assert from "node:assert/strict";
import { checkIntake, emptyIntake, practiceIntake, sentences } from "./intake.ts";
import { ACTION_LABEL, ABC_LABEL, GAP_LABEL, JOB_STATUS_LABEL, VERDICT_LABEL, evidenceLayerCaption, formatScore, gapHeadline, layerName } from "./copy.ts";
import {
  compareTasks, emptyFilters, isRunning, issueSources, jobStatus, matchesTask, plain, platformList,
  questionsOf, rate, scenesOf, scopeOf, snapshotTasks, withLiveStatus, prepareReplay,
} from "./copy.ts";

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
assert.equal(ACTION_LABEL.add_monitor_sample, "核对历史监测样本");
assert.equal(evidenceLayerCaption({}, "官网"), "官网：未检索到摘录");
const rejectedCaption = evidenceLayerCaption(
  { retrieved: true, role: "rejected", excerpt: "荣获模范集体", reject: ["荣誉或奖项单独出现不是消费者口碑"], supports_claim: false },
  "官网",
);
assert.equal(rejectedCaption.includes("未采纳为支持该结论的证据"), true);
assert.equal(rejectedCaption.includes("荣获模范集体"), true);
assert.equal(rejectedCaption.startsWith("官网（支持该结论）"), false);
assert.equal(evidenceLayerCaption({ retrieved: true, role: "supports", excerpt: "畅销茶饮包括霸气橙子", supports_claim: true }, "官网").startsWith("官网（支持该结论）"), true);
assert.equal(plain("completed / done / skipped / valid_n=3 / succeeded / sufficiency"), "已完成 / 已完成 / 已跳过 / 有效样本数=3 / 成功 / 证据充分性");
assert.equal(plain("theme_only"), VERDICT_LABEL.theme_only);
assert.equal(plain("extract_gap"), VERDICT_LABEL.extract_gap);
assert.equal(jobStatus({ status: "completed", failed: 1 }), "部分成功");
assert.equal(jobStatus({ status: "completed", failed: 0 }), "已完成");
assert.equal(jobStatus({ status: "failed", failed: 1 }), "失败");
assert.equal(isRunning({ status: "cancelling" }), true);
assert.equal(isRunning({ status: "cancelled" }), false);

assert.equal(formatScore(0), "0.00");
assert.equal(rate(null, 5), "—");
assert.equal(rate(0, 0), "—");
assert.equal(rate(0, undefined), "—");
assert.equal(rate(0, 3), "0%");
assert.equal(rate(0.1234, 10), "12.34%");
const legacy = { sections: { geo_overview: { valid_n: 4 }, platform_monitor: {
  web: { recommend_rate: 0 }, offline: { recommend_rate: 1 }, by_platform: { qwen: { valid_n: 4 } },
} } };
assert.equal(scopeOf({}).valid_n, undefined);
assert.equal(scopeOf(legacy).recommend_rate, 0);
assert.equal(platformList(scopeOf(legacy)), "千问");
assert.equal(scopeOf({ ...legacy, merchant_view: { monitor_scope: { valid_n: 0, recommend_rate: null } } }).recommend_rate, null);

const saved = {
  id: "task", merchant_id: "one", job_id: "old", status: "pending", status_label: "待处理",
  abc: "C", title: "核实原始事实", scene: "__claim__", priority_label: "高", priority: 36, evidence: ["old"],
  contributions: [{ scene: "口碑", question: "评价如何？", priority: 36 }, { scene: "价格", question: "价格如何？", priority: 8 }],
};
const live = { ...saved, status: "done", status_label: "已处理", title: "新增建议", job_id: "new", evidence: ["new"], contributions: [], priority: 8 };
assert.deepEqual(snapshotTasks({ merchant_view: { recommended_fixes: { investigate: [saved] } } }), [saved]);
assert.deepEqual(snapshotTasks({ sections: { executable_tasks: { C: [saved] } } }), [saved]);
assert.deepEqual(snapshotTasks({}), []);
assert.deepEqual(withLiveStatus(saved, live), { ...saved, status: "done", status_label: "已处理" });
assert.equal(withLiveStatus(saved, { ...live, merchant_id: "two" }), saved);
assert.equal(withLiveStatus(saved, { ...live, id: "other" }), saved);
assert.equal(saved.status, "pending");
assert.deepEqual(scenesOf(saved), ["口碑", "价格"]);
assert.deepEqual(questionsOf(saved), ["评价如何？", "价格如何？"]);
assert.ok(compareTasks(saved, { ...saved, priority: 90, priority_label: "低" }) < 0);
const filters = { type: "C", priority: "高", status: "pending", scene: "价格", search: "评价" };
assert.equal(matchesTask(saved, filters), true);
for (const key of Object.keys(emptyFilters)) assert.equal(matchesTask(saved, { ...filters, [key]: "不匹配" }), false);

const rejected = { layer: "site", excerpt: "荣获模范集体", reject_reasons: ["荣誉不是消费者口碑"], sufficient: false };
const accepted = { layer: "kb", excerpt: "已核实原文", reject_reasons: [], sufficient: true };
assert.deepEqual(issueSources({ candidates: [accepted, rejected] }), [accepted, rejected]);
assert.equal(issueSources({ site_excerpt: "原文", site_reject: ["未核实"] })[0].reject[0], "未核实");
assert.equal(issueSources({ evidence: { kb: { role: "rejected", excerpt: "旧摘录" } } })[0].excerpt, "旧摘录");
const record = {
  operation: "accept", recorded_at: "2026-12-20T01:00:00Z", preview_id: "preview",
  review: { reviewer_id: "team" }, after: { hash: "version" },
};
const recent = { ...record, acceptance_receipt: "in-memory-only" };
const exported = (row, ...rest) => JSON.stringify({ material: {}, records: [row, ...rest] });
const replayReceipt = (row, ...rest) => prepareReplay(exported(row, ...rest), recent).records[0].acceptance_receipt;
assert.equal(replayReceipt(record), recent.acceptance_receipt);
assert.equal(prepareReplay(exported(record)).records[0].acceptance_receipt, undefined);
assert.equal(replayReceipt(record, { operation: "undo" }), undefined);
for (const patch of [
  { operation: "reject" }, { recorded_at: "changed" }, { preview_id: "other" },
  { review: { reviewer_id: "other" } }, { after: { hash: "other" } },
]) assert.equal(replayReceipt({ ...record, ...patch }), undefined);
assert.deepEqual(prepareReplay('{"material":{},"preview":{}}', recent), { material: {}, preview: {} });
for (const invalid of [
  exported(recent), exported({ ...record, api_key: "sensitive" }),
  exported({ ...record, url: "https://example.test/copy?private" }),
  '{"material":{},"records":[]}', '{"material":{},"preview":{},"records":[{}]}', "null", "broken",
]) assert.throws(() => prepareReplay(invalid, recent));
assert.deepEqual(sentences("🍵菜单。重复。重复。 前有空格。问句？原文。结尾"), ["🍵菜单。", "原文。"]);
assert.deepEqual(sentences("店".repeat(160000)), []);
assert.deepEqual([emptyIntake.site, emptyIntake.kb, emptyIntake.retrieval, emptyIntake.context], ["unknown", null, null, null]);
const training = practiceIntake({
  page: { source_url: "https://jia.test/shop", text: "青铃小馆。到店可借用小朋友的高脚椅。" },
  case: {
    anchor: { text: "到店可借用小朋友的高脚椅。" },
    evidence: { source_url: "https://jia.test/note", source_text: "青铃小馆。周末儿童餐椅数量为6把。",
      evidence_span: { quote: "周末儿童餐椅数量为6把。" } },
  },
}, new Date("2026-12-31T12:00:00Z"));
assert.equal(training.valid_until, "2027-01-02");
assert.match(checkIntake(training), /确认/);
const entered = { ...training, page_confirmed: true, source_confirmed: true, fact_confirmed: true };
assert.equal(checkIntake(entered), "");
for (const patch of [
  { practice: false }, { anchor: "另一句。" }, { source_url: entered.page_url },
  { page_url: "https://jia.test/shop?private" }, { source_url: "https://jia.test/encoded%3Fkey" },
  { valid_until: "2000-01-01" }, { verifier: "" }, { page_confirmed: false },
  { source_confirmed: false }, { fact_confirmed: false },
]) assert.ok(checkIntake({ ...entered, ...patch }));
for (const unsafe of ["ｐａｓｓｗｄ=", "139 0000 0000", "contact@example.test", "密钥", '{"token":"example"}', "https://jia.test/doc?q=1"])
  assert.match(checkIntake({ ...entered, page_text: entered.page_text + unsafe }), /尚未发送/);
console.log("degeo copy.node-test ok");
