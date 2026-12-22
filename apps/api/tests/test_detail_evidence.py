"""Cross-layer checks with literal values, stale metadata and ambiguous web passages."""
import pytest

from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, match_documents
from app.degeo.judge import judge


def decide(question, pages, item, **metadata):
    site = [Doc(f"s{i}", "page_passages", "passage", "site", text, "official_site",
                "https://shop.test/", extra={"freshness_status": "fresh"}) for i, text in enumerate(pages)]
    kb = [Doc("k", "knowledge_items", "item", "kb", item, "manual", "",
              extra={"review_status": "confirmed", "freshness_status": "fresh", **metadata})]
    dual = match_documents(question, site, kb)
    dual["retrieved_kb_ids"] = ["k"]
    crawl = {"status": "completed", "pages_ok": len(site)}
    result = judge(question=question, crawl=crawl, dual=dual, retrieve_score=1, retrieve_ids=["k"],
                   extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(judge_out=result, diagnosis={}, exposure={}, crawl=crawl, dual=dual, question=question)
    assert all(a["auto_publish"] is False for a in actions)
    return dual, result, [a for a in actions if a["type"] == "publish_on_site"]


CASES = [
    ("周四营业时间？", "周四营业时间10:00-20:00。", "星期四上午十点开门，晚上八点打烊。",
     "周三营业时间09:00-19:00。", "周四营业时间11:00-21:00。", "周四营业时间暂定为10:00-20:00。"),
    ("订座专线是多少？", "订座热线0000-1234567。", "订位电话00001234567。",
     "外送电话0000-1234568。", "订座电话0000-1234569。", "订座专线可能是0000-1234567。"),
    ("山林双人套餐多少钱？", "山林双人套餐每套126元。", "山林两人套餐每套一百二十六元。",
     "山林四人套餐每套226元。", "山林双人套餐每套136元。", "山林双人套餐价格暂定为126元。"),
    ("GK89 无线鼠标的整机保修期是多久？", "GK89 无线鼠标整机保修一年。", "GK89 无线鼠标整机保修12个月。",
     "GK98 无线鼠标整机保修两年。", "GK89 无线鼠标整机保修两年。", "GK89 无线鼠标整机保修可能是一年。"),
]


@pytest.mark.parametrize("q,a,b,foil,other,doubt", CASES)
def test_values_apply_before_diagnosis(q, a, b, foil, other, doubt):
    dual, result, edits = decide(q, [foil, a], b)
    assert dual["site_doc"]["id"] == "s1" and dual["supporting_kb_ids"] == ["k"]
    assert not dual["conflict"] and result["verdict"] == "covered" and not edits
    dual, result, edits = decide(q, [foil], b)
    assert result["verdict"] == "missing_site" and len(edits) == 1 and "k" in edits[0]["evidence_ids"]
    dual, result, edits = decide(q, [a, foil, other], b)
    assert dual["conflict"] and not dual["supporting_kb_ids"] and not edits
    dual, result, edits = decide(q, [foil, doubt], b)
    assert dual["unresolved_site"] and dual["site_doc"]["id"] == "s1"
    assert "复核" in result["uncertainty"]["reason"] and result["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("metadata", [
    {"review_status": "pending"}, {"review_status": "rejected"}, {"review_status": "needs_review"},
    {"trust_status": "conflict"}, {"conflict_group_id": "G"}, {"freshness_status": "stale"},
])
def test_a_full_attribute_cannot_override_review(metadata):
    for q, _, b, foil, _, _ in CASES:
        dual, _, edits = decide(q, [foil], b, **metadata)
        assert not dual["supporting_kb_ids"] and not edits


def test_heading_cannot_silently_override_branch():
    question = "白桥店订位电话是多少？"
    page = Doc("p", "page_passages", "passage", "site", "白桥店订位电话0000-8765432。", "official_site",
               "https://shop.test/", extra={"section_title": "新白桥店"})
    dual = match_documents(question, [page], [])
    assert not dual["fact_site"] and dual["unresolved_site"]


def test_receiver_location_never_uses_an_office_address():
    q = "GK89 无线鼠标的接收器收在哪儿？"
    dual, _, edits = decide(q, ["体验店位于示例街59号。"], "售后中心地址为样例路7号。")
    assert dual["scene_kind"] == "products" and not dual["fact_site"] and not dual["fact_kb"] and not edits
