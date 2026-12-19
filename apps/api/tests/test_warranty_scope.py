"""Bounded warranty extraction, normalization and merchant-specific review."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.degeo.product_scope import catalog_conflict
from app.knowledge.conflicts import conflict_components
from app.knowledge.extract_info import extract_items
from app.knowledge.limits import PRODUCT_ITEM_CAP
from app.knowledge.service import refresh_conflicts
from app.knowledge.warranty import eligible, parse_policy
from app.models import KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant
from app.retrieval.adapt import classify_intent

A = "星鸟商品页注明，2026年6月在本店购买的全新霜花V2鼠标，整机免费保修期为签收之日起12个月。"
B = A.replace("商品页注明", "售后说明写明").replace("12个月", "两年")


def item(content, kind="products", owner="a", status="confirmed", title=""):
    return SimpleNamespace(kind=kind, content=content, merchant_id=owner, review_status=status, section_title=title)


def test_shared_key_keeps_context_and_normalizes_units():
    same = A.replace("V2", "ｖ２").replace("保修期为", "质保").replace("12个月", "一年").replace("之日", "日")
    assert parse_policy(same) == parse_policy(A)
    assert parse_policy(B).months == 24
    assert parse_policy(A).group_kind == parse_policy(B).group_kind
    assert conflict_components([item(A), item(same, "faq")]) == []
    contrasting = [item(A), item(same, "faq"), item(B, "faq"), item(B, owner="b"),
                   item(B, status="rejected"), item(B, title="海外版")]
    assert conflict_components(contrasting) == [[0, 1, 2]]
    assert catalog_conflict("霜花V2质保期多久？", [A, B])
    assert not catalog_conflict("霜花V2需要几节电池？", [A, B])
    assert not catalog_conflict("霜花V2保修多久？", [A, same])


@pytest.mark.parametrize("word,other", [
    ("V2", "V2 Pro"), ("V2", "V20"), ("V2", "V-2"), ("V2", "V2S"), ("V2", "V2-01"),
    ("V2", "V2 Max"), ("V2", "V2 Air"), ("霜花", "新苗"), ("6月", "5月"), ("2026", "2025"),
    ("本店", "官网"), ("本店", "第三方"), ("全新", "翻新"), ("整机", "电池"),
    ("免费", "收费"), ("签收", "下单"), ("签收", "开票"),
])
def test_distinct_policies_are_not_contradictions(word, other):
    alternate = B.replace(word, other)
    assert parse_policy(alternate)
    assert not conflict_components([item(A), item(alternate, "faq")])
    query = "2026年6月在本店购买的全新霜花V2鼠标，整机免费保修从签收算吗？".replace(word, other)
    assert not eligible(A, query)
    assert eligible(alternate, query)


@pytest.mark.parametrize("text", [
    "V2不一定保修12个月", "V2没有保修12个月", "V2可选保修12个月", "听说V2保修12个月",
    "V2不提供保修12个月", "V2保修12个月或24个月", "V2保修12至24个月", "V2保修一年半",
    "V2保修2026年6月", "保修期12个月", "V2、V3保修期12个月", "V2保修期最长2年",
    "V2保修期2年起", "V2保修期限为0个月", "V2保修期12个月，电池除外", "V2保修，7天无理由退货",
    "V2保修并可包换12个月", "V2质保12个月？", "V2质保期12个月。海外仅6个月。", "V2延保后保修24个月",
])
def test_ambiguous_or_qualified_statements_cannot_set_a_definite_term(text):
    assert parse_policy(text) is None


@pytest.mark.parametrize("question", [
    "V2海外版保修多久？", "V2 7月买的保修多久？", "V2非本店购买保修多久？",
    "V2昨天购买保修多久？", "V2 2026-07-01购买保修多久？", "V2、V3质保多久？",
])
def test_explicit_missing_conditions_do_not_match(question):
    assert not eligible(A, question)


def test_html_uses_whole_statements_and_preserves_separate_sources():
    html = (f"<p>{A}</p><h2>常见问题</h2><details><summary>V2保修多久？</summary>"
            f"<p>{B}</p></details>")
    rows = extract_items(html)
    assert [(r.kind, r.content, r.evidence) for r in rows] == [("products", A, A), ("faq", B, B)]
    assert conflict_components(rows) == [[0, 1]]
    assert len(extract_items(f"<h2>产品</h2><li>{A}</li><li>{B}</li>")) == 2
    assert not [r for r in extract_items(f"<h2>海外版</h2><li>{A}</li>") if parse_policy(r.content)]
    assert not [r for r in extract_items(f"<nav><p>{A}</p></nav>") if parse_policy(r.content)]
    rows = extract_items(f"<details><summary>V5保修多久？</summary><p>{B}</p></details>")
    assert not [r for r in rows if parse_policy(r.content)]
    html = "<h2>产品</h2>" + "".join(f"<li>K{i}保修一年</li>" for i in range(60))
    assert len([r for r in extract_items(html) if r.kind == "products"]) == PRODUCT_ITEM_CAP


def test_review_groups_resolve_independently():
    with SessionLocal() as db:
        m = Merchant(name="售后核查虚构店", site="https://policy.example.test", industry="零售")
        db.add(m)
        db.flush()
        lib = KnowledgeLibrary(merchant_id=m.id)
        db.add(lib)
        db.flush()
        items = [KnowledgeItem(library_id=lib.id, kind=kind, content=text, evidence=text,
                               source_url=f"{m.site}/{sku}/{kind}", review_status="confirmed", trust_status="manual")
                 for sku in ("V2", "V3") for kind, text in (("products", A.replace("V2", sku)),
                                                          ("faq", B.replace("V2", sku)))]
        db.add_all(items)
        refresh_conflicts(db, lib.id)
        left, right = items[0].conflict_group_id, items[2].conflict_group_id
        assert left and right and left != right
        refresh_conflicts(db, lib.id)
        assert [r.conflict_group_id for r in items] == [left, left, right, right]
        items[1].review_status = "rejected"
        refresh_conflicts(db, lib.id)
        assert [r.conflict_group_id for r in items] == [None, None, right, right]
        assert db.get(KnowledgeConflict, left).resolved_at is not None
        assert db.get(KnowledgeConflict, right).resolved_at is None
        assert len(db.scalars(select(KnowledgeConflict).where(KnowledgeConflict.library_id == lib.id)).all()) == 2


@pytest.mark.parametrize("question", [
    "霜花V2非全新的保修多久？", "新苗 V2保修多久？", "霜花V2青春版保修多久？",
    "霜花V2键盘保修多久？", "霜花V2从拼多多购买的保修多久？", "霜花V2在2026年6月签收的保修多久？",
    "霜花V2保修包括运费吗？", "V2不在本店买的保修几年？", "V2保修多久且含发票吗？",
])
def test_duration_guard_rejects_unverified_qualifiers(question):
    from app.knowledge.warranty import duration_question
    assert not duration_question(A, question)


def test_keep_qualified_sources_and_origins_separate():
    for html in (
        "<h1>海外版</h1><h2>保修政策</h2><p>V2保修12个月。</p>",
        "<table><tr><td>V2保修12个月。</td><td>仅限海外版</td></tr></table>",
        "<h2>保修政策</h2><p>V2保修12个月。</p><p>仅限海外版，国行除外。</p>",
    ):
        assert not [r for r in extract_items(html) if parse_policy(r.content)]
    assert not conflict_components([item(A), item(B.replace("星鸟", "星鸟南区"))])
    left, right = item(A), item(B)
    left.section_path = "海外版"
    right.section_path = "国行版"
    assert not conflict_components([left, right])


def test_duration_does_not_request_a_list():
    assert classify_intent("产品V2保修期为12个月吗？") == ("fact", None)
    assert classify_intent("12个工作日后可以取件吗？") == ("fact", None)
    assert classify_intent("列出12个服务") == ("count_list", 12)
