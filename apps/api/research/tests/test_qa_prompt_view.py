"""Byte reproducibility and evidence-level checks for the offline four-arm reader."""
from contextlib import redirect_stdout
from html import unescape
import io
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import qa_prompt_view as view


class PromptViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = view.audit.verify()
        cls.page = view.render()
        cls.cards = dict(re.findall(r'<article id="([^"]+)">(.*?)</article>', cls.page, re.S))
        cls.sections = dict(re.findall(r'<section id="([^"]+)">(.*?)</section>', cls.page, re.S))

    def test_every_arm_input_and_output(self):
        _, items, questions, pairs = view.run.archive.run.documents()
        self.assertEqual(len(self.cards), 28)
        self.assertEqual(len(self.sections), 112)
        for row in self.rows:
            qid, arm = row["question"], row["arm"]
            text = self.sections[f"{qid}-{arm}"]
            check = view.audit.classify(row)
            raw = re.search(r'<pre class="raw">(.*?)</pre>', text, re.S)[1]
            self.assertEqual(unescape(raw), row["result"].get("raw", row["result"].get("failure")))
            inputs = [unescape(value) for value in re.findall(r"<pre>(.*?)</pre>", text, re.S)]
            self.assertEqual(inputs, [m["content"] for m in row["messages"]] + [check["body"]])
            card = unescape(self.cards[qid])
            self.assertIn(questions[qid][1], card)
            self.assertIn(pairs[qid.split("-")[0]]["answer"], card)
            for source in set(row["refs"].values()) | set(check["required"]):
                self.assertIn(items[source]["text"], card)
            for key, source in row["refs"].items():
                self.assertIn(f"{key} → {source}", unescape(text))
            refs = dict(re.findall(r'class="refs"><small>(.*?)</small>(.*?)</div>', text, re.S))
            for label, expected in [("识别引用", check["cited"]), ("其中额外", check["extra"])]:
                self.assertEqual(re.findall(f'href="#{qid}-(\\w+)"', refs.get(label, "")), expected)

    def test_echo_not_presented_as_a_success(self):
        counts = view.audit.summarize()["groups"]["complete"]
        self.assertEqual([counts[a]["n"] for a in view.ARMS], [18] * 4)
        for key, values in (("refusal", [9, 9, 3, 1]), ("covered", [5, 2, 3, 6]),
                            ("covered_echo", [0, 0, 1, 4]), ("empty", [0, 0, 2, 3])):
            self.assertEqual([counts[a][key] for a in view.ARMS], values)
        self.assertIn("观察结果后补充", self.page)
        self.assertIn("引齐不等于答对", self.page)
        for row in self.rows:
            result = view.audit.classify(row)
            block = self.sections[row["question"] + "-" + row["arm"]]
            self.assertEqual("正文仅原样复述问题" in block, result["echo"])
            self.assertEqual("虽引齐，也未作答" in block, result["echo"] and result["covered"])
            if not result["body"] and "failure" not in row["result"]:
                self.assertIn(">空白</span>", block)

    def test_links_and_literal_text(self):
        ids = re.findall(r' id="([^"]+)"', self.page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', self.page)) - set(ids))
        attack = '</pre><script>alert("x")</script>&'
        row = self.rows[0]
        altered = dict(row, result=dict(row["result"], raw=attack))
        html = view._output(altered, view.audit.classify(altered))
        self.assertIn(attack, unescape(html))
        self.assertNotIn("<script", self.page + html)
        self.assertIn("default-src 'none'", self.page)

    def test_rejects_drift(self):
        with patch.object(view.audit, "summarize", return_value={}):
            with self.assertRaisesRegex(ValueError, "unexpected prompt summary"):
                view.render()

    def test_cli_is_exclusive_and_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "prompt.html"
            with patch.object(sys, "argv", ["reader", "--output", str(path)]), redirect_stdout(io.StringIO()):
                view.main()
                self.assertEqual(path.read_bytes(), self.page.encode())
                with self.assertRaises(FileExistsError):
                    view.main()


if __name__ == "__main__":
    unittest.main()
