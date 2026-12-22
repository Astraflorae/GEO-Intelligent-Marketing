"""Plan, reconstruction and matching tests using only the attributed development pool."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import case_order as study, case_order_report as report
from app.research import case_order_reading as reading
from app.research.evaluation_io import read_json
from scripts import replay_case_order as cli


def synthetic(uniform):
    model = read_json(study.qa.BASE / "case_answers.json")["model"]
    plan = study.inputs(uniform)
    responses = []
    for i, job in enumerate(plan["jobs"], 1):
        responses.append(dict(ordinal=i, prompt_hash=job["prompt_hash"], answer="仅测试 [S1]",
                              status="succeeded", reason="",
                              usage=dict(input_tokens=1, output_tokens=1, cost_cny=0, latency_ms=1.0)))
    key = study.digest(plan)
    return dict(plan_hash=key, responses=responses, model=model, run_hash=study.digest([key, model, responses]))


class CaseOrderTests(unittest.TestCase):
    def test_development_labels_bind_bodies_and_keep_disagreements(self):
        packets = [synthetic(False), synthetic(True)]
        required = reading.tasks(packets)
        self.assertEqual(len(required), 10)
        readers = [dict(version=reading.VERSION, origin="ai_development_only", reader=name,
                        judgments=dict.fromkeys(required, "I")) for name in ("a", "b")]
        key = next(iter(required))
        readers[1]["judgments"][key] = "E"
        stats, data = cli.compute(packets, readers)
        check = stats["developer_checks"]
        self.assertEqual(check["disputed_ids"], [key])
        self.assertEqual(check["human_reviews"], 0)
        for row in data["cells"]:
            self.assertEqual(row["reading"]["state"], "disputed" if row["reading"]["id"] == key else "I")
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "outputs"
            cli.export(dest, stats, data)
            self.assertEqual(read_json(dest / "summary.json"), stats)
            self.assertIn("uniform-minus-mixed", (dest / "contrasts.csv").read_text("utf-8-sig"))
            with self.assertRaises(FileExistsError):
                cli.export(dest, stats, data)
        for invalid in (dict(readers[1], origin="human"), dict(readers[1], judgments={}),
                        dict(readers[1], judgments=dict.fromkeys(required, "?")), readers[0]):
            with self.assertRaises(ValueError):
                reading.review(packets, data, [readers[0], invalid])

    def test_frozen_release(self):
        stats, data = cli.replay()
        self.assertEqual(len(data["cells"]), 228)
        self.assertEqual(stats["formal_answers"], 0)
        self.assertEqual(stats["runs"]["uniform"]["historical"]["matches"], 20)

    def test_target_independent_of_display_order_and_number(self):
        mixed, uniform = study.inputs()["jobs"], study.inputs(True)["jobs"]
        self.assertEqual(len(mixed), 114)
        self.assertEqual(len({j["prompt_hash"] for j in mixed + uniform}), 228)
        for left, right in zip(mixed, uniform, strict=True):
            pos = left["position"] - 1
            item = left["sources"][pos]
            self.assertEqual(item["id"], left["case_id"])
            self.assertEqual(item["citation_id"], f"S{left['number']}")
            self.assertEqual(sorted(s["citation_id"] for s in left["sources"]),
                             [f"S{i+1}" for i in range(len(left["sources"]))])
            payload = json.loads(study.messages(left)[1]["content"])
            self.assertEqual(set(payload), {"question", "sources"})
            self.assertTrue(all(set(s) == {"citation_id", "text"} for s in payload["sources"]))
            adjusted = deepcopy(left)
            adjusted["sources"][pos]["text"] = item["text"].replace("，", ",")
            adjusted["prompt_hash"] = study.digest(study.messages(adjusted))
            self.assertEqual(adjusted, right)

    def test_match_changes_and_nonapplicable_controls(self):
        bundle = report.data(synthetic(False), synthetic(True))
        summary = report.summary(bundle)
        self.assertEqual(summary["runs"]["mixed"]["historical"]["matches"], 0)
        self.assertEqual(summary["runs"]["uniform"]["historical"]["matches"], 20)
        for cid, record in summary["cases"].items():
            group = record["uniform"]["all"]
            self.assertEqual(group["pairs"]["position"]["gain"], 0)
            self.assertEqual(group["pairs"]["position"]["loss"], 0)
            self.assertEqual(group["pairs"]["number"]["difference_pp"], 100)
            self.assertEqual(group["pairs"]["text"] is None, cid in ("seafood-branches", "m185"))
            self.assertEqual(record["punctuation"]["answer_changed"], 0)
            self.assertEqual(group["other"] + group["target"], group["valid"])
            self.assertEqual(group["planned"], sum(record["uniform"][k]["planned"]
                                                   for k in ("original", "paraphrase")))

    def test_missed_arms_and_duplicate_or_incomplete_grid(self):
        packet = synthetic(False)
        jobs = study.inputs()["jobs"]
        rows = [report.cell(j, res, False) for j, res in zip(jobs, packet["responses"])
                if j["case_id"] == "qing-dumplings"]
        for row in rows:
            if row["text"] == "candidate":
                row.update(status="failed", reason="timeout", target_marker=None, answer="")
        pairs = report.contrast(rows, "text")
        self.assertEqual((pairs["valid"], pairs["right_missing"], pairs["difference_pp"]), (0, 8, None))
        with self.assertRaisesRegex(ValueError, "unmatched"):
            report.contrast(rows[:-1], "text")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            report.contrast(rows + rows[:1], "text")

    def test_strict_markers_and_unknown_id(self):
        job = next(j for j in study.inputs()["jobs"] if j["position"] == 1 and j["number"] == 2)
        r = dict(synthetic(False)["responses"][0], answer="[S1][S2][S2]、S21 [S8]")
        got = report.cell(job, r, False)
        self.assertTrue(got["target_marker"] and got["other_marker"])
        self.assertEqual(got["unmapped"], ["S8"])
        self.assertFalse(report.cell(job, dict(r, answer="S2 [2] [S02]"), False)["target_marker"])

    def test_invalid_run_rejected_even_with_recomputed_digest(self):
        packet = synthetic(False)
        for bad in (dict(status="failed"), dict(ordinal=True), dict(answer=" "), dict(prompt_hash="x"),
                    dict(usage=dict(packet["responses"][0]["usage"], cost_cny=1))):
            trial = deepcopy(packet)
            trial["responses"][0].update(bad)
            trial["run_hash"] = study.digest([trial[k] for k in ("plan_hash", "model", "responses")])
            with self.assertRaises(ValueError):
                study.verify(trial)
        with self.assertRaisesRegex(ValueError, "switched"):
            report.data(packet, packet)

    def test_request_result_pairs_bound_to_actual_input(self):
        packet = synthetic(True)
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "input.json").write_text(json.dumps(dict(model=packet["model"], plan=study.inputs(True))),
                                               encoding="utf8")
            events = []
            for r in packet["responses"]:
                events.extend([dict(event="request", ordinal=r["ordinal"], prompt_hash=r["prompt_hash"]),
                               dict(event="result", **r)])
            for n in range(3):
                (folder / "attempts.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), "utf8")
                if n == 0:
                    self.assertEqual(study.from_log(folder, uniform=True), packet)
                    events[0]["ordinal"] = True
                else:
                    with self.assertRaises(ValueError):
                        study.from_log(folder, uniform=True)
                    events.pop()
