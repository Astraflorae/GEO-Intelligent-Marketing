"""Whether monitoring scopes can be compared.

Same merchant, complete prompt set or question ids, platform+model, and
scoring口径. Missing fields mean unverifiable — not comparable.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable


def _text(row: dict) -> str:
    return str(row.get("prompt_text") or "").strip()


def _platform_model(row: dict) -> str:
    return f"{row.get('platform') or ''}|{row.get('model') or ''}|{row.get('model_version') or ''}"


def scoring_version(row: dict) -> str:
    evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
    value = str(row.get("scoring_version") or evidence.get("scoring_version") or "").strip()
    return "" if value == "unknown" else value


def catalog_key(row: dict) -> str:
    evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
    catalog = row.get("scoring_catalog") or evidence.get("scoring_catalog")
    return json.dumps(catalog, sort_keys=True, ensure_ascii=False) if catalog else ""


def citation_verifiable(row: dict) -> bool:
    evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
    return row.get("citation_verifiable", evidence.get("citation_verifiable")) is not False


def _web_mode(row: dict) -> str:
    return "web" if row.get("web_search") else "offline"


def fingerprint(runs: Iterable[dict]) -> dict:
    rows = [row for row in runs if isinstance(row, dict)]
    prompts = tuple(sorted({_text(row) for row in rows if _text(row)}))
    question_ids = tuple(
        sorted(
            {
                str(row.get("official_question_id") or row.get("question_id") or "")
                for row in rows
                if row.get("official_question_id") or row.get("question_id")
            }
        )
    )
    platforms = tuple(sorted({_platform_model(row) for row in rows if row.get("platform")}))
    merchants = tuple(sorted({str(row.get("merchant_id") or "") for row in rows if row.get("merchant_id")}))
    versions = tuple(sorted({scoring_version(row) for row in rows}))
    modes = tuple(sorted({_web_mode(row) for row in rows}))
    units = tuple(sorted((
        str(r.get("official_question_id") or r.get("question_id") or ""), _text(r),
        _platform_model(r), _web_mode(r), scoring_version(r), catalog_key(r),
    ) for r in rows))
    return {
        "units": units,
        "merchants": merchants,
        "prompts": prompts,
        "question_ids": question_ids,
        "platforms": platforms,
        "scoring": tuple(item for item in versions if item),
        "catalogs": tuple(sorted({catalog_key(row) for row in rows})),
        "citations_verifiable": all(map(citation_verifiable, rows)),
        "scoring_missing": (not versions) or any(not item for item in versions),
        "modes": modes,
        "verifiable_bank": bool(units) and all(qid or text for qid, text, *_ in units),
        "verifiable_platform": bool(rows) and all(r.get("model") and r.get("platform") for r in rows),
        "run_n": len(rows),
    }


def _key(fp: dict) -> tuple:
    return (
        fp["units"],
        fp["merchants"],
        fp["prompts"],
        fp["question_ids"],
        fp["platforms"],
        fp["scoring"],
        fp["modes"],
        fp["verifiable_bank"],
        fp["verifiable_platform"],
        fp["scoring_missing"],
    )


def align(left: Iterable[dict], right: Iterable[dict]) -> tuple[bool, list[str]]:
    a = fingerprint(left)
    b = fingerprint(right)
    reasons: list[str] = []
    if len(a["merchants"]) != 1 or a["merchants"] != b["merchants"]:
        reasons.append("商家不同，不能直接比较。")
    if not a["verifiable_bank"] or not b["verifiable_bank"]:
        reasons.append("无法核对完整题库或题目版本，不能直接比较。")
    else:
        if a["prompts"] and b["prompts"] and a["prompts"] != b["prompts"]:
            reasons.append("题库不同，不能直接比较。")
        if a["question_ids"] and b["question_ids"] and a["question_ids"] != b["question_ids"]:
            reasons.append("题目版本或编号无法对齐，不能直接比较。")
        if a["prompts"] != b["prompts"] and not (a["prompts"] and b["prompts"]):
            reasons.append("题库或题目版本不同，不能直接比较。")
    if not a["verifiable_platform"] or not b["verifiable_platform"]:
        reasons.append("无法核对平台或模型，不能直接比较。")
    elif a["platforms"] != b["platforms"]:
        reasons.append("平台或模型不同，不能直接比较。")
    if a["scoring_missing"] or b["scoring_missing"]:
        reasons.append("无法核对统计口径，不能直接比较。")
    elif a["scoring"] != b["scoring"] or len(a["scoring"]) != 1:
        reasons.append("统计口径或计分版本不同，不能直接比较。")
    if a["catalogs"] != b["catalogs"] or len(a["catalogs"]) > 1:
        reasons.append("商家别名、竞品或官网配置不一致，不能直接比较。")
    if not (a["citations_verifiable"] and b["citations_verifiable"]):
        reasons.append("旧回答缺少可核对的引用来源，不能直接比较。")
    if a["modes"] != b["modes"]:
        reasons.append("联网与离线口径不同，不能直接比较。")
    if not reasons and a["units"] != b["units"]:
        reasons.append("逐题的平台、模型或重复次数不一致，不能直接比较。")
    unique: list[str] = []
    for item in reasons:
        if item not in unique:
            unique.append(item)
    return (not unique, unique)


def _group(rows: list[dict], field: str) -> dict[str, list]:
    buckets: dict[str, list] = defaultdict(list)
    for row in rows:
        key = str(row.get(field) or "")
        if key:
            buckets[key].append(row)
    return buckets


def report(runs: Iterable[dict], *, merchant_scoped: bool) -> dict:
    rows = [row for row in runs if isinstance(row, dict)]
    succeeded = [row for row in rows if row.get("status") == "succeeded"]
    if not merchant_scoped:
        return {
            "comparable": False,
            "draw_trend": False,
            "kind": "all_merchants",
            "reasons": ["全部商家只提供汇总，不把不同商家连成趋势，也不给出增减结论。"],
        }
    merchants = {row.get("merchant_id") for row in succeeded if row.get("merchant_id")}
    if len(merchants) > 1:
        return {
            "comparable": False,
            "draw_trend": False,
            "kind": "mixed_merchants",
            "reasons": ["样本来自多家商家，不能直接比较。"],
        }
    by_batch = _group(succeeded, "batch_id")
    by_day: dict[str, list] = defaultdict(list)
    for row in succeeded:
        created = str(row.get("finished_at") or row.get("created_at") or "")
        day = created[:10]
        if day:
            by_day[day].append(row)
    reasons: list[str] = []
    mixed_rules = len({scoring_version(row) for row in succeeded}) > 1
    mixed_catalogs = len({catalog_key(row) for row in succeeded}) > 1
    if mixed_rules:
        reasons.append("计分版本不同，不能直接比较。")
    if mixed_catalogs:
        reasons.append("商家别名、竞品或官网配置不一致，不能直接比较。")
    keys = {_key(fingerprint(group)) for group in by_batch.values()} if by_batch else set()
    unverifiable = any(not r.get("batch_id") or not r.get("merchant_id") for r in succeeded)
    if not all(map(citation_verifiable, succeeded)):
        unverifiable = True
        reasons.append("旧回答缺少可核对的引用来源，不能直接比较。")
    for group in by_batch.values():
        fp = fingerprint(group)
        if not fp["verifiable_bank"] or not fp["verifiable_platform"] or fp["scoring_missing"]:
            unverifiable = True
    if len(by_batch) < 2:
        reasons.append("没有第二期可核对的监测批次，不能当作对照。")
    elif len(keys) > 1:
        sample = list(by_batch.values())
        _, why = align(sample[0], sample[1])
        reasons.extend(why or ["题库、平台、商家或统计口径不一致，不能直接比较。"])
    elif unverifiable:
        reasons.append("无法核对完整题库、平台模型或统计口径，不能直接比较。")
    comparable = (len(by_batch) >= 2 and len(keys) == 1 and not unverifiable
                  and not mixed_rules and not mixed_catalogs)
    day_keys = {_key(fingerprint(group)) for group in by_day.values()} if by_day else set()
    day_unverified = any(
        (not fingerprint(group)["verifiable_bank"] or not fingerprint(group)["verifiable_platform"] or fingerprint(group)["scoring_missing"])
        for group in by_day.values()
    )
    draw_trend = (comparable and len(by_day) >= 3 and len(day_keys) == 1 and not day_unverified
                  and sum(map(len, by_day.values())) == len(succeeded))
    if not comparable and not reasons:
        reasons.append("题库、平台、商家或统计口径无法对齐，不能直接比较。")
    unique: list[str] = []
    for item in reasons:
        if item not in unique:
            unique.append(item)
    return {
        "comparable": comparable,
        "draw_trend": draw_trend,
        "kind": "single",
        "reasons": [] if comparable else unique,
        "day_n": len(by_day),
        "batch_n": len(by_batch),
    }
