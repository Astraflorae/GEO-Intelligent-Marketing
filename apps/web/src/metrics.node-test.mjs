import assert from "node:assert/strict";
import { isForeignReport, recommendHeadline } from "./metrics.ts";

const original = recommendHeadline({ recommend_rate: 0.4, valid_n: 4 });
assert.equal(original.organic, false);
assert.equal(original.rate, 0.4);
assert.match(original.note, /尚未交付/);
assert.match(original.label, /全样本/);

const sliced = recommendHeadline({
  recommend_rate: 0.9,
  valid_n: 4,
  organic: { recommend_rate: 0.2, valid_n: 2 },
});
assert.equal(sliced.organic, true);
assert.equal(sliced.rate, 0.2);
assert.match(sliced.label, /无品牌/);

assert.equal(isForeignReport("gongniu", "nanshan"), true);
assert.equal(isForeignReport("nanshan", "nanshan"), false);
assert.equal(isForeignReport("gongniu", ""), false);
assert.equal(isForeignReport(null, "nanshan"), false);

console.log("metrics.node-test ok");
