"""Fiction-only harness. Never read the follow-up questions or call the application."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import call_followup as study, linked_observe


def example():
    groups = {}
    for g in ("c", "d"):
        groups[g] = []
        for i in range(1, 5):
            name = f"{g}{i:02}"
            groups[g].append(dict(id=name, question="占位问题" + name, merchant="测试店" + name,
                                  knowledge="测试知识" + name, why="内部答案", trap_why="内部解释",
                                  **{kind: f"占位页{j}" for j, kind in enumerate(study.KINDS)}))
    items, key = study.design(groups, [])
    return groups, items, key


def packets(items, key):
    source = {"app/degeo/call_window.py": "f" * 64}
    traces, views, observed = [], [], []
    for i, row in enumerate(items):
        code = row["id"]
        group = i // 5
        merchant = str(UUID(int=100 + group))
        kb = dict(id=str(UUID(int=200 + group)), revision="a" * 64)
        passage = dict(id=str(UUID(int=300 + i)), revision="b" * 64)
        verdict = "theme_only"
        view = dict(id=code, merchant_id="00000000-0000-4000-8000-000000000036", verdict=verdict,
                    conflict=False, proposes_change=False, site=dict(sufficient=False), knowledge=dict(sufficient=False))
        views.append(view)
        traces.append(dict(id=code, channel="provided", retrieved=["k"], actions=[], selected=[],
                           verdict=verdict, conflict=False))
        result = dict(id=code, merchant_id=merchant, knowledge=kb, passage=passage)
        for phase in ("original", "draft", "restored", "revoked"):
            draft = phase == "draft"
            text = row["page"] + (row["knowledge"] if draft else "")
            payload = dict(merchant_id=merchant, knowledge=kb, passage=passage, question=row["question"], page=text)
            body = dict(view, merchant_id=merchant, knowledge_revision=kb["revision"],
                        passage_revision=passage["revision"], page_origin="draft" if draft else "captured")
            result[phase] = dict(status=409 if phase == "revoked" else 200, body=body,
                                 payload_hash=study.digest(payload))
        observed.append(result)
    manual = dict(views=views, obs=dict(sources=source, rows=traces,
                                        inputs=study.digest(study.ct.bookings.inputs(items))))
    linked = dict(sources=source, rows=observed, inputs=study.digest(items))
    return dict(old=deepcopy(manual), trial=manual, linked=linked)


class FollowupTest(unittest.TestCase):
    def setUp(self):
        self.groups, self.items, self.key = example()
        self.obs = packets(self.items, self.key)

    def score(self):
        return study.evaluate(self.items, self.key, self.obs["old"], self.obs["trial"], self.obs["linked"])

    def test_holds_do_not_count_for_clear_pages(self):
        report = self.score()
        for section in report["overall"].values():
            self.assertEqual(section["by_kind"], dict(gap=0, covered=0, conflict=0, ambiguous=8, trap=8))
            self.assertEqual(section["non_gap_proposals"], 0)
            self.assertEqual(section["clear_complete"], [])
            self.assertEqual(section["complete"], [])
        self.assertEqual(report["groups"]["d"]["linked"]["by_kind"]["trap"], 4)
        self.assertEqual(report["paired"]["clear"], dict(win=0, tie=8, loss=0))
        self.assertEqual(report["restored"], 40)
        self.assertEqual(report["revoked"], 40)
        self.assertEqual(report["formal_answers"], 0)
        self.assertFalse(report["manual_diff"])

    def test_different_results_on_clear_or_all_pages(self):
        trial = self.obs["trial"]
        for view, trace in zip(trial["views"], trial["obs"]["rows"], strict=True):
            info = self.key[view["id"]]
            if info["case"] == "c01" and info["condition"] == "conflict":
                trace["conflict"] = view["conflict"] = True
            elif info["case"] == "c01" and info["condition"] == "trap":
                view.update(verdict="missing_site", proposes_change=True, knowledge=dict(sufficient=True))
                trace.update(verdict="missing_site", selected=[dict(id="k", sufficient=True)],
                             actions=[dict(type="publish_on_site", evidence=["k"])])
        report = self.score()
        self.assertEqual(report["overall"]["trial"]["wrong_edit_by_kind"]["trap"], 1)
        self.assertEqual(len(report["manual_diff"]), 2)
        self.assertEqual(report["paired"]["clear"]["win"], 1)
        self.assertEqual(report["paired"]["all"]["win"], 0)
        self.assertEqual(report["paired"]["questions"]["c01"]["lost"], ["trap"])

    def test_repeated_or_ambiguous_assignments(self):
        with self.assertRaisesRegex(ValueError, "repeated material"):
            study.design(self.groups, self.items[:1])
        case = self.groups["c"][0]
        case["trap"] = case["ambiguous"]
        with self.assertRaisesRegex(ValueError, "repeated page"):
            study.design(self.groups, [])
        subset = self.score()["cases"][:-1]
        with self.assertRaisesRegex(ValueError, "incomplete question"):
            study.summarize(subset, "trial")

    def test_binding_and_reversal_are_checked_separately(self):
        link = self.obs["linked"]["rows"][0]
        link["revoked"]["status"] = 200
        link["restored"]["body"]["conflict"] = True
        report = self.score()
        self.assertEqual((report["revoked"], report["restored"]), (39, 39))
        link["draft"]["payload_hash"] = link["original"]["payload_hash"]
        with self.assertRaisesRegex(ValueError, "different input"):
            self.score()

    def test_changed_source_and_manual_order(self):
        self.obs["linked"]["sources"] = {}
        with self.assertRaisesRegex(ValueError, "unpaired linked inputs"):
            self.score()
        self.obs["trial"]["views"].reverse()
        with self.assertRaisesRegex(ValueError, "preview decision disagrees"):
            self.score()

    def test_collect_receives_only_text_and_seed_metadata(self):
        with TemporaryDirectory() as temp:
            dest = Path(temp) / "run"
            previous = Path(temp) / "earlier"

            def fake(source, folder, historical, rows):
                self.assertEqual((source, folder, historical), (previous, dest, []))
                self.assertEqual(len(rows), 40)
                for row in rows:
                    self.assertEqual(set(row), {"id", "question", "merchant", "knowledge", "page", "industry", "kind"})
                    self.assertNotIn("内部", str(row))
                folder.mkdir()
                for key, content in self.obs.items():
                    study.save(folder / (key + ".json"), content)

            with patch.object(study, "inputs", return_value=(self.groups, self.items, self.key)), \
                    patch.object(linked_observe, "collect", side_effect=fake):
                result = study.measure(dest, previous)
                self.assertEqual(result, study.replay(dest))
                self.groups["c"][0]["trap_why"] = "changed"
                with self.assertRaisesRegex(ValueError, "changed questions"):
                    study.replay(dest)
