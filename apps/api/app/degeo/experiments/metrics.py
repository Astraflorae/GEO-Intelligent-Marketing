"""Gap accuracy, macro-F1, judge accuracy, bad-repair, abstain, cost, latency."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.degeo.labels import GAP_LABELS


def _f1(prec: float, rec: float) -> float:
    if prec + rec == 0:
        return 0.0
    return 2 * prec * rec / (prec + rec)


def confusion(pairs: list[tuple[str, str]], labels: tuple[str, ...] = GAP_LABELS) -> dict[str, Any]:
    gold_pred = [(gold, pred) for gold, pred in pairs if gold in labels]
    total = len(gold_pred)
    correct = sum(1 for gold, pred in gold_pred if gold == pred)
    per: dict[str, dict[str, float]] = {}
    f1s: list[float] = []
    for label in labels:
        tp = sum(1 for gold, pred in gold_pred if gold == label and pred == label)
        fp = sum(1 for gold, pred in gold_pred if gold != label and pred == label)
        fn = sum(1 for gold, pred in gold_pred if gold == label and pred != label)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        score = _f1(prec, rec)
        per[label] = {"precision": round(prec, 4), "recall": round(rec, 4), "f1": round(score, 4), "support": tp + fn}
        if tp + fn > 0:
            f1s.append(score)
    return {
        "n": total,
        "gap_acc": round(correct / total, 4) if total else 0.0,
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "per_label": per,
    }


def summarize_runs(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_source: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_source[str(row.get("source") or "unknown")].append(row)
    return {key: _slice(value) for key, value in by_source.items()} | {"all": _slice(rows)}


def _slice(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pairs = [(str(row.get("gold_label")), str(row.get("pred_label"))) for row in rows]
    judge_n = [row for row in rows if "gold_sufficient" in row]
    judge_acc = (
        sum(1 for row in judge_n if bool(row.get("gold_sufficient")) == bool(row.get("pred_sufficient"))) / len(judge_n)
        if judge_n
        else 0.0
    )
    repairs = [row for row in rows if row.get("pred_actions")]
    bad = 0
    for row in repairs:
        for action in row.get("pred_actions") or []:
            if action.get("type") not in {"do_not_act", None} and not action.get("evidence_ids"):
                bad += 1
                break
            if action.get("auto_publish"):
                bad += 1
                break
    abstain = sum(1 for row in rows if (row.get("next_action") == "abstain") or (row.get("pred_label") == "insufficient"))
    retrieve_cost = sum(int(row.get("retrieve_calls") or 0) for row in rows)
    latencies = [int(row.get("latency_ms") or 0) for row in rows]
    return {
        **confusion(pairs),
        "evidence_judge_acc": round(judge_acc, 4),
        "bad_repair_rate": round(bad / len(rows), 4) if rows else 0.0,
        "abstain_rate": round(abstain / len(rows), 4) if rows else 0.0,
        "retrieve_cost": retrieve_cost,
        "retrieve_cost_mean": round(retrieve_cost / len(rows), 4) if rows else 0.0,
        "latency_ms_mean": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "n_rows": len(rows),
        "uplift_claimed": False,
        "note": "real_labeled 与 synthetic 分开统计。没有 GEO 前后监测提升。",
    }
