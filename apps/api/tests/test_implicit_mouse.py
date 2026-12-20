"""Single subject inference is conditional on complete same-shop evidence."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.implicit_mouse import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit
from scripts.run_qa_fresh import documents

SHOP = "杉木铺"
Q = "这款保修几年，从什么时候算？"
W = "墨石M6无线鼠标自开票之日起质保三年。"


def item(text, key="a"):
    now = datetime.now(UTC)
    return EvidenceHit(
        rank=1, item_id=key, merchant_id="store", merchant_name=SHOP, kind="products", kind_label="产品",
        content=text, review_status="confirmed", trust_status="manual", source_url="https://store.example/",
        evidence=text, extracted_at=now, updated_at=now, score=.93, matched_terms=[], credibility_score=85,
        freshness_status="fresh", snippet=text,
    )


@pytest.mark.parametrize("key", ["c1", "c2", "d1", "d2"])
@pytest.mark.parametrize("style", ["short", "casual"])
def test_named_scope_even_when_question_omits_it(key, style):
    _, items, _, pairs = documents()
    q = pairs[key][style]
    hits = [item(v["text"], k) for k, v in items.items() if k.startswith(key[0])]
    assert request(q)
    answer, refs, reason = reply(q, SHOP, hits)
    assert refs == pairs[key]["requires"] and not reason
    assert items[refs[0]]["text"] in answer and "仅适用于" in answer
    assert all(related(hit.content, q) for hit in hits)
    extra = item("夕林鼠标支持蓝牙连接。", "other")
    assert related(extra.content, q)
    assert not reply(q, SHOP, [*hits, extra])[1]


@pytest.mark.parametrize("q", [
    "雪色K2鼠标保修多久，从哪天算？", "保修多久？", "滚轮静音吗？", "墨石接收器放在哪儿？",
    "X2装电池后多重？", "海外版鼠标中键按下有声吗？", "接收器放在哪里，能补发吗？",
])
def test_explicit_or_incomplete_scope_is_left_to_other_routes(q):
    assert not request(q)


@pytest.mark.parametrize("q,text", [
    (Q, W),
    ("鼠标装上电池后多重？", "水滴鼠标装入原配电池后净重76克。"),
    ("USB接收器收在哪里？", "赤云鼠标接收器收纳在底盖内侧的卡槽里。"),
    ("鼠标中键按下静音吗？", "红杉鼠标中键采用静音微动。"),
])
def test_other_models(q, text):
    assert request(q)
    answer, refs, reason = reply(q, SHOP, [item(text)])
    assert text in answer and refs == ["a"] and not reason


@pytest.mark.parametrize("text", [
    W.replace("M6", "M60"), W.replace("M6", "M6-Pro"), W.replace("三年", "一年"),
    W.replace("开票", "购买"), W + "限指定地区。", "M6翻新机不保修。", "节日订单不保修。",
    "白云鼠标内置充电电池。", "墨石M6鼠标和白云鼠标有两种规格。",
])
def test_second_subject_or_exception_vetoes_quote(text):
    assert related(text, Q)
    answer, refs, reason = reply(Q, SHOP, [item(W), item(text, "b")])
    assert not refs and reason and "三年" not in answer


@pytest.mark.parametrize("fields", [
    {"merchant_id": ""}, {"merchant_name": "另店"}, {"freshness_status": "stale"},
    {"entity_key": "sku:m60"}, {"section_path": "其他款式"}, {"snippet": W[:-4]},
    {"evidence": W + "仅限首批。"}, {"credibility_score": 0}, {"review_status": "pending"},
    {"conflict_group_id": "disputed"}, {"kind": "hours"},
])
def test_incomplete_or_unverified_source(fields):
    answer, refs, reason = reply(Q, SHOP, [replace(item(W), **fields)])
    assert not refs and reason and "三年" not in answer


@pytest.mark.parametrize("label", ["所有", "全店", "活动期间墨石", "旧款墨石", "M 6", "这款", "墨石和夕林"])
def test_generic_or_qualified_label_is_not_a_model(label):
    assert not reply(Q, SHOP, [item(W.replace("墨石M6", label))])[1]
