"""Compare baseline Top-6 vs adaptive retrieval timings.

Uses DATABASE_URL (default geo_quality). Does not print secrets.
Set GEO_LIVE_QA=1. If LLM env is configured, records DeepSeek TTFB; otherwise retrieval only.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.llm import current_model
from app.models import Merchant
from app.qa.grounding import context_messages, visible_answer
from app.retrieval.adapt import classify_intent, llm_hits
from app.retrieval.hybrid import search_for_answer

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if os.environ.get("GEO_LIVE_QA") != "1":
        print("Set GEO_LIVE_QA=1 to run timing comparison.", file=sys.stderr)
        return 2
    os.chdir(ROOT)
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    db = sessionmaker(bind=engine)()
    merchant = db.scalar(select(Merchant).where(Merchant.name == "奈雪的茶")) or db.scalar(select(Merchant))
    if merchant is None:
        print("No merchant in this database.", file=sys.stderr)
        return 1
    question = "列出6个畅销商品"
    report: dict = {
        "database": settings.database_url.split("@")[-1],
        "llm_configured": settings.llm_configured,
        "merchant": merchant.name,
        "question": question,
        "runs": [],
    }
    for baseline in (True, False):
        label = "top6" if baseline else "adaptive"
        started = time.perf_counter()
        outcome = search_for_answer(db, question, merchant.id, "", False, baseline=baseline)
        row = {
            "mode": label,
            "hit_count": len(outcome.hits),
            "product_hits": sum(1 for hit in outcome.hits if hit.kind == "products"),
            "stages": (outcome.diagnostics or {}).get("stages") or {},
            "search_ms": int((time.perf_counter() - started) * 1000),
        }
        model = current_model()
        if model is None:
            row["llm"] = "skipped"
        else:
            intent, requested = classify_intent(question)
            packed = llm_hits(outcome.hits, intent, requested)
            messages = context_messages(question, packed, [], False)
            raw = ""
            shown = ""
            ttfb = None
            gen_at = time.perf_counter()
            for delta in model.stream(messages):
                raw += delta
                current = visible_answer(raw)
                if current and ttfb is None:
                    ttfb = int((time.perf_counter() - gen_at) * 1000)
                if current and not shown:
                    shown = current
            row["llm"] = {
                "mode": "real",
                "ttfb_ms": ttfb,
                "gen_ms": int((time.perf_counter() - gen_at) * 1000),
                "chars": len(visible_answer(raw)),
                "finish_reason": getattr(model, "last_finish_reason", ""),
                "reasoning_chars": getattr(model, "last_reasoning_chars", 0),
                "packed_hits": len(packed),
                "context_chars": len(messages[1]["content"]),
                "json_leaked": visible_answer(raw).lstrip().startswith("{"),
            }
        report["runs"].append(row)
        print(json.dumps(row, ensure_ascii=False))
    db.close()
    out = Path(os.environ.get("GEO_QA_TIMING_OUT", "/tmp/geo-qa-timing.json"))
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
