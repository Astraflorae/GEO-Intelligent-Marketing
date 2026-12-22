"""Two fictional records in the isolated demo only. Reports come from the application."""
from hashlib import sha256
import os

DINING_ID = "00000000-0000-4000-8000-000000000044"
MOUSE_ID = "00000000-0000-4000-8000-000000000045"
EXAMPLES = [
    (DINING_ID, "桐叶小馆（虚构练习）", "餐饮", "https://dining.example/", "contact",
     "下午几点起能打 0000-2186415 订晚餐？",
     "晚餐订位请拨 0000-2186415。晚市十七点半迎客。",
     "晚餐订位专线 0000-2186415 每天下午三点起接听。"),
    (MOUSE_ID, "汀狐配件（虚构练习）", "零售", "https://device.example/", "products",
     "汀狐 K46 无线鼠标需要几节几号电池？",
     "汀狐 K46S 无线鼠标使用一节五号电池。",
     "汀狐 K46 无线鼠标由两节七号（AAA）电池供电。"),
]


def seed():
    if os.getenv("GEO_ISOLATED") != "1":
        raise RuntimeError("Only allowed on a disposable demo cluster")
    from app.db import SessionLocal
    from app.degeo.jobs import start_job
    from app.models import (CrawlJob, CrawledPage, KnowledgeItem, KnowledgeLibrary,
                            Merchant, MonitorQuestion, PagePassage)

    with SessionLocal() as db:
        for mid, name, industry, site, kind, question, text, fact in EXAMPLES:
            db.add(Merchant(id=mid, name=name, site=site, industry=industry))
            db.flush()
            library = KnowledgeLibrary(merchant_id=mid)
            db.add(library)
            db.flush()
            job = CrawlJob(library_id=library.id, merchant_id=mid, requested_url=site,
                           status="completed", pages_found=1, pages_done=1, current_step="虚构练习")
            db.add(job)
            db.flush()
            page = CrawledPage(job_id=job.id, url=site, final_url=site, title="虚构网页", status="ok")
            db.add(page)
            db.flush()
            db.add(PagePassage(library_id=library.id, merchant_id=mid, page_id=page.id,
                               source_url=site, content=text, evidence=text,
                               content_hash=sha256(text.encode()).hexdigest(), section_title="虚构网页",
                               source_class="official_site", freshness_status="fresh", credibility_score=80))
            db.add(KnowledgeItem(library_id=library.id, kind=kind, content=fact, review_status="confirmed",
                                 source_class="manual", trust_status="manual", freshness_status="fresh",
                                 credibility_score=80, evidence="虚构知识，仅用于本机临时核对。"))
            db.add(MonitorQuestion(merchant_id=mid, question_type="brand", text=question,
                                   bank_status="confirmed", eval_kind="brand_fact"))
        db.commit()
        for mid, *_ in EXAMPLES:
            result = start_job(db, mid, wait=True)
            if result.get("status") != "completed" or result.get("failed"):
                raise RuntimeError(f"Failed to diagnose the isolated example {mid}")
