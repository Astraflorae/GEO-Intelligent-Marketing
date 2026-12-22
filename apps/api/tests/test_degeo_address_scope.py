"""A named branch must be present in the supporting address and its retrieved KB record."""

import pytest

from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, match_documents
from app.degeo.judge import judge


BRAND = "白松汤铺"
QUERY = "想去白松汤铺的南岸分店，具体地址是哪儿？"
HERE = "白松汤铺南岸分店位于沙蒲市松荫路62号。"
SAME = "沙蒲市松荫路62号是白松汤铺南岸分店的地址。"
OTHER = "白松汤铺新南岸分店位于沙蒲市松荫路82号。"


def doc(key, text, *, branch="", title="", url=None):
    site = key.startswith("p")
    return Doc(key, "page_passages" if site else "knowledge_items", "passage" if site else "item",
               "site" if site else "kb", text, "official_site", url or "https://food.test/" + key,
               extra={"merchant_id": "food", "item_kind": "passage" if site else "address",
                      "freshness_status": "fresh", "review_status": "confirmed", "store_id": branch,
                      "section_title": title})


def assess(pages, items, found, question=QUERY):
    dual = match_documents(question, pages, items, merchant_name=BRAND)
    dual["retrieved_kb_ids"] = found
    crawl = {"status": "completed" if pages else "never", "pages_ok": len(pages), "bounded": True}
    result = judge(question=question, crawl=crawl, dual=dual, retrieve_score=1, retrieve_ids=found,
                   extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(judge_out=result, diagnosis={}, exposure={}, crawl=crawl, dual=dual, question=question)
    assert all(not a["auto_publish"] for a in actions)
    return dual, result, [a for a in actions if a["type"] == "publish_on_site"]


@pytest.mark.parametrize("question", [QUERY, "请问南岸分店的地址？", "南岸分店在哪里？"])
def test_correct_branch_beats_similarly_named_store(question):
    dual, result, edits = assess([doc("p2", OTHER), doc("p", HERE)],
                                 [doc("k2", OTHER), doc("k", SAME)], ["k"], question)
    assert result["verdict"] == "covered" and not edits
    assert dual["site_doc"]["id"] == "p"
    assert dual["supporting_kb_ids"] == ["k"]
    assert set(dual["evidence_ids"]) == {"p", "k"}


@pytest.mark.parametrize("intro", ["我预约的是", "我们选的是", "预订的为"])
def test_booking_context_and_navigation_address(intro):
    q = f"{BRAND}有三家门店，{intro}南岸分店，在哪条街几号？请把市和区一起列出。"
    page = "前往南岸分店，请导航到沙蒲市兰林区松荫路62号。"
    item = "南岸分店的地址是沙蒲市兰林区松荫路62号。"
    nearby = "新南岸分店开在沙蒲市兰林区松荫路81号。"
    dual, result, edits = assess([doc("p2", nearby), doc("p", page)],
                                 [doc("k2", nearby), doc("k", item)], ["k"], q)
    assert result["verdict"] == "covered" and not edits and dual["supporting_kb_ids"] == ["k"]
    for doubtful in [HERE, page.replace("兰林区", "望津区"), "南岸分店的旧址请导航至沙蒲市兰林区松荫路62号。"]:
        _, result, edits = assess([doc("p", doubtful)], [doc("k", item)], ["k"], q)
        assert result["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("page", [OTHER, HERE])
def test_unrelated_hit_does_not_mask_index_lag(page):
    dual, result, edits = assess([doc("p", page)], [doc("k", SAME), doc("k2", OTHER)], ["k2"])
    assert dual["supporting_kb_ids"] == ["k"]
    assert result["verdict"] == "retrieve_gap" and not edits


def test_equivalent_same_branch_retrieval_need_not_be_the_top_candidate():
    dual, result, edits = assess([doc("p", HERE)], [doc("k", SAME), doc("k2", HERE)], ["k2"])
    assert set(dual["supporting_kb_ids"]) == {"k", "k2"}
    assert result["verdict"] == "covered" and not edits


@pytest.mark.parametrize("page,item,verdict", [
    (HERE, OTHER, "extract_gap"), (OTHER, SAME, "missing_site"),
    (OTHER, OTHER, "theme_only"), (None, SAME, "crawl_gap"),
])
def test_other_branch_is_neither_a_missing_fact_nor_its_support(page, item, verdict):
    dual, result, edits = assess([doc("p", page)] if page else [], [doc("k", item)], ["k"])
    assert result["verdict"] == verdict
    assert dual["supporting_kb_ids"] == (["k"] if item == SAME else [])
    assert [a["evidence_ids"] for a in edits] == ([["k"]] if verdict == "missing_site" else [])


@pytest.mark.parametrize("bad", [
    "地址位于沙蒲市松荫路62号。",
    "南岸分店的地址待核实，可能位于沙蒲市松荫路62号。",
    "南岸分店不在沙蒲市松荫路62号。",
    "南岸分店旧址位于沙蒲市松荫路62号。",
    "南岸分店位于沙蒲市松荫路62号吗？",
    "南岸分店已搬迁。地址位于沙蒲市松荫路62号。",
    "南岸分店周末开门。地址位于沙蒲市松荫路62号。",
    "南岸分店位于沙蒲市松荫路62号或88号。",
    "南岸分店与新南岸分店位于沙蒲市松荫路62号。",
])
def test_ambiguous_or_negative_address_cannot_prove_coverage_or_justify_edit(bad):
    for page, item in ((bad, SAME), (OTHER, bad)):
        dual, result, edits = assess([doc("p", page)], [doc("k", item)], ["k"])
        assert result["next_action"] == "abstain" and not edits
        assert not dual["supporting_kb_ids"]


@pytest.mark.parametrize("pages,items", [
    ([doc("p", HERE)], [doc("k", SAME.replace("62", "12"))]),
    ([doc("p", OTHER)], [doc("k", SAME), doc("k2", SAME.replace("62", "12"))]),
    ([doc("p", HERE, branch="north")], [doc("k", SAME, branch="west")]),
    ([doc("p", HERE, url="https://food.test/stores/14")], [doc("k", SAME, url="https://food.test/stores/98")]),
])
def test_conflicting_address_or_store_id_for_same_name_abstains(pages, items):
    dual, result, edits = assess(pages, items, ["k"])
    assert dual["conflict"] and not dual["supporting_kb_ids"]
    assert result["next_action"] == "abstain" and not edits


def test_explicit_heading_binds_address_but_conflicting_heading_blocks_edit():
    page = doc("p", "地址位于沙蒲市松荫路62号。", title="南岸分店")
    assert assess([page], [doc("k", SAME)], ["k"])[1]["verdict"] == "covered"
    bad = doc("p", HERE, title="新南岸分店")
    _, result, edits = assess([bad], [doc("k", SAME)], ["k"])
    assert result["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("item", [
    doc("k", SAME, url="https://food.test/stores/新南岸分店"),
    doc("k", SAME, url="https://food.test/stores?branch_id="),
    doc("k", SAME, branch="新南岸分店"),
])
def test_ambiguous_or_wrong_branch_metadata_cannot_support_an_edit(item):
    dual, result, edits = assess([doc("p", OTHER)], [item], ["k"])
    assert not dual["supporting_kb_ids"] and not edits
    assert result["next_action"] == "abstain"


def test_place_names_can_contain_negative_characters():
    _, result, _ = assess([doc("p", HERE.replace("沙蒲", "无锡"))],
                          [doc("k", SAME.replace("沙蒲", "无锡"))], ["k"])
    assert result["verdict"] == "covered"


def test_multiple_branches_are_not_one_address_request():
    _, result, edits = assess([doc("p", HERE)], [doc("k", SAME)], ["k"], "南岸分店和东岸分店地址？")
    assert result["next_action"] == "abstain" and not edits


@pytest.mark.parametrize("question", ["具体地址在哪里？", "门店地址是什么？", "白松汤铺的门店地址是什么？"])
def test_single_address_without_named_branch_keeps_existing_behavior(question):
    text = "地址位于沙蒲市松荫路62号。"
    _, result, edits = assess([doc("p", text)], [doc("k", text)], ["k"], question)
    assert result["verdict"] == "covered" and not edits
