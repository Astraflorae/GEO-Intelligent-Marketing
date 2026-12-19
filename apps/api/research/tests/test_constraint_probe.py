"""Standard-library checks of the diagnostic plan. No generation or server."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import constraint_probe as probe


def reply(qid="d01", decision="支持", raw=None, finish="stop"):
    if raw is None:
        raw = json.dumps({"decision": decision, "citations": []})
    return dict(
        qid=qid, error=None,
        response=dict(
            object="chat.completion", model="qwen3", system_fingerprint=probe.original.FINGERPRINT,
            id="fixture", choices=[dict(finish_reason=finish, message=dict(role="assistant", content=raw))],
            usage=dict(prompt_tokens=12, completion_tokens=6, total_tokens=18,
                       prompt_tokens_details=dict(cached_tokens=0)),
        ),
    )


class ConstraintProbeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials, cls.payloads, cls.baseline = probe.pinned()

    def test_sealed_plan_has_every_single_edit_and_no_others(self):
        self.assertEqual(len(self.trials), 72)
        self.assertEqual(len(self.baseline), 24)
        _, original = probe.original.pinned()
        variants = ("reverse_enum", "remove_format", "reverse_prompt")
        positions = Counter()
        for index, (row, wire) in enumerate(zip(self.trials, self.payloads, strict=True)):
            qno, pos = divmod(index, 3)
            variant = variants[(pos + qno) % 3]
            self.assertEqual(variant, row["variant"])
            positions[variant, pos] += 1
            self.assertEqual(row["qid"], list(self.baseline)[qno])
            src = original[row["original_index"] - 1]
            self.assertEqual(src["method"], "adaptive")
            self.assertEqual((src["qid"], src["ids"]), (row["qid"], row["ids"]))
            self.assertEqual(row["request_sha256"], sha256(wire).hexdigest())
            original_request = {**probe.original.OPTIONS, "messages": src["messages"]}
            decoded = json.loads(wire)
            self.assertEqual(row["prompt"], probe.digest(decoded["messages"]))
            self.assertEqual(row["original_prompt"], probe.digest(src["messages"]))
            if variant == "reverse_enum":
                enum = decoded["response_format"]["schema"]["properties"]["decision"]["enum"]
                self.assertEqual(enum, ["冲突", "未知", "反驳", "支持"])
                enum.reverse()
            elif variant == "remove_format":
                self.assertNotIn("response_format", decoded)
                decoded["response_format"] = probe.original.OPTIONS["response_format"]
            else:
                system = decoded["messages"][0]
                self.assertIn("decision 填冲突、未知、反驳或支持", system["content"])
                system["content"] = system["content"].replace("decision 填冲突、未知、反驳或支持",
                                                              "decision 填支持、反驳、未知或冲突")
            self.assertEqual(decoded, original_request)
        self.assertEqual(positions, {(v, p): 8 for v in variants for p in range(3)})

    def test_unplanned_edits_refused(self):
        task = dict(messages=[dict(role="system", content="changed")])
        for variant in ("more_tokens", "reverse_prompt"):
            with self.subTest(variant=variant), self.assertRaises(ValueError):
                probe.request_body(task, variant)

    def test_reject_plan_or_original_drift_without_starting_server(self):
        changed = deepcopy(probe.read_json(probe.PLAN))
        changed["trials"][0]["ids"] = ["wrong"]
        with patch.object(probe, "read_json", return_value=changed), self.assertRaises(ValueError):
            probe.pinned()
        rows = probe.read_jsonl(probe.original.BASE / "answers.jsonl")
        rows[0]["response"]["choices"][0]["message"]["content"] = "{}"
        with patch.object(probe, "read_jsonl", return_value=rows), self.assertRaises(ValueError):
            probe.build()
        with patch.object(probe, "RESPONSES") as file, patch.object(probe.llm, "local_server") as launch:
            file.exists.return_value = True
            with self.assertRaises(ValueError):
                probe.run()
            launch.assert_not_called()

    def test_exact_schema_and_valid_finish_required(self):
        raw = '{"decision":"未知","citations":[]}'
        for invalid in (
            raw + raw, raw + "补充解释", "```json\n" + raw + "\n```", "{}",
            '{"decision":"未知","decision":"未知","citations":[]}',
            '{"decision":"其他","citations":[]}',
            '{"decision":"未知","citations":[],"extra":true}',
            '{"decision":"支持","citations":[{"source":true,"quote":"原文摘录"}]}',
            '{"decision":"支持","citations":[{"source":0,"quote":null}]}',
            json.dumps(dict(decision="支持", citations=[dict(source=1, quote="引用")] * 4)),
        ):
            with self.subTest(invalid=invalid):
                self.assertIsNone(probe.interpret(reply(raw=invalid))[0])
        self.assertIsNone(probe.interpret(reply(raw=raw, finish="length"))[0])
        multiple = reply(raw=raw)
        multiple["response"]["choices"] *= 2
        self.assertIsNone(probe.interpret(multiple)[0])
        self.assertEqual(probe.interpret(reply(raw=raw))[0]["decision"], "未知")

    def test_failed_responses_do_not_count_as_unknown_or_drop_from_denominator(self):
        baseline = {q: reply(q) for q in "abcde"}
        refs = {q: dict(decision=label) for q, label in zip("abcde", ("未知", "支持", "反驳", "支持", "未知"))}
        records = [
            reply("a", raw="invalid"), reply("b", finish="length"), reply("c", "反驳"),
            reply("d", raw='{"decision":"支持","citations":[{"source":1,"quote":"合成短句"}]}'),
            dict(qid="e", response=None, error="TimeoutError"),
        ]
        result = probe.count(records, refs, baseline)
        self.assertEqual(result["decisions"], {"支持": 1, "反驳": 1, "未知": 0, "冲突": 0})
        self.assertEqual((result["failed"], result["correct"], result["accuracy"]), (3, 2, 0.4))
        self.assertEqual((result["prompt_tokens"], result["completion_tokens"], result["tokens_missing"]),
                         (48, 24, 1))
        pair = result["vs_original"]
        self.assertEqual(pair["valid_pairs"], 2)
        self.assertEqual((pair["changed"], pair["changed_reply"]), (["c"], ["c", "d"]))
        self.assertEqual((pair["gained"], pair["lost"]), (["c"], ["b"]))

    def test_loopback_only_and_non_json_http_errors_preserved(self):
        with patch.object(probe.http.client, "HTTPConnection") as connection:
            with patch.object(probe.llm, "HOST", "other.example"), self.assertRaises(ValueError):
                probe.post(49160, b"{}")
            connection.assert_not_called()
            res = Mock(status=503)
            res.read.return_value = b"\xff"
            connection.return_value.getresponse.return_value = res
            record = probe.post(49160, b"{}")
            connection.assert_called_once_with("127.0.0.1", 49160, timeout=60)
            connection.return_value.request.assert_called_once()
            connection.return_value.close.assert_called_once()
            self.assertEqual(record["error"], "HTTP_503")
            self.assertEqual(record["raw_base64"], "/w==")

    def test_chain_completeness_and_attempt_binding(self):
        prev, rows = probe.FROZEN, []
        for item in self.trials:
            record = dict(**item, http_status=None, raw_base64=None, response=None, error="TimeoutError",
                          started_at="2026-12-19T00:00:00+00:00", elapsed_ms=5.0, prev=prev)
            record["sha256"] = prev = probe.digest(record)
            rows.append(record)
        self.assertEqual(probe.verify_rows(rows, self.trials), prev)
        for bad in (rows[:-1], rows[::-1], rows + [rows[-1]]):
            with self.assertRaises(ValueError):
                probe.verify_rows(bad, self.trials)
        rows[-1]["error"] = "OSError"
        with self.assertRaises(ValueError):
            probe.verify_rows(rows, self.trials)

    def test_replay_rejects_rehashed_last_record_before_reading_gold(self):
        rows = probe.read_jsonl(probe.RESPONSES)
        self.assertEqual(probe.verify_rows(rows, self.trials), probe.TERMINAL)
        rows[-1]["elapsed_ms"] += 1
        rows[-1]["sha256"] = probe.digest({k: v for k, v in rows[-1].items() if k != "sha256"})
        self.assertNotEqual(probe.verify_rows(rows, self.trials), probe.TERMINAL)
        with patch.object(probe, "pinned", return_value=(self.trials, self.payloads, self.baseline)), \
             patch.object(probe, "read_jsonl", return_value=rows), patch.object(probe.score, "labels") as labels:
            with self.assertRaisesRegex(ValueError, "frozen probe"):
                probe.summarize()
            labels.assert_not_called()


if __name__ == "__main__":
    unittest.main()
