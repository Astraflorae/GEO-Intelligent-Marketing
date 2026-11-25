"""Scripted truncation recovery vs optional real DeepSeek.

Never invent model scores. If LLM env is missing, only the fixture model runs.
Does not print secrets.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from app.config import settings
from app.knowledge.limits import QA_CONTINUE_LIMIT, QA_LLM_HIT_CAP
from app.llm import current_model
from app.llm.openai_compat import OpenAICompatibleModel
from app.qa.adapter import LanguageModel
from app.qa.grounding import continue_messages, context_messages, visible_answer
from app.retrieval.adapt import classify_intent, llm_hits
from app.retrieval.evidence_builder import EvidenceHit
from datetime import UTC, datetime

ROOT = Path(__file__).resolve().parents[1]


class TruncationModel(LanguageModel):
    name = "scripted-truncation"
    calls = 0

    def stream(self, messages):
        TruncationModel.calls += 1
        if TruncationModel.calls == 1:
            self.last_finish_reason = "length"
            yield "畅销包括绿瓶一号"
            return
        self.last_finish_reason = "stop"
        yield "和绿瓶二号。\nCITED: hit-0"


def _hits(n: int) -> list[EvidenceHit]:
    now = datetime.now(UTC)
    return [
        EvidenceHit(
            rank=i + 1,
            item_id=f"hit-{i}",
            merchant_id="m",
            merchant_name="甲",
            kind="products",
            kind_label="产品",
            content=f"绿瓶{i}号",
            review_status="pending",
            trust_status="extracted",
            source_url="https://example.test/",
            evidence=f"热销：绿瓶{i}号",
            extracted_at=now,
            updated_at=now,
            score=0.5,
            matched_terms=[],
            snippet=f"绿瓶{i}号",
            credibility_score=80,
        )
        for i in range(n)
    ]


def _drain(model: LanguageModel, messages: list[dict[str, str]]) -> tuple[str, str]:
    raw = ""
    for delta in model.stream(messages):
        raw += delta
    return raw, getattr(model, "last_finish_reason", "")


def main() -> int:
    os.chdir(ROOT)
    hits = _hits(19)
    intent, requested = classify_intent("畅销产品有哪些")
    packed = llm_hits(hits, intent, requested)
    messages = context_messages("畅销产品有哪些", packed, [], False)
    TruncationModel.calls = 0
    scripted = TruncationModel()
    raw, reason = _drain(scripted, messages)
    continues = 0
    while reason == "length" and continues < QA_CONTINUE_LIMIT:
        continues += 1
        extra, reason = _drain(scripted, continue_messages(messages, visible_answer(raw)))
        raw += extra
    report = {
        "real_deepseek": bool(settings.llm_configured),
        "scripted": {
            "calls": TruncationModel.calls,
            "continues": continues,
            "finish_reason": reason,
            "visible": visible_answer(raw),
            "packed_hits": len(packed),
            "source_hits": len(hits),
            "llm_hit_cap": QA_LLM_HIT_CAP,
            "context_chars": len(messages[1]["content"]),
        },
    }
    if settings.llm_configured:
        model = current_model()
        payload = None
        if isinstance(model, OpenAICompatibleModel):
            payload = model._payload(messages, True)
        raw, reason = _drain(model, messages)
        continues = 0
        while reason == "length" and continues < QA_CONTINUE_LIMIT:
            continues += 1
            extra, reason = _drain(model, continue_messages(messages, visible_answer(raw)))
            raw += extra
        report["live"] = {
            "mode": "real",
            "model_name": getattr(model, "name", ""),
            "max_tokens": None if payload is None else payload.get("max_tokens"),
            "finish_reason": reason,
            "continues": continues,
            "visible_chars": len(visible_answer(raw)),
            "reasoning_chars": getattr(model, "last_reasoning_chars", 0),
            "json_leaked": visible_answer(raw).lstrip().startswith("{"),
        }
    else:
        report["live"] = "skipped_no_credentials"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
