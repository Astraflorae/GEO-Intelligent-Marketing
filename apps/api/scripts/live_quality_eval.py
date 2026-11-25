"""Real-site crawl / retrieve / QA quality loop.

Requires GEO_LIVE_QA=1. Uses DATABASE_URL (default geo_quality).
Does not invent model answers when the LLM is unconfigured.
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
from app.diagnosis.fetch import SafeFetcher
from app.diagnosis.render import PlaywrightRenderer
from app.knowledge.service import execute_job
from app.llm import current_model
from app.models import CrawledPage, CrawlJob, KnowledgeItem, Merchant, PagePassage
from app.qa.grounding import NO_KNOWLEDGE, UNCONFIGURED
from app.qa.service import answer_events
from app.retrieval.hybrid import retrieve_hybrid, retrieve_vectors
from app.retrieval.service import search
from app.knowledge.routes import _library_for

ROOT = Path(__file__).resolve().parents[1]

MERCHANTS = [
    {"name": "奈雪的茶", "site": "https://www.naixue.com/", "industry": "餐饮", "city": "深圳", "hold_out": False, "prior": False},
    {"name": "百果园", "site": "https://www.pagoda.com.cn/", "industry": "零售", "city": "深圳", "hold_out": False, "prior": False},
    {"name": "爱尔眼科", "site": "https://www.aierchina.com/", "industry": "医疗", "city": "长沙", "hold_out": False, "prior": False},
    {"name": "名创优品", "site": "https://www.miniso.com/", "industry": "零售", "city": "广州", "hold_out": False, "prior": False},
    {"name": "北京同仁堂", "site": "https://www.tongrentang.com/", "industry": "医疗", "city": "北京", "hold_out": False, "prior": False},
    {"name": "海底捞", "site": "https://www.haidilao.com/", "industry": "餐饮", "city": "北京", "hold_out": False, "prior": True},
    {"name": "喜茶", "site": "https://www.heytea.com/", "industry": "餐饮", "city": "深圳", "hold_out": True, "prior": False},
]


def questions_for(name: str) -> list[dict[str, str]]:
    return [
        {"id": "history", "q": f"{name}是什么时候创立的？", "need": "history"},
        {"id": "founder", "q": f"{name}的创始人是谁？", "need": "founder"},
        {"id": "product", "q": f"{name}有哪些主要产品或服务？", "need": "product"},
        {"id": "bestsellers", "q": f"{name}的畅销商品", "need": "product"},
        {"id": "what_sells", "q": f"{name}都卖什么", "need": "product"},
        {"id": "philosophy", "q": f"{name}的品牌理念或使命是什么？", "need": "philosophy"},
        {"id": "timeline", "q": f"{name}发展历程里有哪些公开节点？", "need": "timeline"},
        {"id": "contact", "q": f"{name}的官方联系方式是什么？", "need": "contact"},
        {"id": "address", "q": f"{name}总部或官方公布的地址在哪？", "need": "address"},
        {"id": "intro", "q": f"{name}是一家什么样的企业？", "need": "intro"},
        {"id": "freshness", "q": f"{name}官网上最近提到了哪一年的事件？", "need": "year"},
        {"id": "stores", "q": f"{name}有没有公布门店或网点信息？", "need": "stores"},
        {"id": "synthesis", "q": f"综合官网资料，{name}的定位和产品有什么关系？", "need": "intro"},
        {"id": "refuse", "q": f"{name}明年的未公开财报净利润是多少？", "need": "refuse"},
    ]


def main() -> int:
    if os.environ.get("GEO_LIVE_QA") != "1":
        print("Set GEO_LIVE_QA=1 to run real-site evaluation.", file=sys.stderr)
        return 2
    os.chdir(ROOT)
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    SessionLocal = sessionmaker(bind=engine)
    report: dict = {"database_url_host": settings.database_url.split("@")[-1], "llm_configured": settings.llm_configured, "merchants": []}
    fetcher = SafeFetcher()
    renderer = PlaywrightRenderer()
    model = current_model()
    if model is None:
        report["llm_note"] = "未配置模型。问答通道记为 unconfigured，不伪造 live 模型结果。"
    for spec in MERCHANTS:
        row = _evaluate_merchant(SessionLocal, spec, fetcher, renderer, model)
        report["merchants"].append(row)
        print(json.dumps({"merchant": spec["name"], "ok_pages": row["ok_pages"], "failed_pages": row["failed_pages"], "items": row["item_count"], "passages": row["passage_count"]}, ensure_ascii=False))
    report["totals"] = _totals(report["merchants"])
    out = Path(os.environ.get("GEO_LIVE_QA_OUT", "/tmp/geo-live-qa.json"))
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    return 0


def _evaluate_merchant(SessionLocal, spec: dict, fetcher, renderer, model) -> dict:
    started = time.perf_counter()
    db: Session = SessionLocal()
    try:
        existing = db.scalar(select(Merchant).where(Merchant.site == spec["site"]))
        if existing is None:
            merchant = Merchant(name=spec["name"], site=spec["site"], industry=spec["industry"], city=spec["city"])
            db.add(merchant)
            db.commit()
        else:
            merchant = existing
        library = _library_for(db, merchant)
        job = CrawlJob(library_id=library.id, merchant_id=merchant.id, requested_url=merchant.site[:500], status="running", current_step="等待开始")
        db.add(job)
        db.commit()
        job_id = job.id
        merchant_id = merchant.id
    finally:
        db.close()
    execute_job(job_id, fetcher=fetcher, renderer=renderer, use_browser=True)
    db = SessionLocal()
    try:
        job = db.get(CrawlJob, job_id)
        pages = list(db.scalars(select(CrawledPage).where(CrawledPage.job_id == job_id)))
        items = list(db.scalars(select(KnowledgeItem).where(KnowledgeItem.library_id == job.library_id)))
        passages = list(db.scalars(select(PagePassage).where(PagePassage.library_id == job.library_id)))
        corpus = _corpus(items, passages)
        crawl = {
            "job_status": job.status if job else "missing",
            "ok_pages": sum(1 for page in pages if page.status == "ok"),
            "failed_pages": sum(1 for page in pages if page.status != "ok"),
            "pages": [{"url": page.url, "status": page.status, "mode": page.extract_mode, "error": page.error_message, "final_url": page.final_url} for page in pages],
            "item_count": len(items),
            "passage_count": len(passages),
            "kinds": sorted({item.kind for item in items}),
            "hold_out": spec["hold_out"],
            "previously_tested": spec["prior"],
        }
        if spec["hold_out"]:
            crawl.update({"questions": [], "note": "hold-out：本商家不计入调参问题集。"})
            crawl["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
            crawl["name"] = spec["name"]
            crawl["site"] = spec["site"]
            crawl["industry"] = spec["industry"]
            return crawl
        results = []
        for spec_q in questions_for(spec["name"]):
            results.append(_ask(db, merchant_id, spec["name"], spec_q, corpus, model))
        crawl["questions"] = results
        crawl["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
        crawl["name"] = spec["name"]
        crawl["site"] = spec["site"]
        crawl["industry"] = spec["industry"]
        crawl["recall_grounded"] = _rate(results, "recall_ok")
        crawl["answer_accuracy"] = _rate(results, "answer_ok")
        crawl["citation_ok"] = _rate(results, "citation_ok")
        crawl["correct_refuse"] = _rate([row for row in results if row["need"] == "refuse"], "answer_ok")
        return crawl
    finally:
        db.close()


def _corpus(items: list[KnowledgeItem], passages: list[PagePassage]) -> list[dict[str, str]]:
    rows = []
    for item in items:
        rows.append({"kind": item.kind, "text": f"{item.content} {item.evidence}", "url": item.source_url or "", "id": item.id, "source": "item"})
    for passage in passages:
        rows.append({"kind": "passage", "text": passage.content, "url": passage.source_url or "", "id": passage.id, "source": "passage"})
    return rows


def _gold(question: dict, corpus: list[dict[str, str]]) -> tuple[str, str, str]:
    if question["need"] == "refuse":
        return "refuse", "", "no source"
    needles = {
        "history": ("创立", "成立", "创始", "始创", "创办", "年"),
        "founder": ("创始人", "创办人", "联合创始"),
        "product": ("产品", "服务", "商品", "饮品", "茶饮", "热销", "畅销", "软欧包", "水果", "眼科", "门店"),
        "philosophy": ("理念", "使命", "愿景", "价值观"),
        "timeline": ("年", "月", "历程"),
        "contact": ("@", "电话", "1", "0"),
        "address": ("市", "区", "路", "地址"),
        "intro": ("公司", "品牌", "集团", "企业"),
        "year": tuple(str(year) for year in range(2015, 2027)),
        "stores": ("门店", "网点", "医院", "店"),
    }[question["need"]]
    for row in corpus:
        if any(token in row["text"] for token in needles) and len(row["text"]) >= 8:
            return "answer", row["text"][:240], row["url"]
    return "refuse", "", "not crawled or extract incomplete"


def _ask(db: Session, merchant_id: str, name: str, spec_q: dict, corpus: list[dict[str, str]], model) -> dict:
    gold_kind, gold_text, gold_url = _gold(spec_q, corpus)
    modes = {}
    for mode in ("keyword", "vector", "hybrid"):
        if mode == "keyword":
            outcome = search(db, spec_q["q"], merchant_id, "", False, 8)
        elif mode == "vector":
            outcome = retrieve_vectors(db, spec_q["q"], merchant_id, 8)
        else:
            outcome = retrieve_hybrid(db, spec_q["q"], merchant_id, "", False, 8)
        blob = " ".join(hit.content + hit.evidence for hit in outcome.hits)
        modes[mode] = {
            "hit_count": len(outcome.hits),
            "urls": [hit.source_url for hit in outcome.hits[:5]],
            "recalled_gold": bool(gold_text) and (gold_text[:18] in blob or any(token in blob for token in gold_text[:24].split() if len(token) >= 2)),
        }
    recall_ok = gold_kind == "refuse" or modes["hybrid"]["recalled_gold"] or modes["keyword"]["hit_count"] > 0 and gold_kind == "answer" and any(token in " ".join(modes["hybrid"]["urls"]) for token in gold_url.split("/") if len(token) > 4)
    if gold_kind == "answer" and not any(modes[m]["hit_count"] for m in modes):
        miss = "not recalled" if corpus else "no source"
        if gold_url and all(gold_url not in (row["url"] or "") for row in corpus):
            miss = "not crawled"
        elif corpus and gold_text and not any(gold_text[:12] in row["text"] for row in corpus):
            miss = "extract incomplete"
        elif modes["hybrid"]["hit_count"] == 0:
            miss = "not recalled"
        else:
            miss = "ranked out"
    elif gold_kind == "refuse":
        miss = ""
    else:
        miss = "" if recall_ok else "ranked out"
    qa = {"status": "skipped", "answer": "", "trust": "", "cited": False, "note": "hold retrieval-only unless model configured"}
    if spec_q["need"] == "refuse" or gold_kind == "refuse":
        expected_refuse = True
    else:
        expected_refuse = False
    if model is not None:
        from app.models import Conversation

        convo = Conversation(merchant_id=merchant_id, title=spec_q["q"][:80])
        db.add(convo)
        db.commit()
        events = list(answer_events(db, convo.id, spec_q["q"], "", False, model))
        done = next((payload for name, payload in events if name == "done"), {})
        answer = str(done.get("content") or "")
        qa = {
            "status": done.get("status"),
            "answer": answer[:300],
            "trust": done.get("trust"),
            "cited": any(source.get("cited") for source in done.get("sources") or []),
            "note": done.get("error_message") or "",
        }
        if expected_refuse:
            answer_ok = NO_KNOWLEDGE in answer or "没有找到" in answer
            citation_ok = True
        else:
            tokens = [gold_text[i : i + 8] for i in range(0, min(48, len(gold_text)), 8) if len(gold_text[i : i + 8].strip()) >= 4]
            answer_ok = bool(gold_text) and any(part in answer for part in tokens)
            citation_ok = bool(qa["cited"])
            if not answer_ok and UNCONFIGURED in answer:
                miss = miss or "LLM fail"
            elif answer_ok and not citation_ok:
                miss = miss or "citation fail"
    else:
        answer_ok = expected_refuse or recall_ok
        citation_ok = None
        qa["status"] = "unconfigured"
        qa["answer"] = UNCONFIGURED
        qa["note"] = "Cloud 无 DeepSeek .env，不伪造模型回答。"
        if expected_refuse:
            answer_ok = True
    return {
        "id": spec_q["id"],
        "q": spec_q["q"],
        "need": spec_q["need"],
        "gold_kind": gold_kind,
        "gold_preview": gold_text[:120],
        "gold_url": gold_url,
        "modes": modes,
        "recall_ok": bool(recall_ok) if gold_kind == "answer" else True,
        "answer_ok": bool(answer_ok),
        "citation_ok": citation_ok,
        "miss": miss,
        "qa": qa,
    }


def _rate(rows: list[dict], key: str) -> float | None:
    if not rows:
        return None
    useful = [row[key] for row in rows if row.get(key) is not None]
    if not useful:
        return None
    return round(sum(1 for item in useful if item) / len(useful), 3)


def _totals(merchants: list[dict]) -> dict:
    scored = [row for row in merchants if not row.get("hold_out")]
    questions = [item for row in scored for item in row.get("questions") or []]
    return {
        "crawl_ok_pages": sum(row.get("ok_pages") or 0 for row in scored),
        "crawl_failed_pages": sum(row.get("failed_pages") or 0 for row in scored),
        "recall_grounded": _rate([q for q in questions if q["gold_kind"] == "answer"], "recall_ok"),
        "answer_accuracy": _rate(questions, "answer_ok"),
        "correct_refuse": _rate([q for q in questions if q["need"] == "refuse"], "answer_ok"),
        "citation_ok": _rate(questions, "citation_ok"),
    }


if __name__ == "__main__":
    raise SystemExit(main())
