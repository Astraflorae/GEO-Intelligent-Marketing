import assert from "node:assert/strict";
import { readMerchantQuery, writeMerchantQuery } from "./merchant.ts";

const empty = new URLSearchParams();
assert.equal(readMerchantQuery(empty), "");

const alias = new URLSearchParams("merchant=abc");
assert.equal(readMerchantQuery(alias), "abc");

const canon = new URLSearchParams("merchant_id=xyz&merchant=old");
assert.equal(readMerchantQuery(canon), "xyz");

const written = writeMerchantQuery(new URLSearchParams("q=1"), "m1");
assert.equal(written.get("merchant_id"), "m1");
assert.equal(written.get("merchant"), "m1");
assert.equal(written.get("q"), "1");

const cleared = writeMerchantQuery(written, "");
assert.equal(cleared.get("merchant_id"), null);
assert.equal(cleared.get("merchant"), null);
assert.equal(cleared.get("q"), "1");

const review = new URLSearchParams("merchant_id=m1&review=claims&claim_run=r123");
assert.equal(writeMerchantQuery(review, "m1").get("claim_run"), "r123");
assert.equal(writeMerchantQuery(review, "m2").has("claim_run"), false);
assert.equal(writeMerchantQuery(review, "").has("claim_run"), false);
console.log("merchant.node-test ok");
