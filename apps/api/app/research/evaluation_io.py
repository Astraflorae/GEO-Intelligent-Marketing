"""Strict UTF-8 JSON input shared by the offline scorers."""

import json


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _invalid_constant(value):
    raise ValueError(f"non-finite JSON number: {value}")


def _parse(data):
    return json.loads(data, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)


def read_json(path):
    return _parse(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path):
    return [_parse(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
