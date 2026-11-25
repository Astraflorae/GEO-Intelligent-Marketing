#!/usr/bin/env python3
"""Mock-API concurrency bench on an isolated database. Never calls paid Qwen/DeepSeek."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("GEO_SKIP_EMBED", "1")
os.environ.setdefault("GEO_SKIP_OCR", "1")
os.environ["DATABASE_URL"] = os.environ.get(
    "GEO_CONCURRENCY_DATABASE_URL",
    "postgresql+psycopg://geo:geo@127.0.0.1:5432/geo_v71_conc",
)

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.monitor.adapters import AdapterResult
from app.monitor.catalog import KIND_WEB_API
from app.monitor.limits import clamp_target
from app.models import Merchant, MonitorQuestion


QUESTIONS = [
    "杭州有哪些茶饮值得去？",
    "约会想喝果茶可以去哪？",
    "西湖附近有什么茶饮推荐？",
    "不想踩雷的话茶饮怎么选？",
    "和喜茶比起来还有哪些选择？",
    "家庭聚餐适合哪家茶饮？",
    "夏天想喝水果茶去哪家？",
    "晚上想坐一坐喝杯茶？",
]


class MockSearch:
    def __init__(self, delay: float, tracker: dict) -> None:
        self.delay = delay
        self.tracker = tracker
        self.spec = type("S", (), {"id": "qwen-web-search"})()

    def search(self, prompt: str) -> AdapterResult:
        self.tracker["calls"] += 1
        self.tracker.setdefault("prompts", []).append(prompt)
        time.sleep(self.delay)
        return AdapterResult(
            status="succeeded",
            platform="qwen-web-search",
            kind=KIND_WEB_API,
            web_search=True,
            search_requested=True,
            search_executed=True,
            answer=f"可以考虑南山茶事。{prompt[:12]}",
            search_sources=[{"index": 1, "url": "https://nanshancha.com", "title": "南山茶事"}],
            cited_urls=["https://nanshancha.com"],
            latency_ms=int(self.delay * 1000),
            prompt_tokens=80,
            completion_tokens=40,
            http_status=200,
            request_id="mock",
        )


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round((p / 100) * (len(ordered) - 1)))))
    return ordered[index]


def main() -> None:
    engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    from app import db as dbmod
    from app.monitor import service as svc
    from app.monitor.scheduler import call_stats, reset_runtime_for_tests

    dbmod.engine.dispose()
    dbmod.engine = engine
    dbmod.SessionLocal = SessionLocal
    svc.SessionLocal = SessionLocal

    delay = float(os.environ.get("MOCK_DELAY", "0.12"))
    modes = [
        ("serial", "fixed", 1),
        ("c4", "fixed", 4),
        ("c8", "fixed", 8),
        ("c16", "fixed", 16),
        ("adaptive", "adaptive", 8),
    ]
    report = []
    with Session(engine) as db:
        db.execute(text("delete from monitor_runs"))
        db.execute(text("delete from monitor_batches"))
        db.execute(text("delete from monitor_questions"))
        merchant = db.query(Merchant).filter(Merchant.name == "南山茶事").one()
        questions = []
        for index, text_q in enumerate(QUESTIONS):
            row = MonitorQuestion(
                merchant_id=merchant.id,
                question_type="industry_rec",
                text=text_q,
                include_brand_name=False,
                sort_order=index,
            )
            db.add(row)
            questions.append(row)
        db.commit()
        db.refresh(merchant)
        questions = list(db.query(MonitorQuestion).filter(MonitorQuestion.merchant_id == merchant.id).order_by(MonitorQuestion.sort_order))
        for label, mode, target in modes:
            reset_runtime_for_tests()
            tracker = {"calls": 0, "prompts": []}
            mock = MockSearch(delay, tracker)
            batch = svc.create_runs(
                db,
                merchant_id=merchant.id,
                task=None,
                questions=questions,
                platforms=["qwen-web-search"],
                experiment_id=None,
                concurrency_mode=mode,
                concurrency_target=clamp_target(target),
            )
            started = time.perf_counter()
            from unittest.mock import patch

            with patch("app.monitor.service.build_adapter", lambda platform_id: mock), patch(
                "app.monitor.service.availability_of", lambda spec: "connected"
            ):
                svc.execute_batch(batch.id)
            elapsed = time.perf_counter() - started
            db.expire_all()
            from app.models import MonitorBatch, MonitorRun

            stored = db.get(MonitorBatch, batch.id)
            runs = list(db.query(MonitorRun).filter(MonitorRun.batch_id == batch.id))
            lat = [r.latency_ms for r in runs]
            success = sum(1 for r in runs if r.status == "succeeded")
            stats = call_stats()
            jobs_min = (len(runs) / elapsed) * 60 if elapsed else 0
            row = {
                "label": label,
                "mode": mode,
                "target": target,
                "n": len(runs),
                "batch_s": round(elapsed, 3),
                "avg_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0,
                "p95_latency_ms": round(percentile([float(v) for v in lat], 95), 1),
                "jobs_per_min": round(jobs_min, 2),
                "success_rate": round(success / len(runs), 4) if runs else 0,
                "http_429": 0,
                "timeouts": (stored.cost or {}).get("runtime", {}).get("timeouts", 0),
                "retries": stats["retries"],
                "duplicate_requests": stats["duplicate_requests"],
                "api_calls": tracker["calls"],
                "cost_cny": (stored.cost or {}).get("estimated_cny"),
                "statuses": sorted({r.status for r in runs}),
            }
            report.append(row)
            print(json.dumps(row, ensure_ascii=False))
    out = ROOT / "scripts" / "bench_concurrency_last.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
