"""A retry may improve retrieval but can never manufacture a supporting ID."""
import pytest

from app.degeo import retrieve
from app.degeo.judge import classify_gap
from app.retrieval.routing import choose_route


@pytest.mark.parametrize("question", ["河畔店订位专线是多少？", "堂食订座请拨哪个号码？", "如何联系商家，联系方式是什么？"])
def test_contact_relation_in_retry_preserves_purpose(question):
    query = retrieve.gap_query(question, {"slot":"contact", "target":"f" * 36})
    assert query.startswith(question) and query.count("联系方式") == 1 and "contact" not in query
    route = choose_route(query, "", False, True)
    assert route.channel == "graph" and route.relations == ("contact",)


def test_noncontact_and_limits_unchanged():
    assert retrieve.gap_query("这款多少钱？", {"slot": "price"}) == "这款多少钱？ price"
    assert len(retrieve.gap_query("甲" * 401, {"slot": "contact"})) <= 400
    assert retrieve.gap_guided(None, "store", "订座专线？", {"next_action":"abstain"}, None)[1] == 0


@pytest.mark.parametrize("found,expected", [(["delivery"], "retrieve_gap"), (["delivery","reserve"], "unknown")])
def test_extra_query_must_return_the_right_phone(monkeypatch, found, expected):
    calls = []
    def search(db, merchant_id, text, tracer, *, layer, adaptive):
        calls.append((merchant_id, text, layer, adaptive))
        return {"hits": [{"layer":"kb","id":i,"content":"订座专线"} for i in found]}
    monkeypatch.setattr(retrieve, "search_knowledge", search)
    q = "订座专线？"
    output, used, _ = retrieve.gap_guided(None,"store",q,{"next_action":"retrieve","gaps":[{"slot":"contact"}]*2},
                                         None,budget=1,supporting_ids={"reserve"})
    assert calls == [("store", q+" 联系方式","fused",True)] and used == 1
    dual = dict(site_n=1, fact_site=True, fact_kb=True, requires_fact=True, supporting_kb_ids=["reserve"],
                retrieved_kb_ids=[h["id"] for h in output["hits"]])
    assert classify_gap(crawl={"status":"completed"},dual=dual,retrieve_score=1) == expected
