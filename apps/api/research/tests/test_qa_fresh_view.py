"""Verify the single-build cohort reader without a database or model."""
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
from scripts import qa_fresh_view as view, score_qa_fresh as audit


class FreshViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = audit.verify()
        cls.page = view.render()

    def test_separate_cohorts_and_limitations(self):
        self.assertIn("两组商家、资料和问题不同，不逐题配对", self.page)
        self.assertIn("引齐不等于答对", self.page)
        self.assertIn("仍需独立人工复核", self.page)
        self.assertNotIn("旧版", self.page)
        self.assertNotIn("新版", self.page)
        boards = self.page.split('<div class="board">')[1:]
        self.assertEqual(len(boards), 2)
        for block, values in zip(boards, [["12/12", "12/12", "24/24"], ["7/12", "0/12", "3/24"]], strict=True):
            self.assertEqual(re.findall(r"<strong>(\d+/\d+)</strong>", block), values)
        indexes = self.page.split('<div class="index"')[1:]
        for group, block in zip(("abxy", "efcd"), indexes, strict=True):
            links = re.findall(r'<div class="tile"><a href="#(\w+)">', block)
            self.assertEqual(links, [k + str(i) for k in group for i in range(1, 5)])
        alert = re.search(r'<div class="alert">(.*?)</div>', self.page, re.S)[1]
        self.assertIn('href="#d2-casual"', alert)
        self.assertEqual(self.rows["d2-casual"]["trust"], "unverified")

    def test_all_originals_inputs_and_answers(self):
        _, items, questions, pairs = view.run.documents()
        cards = dict(re.findall(r'<article id="(\w+)">(.*?)</article>', self.page, re.S))
        self.assertEqual(set(cards), set(pairs))
        answers = dict(re.findall(r'<section id="([^"]+)">(.*?)</section>', self.page, re.S))
        self.assertEqual(len(answers), 64)
        for qid, (owner, question) in questions.items():
            row = self.rows[qid]
            key = qid.split("-")[0]
            card, section = cards[key], answers[qid]
            self.assertIn(f"<h3>{question}</h3>", unescape(section))
            self.assertIn(pairs[key]["answer"], unescape(card))
            for source, item in items.items():
                if source.startswith(owner):
                    self.assertIn(item["text"], unescape(card))
            body = re.search(r'<p class="answer">(.*?)</p>', section, re.S)[1]
            self.assertEqual(unescape(body), row["content"])
            refs = dict(re.findall(r'class="refs"><small>(.*?)</small>(.*?)</div>', section, re.S))
            for label, expected in [("召回", row["sources"]), ("实际引用", row["cited"]),
                                    ("送入模型", view.scoring.prompt_refs(row, items))]:
                self.assertEqual(re.findall(f'href="#{key}-(\\w+)"', refs.get(label, "")), expected)
            for call in row["requests"]:
                if "raw" in call:
                    self.assertIn(call["raw"], unescape(section))
                for message in call["messages"]:
                    self.assertIn(message["content"], unescape(section))

    def test_links_and_literal_display(self):
        ids = re.findall(r' id="([^"]+)"', self.page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', self.page)) - set(ids))
        payload = '</p><script>alert("x")</script>&'
        row = dict(self.rows["a1-short"], content=payload, requests=[])
        answer = view._answer("a1", "short", row, ["a01", "a02"], {}, {})
        self.assertIn(payload, unescape(answer))
        self.assertNotIn("<script", self.page + answer)
        self.assertIn("default-src 'none'", self.page)

    def test_ledger_and_merchant_checks(self):
        rows = dict(self.rows)
        rows["e1-short"] = dict(rows["e1-short"], sources=["a01"])
        with self.assertRaisesRegex(ValueError, "bad merchant"):
            view._page(rows)
        with patch.object(audit, "verify", return_value=rows):
            with self.assertRaisesRegex(ValueError, "unexpected fresh ledger"):
                view.render()

    def test_both_ratings_follow_their_own_card_order(self):
        labels = audit.reviews(self.rows)
        answers = dict(re.findall(r'<section id="([^"]+)">(.*?)</section>', self.page, re.S))
        for qid, body in answers.items():
            for judge, grades in labels.items():
                self.assertIn(judge + " " + view.reader.LABELS[grades[qid]], body)
        self.assertEqual([k for k in answers if labels["A"][k] != labels["B"][k]], ["d3-short"])

    def test_exclusive_cli_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.html"
            with patch.object(sys, "argv", ["view", "--output", str(path)]), redirect_stdout(io.StringIO()):
                view.main()
                self.assertEqual(path.read_bytes(), self.page.encode())
                with self.assertRaises(FileExistsError):
                    view.main()


if __name__ == "__main__":
    unittest.main()
