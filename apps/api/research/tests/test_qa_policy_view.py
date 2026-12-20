"""Check the static policy report against both frozen ledgers."""
from collections import Counter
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
from scripts import qa_policy_view as view


class PolicyViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = view.render()
        cls.cards = dict(re.findall(r'<article id="(\w+)">(.*?)</article>', cls.page, re.S))

    def test_verbatim_answers_links_and_originals(self):
        _, items, questions = view.audit.trial.run.replay.documents()
        self.assertEqual(set(self.cards), set(questions))
        self.assertEqual(len(self.cards), 24)
        before = view.audit.read_rows(view.audit.prior.OBS, "recheck")
        after = view.audit.read_rows(view.audit.OBS, "policy")
        for old, new in zip(before, after, strict=True):
            qid = new["question_id"]
            card = self.cards[qid]
            self.assertIn(f'<h2>{new["question"]}</h2>', unescape(card))
            for section, row in zip(re.findall(r"<section>(.*?)</section>", card, re.S),
                                    (old, new), strict=True):
                self.assertEqual(unescape(re.search(r"<p>(.*?)</p>", section, re.S)[1]), row["content"])
                self.assertEqual(re.findall(f'href="#{qid}-(\\w+)"', section), row["cited"])
            for key in new["sources"]:
                self.assertIn(items[key]["text"], unescape(card))
        ids = re.findall(r' id="([^"]+)"', self.page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(re.findall(r'href="#([^"]+)"', self.page)) - set(ids))

    def test_six_changes_and_eighteen_stable(self):
        categories = {qid: re.search(r'class="label (\w+)"', card)[1] for qid, card in self.cards.items()}
        self.assertEqual(Counter(categories.values()), {"new": 6, "both": 10, "missing": 2, "none": 6})
        self.assertEqual(list(self.cards)[:6], ["d06", "d07", "d11", "d12", "m08", "m11"])
        self.assertEqual({qid for qid, label in categories.items() if label == "missing"}, {"d05", "m09"})
        for qid, card in self.cards.items():
            old, new = re.findall(r'<section>.*?<p>(.*?)</p>', card, re.S)
            self.assertEqual(old != new, categories[qid] == "new")
        self.assertIn("18/18 不等于准确率", self.page)
        self.assertNotIn("<script", self.page)
        self.assertIn("default-src 'none'", self.page)

    def test_summary_mismatch(self):
        with patch.object(view.audit, "compare", return_value={}):
            with self.assertRaisesRegex(ValueError, "unexpected policy summary"):
                view.render()

    def test_cli_reproducible_without_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "offline.html"
            with patch.object(sys, "argv", ["view", "--output", str(target)]), redirect_stdout(io.StringIO()):
                view.main()
                self.assertEqual(target.read_bytes(), self.page.encode())
                with self.assertRaises(FileExistsError):
                    view.main()


if __name__ == "__main__":
    unittest.main()
