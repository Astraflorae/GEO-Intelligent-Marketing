"""Check that the orders comparison displays both original ledgers, including misses."""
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
from scripts import qa_orders_view as view


class OrdersViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before, cls.after = view.audit.verify()
        cls.page = view.render()

    def test_all_questions_responses_and_citations(self):
        _, items, _, pairs = view.transfer.run.documents()
        cards = dict(re.findall(r'<article id="(\w+)">(.*?)</article>', self.page, re.S))
        self.assertEqual(set(cards), set(pairs))
        self.assertEqual(self.page.count('<section>'), 64)
        for key, pair in pairs.items():
            card = cards[key]
            self.assertIn(pair["answer"], unescape(card))
            for source, item in items.items():
                if source.startswith(key[0]):
                    self.assertIn(item["text"], unescape(card))
            sections = re.findall(r"<section>(.*?)</section>", card, re.S)
            for n, style in enumerate(("short", "casual")):
                qid = key + "-" + style
                self.assertIn(pair[style], unescape(card))
                for index, rows in enumerate((self.before, self.after)):
                    row = rows[qid]
                    section = sections[n * 2 + index]
                    body = re.search(r'<p class="answer">(.*?)</p>', section, re.S)[1]
                    self.assertEqual(unescape(body), row["content"])
                    refs = dict(re.findall(r'class="refs"><small>(.*?)</small>(.*?)</div>', section, re.S))
                    for label, codes in [("实际引用", row["cited"]), ("召回", row["sources"]),
                                         ("其中额外", sorted(set(row["cited"]) - set(pair["requires"]))),
                                         ("仍缺原文", sorted(set(pair["requires"]) - set(row["cited"])))]:
                        self.assertEqual(re.findall(f'href="#{key}-(\\w+)"', refs.get(label, "")), codes)
                    for call in row["requests"]:
                        if "raw" in call:
                            self.assertIn(call["raw"], unescape(section))

    def test_summary_and_internal_navigation(self):
        summary = view.audit.summarize()
        for metric in ("complete_refs", "covered_refs", "unknown_with_citations"):
            old, new = [summary[s]["all"][metric] for s in ("before", "after")]
            self.assertIn(f"<strong>{old} → {new}</strong>", self.page)
        self.assertIn("不等于回答正确", self.page)
        self.assertIn("不沿用上一轮的正文判读", self.page)
        ids = re.findall(r' id="([^"]+)"', self.page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', self.page)) - set(ids))
        self.assertNotIn("<script", self.page)
        self.assertIn("default-src 'none'", self.page)

    def test_unverified_but_fully_linked_examples_are_flagged(self):
        alert = re.search(r'<div class="alert">(.*?)</div>', self.page, re.S)[1]
        self.assertIn("未核实", alert)
        linked = re.findall(r'href="#([^"]+)"', alert)
        self.assertEqual(linked, ["x2-casual", "y3-casual"])
        self.assertEqual(linked, view.audit.summarize()["after"]["all"]["complete_but_unverified"])

    def test_mismatched_question_rejected(self):
        altered = {**self.before, "a1-short": self.before["b1-short"]}
        with self.assertRaisesRegex(ValueError, "mismatched answer"):
            view._page(altered, self.after)

    def test_response_text_escaped_without_filtering(self):
        payload = '</p><script>alert("x")</script>&'
        row = dict(self.after["b1-short"], content=payload)
        section = view._answer("b1", row, ["b02", "b03"], {}, "新版")
        self.assertIn(payload, unescape(section))
        self.assertNotIn("<script", section)

    def test_cli_reproduces_bytes_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "orders.html"
            with patch.object(sys, "argv", ["view", "--output", str(target)]), redirect_stdout(io.StringIO()):
                view.main()
                self.assertEqual(target.read_bytes(), self.page.encode())
                with self.assertRaises(FileExistsError):
                    view.main()


if __name__ == "__main__":
    unittest.main()
