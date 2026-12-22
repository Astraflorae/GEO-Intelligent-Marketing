"""Decode one recorded diagnosis reply without retrieval data or labels."""

from app.research.evaluation_io import _parse


DECISIONS = ("已覆盖", "漏抽取", "漏检索", "缺网页", "未采集", "证据不足")
FINGERPRINT = "b13368-7b923e60a"
_TOKENS = ("prompt_tokens", "completion_tokens", "total_tokens")


def _usage(raw):
    if raw is None or (type(raw) is dict and any(k not in raw for k in _TOKENS)):
        return None, "用量缺失"
    if type(raw) is not dict or any(type(raw[k]) is not int or raw[k] < 0 for k in _TOKENS):
        return None, "用量异常"
    if raw["prompt_tokens"] + raw["completion_tokens"] != raw["total_tokens"]:
        return None, "用量异常"
    details = raw.get("prompt_tokens_details")
    if details is None or (type(details) is dict and "cached_tokens" not in details):
        return None, "用量缺失"
    if type(details) is not dict or type(details["cached_tokens"]) is not int or details["cached_tokens"] != 0:
        return None, "用量异常"
    return {k: raw[k] for k in _TOKENS}, None


def parse(response, error):
    """Return (answer, failure, usage), retaining validated costs on output errors.

    The caller checks completion ID uniqueness, the run's token cap and whether
    each integer citation actually refers to evidence in the correct list.
    """
    if response is None and type(error) is str and error.strip():
        return None, "请求失败", None
    if type(response) is not dict or error is not None:
        return None, "记录异常", None
    if (response.get("model") != "qwen3" or response.get("system_fingerprint") != FINGERPRINT
            or response.get("object") != "chat.completion"
            or type(response.get("id")) is not str or not response["id"].strip()):
        return None, "身份异常", None
    usage, reason = _usage(response.get("usage"))
    if reason:
        return None, reason, None

    choices = response.get("choices")
    if type(choices) is not list or len(choices) != 1 or type(choices[0]) is not dict:
        return None, "结构错误", usage
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        return None, "截断或异常停止", usage
    message = choice.get("message")
    if type(message) is not dict or type(message.get("content")) is not str:
        return None, "结构错误", usage
    if message.get("role") != "assistant":
        return None, "角色错误", usage
    try:
        obj = _parse(message["content"])
    except (ValueError, RecursionError):
        return None, "解析失败", usage
    if (type(obj) is not dict or set(obj) != {"decision", "site", "kb", "fact"}
            or obj["decision"] not in DECISIONS or type(obj["fact"]) is not str
            or type(obj["site"]) is not int or type(obj["kb"]) is not int):
        return None, "格式错误", usage
    return obj, None, usage
