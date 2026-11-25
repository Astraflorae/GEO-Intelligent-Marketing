"""把已完成的检测项加成 0 到 100 分。"""

from app.diagnosis.rules import BANDS, DISCLAIMER


def band_for(score: int) -> tuple[str, str]:
    for low, high, name, label in BANDS:
        if low <= score <= high:
            return name, label
    return "critical", "薄弱"


def total_score(points: list[int]) -> int:
    return max(0, min(100, sum(points)))


def summary_for(score: int, label: str, page_missing: bool) -> str:
    prefix = f"技术诊断 {score} 分（{label}）。"
    if page_missing:
        prefix += "网页没有完整取回，依赖正文的项目已标为无法检测。"
    return prefix + DISCLAIMER
