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


@pytest.mark.parametrize("q,text", [
    ("随包装附送的保护袋用什么材料？","竹声无线鼠标随盒附送一个帆布保护袋。"),
    ("随附充电线的长度是多少米？","星颂鼠标随盒附带的充电线长度为1.25米。"),
    ("整机保几年，从什么时候算？","晓鹿无线鼠标从开票之日起整机质保两年。"),
    ("装入随附电池后不计接收器，鼠标有多重？","晴枫鼠标装入原装电池后重约68克，不包括接收器。"),
    ("左侧前后两键有什么用？","鹤影鼠标左侧前键默认用于网页后退，后键默认用于网页前进。"),
])
def test_distinct_evidence_for_bundled_items_and_conditions(q,text):
    assert request(q)
    answer,refs,reason = reply(q,SHOP,[item(text)])
    assert refs == ["a"] and not reason and text in answer
    for changed in (replace(item(text),snippet=text[:-2]), replace(item(text),review_status="pending")):
        assert not reply(q,SHOP,[changed])[1]
    assert not reply(q,SHOP,[item(text),item("陌川鼠标支持蓝牙。","b")])[1]


@pytest.mark.parametrize("q,text", [
    ("随盒附送的收纳袋是什么材质？","晴枫鼠标兼容尼龙收纳袋。"),
    ("随盒附送的收纳袋是什么材质？","晴枫鼠标随盒附带一根布质充电线和一个收纳袋。"),
    ("随附充电线有多长？","晴枫鼠标随盒附带一根充电线和一个布质收纳袋。"),
    ("随附充电线有多长？","晴枫鼠标可另购的充电线长2米。"),
    ("随附充电线有多长？","晴枫鼠标随盒附带的充电线长1 2米。"),
    ("整机保修多久，从哪天算起？","晴枫鼠标自签收之日起享受十八个月的按键保修。"),
    ("整机保修多久，从哪天算起？","晴枫鼠标从购买当天起保修一年。"),
    ("装上原配电池不含接收器，重多少克？","晴枫鼠标装上随附电池后重78克。"),
    ("装上原配电池不含接收器，重多少克？","晴枫鼠标装上随附电池后重78克，包含接收器。"),
    ("装上原配电池不含接收器，重多少克？","晴枫鼠标装上随附电池后重78克，不含接收器，仅限样品。"),
    ("左侧前后两键的默认功能分别是什么？","晴枫鼠标左侧的前键默认用于网页前进，后键可设为网页后退。"),
])
def test_do_not_substitute_other_conditions_or_accessory_attributes(q,text):
    assert request(q)
    answer,refs,reason = reply(q,SHOP,[item(text)])
    assert not refs and reason and text not in answer


def test_bundle_material_must_agree_across_sources():
    q = "随盒附送的收纳袋是什么材质？"
    hits = [item(f"葵影鼠标随盒附送一个{fabric}收纳袋。",str(n)) for n,fabric in enumerate(["帆布","尼龙"])]
    answer,refs,reason = reply(q,SHOP,hits)
    assert not refs and reason and "不一致" in answer
