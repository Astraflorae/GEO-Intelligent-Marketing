"""Verify claims, anchors and unchanged evidence in the offline follow-up."""
from collections import Counter
from html import unescape
import json
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import qa_recheck_view as view


class QARecheckViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = view.render()
        cls.cards = dict(re.findall(r'<article id="(\w+)">(.*?)</article>', cls.page, re.S))

    def test_both_revisions_verbatim_and_linked(self):
        old = {r["question_id"]: r for r in view.audit.score.verify().values() if r["stage"] == "after"}
        _, items, _ = view.audit.score.run.replay.documents()
        self.assertEqual(set(self.cards), set(old))
        self.assertEqual(len(self.cards), 24)
        for line in (view.audit.OBS / "recheck.jsonl").read_bytes().splitlines():
            current = json.loads(line)
            qid = current["question_id"]
            card = self.cards[qid]
            self.assertIn(f'<h2>{current["question"]}</h2>', unescape(card))
            for text, row in zip(re.findall(r"<section>(.*?)</section>", card, re.S),
                                 (old[qid], current), strict=True):
                self.assertEqual(unescape(re.search(r"<p>(.*?)</p>", text, re.S)[1]), row["content"])
                self.assertEqual(re.findall(f'href="#{qid}-(\\w+)"', text), row["cited"])
            for key in current["sources"]:
                self.assertIn(items[key]["text"], unescape(card))
        ids = re.findall(r' id="([^"]+)"', self.page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', self.page)) - set(ids))

    def test_gap_index_and_counts(self):
        labels = Counter(re.search(r'class="label (\w+)"', card)[1] for card in self.cards.values())
        self.assertEqual(labels, {"new": 7, "both": 5, "none": 6, "missing": 6})
        self.assertEqual({qid for qid, card in self.cards.items() if "仍漏答" in card},
                         {"d06", "d07", "d11", "d12", "m08", "m11"})
        self.assertIn("不能据此计算回答准确率", self.page)
        self.assertIn("CITED:", self.cards["d01"])
        self.assertEqual(self.page, view.render())

    def test_summary_drift_is_rejected(self):
        with patch.object(view.audit, "summarize", return_value={}):
            with self.assertRaisesRegex(ValueError, "unexpected recheck summary"):
                view.render()

    def test_plain_text_only(self):
        attack = "<script>alert(1)</script>&"
        fragment = view._answer({"requests": [], "content": attack, "cited": []}, "复测", "abc")
        self.assertNotIn("<script", fragment)
        self.assertIn(attack, unescape(fragment))
        self.assertNotIn("<script", self.page)
        self.assertIn("default-src 'none'", self.page)


if __name__ == "__main__":
    unittest.main()
