"""Check the offline QA reader without starting a server, database or model."""

import base64
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import scoped_qa_view as view


def embedded(html):
    return json.loads(html.split('id="payload">', 1)[1].split("</script>", 1)[0])


class ScopedQaViewTest(unittest.TestCase):
    def test_both_replays_and_all_merchant_records_are_lossless(self):
        data = embedded(view.render())
        records = data["records"]
        merchants, items, questions = view.source.documents()
        self.assertEqual([r["id"] for r in records], list(questions))
        self.assertEqual(len(records), 24)
        for key in ("before", "after"):
            original = json.loads((view.REPLAY / (key + ".json")).read_text(encoding="utf-8"))
            self.assertEqual([r[key] for r in records], original.pop("rows"))
            self.assertEqual(data[key], original)
        self.assertEqual(data["before"]["counts"], dict(generation_requested=23, conflicting_evidence=1))
        self.assertEqual(data["after"]["counts"], dict(generation_requested=16, quote=2,
                         conflicting_evidence=2, insufficient_scoped_evidence=4))
        for row in records:
            scope, prompt = questions[row["id"]]
            self.assertEqual((row["merchant"], row["question"]), (merchants[scope][0], prompt))
            self.assertEqual({d["id"]: d["text"] for d in row["docs"]},
                             {k: d["text"] for k, d in items.items() if k.startswith(scope)})
            self.assertEqual(len(row["docs"]), 5)

    def test_quotes_and_conflicts_are_distinct_from_comparison_notes(self):
        data = embedded(view.render())
        rows = {r["id"]: r for r in data["records"]}
        self.assertEqual(list(data["examples"]), ["d02", "m02", "m09", "d05", "m01", "m10"])
        for qid, ref in (("d02", "a03"), ("m02", "x01")):
            item = rows[qid]
            self.assertEqual(item["before"]["outcome"], "generation_requested")
            self.assertEqual(item["after"]["outcome"], "quote")
            self.assertEqual(item["after"]["cited"], [ref])
        self.assertIn("a02", data["examples"]["d02"][1])
        for stage in ("before", "after"):
            self.assertNotIn("a02", rows["d02"][stage]["sources"])
            self.assertEqual(rows["d05"][stage]["cited"], ["b02", "b03"])
            self.assertEqual(rows["d05"][stage]["outcome"], "conflicting_evidence")
        self.assertEqual(rows["m09"]["before"]["outcome"], "generation_requested")
        self.assertEqual(rows["m09"]["after"]["outcome"], "conflicting_evidence")
        self.assertEqual(rows["m09"]["after"]["cited"], ["z01", "z02"])

    def test_unanswered_compound_claims_have_returned_supporting_material(self):
        data = embedded(view.render())
        rows = {r["id"]: r["after"] for r in data["records"]}
        for qid, refs in (("m01", ["x02", "x04"]), ("m10", ["z03", "z05"])):
            self.assertEqual(data["examples"][qid][1], refs)
            self.assertIn("仍未回答", data["examples"][qid][2])
            self.assertTrue(set(refs) <= set(rows[qid]["sources"]))
            self.assertEqual(rows[qid]["cited"], [])
            self.assertEqual(rows[qid]["outcome"], "insufficient_scoped_evidence")

    def test_rejects_drifted_inputs_rows_and_untraceable_quotes(self):
        raw = (view.REPLAY / "after.json").read_text(encoding="utf-8")
        _, items, questions = view.source.documents()
        for change, expected in (
            (lambda d: d["inputs"].update({"dining.json": "0" * 64}), "different development"),
            (lambda d: d["rows"].pop(), "inventory"),
            (lambda d: d["counts"].update(quote=3), "counts"),
            (lambda d: d["rows"][0].update(sources=["z01"]), "merchant mismatch"),
            (lambda d: d["rows"][0].update(text="模型输出"), "unexpected generation"),
            (lambda d: d["rows"][1].update(cited=["a02"]), "citation"),
            (lambda d: d["rows"][1].update(text="未见原文"), "untraceable"),
        ):
            with self.subTest(expected=expected):
                doc = json.loads(raw)
                change(doc)
                with patch.object(Path, "read_text", return_value=json.dumps(doc)):
                    with self.assertRaisesRegex(ValueError, expected):
                        view._read("after", items, questions)

    def test_offline_disclosures_and_content_hashes(self):
        html = view.render()
        for required in ("合成开发集", "未运行模型", "不代表回答准确率或真实商家效果", "有证据仍未作答",
                         "顺序不代表检索排名", "不能替代独立留出评测", "default-src 'none'"):
            self.assertIn(required, html)
        self.assertNotRegex(html, r"<(?:script|link|img)\b[^>]*\b(?:src|href)=")
        self.assertNotIn("unsafe-inline", html)
        for tag in ("script", "style"):
            content = re.search(f"<{tag}>(.*?)</{tag}>", html, re.DOTALL).group(1)
            digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", html)

    def test_evidence_cannot_close_the_inert_data_block(self):
        data = embedded(view.render())
        value = '</script><img src="https://example.invalid/a">&'
        data["records"][0]["docs"][0]["text"] = value
        with patch.object(view, "payload", return_value=data):
            html = view.render()
        self.assertNotIn(value, html)
        self.assertNotIn("innerHTML", html)
        self.assertEqual(embedded(html), data)

    def test_cli_matches_render_and_preserves_existing_file(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "问答.html"
            with patch.object(sys, "argv", ["scoped_qa_view", "--output", str(dest)]):
                with redirect_stdout(io.StringIO()):
                    view.main()
                self.assertEqual(dest.read_bytes(), view.render().encode("utf-8"))
                with patch.object(view, "render", return_value="changed"):
                    with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                        view.main()
                self.assertEqual(dest.read_bytes(), view.render().encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
