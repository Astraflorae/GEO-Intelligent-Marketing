"""Fictional observations for the disposable local practice site only."""

from datetime import datetime, timedelta, timezone
import os
from uuid import UUID

PRACTICE_ID = "00000000-0000-4000-8000-000000000043"
PROMPTS = ("周末带孩子吃饭，附近哪家有儿童餐椅？", "周六晚七点后还有哪些餐馆营业？",
           "附近哪家可以预约早餐自取？", "松涧小厨周末几点关门？")
MODELS = ("fixture-甲", "fixture-乙")


def seed(db, mid=PRACTICE_ID):
    from app.models import Competitor, KnowledgeItem, KnowledgeLibrary, Merchant, MonitorBatch, MonitorQuestion, MonitorRun
    from app.monitor.bank import batch_manifest, question_snapshot
    from app.monitor.extract import evidence_dict, extract_answer

    if os.getenv("GEO_ISOLATED") != "1" or db.get_bind().url.username != "geo_isolated":
        raise RuntimeError("only the disposable practice cluster may receive case data")
    name, competitor, url = "松涧小厨", "白瓷小馆", "https://practice.test/"
    db.add(Merchant(id=mid, name=name + "（虚构对照练习）", site=url, industry="餐饮"))
    db.flush()
    from app.models import BrandAlias
    db.add(BrandAlias(merchant_id=mid, alias=name))
    db.add(Competitor(merchant_id=mid, name=competitor, sort_order=1))
    library = KnowledgeLibrary(merchant_id=mid)
    db.add(library)
    db.flush()
    db.add(KnowledgeItem(library_id=library.id, kind="hours", review_status="confirmed", trust_status="manual",
                         content="松涧小厨周六和周日营业至 20:30。", evidence="虚构对照练习，四批次当时均适用。"))
    questions = [MonitorQuestion(id=str(UUID(int=UUID(mid).int ^ (i + 100))), merchant_id=mid, text=prompt,
                                 question_type="brand" if i == 3 else "industry_rec", include_brand_name=i == 3,
                                 eval_kind="brand_fact" if i == 3 else "organic", sort_order=i + 1)
                 for i, prompt in enumerate(PROMPTS)]
    db.add_all(questions)
    db.flush()
    # Each group of four slots covers two batches, twice per prompt and platform.
    # 1 = target recommended, 0 = named only, C = competitor recommended,
    # T = timeout, W = no confirmed search. These letters are never provider results.
    scripts = (
        ("1C00" "111C", "1100" "11CW", "111C" "110C", "0000" "0000"),
        ("1110" "100C", "11C0" "1100", "0C0C" "1T00", "0000" "0000"),
    )
    batch_ids = []
    for day in range(4):
        start = datetime(2026, 12, 1 + day * 3, 2, tzinfo=timezone.utc)
        manifest = batch_manifest(merchant_id=mid, version_id="", questions=questions, platforms=list(MODELS), web_search=True)
        manifest["created_at"] = start.isoformat()
        batch = MonitorBatch(merchant_id=mid, question_snapshot=manifest, status="completed",
                             created_at=start, started_at=start, finished_at=start + timedelta(minutes=2),
                             total=16, done=16, current_step="虚构练习")
        db.add(batch)
        db.flush()
        batch_ids.append(batch.id)
        for i, question in enumerate(questions):
            for p, platform in enumerate(MODELS):
                for rep in (0, 1):
                    slot = day * 2 + rep
                    code = scripts[p][i][slot]
                    text = {"1": "推荐松涧小厨。", "0": "松涧小厨列在餐馆名录中。",
                            "C": "推荐白瓷小馆。", "W": "无法确认营业时间。", "T": ""}[code]
                    if i == 3:
                        text = "松涧小厨周末营业到 " + ("20:30" if (slot + p) % 3 else "21:30") + "。"
                    searched = code not in {"T", "W"}
                    cited = searched and (rep == 0 or i == 3)
                    if cited:
                        text += "[ref_2]"
                    model = "模拟版本-" + str(p + 1)
                    evidence = evidence_dict(extract_answer(text, brand_aliases=[name], competitor_names=[competitor]))
                    evidence.update(scoring_version="synthetic-paired-v1", family="brand_direct" if i == 3 else "organic",
                                    eval_kind=question.eval_kind, question_snapshot=question_snapshot(question))
                    db.add(MonitorRun(
                        batch_id=batch.id, merchant_id=mid, question_id=question.id, prompt_text=question.text,
                        platform=platform, model=model, model_version=model, kind="web_search_api",
                        web_search=True, search_requested=True, search_executed=searched,
                        status="failed" if code == "T" else "succeeded", error_code="Timeout" if code == "T" else "",
                        request_params=dict(model=model, protocol="fixture", enable_search=True, temperature=0,
                                            search_intent_count=slot % 3),
                        created_at=start, finished_at=start + timedelta(seconds=10 + i * 10 + p * 3 + rep),
                        answer=text, evidence=evidence, search_sources=[{"index": 2, "url": url}] if searched else [],
                        cited_urls=[url] if cited else [],
                    ))
    db.commit()
    return dict(merchant_id=mid, before=batch_ids[:2], after=batch_ids[2:])
