"""Synthetic T03 → T07 → T08 checks. The fixture reviewers are not people."""

import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[4]
DATA = ROOT / "research/fixtures/attribution"
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution as attr, evaluation as ev
from app.research.evaluation_io import read_json, read_jsonl
from scripts.attribute_geo import demo_probe


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.plan = read_json(DATA / "plan.json")
        probe = demo_probe()
        self.audit = probe.audit
        self.contexts = probe.contexts
        self.answers = read_jsonl(DATA / "answers.jsonl")
        self.reviews = read_jsonl(DATA / "reviews.jsonl")
        self.repairs = read_jsonl(DATA / "repairs.jsonl")
        self.pids = {r["arm"]: r["probe_id"] for r in self.audit}

    def item(self, rows, arm):
        return next(row for row in rows if row["probe_id"] == self.pids[arm])

    def labels(self, arm):
        return self.item(self.reviews, arm)["reviews"][0]["labels"]

    def tasks(self):
        return attr.build_review_tasks(self.plan, self.audit, self.contexts, self.answers)

    def evaluate(self):
        return attr.adjudicate(self.plan, self.audit, self.contexts, self.answers, self.reviews)

    def refusal(self):
        self.item(self.answers, "D")["answer"] = "无法确定。[S2][S999]"
        task = self.item(self.tasks(), "D")
        review = self.item(self.reviews, "D")
        review["task_hash"] = task["task_hash"]
        review.pop("decision", None)
        for rater in review["reviews"]:
            rater["labels"] = dict(
                refused=True, claims=[], mentions=[], no_claim_reason="仅表达无法回答",
                unattached_markers=[dict(start=m["start"], reason="拒答后无主张可挂接") for m in task["markers"]])
        return self.labels("D")

    def test_stray_markers_on_pure_refusal_never_score(self):
        self.refusal()
        result = self.evaluate()
        details = self.item(result["evidence"], "D")
        self.assertEqual([m["citation_id"] for m in details["unattached_markers"]], ["S2", "S999"])
        arm = ev.evaluate(self.plan, result["results"], self.repairs)["groups"][0]["arms"]["D"]
        self.assertEqual((arm["unattached_markers"], arm["unmapped_citations"]), (2, 1))
        metrics = arm["metrics"]
        self.assertEqual(metrics["refusal"]["numerator"], 1)
        self.assertIsNone(metrics["fact_accuracy"]["estimate"])
        for key in ("target_citation", ev.PRIMARY):
            self.assertEqual(metrics[key]["numerator"], 0)
        markers = self.item(result["results"], "D")["unattached_markers"]
        markers.append(markers[0])
        with self.assertRaisesRegex(ValueError, "overlapping"):
            ev.evaluate(self.plan, result["results"], self.repairs)

    def unlinked(self, answer, claim=None):
        self.item(self.answers, "D")["answer"] = answer
        task = self.item(self.tasks(), "D")
        review = self.item(self.reviews, "D")
        review["task_hash"] = task["task_hash"]
        review.pop("decision", None)
        for rater in review["reviews"]:
            label = dict(refused=False, claims=[], mentions=[], no_claim_reason="仅问候",
                         unattached_markers=[dict(start=m["start"], reason="前面没有相邻主张", kind="unlinked")
                                             for m in task["markers"]])
            if claim:
                start = answer.index(claim)
                label["no_claim_reason"] = ""
                label["claims"].append(dict(start=start, end=start+len(claim), quote=claim, claim_id="c",
                                            correct=True, relevant=True, adopted_fact_ids=[], citations=[]))
            rater["labels"] = label
        return self.labels("D")

    def test_prefix_bibliography_and_greeting_never_substitute_for_support(self):
        for answer, claim in (("[S2] 周末20:00打烊。参考资料 [S999]", "周末20:00打烊"),
                              ("👋[S2] 你好！资料 [S999]", None)):
            with self.subTest(answer=answer):
                self.unlinked(answer, claim)
                result = self.evaluate()
                details = self.item(result["evidence"], "D")
                markers = details["unattached_markers"]
                self.assertEqual([m["start"] for m in markers], [answer.index("[S2]"), answer.index("[S999]")])
                arm = ev.evaluate(self.plan, result["results"], self.repairs)["groups"][0]["arms"]["D"]
                self.assertEqual((arm["unattached_markers"], arm["unmapped_citations"]), (2, 1))
                for k in ("refusal", "target_citation", ev.PRIMARY):
                    self.assertEqual(arm["metrics"][k]["numerator"], 0)
                self.item(result["results"], "D")["unattached_markers"][0].pop("kind")
                with self.assertRaisesRegex(ValueError, "bad unattached marker"):
                    ev.evaluate(self.plan, result["results"], self.repairs)

    def test_a_following_marker_cannot_be_marked_unlinked(self):
        for sep in ("", "。 ", "，\n", " [S999] "):
            with self.subTest(sep=sep), self.assertRaisesRegex(ValueError, "can follow"):
                self.unlinked("周末20:00打烊" + sep + "[S2]", "周末20:00打烊")
                self.evaluate()
        with self.assertRaisesRegex(ValueError, "overlaps"):
            self.unlinked("[S2] 周末20:00打烊", "2] 周末20:00打烊")
            self.evaluate()

    def test_linked_marker_cannot_be_part_of_another_claim(self):
        task = self.item(self.tasks(), "D")
        at = task["markers"][0]["start"]
        for rater in self.item(self.reviews, "D")["reviews"]:
            rater["labels"]["claims"].append(dict(
                claim_id="fragment", start=at, end=at+2, quote=task["answer"][at:at+2],
                correct=False, relevant=False, adopted_fact_ids=[], citations=[]))
        with self.assertRaisesRegex(ValueError, "overlaps"):
            self.evaluate()

    def test_unlinked_markers_remain_exhaustive_and_reasoned(self):
        for change in (lambda l: l.clear(), lambda l: l.append(l[0]), lambda l: l[0].pop("kind"),
                       lambda l: l[0].update(reason="\u200b"), lambda l: l[0].update(kind="supported"),
                       lambda l: l[0].update(start=1), lambda l: l[0].update(support="supported")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                label = self.unlinked("[S2] 周末20:00打烊", "周末20:00打烊")
                change(label["unattached_markers"])
                self.evaluate()

    def test_refusal_requires_exact_reasoned_marker_decisions(self):
        for mutate in (lambda x: x.pop("no_claim_reason"), lambda x: x.update(refused=False),
                       lambda x: x["unattached_markers"].pop(),
                       lambda x: x["unattached_markers"].append(x["unattached_markers"][0]),
                       lambda x: x["unattached_markers"][0].update(start=0),
                       lambda x: x["unattached_markers"][0].update(reason=" "),
                       lambda x: x["unattached_markers"][0].update(support="supported")):
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                mutate(self.refusal())
                self.evaluate()

    def test_refusal_with_competitor_only_is_not_a_pure_refusal(self):
        self.refusal()
        self.item(self.answers, "D")["answer"] = "推荐乙店。[S2][S999]"
        review = self.item(self.reviews, "D")
        review["task_hash"] = self.item(self.tasks(), "D")["task_hash"]
        for rater in review["reviews"]:
            rater["labels"]["mentions"] = [dict(merchant_id="yi", start=2, end=4, quote="乙店",
                                                 recommendation=dict(start=0, end=4, quote="推荐乙店"))]
        with self.assertRaisesRegex(ValueError, "any entity mention"):
            self.evaluate()

    def test_integrated_blind_trial(self):
        tasks = self.tasks()
        self.assertEqual(len(tasks), 3)
        for row in tasks:
            self.assertEqual(set(row), {"probe_id", "question", "answer", "sources", "markers",
                                        "task_hash", "synthetic", "version"})
            review = next(item for item in self.reviews if item["probe_id"] == row["probe_id"])
            self.assertEqual(row["task_hash"], review["task_hash"])
            self.assertTrue(all(set(s) == {"citation_id", "text"} for s in row["sources"]))
        result = self.evaluate()
        self.assertEqual(result["summary"]["disagreements"], 1)
        self.assertEqual(result["summary"]["exact_span_f1"], 1)
        agreement = result["summary"]["agreement_by_pair"][0]["metrics"]
        self.assertIsNone(agreement["mentioned"]["kappa"])  # constant labels
        self.assertEqual(agreement["recommended"]["kappa"], 1)
        self.assertEqual(agreement["support"], {"n": 2, "unknown_n": 1, "agreement": 0.5, "kappa": 0.5})
        arms = ev.evaluate(self.plan, result["results"], self.repairs)["groups"][0]["arms"]
        self.assertEqual([arms[k]["metrics"]["target_citation"]["numerator"] for k in "ABD"], [0, 1, 1])
        self.assertEqual([arms[k]["metrics"][ev.PRIMARY]["numerator"] for k in "ABD"], [0, 0, 1])
        self.assertEqual(arms["A"]["unmapped_citations"], 1)
        self.assertEqual(arms["A"]["metrics"]["fact_adoption"]["estimate"], 1)
        self.assertEqual(arms["B"]["metrics"]["fact_accuracy"]["estimate"], 0)
        self.assertIsNone(arms["D"]["metrics"]["recommendation"]["estimate"])

    def test_span_replay_and_preserved_initial_labels(self):
        evidence = self.evaluate()["evidence"]
        a, b, d = [self.item(evidence, k) for k in "ABD"]
        self.assertFalse(a["claims"][0]["links"][0]["mapped"])
        self.assertEqual(b["review"]["reviews"][1]["labels"]["claims"][0]["citations"][0]["support"], "partial")
        self.assertEqual(b["claims"][0]["links"][0]["support"], "contradicted")
        link = d["claims"][0]["links"][0]
        self.assertEqual(link["document_id"], "jia-family")
        self.assertEqual(link["source_url"], "https://jia.test/jia-family")
        self.assertEqual(link["version_hash"], self.plan["targets"][0]["versions"]["D"])
        page = self.repairs[1]["after"]
        span = link["evidence"][0]
        self.assertEqual(page[span["page_start"]:span["page_end"]], span["quote"])

    def test_no_similarity_or_url_inference(self):
        self.assertEqual(attr.markers("官网 S1 https://example.test/1 [1] [s1] [S0] [S01]"), [])
        self.assertEqual([m["citation_id"] for m in attr.markers("事实[S1][S12]。")], ["S1", "S12"])
        row = self.item(self.answers, "D")
        row["answer"] = row["answer"].replace("[S2]", "")
        review = self.item(self.reviews, "D")
        review["task_hash"] = self.item(self.tasks(), "D")["task_hash"]
        for rater in review["reviews"]:
            rater["labels"]["claims"][0]["citations"] = []
        answer = self.item(self.evaluate()["results"], "D")
        self.assertEqual(answer["claims"][0]["citations"], {})
        self.assertTrue(answer["recommended"])

    def test_invalidated_or_duplicated_inputs(self):
        for records in (self.audit, self.contexts, self.answers, self.reviews):
            records.append(records[0])
            with self.assertRaisesRegex(ValueError, "duplicate"):
                self.evaluate()
            records.pop()
            removed = records.pop()
            with self.assertRaisesRegex(ValueError, "unmatched|missing"):
                self.evaluate()
            records.append(removed)

    def test_fabricated_or_truncated_context_blocked(self):
        a = self.item(self.answers, "D")
        src = a["actual_sources"][1]
        text = src["text"]
        src["text"] = "不存在的原文"
        with self.assertRaisesRegex(ValueError, "actual excerpt"):
            self.evaluate()
        src["text"] = text[:8]
        with self.assertRaisesRegex(ValueError, "stale review"):
            self.evaluate()
        self.item(self.reviews, "D")["task_hash"] = self.item(self.tasks(), "D")["task_hash"]
        with self.assertRaisesRegex(ValueError, "span/quote"):
            self.evaluate()

    def test_swapped_source_identity_and_tampered_probe(self):
        mapping = self.audit[0]["context_map"]
        mapping[0]["citation_id"], mapping[1]["citation_id"] = mapping[1]["citation_id"], mapping[0]["citation_id"]
        with self.assertRaisesRegex(ValueError, "source map"):
            self.evaluate()
        mapping[0]["citation_id"], mapping[1]["citation_id"] = mapping[1]["citation_id"], mapping[0]["citation_id"]
        mapping[0]["document_id"] = mapping[1]["document_id"]
        with self.assertRaisesRegex(ValueError, "mapping differs"):
            self.evaluate()
        self.audit[0]["context_hash"] = "a" * 64
        with self.assertRaisesRegex(ValueError, "context hash"):
            self.evaluate()

    def test_non_prompt_id_cannot_be_marked_supported(self):
        link = self.labels("A")["claims"][0]["citations"][0]
        link.update(support="supported", evidence=[{"start": 0, "end": 1, "quote": "青"}])
        with self.assertRaisesRegex(ValueError, "non-prompt"):
            self.evaluate()

    def test_malformed_review_and_unsupported_credit(self):
        for patch, expected in (
            ({"evidence": []}, "requires evidence"),
            ({"start": 1}, "does not follow"),
            ({"start": 1000}, "does not follow|invalid marker"),
            ({"support": "estimated"}, "invalid marker"),
            ({"evidence": [{"start": 0, "end": 1, "quote": "假"}]}, "span/quote"),
        ):
            reviews = copy.deepcopy(self.reviews)
            self.labels("D")["claims"][0]["citations"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaisesRegex(ValueError, expected):
                self.evaluate()
            self.reviews = reviews
        claim = self.labels("D")["claims"][0]
        claim["correct"] = False
        with self.assertRaisesRegex(ValueError, "adoption requires"):
            self.evaluate()
        claim["correct"] = True
        claim["citations"] = []
        with self.assertRaisesRegex(ValueError, "unassigned"):
            self.evaluate()

    def test_two_raters_and_third_adjudicator(self):
        review = self.item(self.reviews, "B")
        removed = review.pop("decision")
        with self.assertRaisesRegex(ValueError, "adjudication"):
            self.evaluate()
        review["decision"] = dict(removed, reviewer_id=review["reviews"][0]["reviewer_id"])
        with self.assertRaisesRegex(ValueError, "adjudication"):
            self.evaluate()
        review["decision"] = removed
        review["reviews"][1]["reviewer_id"] = review["reviews"][0]["reviewer_id"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.evaluate()

    def test_no_override_on_consensus_even_if_identity_and_reason_are_valid(self):
        record = self.item(self.reviews, "D")
        decision = dict(copy.deepcopy(record["reviews"][0]), reviewer_id="fixture-3", reason="测试改判")
        decision["labels"]["claims"][0]["citations"][0]["support"] = "contradicted"
        record["decision"] = decision
        with self.assertRaisesRegex(ValueError, "unexpected adjudication"):
            self.evaluate()

    def test_aliases_and_invisible_reasons_rejected_in_direct_replay(self):
        record = self.item(self.reviews, "B")
        initial, ruling = record["reviews"][1], record["decision"]
        for row in (initial, ruling):
            saved = row["reviewer_id"]
            for alias in ("Fixture-1", "ＦＩＸＴＵＲＥ-1", "fixture-\u200b1", "\u200b"):
                row["reviewer_id"] = alias
                with self.subTest(alias=alias), self.assertRaises(ValueError):
                    self.evaluate()
            row["reviewer_id"] = saved
        ruling["reason"] = "\u200b"
        with self.assertRaisesRegex(ValueError, "adjudication"):
            self.evaluate()
        self.refusal()
        self.labels("D")["unattached_markers"][0]["reason"] = "\u200b"
        ruling["reason"] = "测试判定"
        with self.assertRaisesRegex(ValueError, "invalid refusal marker"):
            self.evaluate()

    def test_aware_times_checked_chronologically_even_when_offsets_differ(self):
        record = self.item(self.reviews, "B")
        record["reviews"][0]["reviewed_at"] = "2020-01-01T09:00:00+08:00"
        record["reviews"][1]["reviewed_at"] = "2020-01-01T02:00:00Z"
        record["decision"]["reviewed_at"] = "2020-01-01T10:00:00+08:00"
        self.evaluate()
        for stamp in ("2020-01-01T09:59:59+08:00", "9999-01-01T00:00:00Z", "2020-01-01T10:00:00"):
            record["decision"]["reviewed_at"] = stamp
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                self.evaluate()

    def test_repeated_source_keeps_each_span_and_counts_one_claim_source(self):
        answer = self.item(self.answers, "D")
        answer["answer"] = answer["answer"].replace("[S2]", "[S2][S2]")
        task = self.item(self.tasks(), "D")
        record = self.item(self.reviews, "D")
        record["task_hash"] = task["task_hash"]
        with self.assertRaisesRegex(ValueError, "unassigned"):
            self.evaluate()
        for rater in record["reviews"]:
            refs = rater["labels"]["claims"][0]["citations"]
            refs.append(dict(refs[0], start=task["markers"][1]["start"]))
        result = self.evaluate()
        evidence = self.item(result["evidence"], "D")["claims"][0]["links"]
        self.assertEqual([link["start"] for link in evidence], [16, 20])
        self.assertTrue(all(link["evidence"] for link in evidence))
        self.assertEqual(self.item(result["results"], "D")["claims"][0]["citations"], {"S2": "supported"})
        self.assertEqual(result["summary"]["agreement_by_pair"][0]["metrics"]["support"]["n"], 2)
        score = ev.evaluate(self.plan, result["results"], self.repairs)["groups"][0]["arms"]["D"]
        self.assertEqual(score["metrics"][ev.PRIMARY]["numerator"], 1)
        refs = self.labels("D")["claims"][0]["citations"]
        refs[1]["support"] = "partial"
        with self.assertRaisesRegex(ValueError, "conflicting repeated citation"):
            self.evaluate()
        refs[1] = dict(refs[0])
        with self.assertRaisesRegex(ValueError, "duplicate marker position"):
            self.evaluate()

    def test_independent_pair_agreement_and_label_origins(self):
        review = self.item(self.reviews, "D")
        review["reviews"].reverse()
        self.assertEqual(self.evaluate()["summary"]["agreement_by_pair"][0]["metrics"]["support"]["kappa"], 0.5)
        review["reviews"][0]["reviewer_id"] = "fixture-4"
        self.assertEqual(len(self.evaluate()["summary"]["agreement_by_pair"]), 2)
        review["kind"] = "human"
        with self.assertRaisesRegex(ValueError, "label origin"):
            self.evaluate()
        self.answers[0]["synthetic"] = False
        with self.assertRaisesRegex(ValueError, "mode mismatch"):
            self.evaluate()

    def test_incomplete_output_not_sent_to_review(self):
        answer = self.item(self.answers, "D")
        answer.update(status="incomplete", reason="stream_truncated")
        self.assertEqual(len(self.tasks()), 2)
        with self.assertRaisesRegex(ValueError, "extra review"):
            self.evaluate()
        self.reviews.remove(self.item(self.reviews, "D"))
        result = self.evaluate()
        self.assertEqual(result["summary"]["failed_n"], 1)
        d = ev.evaluate(self.plan, result["results"], self.repairs)["groups"][0]["arms"]["D"]
        self.assertIsNone(d["metrics"][ev.PRIMARY]["estimate"])
        self.assertEqual(d["failures"], {"stream_truncated": 1})

    def test_cli_two_stages_and_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for filename, rows in (("audit", self.audit), ("contexts", self.contexts)):
                (out / f"{filename}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
            cmd = [sys.executable, "-I", str(ROOT / "apps/api/scripts/attribute_geo.py")]
            inputs = ["--plan", str(DATA / "plan.json"), "--answers", str(DATA / "answers.jsonl"),
                      "--audit", str(out / "audit.jsonl"), "--contexts", str(out / "contexts.jsonl")]
            subprocess.run(cmd + inputs + ["--out-dir", str(out / "blind")], capture_output=True, check=True)
            self.assertEqual(read_jsonl(out / "blind/review_tasks.jsonl"), self.tasks())
            self.assertFalse((out / "blind/results.jsonl").exists())
            for name, args in (("demo", ["--demo"]), ("submitted", inputs + ["--reviews", str(DATA / "reviews.jsonl")])):
                subprocess.run(cmd + args + ["--out-dir", str(out / name)], capture_output=True, check=True)
                self.assertEqual(read_jsonl(out / name / "results.jsonl"), self.evaluate()["results"])
                self.assertEqual(read_jsonl(out / name / "evidence.jsonl"), self.evaluate()["evidence"])
                self.assertEqual(read_json(out / name / "summary.json"), self.evaluate()["summary"])


if __name__ == "__main__":
    unittest.main()
