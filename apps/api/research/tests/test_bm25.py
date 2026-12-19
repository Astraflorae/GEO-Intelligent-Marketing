"""All examples are synthetic and require neither the app nor a database."""

import json
import math
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.research.bm25 import BM25Index, Config, Page, tokenize
from app.research.bm25_probe import run_probe
from app.research.dataset import normalized_text, text_hash
from app.research.manifest import canonical_hash
from scripts import probe_geo_bm25


def fixture(name):
    path = ROOT / "research/fixtures/bm25" / (name + ".jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class IndexTests(unittest.TestCase):
    def test_tokenizer(self):
        self.assertEqual(list(tokenize("周末，餐厅 ＭＴ５５０ 2.4GHz Ａ-９")),
                         ["周", "末", "周末", "餐", "厅", "餐厅", "mt550", "2.4ghz", "a-9"])

    def test_hand_calculation(self):
        # N=2, df(tea)=1, tf(tea)=2, dl=3, avgdl=2. Repetitions count once in query.
        index = BM25Index([Page("1", "https://a.test/", "tea tea cake"),
                           Page("2", "https://b.test/", "rice")])
        expected = math.log(2) * (2 * 2.2) / (2 + 1.2 * (0.25 + 0.75 * 3 / 2))
        hit, = index.search("tea tea")
        self.assertAlmostEqual(hit.score, expected, places=12)
        self.assertEqual(hit, index.search("TEA")[0])
        self.assertEqual(index.search("matcha"), [])

    def test_chunks_count_once_and_keep_best_span(self):
        cfg = Config(chunk_chars=4, overlap_chars=0)
        # Chinese bigrams make several chunks lexically relevant on one page.
        page = Page("x", "https://a.test/", "花园明月花园花园花园花园")
        hit, = BM25Index([page], cfg).search("花园")
        self.assertEqual((hit.rank, hit.start, hit.end), (1, 4, 8))
        self.assertNotEqual(BM25Index([page], cfg).index_hash, BM25Index([page]).index_hash)

    def test_page_limits_ties_and_index_order(self):
        pages = [Page(str(i), f"https://a.test/?sku={i}", f"tea v{i}") for i in range(23)]
        first, second = BM25Index(pages), BM25Index(reversed(pages))
        self.assertEqual(first.index_hash, second.index_hash)
        self.assertEqual(first.search("tea"), second.search("tea"))
        self.assertEqual(len(first.search("tea")), 20)
        expected = sorted(pages, key=lambda p: canonical_hash(p.canonical_url))
        self.assertEqual([h.document_id for h in first.search("tea")], [p.document_id for p in expected[:20]])

    def test_duplicate_pages_fail_closed(self):
        original = Page("1", "https://a.test/", "一餐")
        other = Page("2", "https://b.test/", "一　餐")
        for duplicate in (replace(other, document_id="1"), replace(other, canonical_url=original.canonical_url),
                          replace(other, text=" 一餐 ")):
            with self.subTest(duplicate=duplicate), self.assertRaisesRegex(ValueError, "duplicate"):
                BM25Index([original, duplicate])
        with self.assertRaisesRegex(ValueError, "identity"):
            Page("1", "https://a.test/?utm_source=x", "一餐")

    def test_invalid_inputs(self):
        for options in ({"k1": float("nan")}, {"b": -1}, {"page_k": 9}, {"context_pages": 11},
                        {"candidate_depth": 9}, {"reranker": "fusion"}, {"chunk_chars": 32}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Config(**options)
        for pages in ([], [Page("x", "https://a.test/", "…！")]):
            with self.assertRaises(ValueError):
                BM25Index(pages)


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.docs = fixture("documents")
        self.queries = fixture("queries_dev")
        self.edits = fixture("variants")

    def probe(self):
        return run_probe(self.docs, self.queries, self.edits, {}, synthetic=True)

    def test_aa_and_single_page(self):
        result = self.probe()
        self.assertEqual(result.summary["aa_matches"], len(self.queries))
        self.assertEqual(result.summary["arm_units"], len(self.queries) * 3)
        self.assertEqual(result.summary["actual_answer_count"], 0)
        for q in self.queries:
            rows = [r for r in result.audit if r["question_id"] == q["question_id"]]
            self.assertEqual([r["arm"] for r in rows], ["A", "B", "D"])
            self.assertEqual(len({r["background_hash"] for r in rows}), 1)
            self.assertTrue(all(r["synthetic"] for r in rows))
            if q["question_id"] == "q2":  # D is an explicit no-op.
                for key in ("index_hash", "pages", "target_version_hash", "context_hash"):
                    self.assertEqual(rows[0][key], rows[2][key])
            else:
                self.assertEqual(len({r["index_hash"] for r in rows}), 3)

    def test_no_old_chunks_even_when_unique_term_vanishes(self):
        # Use a unique token in the original only, beyond the first chunk.
        text = "阳光花园" * 80 + " s4401"
        self.docs[0].update(text=text, normalized_text_hash=text_hash(text))
        self.queries[0]["text"] = "s4401"
        for row in self.edits[:2]:
            row["parent_hash"] = text_hash(text)
        original, b, d = self.probe().audit[:3]
        self.assertEqual(original["target_rank"], 1)
        self.assertGreater(original["pages"][0]["start"], 0)
        self.assertEqual((b["candidates"], d["candidates"]), ([], []))

    def test_empty_and_competitor_only_miss(self):
        result = self.probe()
        for row in result.audit:
            if row["question_id"] == "q4":
                self.assertEqual(row["pages"], [])
                self.assertIsNone(row["target_rank"])
            if row["question_id"] == "q6":
                self.assertEqual([h["document_id"] for h in row["pages"]], ["yi-menu"])
                self.assertIsNone(row["target_rank"])
            if row["question_id"] == "q5" and row["arm"] == "D":
                self.assertEqual(row["target_rank"], 6)
                self.assertNotIn(row["target_document_id"], [h["document_id"] for h in row["context_map"]])

    def test_anonymous_context_and_exact_mapping(self):
        result = self.probe()
        audit = {row["probe_id"]: row for row in result.audit}
        self.assertEqual(len(audit), len(result.contexts))
        texts = {d["normalized_text_hash"]: normalized_text(d["text"]) for d in self.docs + self.edits}
        for ctx in result.contexts:
            self.assertEqual(set(ctx), {"probe_id", "question", "sources"})
            trace = audit[ctx["probe_id"]]
            self.assertEqual(trace["context_hash"], canonical_hash([ctx["question"], ctx["sources"]]))
            self.assertLessEqual(len(ctx["sources"]), 5)
            for src, hit in zip(ctx["sources"], trace["context_map"], strict=True):
                self.assertEqual(src, {"citation_id": hit["citation_id"],
                                       "text": texts[hit["version_hash"]][hit["start"]:hit["end"]]})
                if hit["document_id"] == trace["target_document_id"]:
                    self.assertEqual(hit["version_hash"], trace["target_version_hash"])

    def test_reordering_and_hidden_fields_do_not_change_predictions(self):
        expected = self.probe()
        self.queries[0].update(gold_answer="hidden answer", expected_evidence_ids=["not-for-ranking"])
        self.queries.reverse()
        self.docs.reverse()
        self.edits.reverse()
        self.assertEqual(self.probe(), expected)

    def test_aa_mismatch_stops_output(self):
        with patch.object(BM25Index, "search", side_effect=[[], ["mismatch"]]):
            with self.assertRaisesRegex(ValueError, "A/A"):
                self.probe()

    def test_reject_stale_tampered_absent_or_repeated_edits(self):
        for first in ({"parent_hash": "stale"}, {"text": "替换正文"}, {"document_id": "yi-seats"}):
            with self.subTest(first=first), self.assertRaises(ValueError):
                run_probe(self.docs, self.queries, [{**self.edits[0], **first}, *self.edits[1:]], {}, synthetic=True)
        for edits in (self.edits[1:], self.edits + self.edits[:1]):
            with self.assertRaises(ValueError):
                run_probe(self.docs, self.queries, edits, {}, synthetic=True)

    def test_reject_holdout_and_unapproved_input(self):
        self.queries[0]["split"] = "holdout"
        with self.assertRaisesRegex(ValueError, "development"):
            self.probe()
        self.queries[0]["split"] = "dev"
        self.docs[0].update(origin="candidate", content_scope="short_excerpt")
        with self.assertRaisesRegex(ValueError, "synthetic"):
            self.probe()
        with self.assertRaisesRegex(ValueError, "unapproved"):
            run_probe(self.docs, self.queries, self.edits, {})

    def test_development_checks_and_private_random_ids(self):
        # Exercise validation in memory. These mock approvals never become
        # dataset records or evidence of an actual human review.
        rights = dict(research_use="approved", local_retention="approved", adaptation="approved")
        for doc in self.docs:
            doc.update(origin="unit_test", rights=rights, review_status="approved", usage_status="approved",
                       fetch_status="success", content_status="readable", content_scope="full_text")
        for row in self.queries + self.edits:
            row.update(origin="unit_test", review_status="approved", reviewer_id="unit-test")
        args = self.docs, self.queries, self.edits, {}
        first, second = run_probe(*args), run_probe(*args)
        self.assertEqual(first.summary, second.summary)
        self.assertNotEqual(first.audit[0]["probe_id"], second.audit[0]["probe_id"])
        self.edits[0]["review_status"] = "pending"
        with self.assertRaisesRegex(ValueError, "variant review"):
            run_probe(*args)
        rights["adaptation"] = "pending"
        with self.assertRaisesRegex(ValueError, "adaptation"):
            run_probe(*args)

    def test_private_output_cannot_overwrite_or_escape(self):
        result = self.probe()
        with tempfile.TemporaryDirectory() as temp, patch.object(probe_geo_bm25, "ROOT", Path(temp).resolve()):
            output = Path(temp) / "research/local/probe"
            probe_geo_bm25.write_probe(result, output)
            self.assertEqual(probe_geo_bm25.read_rows(output / "contexts.jsonl"), result.contexts)
            self.assertEqual(probe_geo_bm25.read_rows(output / "audit.jsonl"), result.audit)
            self.assertEqual(json.loads((output / "summary.json").read_text(encoding="utf-8")), result.summary)
            with self.assertRaises(FileExistsError):
                probe_geo_bm25.write_probe(result, output)
            with self.assertRaisesRegex(ValueError, "new directory"):
                probe_geo_bm25.write_probe(result, output / "../../public")

    def test_cli_from_arbitrary_directory(self):
        command = [sys.executable, "-I", str(ROOT / "apps/api/scripts/probe_geo_bm25.py")]
        raw = subprocess.check_output(command, cwd=ROOT / "research", text=True)
        report = json.loads(raw)
        self.assertEqual(report["trace_hash"], self.probe().summary["trace_hash"])
        self.assertEqual(report["scope"], "synthetic_engineering")
        self.assertIn("bm25.py", report["source_hashes"])


if __name__ == "__main__":
    unittest.main()
