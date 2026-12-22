"""Recompute both groups and try violating the link between steps."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import score_qa_path as score


class QAPathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = score.observed("new")
        _, cls.items, cls.questions, cls.pairs = score.run.corpus("new")
        cls.key = "i1-casual"

    def test_summary_is_frozen(self):
        result = score.summarize()
        self.assertEqual(result, score.read(score.ROOT / "summary.json"))
        self.assertEqual(score.digest(result), "afdafe68dce06f941487a50037bd12c6a41307d79aac6467a448bc53dd651a46")
        self.assertEqual(result["formal_answer_count"], 0)
        self.assertEqual(result["known"]["all"]["both_ids"]["gains"], ["c3","e3"])
        self.assertEqual(result["new"]["all"]["both_ids"], dict(gains=[],losses=[],retained=["h3"]))
        self.assertEqual(result["known"]["weekday_check"]["after"]["required_cited"], 66)

    def test_linked_but_wrong_and_correct_with_wrong_link(self):
        labels = score.review(self.rows,score.ROOT)
        for key in ("before","after"):
            totals = score.arm(self.rows[key],self.pairs)
            self.assertIn(self.key,totals["complete_ids"])
            self.assertNotIn("j3-casual",totals["complete_ids"])
            for review in labels.values():
                self.assertEqual(review[key+"/"+self.key],"wrong")
                self.assertEqual(review[key+"/j3-casual"],"correct")
            self.assertEqual(totals["unknown_cited"],1)
            self.assertEqual(totals["answerable"],sum(totals["reasons"].values())+totals["complete"])

    def check_modified(self,row):
        row["sha256"] = score.digest({k:v for k,v in row.items() if k!="sha256"})
        return score.validate(row,row["previous"],"new",self.key,self.questions,self.items)

    def test_rehashed_source_prompt_and_saved_mismatches(self):
        for field in ("raw","messages","reloaded","status","scope","usage","text","foreign","partial"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                row = deepcopy(self.rows["before"][self.key])
                req = row["requests"][0]
                if field=="raw":
                    row["final_input"]["raw"] += "changed"
                elif field=="messages":
                    req["messages"][1]["content"] += " hidden evidence"
                elif field=="reloaded":
                    row["content"] += "!"
                elif field=="status":
                    row["status"] = "lost"
                elif field=="scope":
                    row["final_input"]["keys"].clear()
                elif field=="usage":
                    req["usage"]["total_tokens"] += 1
                elif field=="text":
                    row["views"][0]["text"] += " extra content"
                    req["messages"][1]["content"] += " extra content"
                elif field=="foreign":
                    row["retrieved"].append("j01")
                elif field=="partial":
                    row["cited"].pop()
                self.check_modified(row)

    def test_continuation_uses_user_evidence_not_followup_instruction(self):
        row = deepcopy(self.rows["before"][self.key])
        req = row["requests"][0]
        more = deepcopy(req)
        req["finish"] = "length"
        more["messages"] += [dict(role="assistant",content=req["raw"]),dict(role="user",content="继续")]
        more["raw"] = "。"
        row["final_input"]["raw"] += more["raw"]
        row["requests"].append(more)
        self.check_modified(row)
        self.assertEqual(score.arm({self.key:row},self.pairs)["truncated"],1)
        more["messages"][1]["content"] += " another source"
        with self.assertRaises(ValueError):
            self.check_modified(row)

    def test_retry_cannot_reuse_removed_evidence(self):
        row = deepcopy(self.rows["before"][self.key])
        first = row["requests"][0]
        view = row["views"][0]
        self.assertGreater(len(view["keys"]),3)
        removed = next(k for k in view["keys"] if k in row["cited"])
        order = [i for i,k in enumerate(view["keys"]) if k!=removed] + [view["keys"].index(removed)]
        lines = view["text"].splitlines()
        view.update(keys=[view["keys"][i] for i in order],text="\n".join(lines[i] for i in order))
        first["messages"][1]["content"] = "问题："+row["question"]+"\n\n资料：\n"+view["text"]
        retry = deepcopy(first)
        n = max(3,len(order)//2)
        shorter = dict(keys=view["keys"][:n],text="\n".join(view["text"].splitlines()[:n]))
        retry["messages"][1]["content"] = "问题："+row["question"]+"\n\n资料：\n"+shorter["text"]
        retry["scope"] = 1
        first.update(raw="",finish="length")
        row["requests"].append(retry)
        row["views"].append(shorter)
        row["final_input"]["keys"] = shorter["keys"]
        with self.assertRaisesRegex(ValueError,"citation outside final scope"):
            self.check_modified(row)

    def test_missing_tokens_are_not_reported_as_zero(self):
        row = deepcopy(self.rows["before"][self.key])
        row["requests"][0]["usage"] = None
        self.check_modified(row)
        result = score.arm({self.key:row},self.pairs)
        self.assertIsNone(result["input_tokens"])
        self.assertIsNone(result["output_tokens"])
        self.assertEqual(result["missing_usage"],1)

    def test_cards_mask_and_deduplicate(self):
        with TemporaryDirectory() as parent:
            dest = Path(parent)/"blind"
            score.prepare(dest)
            with self.assertRaises(FileExistsError):
                score.prepare(dest)
            for judge in score.JUDGES:
                batch = score.read(dest/(judge+".json"))
                self.assertEqual(len(batch),36)
                self.assertEqual(len(set((c["merchant"],c["question"],c["reply"]) for c in batch)),36)
                for card in batch:
                    self.assertEqual(set(card),{"card","merchant","question","reply","facts"})
                    self.assertEqual(len(card["facts"]),6)
                order = score.read(dest/"order.json")[judge]
                with self.assertRaises(ValueError):
                    score.cards(self.rows,order[1:]+order[1:2])
