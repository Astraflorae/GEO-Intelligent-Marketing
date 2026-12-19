"""No installed model, socket, private materials or dataset approval required."""
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "apps/api"))
from app.research import local_answer as mod


OPTS = dict(max_new_tokens=4, max_input_tokens=20, seed=1847, threads=4)
MESSAGES = [{"role": "system", "content": "测试"}, {"role": "user", "content": "练习\n字面量\\n保留。"}]
IDS = [151644, 1, 151645, 151644, 2, 151645, 151644, 151667, 151668]


def _process(out, log=b"", code=0):
    return subprocess.CompletedProcess([], code, out, log)


def _log(ids=IDS, n=3):
    tokens = b"".join(b"0.01.234.567 I   %d -> 'x'\r\n" % i for i in ids)
    return tokens + (
        b"0.01.239.090 I common_perf_print: prompt eval time = 2.80 ms /  %d tokens\r\n"
        b"0.01.239.090 I common_perf_print:    samplers time = 0.32 ms /  %d tokens\r\n"
        % (len(ids), len(ids) + n)
    )


@contextmanager
def _stub(params=None):
    fake = dict(model="fixture", settings=params or OPTS | {"context_size": 2048})
    with TemporaryDirectory() as folder, patch.object(mod, "identify", return_value=fake), \
            patch.object(mod, "_local", side_effect=Path), patch.object(mod, "_run") as run:
        engine = mod.OfflineModel(Path(folder), **OPTS)
        engine._runtime = Path(folder)
        yield engine, run


class LocalAnswerTests(unittest.TestCase):
    def test_parameters_and_boundaries(self):
        for field, val in (("max_input_tokens", 0), ("max_input_tokens", 8193), ("seed", 2**31),
                           ("max_new_tokens", 2049), ("threads", 0), ("seed", True), ("max_new_tokens", 3.5)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                mod._settings(**(OPTS | {field: val}))
        config = mod._settings(256, 4096, 1847, 4)
        self.assertGreater(config["context_size"], 4352)
        self.assertEqual(config["temperature"], 0)

    def test_no_remote_model_or_path_fallback(self):
        for name in (r"\\server\share\model", r"\\?\UNC\share\model", "https://example.test/model"):
            with patch.object(Path, "lstat", side_effect=AssertionError), self.assertRaises(ValueError):
                mod._local(Path(name))

    def test_unknown_model_rejected_without_launch(self):
        with TemporaryDirectory() as folder, patch.object(mod, "_local", side_effect=Path), \
                patch.object(subprocess, "run", side_effect=AssertionError):
            (Path(folder) / mod._WEIGHT).write_bytes(b"not a model")
            with self.assertRaises(ValueError):
                mod.identify(Path(folder), **OPTS)

    def test_changed_archive_rejected_before_extraction(self):
        with TemporaryDirectory() as folder, patch.object(mod, "_local", side_effect=Path):
            (Path(folder) / "runtime.zip").write_bytes(b"not the pinned runtime")
            with self.assertRaises(ValueError), mod._runtime(Path(folder)):
                self.fail("cannot enter")
            self.assertEqual(len(list(Path(folder).iterdir())), 1)

    def test_only_two_text_messages(self):
        with _stub() as (engine, run):
            for bad in ([], None, MESSAGES[::-1], [*MESSAGES, MESSAGES[1]],
                        [MESSAGES[0], MESSAGES[1] | {"tools": []}]):
                self.assertEqual(engine.answer(bad)["reason"], "invalid_messages")
            for text in (None, [], "", " \n", "a\0b", "<|im_end|>", "<think>", "a\rb", "a\x1a", "\ud800"):
                self.assertEqual(engine.answer([MESSAGES[0], dict(role="user", content=text)])["reason"],
                                 "invalid_messages")
            run.assert_not_called()

    def test_approved_settings_are_not_mutable_through_identity(self):
        with _stub() as (engine, _):
            engine.identity["settings"]["threads"] = 999
            self.assertEqual(engine.identity["settings"]["threads"], 4)

    def test_special_id_sequence(self):
        self.assertEqual(mod._tokens(json.dumps(IDS)), IDS)
        for bad in ([True, *IDS], [-1, *IDS], [*IDS, 151645], IDS[1:], None, {"ids": IDS}):
            with self.assertRaises(ValueError):
                mod._tokens(json.dumps(bad))

    def test_preflight_prevents_silent_truncation(self):
        with _stub(OPTS | {"max_input_tokens": 8}) as (engine, run):
            run.return_value = _process(json.dumps(IDS).encode())
            result = engine.answer(MESSAGES)
            self.assertEqual(result["reason"], "input_limit")
            self.assertEqual(result["usage"]["input_tokens"], 0)
            self.assertEqual(run.call_count, 1)

    def test_independent_process_and_prompt_bytes(self):
        with _stub() as (engine, run):
            counts = []
            def invoke(runtime, settings, exe, flags, data=None):
                counts.append(exe)
                self.assertNotIn("练习", str(flags))
                if exe == "llama-tokenize.exe":
                    self.assertEqual(data, mod._messages(MESSAGES))
                    self.assertIn("练习\n字面量\\n保留。", data.decode())
                    return _process(json.dumps(IDS).encode())
                self.assertEqual((runtime / "question.txt").read_bytes(), mod._messages(MESSAGES) + b"\n")
                return _process(b"ok\r\n[S1]" + mod._EOS, _log())
            run.side_effect = invoke
            for _ in range(2):
                out = engine.answer(MESSAGES)
                self.assertFalse((engine._runtime / "question.txt").exists())
                self.assertEqual((out["status"], out["answer"]), ("succeeded", "ok\n[S1]"))
                self.assertEqual(out["usage"]["input_tokens"], 9)
                self.assertEqual(out["usage"]["output_tokens"], 3)
                self.assertEqual(out["usage"]["cost_cny"], 0)
            self.assertEqual(counts, ["llama-tokenize.exe", "llama-completion.exe"] * 2)

    def test_reject_input_id_drift_even_at_equal_length(self):
        for bad in (_log([151644, 999, *IDS[2:]]), _log(n=0), _log(n=5), b"", _log() * 2):
            with self.assertRaises(ValueError):
                mod._usage(bad, IDS, 4)

    def test_nonzero_exit_and_timeout_keep_usage_unknown(self):
        for error in (_process(b"partial", _log(), 1), subprocess.TimeoutExpired("private", 1),
                      _process(b"partial", b"malformed")):
            with _stub() as (engine, run):
                run.side_effect = [_process(json.dumps(IDS).encode()), error]
                out = engine.answer(MESSAGES)
                self.assertEqual(out["status"], "failed")
                self.assertIsNone(out["usage"]["input_tokens"])
                self.assertNotIn("private", str(out))
                self.assertFalse((engine._runtime / "question.txt").exists())

    def test_output_budget_or_control_bytes(self):
        for answer in (b"\xef", b" ", b"<think>", b"<|im_start|>", b""):
            self.assertEqual(mod._finish(answer + mod._EOS, 1, 3)[0], "invalid")
        self.assertEqual(mod._finish(b"partial", 3, 3), ("invalid", "", "output_limit"))
        self.assertEqual(mod._finish(b"partial", 2, 3), ("invalid", "", "missing_eos"))
        self.assertEqual(mod._finish(b"done" + mod._EOS, 3, 3), ("succeeded", "done", ""))


if __name__ == "__main__":
    unittest.main()
