"""Offline paired reader checks against the original ledger and blinded card assignments."""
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
from scripts import qa_transfer_view as view


class TransferViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = view.render()
        cls.rows = view.audit.verify()
        cls.marks = view.audit.reviews(cls.rows)
        cls.cards = dict(re.findall(r'<article id="(\w+)">(.*?)</article>', cls.page, re.S))

    def test_pairing_answers_prompt_links_and_ratings(self):
        _, items, _, pairs = view.audit.run.documents()
        self.assertEqual(self.cards.keys(), pairs.keys())
        self.assertEqual(len(self.cards), 16)
        self.assertEqual(len(self.rows), 64)
        for key, pair in pairs.items():
            article = self.cards[key]
            self.assertIn(pair["answer"], unescape(article))
            for source, item in items.items():
                if source.startswith(key[0]):
                    self.assertIn(item["text"], unescape(article))
            sections = re.findall(r"<section>(.*?)</section>", article, re.S)
            tokens = [stage + "/" + key + "-" + style for style in ("short", "casual")
                      for stage in ("earlier", "later")]
            for token, section in zip(tokens, sections, strict=True):
                row = self.rows[token]
                self.assertIn(row["question"], unescape(article))
                body = re.search(r'<p class="answer">(.*?)</p>', section, re.S)[1]
                self.assertEqual(unescape(body), row["content"])
                for judge, ratings in self.marks.items():
                    self.assertIn(judge + " " + view.LABELS[ratings[token]], section)
                displayed = dict(re.findall(r'class="refs"><small>(.*?)</small>(.*?)</div>', section, re.S))
                refs = {"召回": row["sources"], "最终引用": row["cited"]}
                if row["requests"]:
                    refs["送入模型"] = view.audit.prompt_refs(row, items)
                self.assertEqual(displayed.keys(), refs.keys())
                for label, codes in refs.items():
                    self.assertEqual(re.findall(f'href="#{key}-(\\w+)"', displayed[label]), codes)
                for call in row["requests"]:
                    if "raw" in call:
                        self.assertIn(call["raw"], unescape(section))
                    for message in call["messages"]:
                        self.assertIn(message["content"], unescape(section))

    def test_complete_index_and_labels(self):
        ids = re.findall(r' id="([^"]+)"', self.page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', self.page)) - set(ids))
        self.assertEqual(self.page.count('class="tile"'), 16)
        self.assertIn("引文覆盖不等于回答准确率", self.page)
        self.assertIn("未经独立人工审核", self.page)
        for src, refs, expected in [([], [], "漏召回"), (["a"], [], "缺引文"), (["a"], ["a"], "引齐")]:
            row = dict(sources=src, cited=refs)
            self.assertEqual(view._state(row, ["a"])[1], expected)
            self.assertEqual(view._state(row, [])[1], "有引用" if refs else "未知")

    def test_summary_integrity(self):
        with patch.object(view.audit, "summarize", return_value={}):
            with self.assertRaisesRegex(ValueError, "unexpected transfer summary"):
                view.render()

    def test_inert_archived_model_and_review_text(self):
        payload = '</pre><script>alert("x")</script>&'
        call = dict(messages=[dict(role="user", content=payload)], raw=payload)
        html = view._calls([call])
        self.assertEqual(unescape(html).count(payload), 2)
        marks = {j: dict(label="partial", reason=payload) for j in ("A", "B")}
        row = dict(stage="later", sources=[], cited=[], content=payload, requests=[], trust="unverified",
                   status="completed", refuse_reason="")
        answer = view._answer("a1", row, marks, [], {})
        self.assertEqual(unescape(answer).count(payload), 3)
        self.assertNotIn("<script", self.page + answer + html)
        self.assertIn("default-src 'none'", self.page)

    def test_exclusive_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "reader.html"
            with patch.object(sys, "argv", ["reader", "--output", str(output)]), redirect_stdout(io.StringIO()):
                view.main()
                self.assertEqual(output.read_bytes(), self.page.encode())
                with self.assertRaises(FileExistsError):
                    view.main()


if __name__ == "__main__":
    unittest.main()
