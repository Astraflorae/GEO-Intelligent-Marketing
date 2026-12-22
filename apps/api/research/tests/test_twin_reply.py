"""Offline reply validation using in-memory, hand-built completion envelopes."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research.twin_reply import parse


ANSWER = dict(decision="已覆盖", site=1, kb=2, fact="原文")
TOKENS = dict(prompt_tokens=10, completion_tokens=5, total_tokens=15)


def response(content=json.dumps(ANSWER)):
    return dict(
        model="qwen3", system_fingerprint="b13368-7b923e60a", id="unit-1", object="chat.completion",
        usage=dict(TOKENS, prompt_tokens_details={"cached_tokens": 0}),
        choices=[dict(finish_reason="stop", message=dict(role="assistant", content=content))],
    )


class TwinReplyTests(unittest.TestCase):
    def test_six_decisions_preserve_exact_fact_and_reference_numbers(self):
        for decision in ("已覆盖", "漏抽取", "漏检索", "缺网页", "未采集", "证据不足"):
            for site, kb, fact in [(0, 0, ""), (6, 1, " 原文 "), (-1, 7, "误引")]:
                obj = dict(decision=decision, site=site, kb=kb, fact=fact)
                with self.subTest(obj=obj):
                    self.assertEqual(parse(response(json.dumps(obj, ensure_ascii=False)), None), (obj, None, TOKENS))

    def test_request_failure_and_inconsistent_records(self):
        self.assertEqual(parse(None, "TimeoutError"), (None, "请求失败", None))
        for res, error in [(None, None), (None, " "), (None, True), ([], None), (response(), "OSError")]:
            with self.subTest(error=error):
                self.assertEqual(parse(res, error), (None, "记录异常", None))

    def test_runtime_identity_required_before_charging_tokens(self):
        for key, bad in [("model", "other"), ("system_fingerprint", "other"), ("object", "chat.completion.chunk"),
                         ("id", " "), ("id", 1)]:
            with self.subTest(key=key, bad=bad):
                res = response()
                res[key] = bad
                self.assertEqual(parse(res, None), (None, "身份异常", None))
                del res[key]
                self.assertEqual(parse(res, None), (None, "身份异常", None))

    def test_missing_usage_is_distinct(self):
        res = response()
        del res["usage"]
        self.assertEqual(parse(res, None), (None, "用量缺失", None))
        for field in (*TOKENS, "prompt_tokens_details"):
            with self.subTest(field=field):
                res = response()
                del res["usage"][field]
                self.assertEqual(parse(res, None), (None, "用量缺失", None))

    def test_usage_types_sum_and_cache(self):
        for prompt, completion, total, cached in [
            (True, 2, 3, 0), (2, False, 2, 0), (1, 0, True, 0), (10.0, 5, 15, 0),
            (-1, 5, 4, 0), (2, -1, 1, 0), (10, 5, 16, 0), (10, 5, 15, 1), (10, 5, 15, False),
        ]:
            res = response()
            res["usage"].update(prompt_tokens=prompt, completion_tokens=completion, total_tokens=total,
                                prompt_tokens_details={"cached_tokens": cached})
            with self.subTest(usage=res["usage"]):
                self.assertEqual(parse(res, None), (None, "用量异常", None))
        self.assertEqual(parse(dict(response(), usage=[]), None), (None, "用量异常", None))

    def test_single_assistant_stop_required_and_usage_retained(self):
        choice = response()["choices"][0]
        for choices in (None, {}, [], [None], [choice, choice], [dict(choice, message=None)],
                        [dict(choice, message=dict(role="assistant", content=ANSWER))]):
            with self.subTest(choices=choices):
                self.assertEqual(parse(dict(response(), choices=choices), None), (None, "结构错误", TOKENS))
        res = response()
        res["choices"][0]["message"]["role"] = "user"
        self.assertEqual(parse(res, None), (None, "角色错误", TOKENS))
        res = response("{")
        res["choices"][0]["finish_reason"] = "length"
        self.assertEqual(parse(res, None), (None, "截断或异常停止", TOKENS))

    def test_strict_json(self):
        for text in ('{"decision":"已覆盖","site":1,"site":2,"kb":2,"fact":""}', "NaN", "{", "{} extra", "[]" * 2):
            with self.subTest(content=text):
                self.assertEqual(parse(response(text), None), (None, "解析失败", TOKENS))

    def test_strict_object_schema(self):
        for obj in [[], None, {}, dict(ANSWER, extra=1), dict(ANSWER, decision="未知"), dict(ANSWER, decision=[]),
                    dict(ANSWER, site=True), dict(ANSWER, kb=False), dict(ANSWER, site=1.0),
                    dict(ANSWER, kb="2"), dict(ANSWER, fact=1), dict(ANSWER, fact=None)]:
            with self.subTest(obj=obj):
                self.assertEqual(parse(response(json.dumps(obj)), None), (None, "格式错误", TOKENS))


if __name__ == "__main__":
    unittest.main()
