"""No website, database, network or declared real-world approvals."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research import scoped_copy
from app.research.dataset import text_hash
from app.research.patches import rollback


def raw(text):
    return hashlib.sha256(text.encode()).hexdigest()


def source(item, text, *, quote=None):
    quote = quote or text
    start = text.index(quote)
    item["case"]["evidence"].update(source_text=text, source_hash=text_hash(text), raw_source_hash=raw(text),
                                     evidence_span={"start": start, "end": start + len(quote), "quote": quote})


def target(item, text):
    item["page"].update(text=text, normalized_text_hash=text_hash(text))
    item["case"].update(parent_hash=text_hash(text), raw_parent_hash=raw(text))


def propose(item):
    return scoped_copy.propose(**item, synthetic=True)


class ScopedCopyTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((ROOT / "research/fixtures/scoped_copies.json").read_text(encoding="utf-8"))

    def blocked(self, item):
        proposal = propose(item)
        self.assertIn(proposal["action"], ("abstain", "collect"))
        self.assertIsNone(proposal["patch"])

    def test_same_question_bound_and_reversible(self):
        for row in self.rows[:3]:
            initial = deepcopy(row)
            proposal = propose(row)
            patch = proposal["patch"]
            self.assertEqual(proposal["action"], "edit")
            review = dict(origin="synthetic", proposal_id=proposal["proposal_id"],
                          reviewer_id="dev", status="synthetic_accept")
            new = scoped_copy.reviewed_text(**row, proposal=proposal, review=review, synthetic=True)
            before = row["page"]["text"]
            quote = row["case"]["evidence"]["source_text"]
            self.assertEqual(initial, row)
            self.assertEqual(new.count(quote), 1)
            self.assertEqual(new.replace(quote, ""), before)
            self.assertEqual(rollback(new, patch["inverse_patch"]), before)
            with self.assertRaises(ValueError):
                rollback(new + " ", patch["inverse_patch"])
            with self.assertRaises(ValueError):
                scoped_copy.reviewed_text(**row, proposal=proposal, review={**review, "status": "approved"},
                                          synthetic=True)
            patch["after"] += "失实内容。"
            with self.assertRaises(ValueError):
                scoped_copy.reviewed_text(**row, proposal=proposal, review=review, synthetic=True)

    def test_noop_internal_and_unobserved_layers(self):
        for row in self.rows[:3]:
            case = row["case"]
            for layer in ("kb", "retrieval", "context"):
                case["layers"][layer] = False
                self.assertEqual(propose(row)["action"], "internal_fix")
                case["layers"][layer] = None
                self.assertEqual(propose(row)["action"], "collect")
                case["layers"][layer] = True
            target(row, row["page"]["text"] + case["evidence"]["source_text"])
            self.blocked(row)
            case["layers"]["site"] = "present"
            self.assertEqual(propose(row)["action"], "noop")
            target(row, row["page"]["text"] + "上述信息已作废。")
            self.blocked(row)

    def test_aliases_conflicts_and_unknown_page_context_do_not_trigger_edit(self):
        self.blocked(self.rows[3])
        self.blocked(self.rows[4])
        risky = [
            ("双休日早九点半开门，晚八点打烊。", "周末可到店用餐时间为9:30—20:00。", "本周六全天闭店。", "节假日另行通知。"),
            ("蓝牙 5.2 可直接配对。", "本款支持 BT5.2。", "仅能有线连接。", "该系列样机需安装专用驱动。"),
            ("标配 2.4G 无线收发器。", "不支持 USB-A 适配器。", "接收端另购。", "需先升级固件。"),
        ]
        for row, sentences in zip(self.rows[:3], risky, strict=True):
            for sentence in sentences:
                for text in [sentence + row["page"]["text"], row["page"]["text"] + sentence]:
                    changed = deepcopy(row)
                    target(changed, text)
                    self.blocked(changed)

    def test_context_restrictions_and_negation_in_evidence(self):
        for row in self.rows[:3]:
            quote = row["case"]["evidence"]["source_text"]
            for condition in ("周六除外。", "暂停。这是一条示例。", "仅适用于试产版本。", "需预约。", "本条未生效。"):
                for text in [quote + condition, condition + "具体安排如下。" + quote]:
                    changed = deepcopy(row)
                    source(changed, text, quote=quote)
                    self.blocked(changed)
            changed = deepcopy(row)
            source(changed, "不适用：" + quote)
            self.blocked(changed)
            for atom in (row["case"]["atom"], row["case"]["evidence"]["atom"]):
                atom["negated"] = True
            self.blocked(row)

    def test_invalid_clock_or_device_even_with_consistent_source_hashes(self):
        for row, values in zip(self.rows[:3], (
            ["22:00至02:00", "09:30至09:30", "09:65至20:00", "9:30至24:00", "09:30至20:00（节日除外）"],
            ["蓝牙", "蓝牙5.2以上", "蓝牙9.9", "不支持蓝牙5.2", "蓝牙5.2（需另购）"],
            ["配套 USB-C 2.4GHz 接收器", "蓝牙5.2", "随附接收器", "无线24G"],
        ), strict=True):
            for value in values:
                changed = deepcopy(row)
                case = changed["case"]
                old = case["atom"]["normalized_value"]
                case["atom"]["normalized_value"] = case["evidence"]["atom"]["normalized_value"] = value
                source(changed, case["evidence"]["source_text"].replace(old, value))
                self.blocked(changed)

    def test_merchant_branch_model_edition_sku_and_scope_cannot_drift(self):
        for row in self.rows[:3]:
            for field, value in (("merchant_id", "elsewhere"), ("product_id", "other"), ("region", "EU"),
                                 ("model", "WF-99"), ("variant", "2022版"), ("sku", "UNKNOWN"),
                                 ("branch", "远山店"), ("copy_scope", {})):
                for path in ("page", "case", "evidence"):
                    changed = deepcopy(row)
                    node = changed["case"]["evidence"] if path == "evidence" else changed[path]
                    node[field] = value
                    self.blocked(changed)
            changed = deepcopy(row)
            changed["case"]["evidence"]["copy_scope"]["brand"] = "别家"
            self.blocked(changed)
            changed = deepcopy(row)
            changed["question"] = "另一个版本：" + row["question"]
            self.blocked(changed)
            changed = deepcopy(row)
            scope = row["page"]["copy_scope"]
            source(changed, row["case"]["evidence"]["source_text"].replace(scope["brand"], "别家"))
            self.blocked(changed)

    def test_provenance_and_answer_snapshot_checks(self):
        for row in self.rows[:3]:
            for key, value in (("party", "review"), ("relation", "uncertain"), ("conflict_status", "unresolved"),
                               ("valid_until", "2022-01-01"), ("source_url", "https://elsewhere.test/note"),
                               ("raw_source_hash", "0" * 64), ("source_hash", "1" * 64),
                               ("source_root_id", row["page"]["source_root_id"]), ("content_scope", "excerpt")):
                item = deepcopy(row)
                item["case"]["evidence"][key] = value
                self.blocked(item)
            row["page"]["text"] += " "
            with self.assertRaisesRegex(ValueError, "parent hash"):
                propose(row)

    def test_explicit_ids_and_urls_cannot_point_to_other_stores_or_editions(self):
        for key in ("branch_id", "store_id", "entity_key", "sku_id", "variant_id"):
            item = deepcopy(self.rows[0])
            item["page"][key] = "east"
            self.blocked(item)
            item["case"]["evidence"][key] = "west"
            self.blocked(item)
            item["case"]["evidence"][key] = "east"
            self.assertEqual(propose(item)["action"], "edit")
            item["case"][key] = "west"
            self.blocked(item)
        item = self.rows[0]
        item["page"]["source_url"] = item["page"]["canonical_url"] = "https://sun.test/stores/east/info"
        item["case"]["evidence"]["source_url"] = "https://sun.test/stores/west/notice"
        self.blocked(item)
        item["case"]["evidence"]["source_url"] = "https://sun.test/stores/east/notice"
        self.assertEqual(propose(item)["action"], "edit")
        item["case"]["evidence"].update(store_id="wrong")
        item["page"].update(branch_id="east")
        self.blocked(item)

    def test_visible_branch_must_be_specific_even_when_every_field_matches(self):
        for branch in ("门店", "各分店", "所有门店", "其他店"):
            item = json.loads(json.dumps(self.rows[0], ensure_ascii=False).replace("柳影店", branch))
            source(item, item["case"]["evidence"]["source_text"])
            target(item, item["page"]["text"])
            self.blocked(item)

    def test_no_independent_source_for_page_aliases(self):
        item = self.rows[0]
        page = item["page"]
        for url in ("http://sun.test/sun-hours", "https://sun.test/sun-hours/",
                    "https://sun.test/%73un-hours/index.html", "https://sun.test/sub/../sun-hours"):
            copy = deepcopy(item)
            copy["case"]["evidence"]["source_url"] = url
            self.blocked(copy)
        for k in ("document_id", "source_root_id"):
            copy = deepcopy(item)
            copy["case"]["evidence"][k] = page[k]
            self.blocked(copy)

    def test_stale_rejected_conflicted_or_future_metadata_prevents_edit(self):
        for key, value in (("freshness_status", "stale"), ("review_status", "rejected"),
                           ("trust_status", "conflict"), ("conflict_group_id", "c1"),
                           ("valid_until", "2026-12-18"), ("valid_from", "2026-12-20"),
                           ("observed_at", "2027-01-01T00:00:00Z"), ("reviewed_at", "not-a-date"),
                           ("rights", {"valid_until": "2026-12-18"})):
            for path in ("page", "case", "evidence"):
                copy = deepcopy(self.rows[1])
                node = copy["case"]["evidence"] if path == "evidence" else copy[path]
                node[key] = value
                self.blocked(copy)
        item = self.rows[1]
        item["case"]["layers"]["conflict"] = True
        self.blocked(item)

    def test_declared_full_text_hash_and_inverse_must_still_match(self):
        item = self.rows[2]
        for node, key in ((item["page"], "text"), (item["case"]["evidence"], "source_text")):
            node["full_text_hash"] = "0" * 64
            self.blocked(item)
            node["full_text_hash"] = raw(node[key])
        proposal = propose(item)
        review = dict(proposal_id=proposal["proposal_id"], origin="synthetic",
                      reviewer_id="dev", status="synthetic_accept")
        candidate = scoped_copy.reviewed_text(**item, proposal=proposal, review=review, synthetic=True)
        inverse = proposal["patch"]["inverse_patch"]
        restored = rollback(candidate, inverse)
        with self.assertRaises(ValueError):
            rollback(restored, inverse)
        inverse["start"] += 1
        with self.assertRaises(ValueError):
            scoped_copy.reviewed_text(**item, proposal=proposal, review=review, synthetic=True)


if __name__ == "__main__":
    unittest.main()
