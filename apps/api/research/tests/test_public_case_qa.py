"""Replay the fixed open-summary packet without invoking any model."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import case_questions as qa
from scripts.measure_cases import PLAN


class PublicSummaryTests(unittest.TestCase):
    def setUp(self):
        self.packet = json.loads((qa.BASE / "case_answers.json").read_text(encoding="utf8"))

    def rehash(self):
        p = self.packet
        p["run_hash"] = qa.digest([p["plan"], p["model"], p["responses"]])

    def test_frozen_counts_and_no_inference(self):
        self.assertEqual(qa.digest(qa.plan()), PLAN)
        report = qa.report(self.packet)
        self.assertTrue(report["matches_release"])
        self.assertEqual((report["planned"], report["distinct_prompts"], report["formal_answers"]), (24, 20, 0))
        self.assertEqual([report["arms"][arm]["target_marker"] for arm in qa.ARMS], [7, 8, 2, 1])
        self.assertEqual([p["same_answer"] for p in report["repeated"]], [True] * 4)
        self.assertEqual(report["resources"]["output_tokens"], {"known_sum": 1212, "missing": 0})
        self.assertEqual(report["resources"]["input_tokens"], {"known_sum": 4071, "missing": 0})

    def test_crosses_and_actual_prompt(self):
        cells = {}
        for j in qa.plan()["jobs"]:
            messages = qa.messages(j)
            message = json.loads(messages[1]["content"])
            self.assertEqual(set(message), {"question", "sources"})
            self.assertTrue(all(set(s) == {"citation_id", "text"} for s in message["sources"]))
            self.assertEqual(qa.digest(messages), j["prompt_hash"])
            cells.setdefault((j["case_id"], j["kind"]), {})[j["arm"]] = j["inputs"]
        for (name, wording), arms in cells.items():
            if name in {"magic-mouse-gen1", "arc-touch-bt"} and wording == "original":
                order = lambda key: [s["id"] for s in arms[key]]
                texts = lambda key: {s["id"]: s["text"] for s in arms[key]}
                self.assertEqual(order("before"), order("text_only"))
                self.assertEqual(order("after"), order("order_only"))
                self.assertEqual(texts("before"), texts("order_only"))
                self.assertEqual(texts("after"), texts("text_only"))
                self.assertNotEqual(order("after"), order("before"))
                self.assertEqual([k for k in texts("before") if texts("before")[k] != texts("after")[k]], [name])
            else:
                self.assertEqual(set(arms), {"before", "after"})

    def test_tampered_and_reordered_answers(self):
        rows = self.packet["responses"]
        rows[0]["answer"] += "!"
        with self.assertRaisesRegex(ValueError, "drift"):
            qa.verify(self.packet)
        rows.reverse()
        self.rehash()
        with self.assertRaisesRegex(ValueError, "order"):
            qa.verify(self.packet)

    def test_rehash_does_not_allow_different_protocol(self):
        self.packet["plan"]["jobs"][0]["inputs"].reverse()
        self.rehash()
        with self.assertRaisesRegex(ValueError, "drift"):
            qa.verify(self.packet)

    def test_matching_protocol_does_not_certify_a_different_run(self):
        self.packet["responses"][0]["usage"]["latency_ms"] += 1
        self.rehash()
        self.assertFalse(qa.report(self.packet)["matches_release"])
        self.packet["model"].pop("model_sha256")
        self.rehash()
        with self.assertRaisesRegex(ValueError, "wrong model"):
            qa.verify(self.packet)

    def test_no_fictitious_sources_on_failure(self):
        p = self.packet
        j, r = p["plan"]["jobs"][0], p["responses"][0]
        r.update(answer="", status="failed", reason="unavailable")
        r["usage"].update(input_tokens=None, output_tokens=None)
        self.rehash()
        self.assertEqual(qa.report(p)["resources"]["input_tokens"]["missing"], 1)
        self.assertIsNone(qa.signals(j, r)["target_rank"])
        self.assertEqual(qa.signals(j, dict(r, answer="S1: [S0] [S99]"))["unmapped"], ["S99"])
        view = qa.view(p, j["case_id"], qa.corpus())
        self.assertEqual(next(r["sources"] for group in view["questions"] for r in group["records"]
                              if r["status"] == "failed"), [])

    def test_invalid_model_and_resources(self):
        for mutate in [lambda p: p["responses"][0].update(ordinal=True),
                       lambda p: p["model"].update(network_allowed=True),
                       lambda p: p["model"]["settings"].update(temperature=1),
                       lambda p: p["responses"][0]["usage"].update(output_tokens=257),
                       lambda p: p["responses"][0]["usage"].update(cost_cny=1)]:
            with self.subTest(change=mutate):
                self.setUp()
                mutate(self.packet)
                self.rehash()
                with self.assertRaises(ValueError):
                    qa.verify(self.packet)


if __name__ == "__main__":
    unittest.main()
