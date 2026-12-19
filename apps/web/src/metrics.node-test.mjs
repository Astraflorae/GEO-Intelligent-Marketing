import assert from "node:assert/strict";
import { isForeignReport, recommendHeadline } from "./metrics.ts";

const original = recommendHeadline({ recommend_rate: 0.4, valid_n: 4 });
assert.equal(original.organic, false);
assert.equal(original.rate, 0.4);
assert.match(original.note, /品牌直问/);
assert.equal(original.label, "推荐率");

const sliced = recommendHeadline({
  recommend_rate: 0.9,
  valid_n: 4,
  organic: { recommend_rate: 0.2, valid_n: 2 },
});
assert.equal(sliced.organic, true);
assert.equal(sliced.rate, 0.2);
assert.equal(sliced.label, "主动推荐");
assert.match(sliced.note, /不含品牌名/);
const natural = recommendHeadline({
  recommend_rate: 0.5, valid_n: 4,
  eval_kinds: { organic: { valid_n: 3, recommend_n: 1, recommend_rate: 0.3333 } },
});
assert.equal(natural.rate, 0.3333);
assert.match(natural.note, /有效 3 条，正向推荐 1 条/);
assert.equal(recommendHeadline({
  recommend_rate: 1, valid_n: 2, eval_kinds: { organic: { valid_n: 0, recommend_rate: null } },
}).rate, null);

assert.equal(isForeignReport("gongniu", "nanshan"), true);
assert.equal(isForeignReport("nanshan", "nanshan"), false);
assert.equal(isForeignReport("gongniu", ""), false);
assert.equal(isForeignReport(null, "nanshan"), false);

console.log("metrics.node-test ok");
