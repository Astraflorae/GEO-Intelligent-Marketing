"""Replay two periods of platform observations. No database, UI or model dependency."""

from collections import Counter, defaultdict
from datetime import datetime
import hashlib
from itertools import combinations
import json
from statistics import fmean

VERSION_V1 = "jianyin-paired-observations-v1"
VERSION = "jianyin-paired-observations-v2"
PERIODS = ("before", "after")
EVENTS = ("mention", "recommend", "competitor", "citation")
METRICS = (*EVENTS, "accuracy", "support")
OUTCOMES = ("ok", "failed", "rate_limit", "timeout", "unconfigured", "cancelled", "empty", "no_search")
MANUAL_V1 = ("correct", "incorrect", "undecided", "supported", "unsupported", "unclear", "unlinked", "stale")
EVIDENCE = ("partial", "linked_sources", "any_supported", "fully_supported", "mixed_sources", "uncertain_sources")
MANUAL = MANUAL_V1 + EVIDENCE


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _validate_sources(info, linked_claims):
    """Check that pair totals can be distributed among the anonymous source groups."""
    if not linked_claims:
        require(not any(info[key] for key in EVIDENCE), "未关联主张时不能统计来源。")
        return
    supported, unsupported, unclear = info["supported"], info["unsupported"], info["unclear"]
    linked, positive, full = info["linked_sources"], info["any_supported"], info["fully_supported"]
    mixed, uncertain = info["mixed_sources"], info["uncertain_sources"]
    require(info["partial"] <= unsupported, "部分支持数超出未充分支持的配对数。")
    # A positive source which is neither fully supported nor mixed needs an unknown verdict.
    pending = positive - full - mixed
    negative_or_pending = linked - positive
    require(positive <= linked and pending >= 0 and pending <= uncertain <= linked - full,
            "已关联来源分组不相符。")
    # Place remaining unknowns on non-positive sources first. Any extra must be on
    # mixed sources. This minimises mandatory pairs and leaves most room for repeats.
    other_pending = min(negative_or_pending, uncertain - pending)
    mixed_pending = uncertain - pending - other_pending
    negative_only = negative_or_pending - other_pending
    remaining = dict(supported=supported - positive, unsupported=unsupported - mixed - negative_only,
                     unclear=unclear - uncertain)
    # The v2 review form accepts at most 100 distinct URLs for each claim.
    require(min(remaining.values()) >= 0 and supported + unsupported + unclear <= 100 * linked_claims,
            "引用配对数与已关联来源或主张数不相符。")

    # Each URL can occur only once per linked claim. After reserving mandatory
    # pairs, every subset of verdicts must fit in the sources that can accept it.
    capacity = {
        ("supported",): full * (linked_claims - 1),
        ("unsupported",): negative_only * (linked_claims - 1),
        ("supported", "unclear"): pending * (linked_claims - 2),
        ("supported", "unsupported"): (mixed - mixed_pending) * (linked_claims - 2),
        ("supported", "unsupported", "unclear"): mixed_pending * (linked_claims - 3),
        ("unsupported", "unclear"): other_pending * (linked_claims - 1),
    }
    require(min(capacity.values()) >= 0, "同一来源在一条主张中不能重复计数。")
    for size in range(1, len(remaining) + 1):
        for subset in combinations(remaining, size):
            requested = set(subset)
            slots = sum(n for kinds, n in capacity.items() if not requested.isdisjoint(kinds))
            require(sum(remaining[key] for key in subset) <= slots, "引用判断数超出对应来源可关联的主张数。")


def _validate(data):
    require(data["version"] in (VERSION_V1, VERSION) and data["origin"] in {"practice", "monitor"}, "数据格式或来源不符。")
    manual = MANUAL if data["version"] == VERSION else MANUAL_V1
    windows = {key: [] for key in PERIODS}
    for batch in data["batches"].values():
        begin, end = (datetime.fromisoformat(batch[k]) for k in ("start", "end"))
        require(begin.tzinfo and end.tzinfo and begin <= end, "批次时段无法确认。")
        require(batch["period"] in windows, "分组不存在。")
        windows[batch["period"]].append((begin, end))
    require(all(windows.values()), "两期都需要至少一批。")
    require(max(t[1] for t in windows["before"]) < min(t[0] for t in windows["after"]), "两期顺序颠倒或时段重叠。")
    require(data["questions"] and data["models"], "没有可比较的题目或联网平台。")
    require(type(data["has_competitors"]) is bool, "竞品范围不明确。")
    require(type(data["repeats"]) is int and data["repeats"] > 0, "重复次数无效。")
    require(len(data["units"]) == len(data["questions"]) * len(data["models"]) * len(data["batches"])
            * data["repeats"], "回答总数与计划不符。")
    for q in data["questions"].values():
        require(q["group"] in {"organic", "reference", "brand_fact", "compare", "reputation"}, "题型无效。")
    groups = {q["group"] for q in data["questions"].values()}
    require("reference" not in groups or "organic" in groups, "设置参照后至少需要一道自然提问。")
    require(len({q["hash"] for q in data["questions"].values()}) == len(data["questions"]), "题目重复。")
    expected = Counter({(batch, q, model): data["repeats"] for batch in data["batches"]
                        for q in data["questions"] for model in data["models"]})
    seen, actual, requests = set(), Counter(), {}
    for row in data["units"]:
        key = row["batch"], row["q"], row["model"]
        require(key in expected and row["id"] not in seen and row["status"] in OUTCOMES, "重复或未知的回答单元。")
        seen.add(row["id"])
        actual[key] += 1
        if row["request"] is not None:
            require(row["request"] and requests.setdefault(key[2], row["request"]) == row["request"],
                    "同一平台的请求参数不同。")
        if row["status"] in {"ok", "empty", "no_search"}:
            require(row["request"] and row["config"] and row["config"] == data["models"][key[2]],
                    "成功记录缺少请求参数或模型配置不匹配。")
        else:
            require(row["config"] is None, "失败记录不能证明实际返回版本。")
        if row["status"] != "ok":
            require(row["outcomes"] is None, "未成功联网的回答不能参与评分。")
            continue
        info = row["outcomes"]
        require(row["config"] and isinstance(info, dict) and set(info) == set(EVENTS + manual), "评分字段或模型配置不符。")
        require(all(type(info[k]) is bool for k in EVENTS), "自动指标必须为布尔值。")
        require(all(type(info[k]) is int and info[k] >= 0 for k in manual), "人工核查数无效。")
        require(not info["recommend"] or info["mention"], "推荐需同时满足提及。")
        require(data["has_competitors"] or not info["competitor"], "未设定竞品时不能标记竞品推荐。")
        statements = info["correct"] + info["incorrect"] + info["undecided"]
        pairs = info["supported"] + info["unsupported"] + info["unclear"]
        require(0 <= info["unlinked"] <= statements and pairs >= statements - info["unlinked"]
                and (not pairs or (info["citation"] and info["unlinked"] < statements)), "引用和主张记录不相符。")
        if data["version"] == VERSION:
            _validate_sources(info, statements - info["unlinked"])
    require(actual == expected, "平台、问题、重复次数未完全对齐。")


def _rate(n, d):
    return dict(n=n, d=d, rate=n / d if d else None)


def _profile(rows, available, fields):
    reasons = Counter(r["status"] for r in rows)
    valid = reasons.pop("ok", 0)
    flags = Counter()
    for row in rows:
        if row["status"] == "ok":
            info = row["outcomes"]
            flags.update(info)
            flags["reviewed"] += int(bool(info["correct"] + info["incorrect"] + info["undecided"]))
    measures = {k: _rate(flags[k], valid) if k in available else _rate(0, 0)
                for k in EVENTS}
    measures.update(
        accuracy=_rate(flags["correct"], flags["correct"] + flags["incorrect"]),
        support=_rate(flags["supported"], flags["supported"] + flags["unsupported"]))
    return dict(total=len(rows), valid=valid, reasons=dict(reasons), reviewed=flags["reviewed"],
                no_config=sum(not r["request"] for r in rows), metrics=measures,
                **{k: flags[k] for k in fields})


def _contrast(per_question, key, available):
    # Repetitions are interchangeable within a question. No fabricated pairing by
    # arrival time, response ID or position. Average only after computing each rate.
    effects = []
    limits = []
    for pair in per_question.values():
        left, right = pair["before"], pair["after"]
        a, b = left["metrics"][key], right["metrics"][key]
        if a["d"] and b["d"]:
            effects.append(b["rate"] - a["rate"])
        if key in available:
            # All planned units, including questions with zero valid answers.
            def bounds(part, rate):
                return rate["n"] / part["total"], (rate["n"] + part["total"] - rate["d"]) / part["total"]
            al, ah = bounds(left, a)
            bl, bh = bounds(right, b)
            limits.append((bl - ah, bh - al))
    n = len(effects)
    loo = [(sum(effects) - delta) / (n - 1) for delta in effects] if n > 1 else []
    return dict(paired=n, questions=len(per_question), delta=fmean(effects) if n else None,
                gain=sum(v > 0 for v in effects), loss=sum(v < 0 for v in effects),
                unchanged=effects.count(0), leave_one_out=[min(loo), max(loo)] if loo else None,
                missing_bounds=[fmean(x) for x in zip(*limits)] if limits else None)


def summarize(data):
    _validate(data)
    fields = ("undecided", "unclear", "unlinked", "stale")
    if data["version"] == VERSION:
        fields += EVIDENCE
    by_group = defaultdict(list)
    for q, spec in data["questions"].items():
        by_group[spec["group"]].append(q)
    units = defaultdict(list)
    for row in data["units"]:
        units[row["model"], row["q"]].append(row)
    platforms = {}
    for model in data["models"]:
        groups = {}
        for group, questions in by_group.items():
            available = set(EVENTS) if group in {"organic", "reference"} else {"mention", "citation"}
            if not data["has_competitors"]:
                available.discard("competitor")
            all_rows = [row for q in questions for row in units[model, q]]
            by_period = {phase: [r for r in all_rows if data["batches"][r["batch"]]["period"] == phase]
                         for phase in PERIODS}
            questions_summary = {q: {phase: _profile([r for r in rows if r["q"] == q], available, fields)
                                     for phase, rows in by_period.items()} for q in questions}
            groups[group] = dict(
                before=_profile(by_period["before"], available, fields),
                after=_profile(by_period["after"], available, fields),
                questions=questions_summary,
                changes={key: _contrast(questions_summary, key, available) for key in METRICS},
                series={batch: _profile([r for r in all_rows if r["batch"] == batch], available, fields)
                        for batch in data["batches"]})
        reference_gap = None
        if "organic" in groups and "reference" in groups:
            target, ref = [groups[g]["changes"]["recommend"] for g in ("organic", "reference")]
            if target["paired"] == target["questions"] and ref["paired"] == ref["questions"]:
                reference_gap = target["delta"] - ref["delta"]
        platforms[model] = dict(groups=groups, recommendation_gap=reference_gap)
    return platforms


def packet(data):
    summary = summarize(data)
    return dict(data=data, summary=summary, sha256=digest([data, summary]))


def verify(payload):
    require(set(payload) == {"data", "summary", "sha256"}, "外层结构不符。")
    summary = summarize(payload["data"])
    require(digest([payload["data"], payload["summary"]]) == payload["sha256"]
            and digest(summary) == digest(payload["summary"]), "统计与记录不符。")
    return summary


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    payload = json.loads(args.file.read_text(encoding="utf-8-sig"))
    summary = verify(payload)
    print(json.dumps(dict(verified=True, origin=payload["data"]["origin"], units=len(payload["data"]["units"]),
                          sha256=payload["sha256"], platforms=summary), ensure_ascii=False, indent=2))
