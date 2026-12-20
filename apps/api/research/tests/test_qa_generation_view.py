"""Regression checks for the offline, archive-preserving QA comparison."""
import base64
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import qa_generation_view as view


def embedded(page):
    return json.loads(page.split('<script id="data" type="application/json">', 1)[1]
                      .split("</script>", 1)[0])


class QAGenerationViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = view.render()
        cls.data = embedded(cls.page)
        cls.records = {r["id"]: r for r in cls.data["records"]}

    def test_unmodified_replies_reviews_and_calls(self):
        rows = view.score.verify()
        reviews = view.score.labels(rows)
        self.assertEqual(len(self.data["records"]), 24)
        self.assertEqual(len(self.records), 24)
        self.assertEqual(self.data["summary"], view.score.summarize())
        seen = set()
        calls = []
        for qid, record in self.records.items():
            self.assertEqual(len(record["documents"]), 5)
            for stage in ("before", "after"):
                key = stage + "/" + qid
                seen.add(key)
                reply = record[stage]
                self.assertEqual(reply, dict(rows[key], reviews={j: reviews[j][key] for j in ("A", "B")}))
                self.assertEqual(reply["reviews"]["A"], reply["reviews"]["B"])
                calls.extend(reply["requests"])
                self.assertEqual(reply["question"], record["question"])
        self.assertEqual(seen, set(rows))
        self.assertEqual(len(calls), 42)
        self.assertEqual(sum(len(c["messages"]) for c in calls), 90)

    def test_changed_answers_and_reference_examples(self):
        for stage, count in (("before", 9), ("after", 10)):
            grades = [r[stage]["reviews"]["A"] for r in self.records.values()]
            self.assertEqual(grades.count("correct"), count)
            self.assertEqual(grades.count("abstain"), 14)
            self.assertIn("CITED:", self.records["d01"][stage]["content"])
            self.assertEqual(len(self.records["m05"][stage]["requests"]), 2)
        changes = {qid: (r["before"]["reviews"]["A"], r["after"]["reviews"]["A"])
                   for qid, r in self.records.items() if r["before"]["reviews"] != r["after"]["reviews"]}
        self.assertEqual(changes, {
            "d02": ("abstain", "correct"), "m02": ("abstain", "correct"),
            "m09": ("partial", "correct"), "m01": ("correct", "abstain"),
            "m10": ("correct", "abstain"),
        })
        for qid in (*changes, "d01", "m05"):
            self.assertIn(f'data-id="{qid}"', self.page)
        for phrase in ("未做人工盲评", "不能推断真实平台表现", "后续显示修补不回写"):
            self.assertIn(phrase, self.page)

    def test_refuses_drift_in_frozen_review(self):
        with patch.object(view.score, "summarize", return_value={}):
            with self.assertRaisesRegex(ValueError, "unexpected frozen"):
                view.render()

    def test_inert_roundtrip_and_offline_policy(self):
        hostile = {"content": '</script><script>alert(1)</script>&<img src=x onerror="alert(1)">\n中文'}
        with patch.object(view, "payload", return_value=hostile):
            page = view.render()
        self.assertNotIn("alert(1)</script>", page)
        self.assertEqual(embedded(page), hostile)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            digest = base64.b64encode(sha256(body.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        self.assertNotRegex(view._JS, r"innerHTML|outerHTML|document\.write|eval\(|fetch\(")

    def test_exclusive_output_and_byte_reproducibility(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "report.html"
            stdout = io.StringIO()
            with patch.object(sys, "argv", ["viewer", "--output", str(target)]), redirect_stdout(stdout):
                view.main()
                self.assertEqual(target.read_bytes(), self.page.encode())
                self.assertIn(sha256(target.read_bytes()).hexdigest(), stdout.getvalue())
                target.write_bytes(b"existing")
                with self.assertRaises(FileExistsError):
                    view.main()
                self.assertEqual(target.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
