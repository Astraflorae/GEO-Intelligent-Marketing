"""Synthetic scope, period and purpose examples. Use scripts/isolated_check.py."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.knowledge.conflicts import conflict_components
from app.knowledge.credibility import score_library
from app.knowledge.extract_info import extract_items
from app.knowledge.service import refresh_conflicts
from app.models import KnowledgeConflict, KnowledgeItem, KnowledgeLibrary, Merchant
from app.qa.grounding import conflict_kinds
from app.retrieval.hybrid import retrieve_adaptive


def fact(kind, text, merchant="cafe", *, url="", evidence="", entity="", trust="extracted", group=None):
    return SimpleNamespace(kind=kind, content=text, merchant_id=merchant, source_url=url, entity_key=entity,
                           review_status="confirmed", evidence=evidence, trust_status=trust, conflict_group_id=group)


def test_founding_year_comparison_ignores_rewording_and_other_events():
    rows = [fact("history", text) for text in (
        "茶社创始于1998年，位于杭州。", "茶社成立于1998年。", "2005年翻新门面。",
    )]
    assert conflict_components(rows) == []
    rows.append(fact("history", "茶社1999年正式创立。"))
    assert conflict_components(rows) == [[0, 1, 3]]
    assert conflict_kinds(rows) == ["history"]


@pytest.mark.parametrize("left,right,conflict", [
    ("工作日营业时间 09:00-18:00", "周末营业时间 10:00-21:00", False),
    ("周一至周五 09:00~18:00", "周六、周日 10:00-21:00", False),
    ("周日 9:00–21:00", "周末 09：00 到 21：00", False),
    ("周日 9:00–21:00", "双休日营业到 19:00", True),
    ("周末 10:00-20:00", "星期六 10:00-19:00", True),
    ("周一至周五 09:00-18:00", "星期三营业到 20:00", True),
    ("周六营业时间 09:00-18:00", "周日营业时间 11:00-19:00", False),
    ("周末 09:00-11:00,17:00-21:00", "周六 17:00-21:00", False),
    ("每日 09:00-21:00", "星期日店休", True),
    ("周六午餐 11:00-14:00", "周六晚餐 17:00-21:00", False),
    ("2026年周末营业到 20:00", "2027年周末营业到 19:00", False),
    ("东门店周末营业时间 11:00-18:00", "西门店周末营业时间 12:00-20:00", False),
    ("10:00–22:00", "11:00-23:00", True),
])
def test_hours_by_period(left, right, conflict):
    hits = [fact("hours", left), fact("hours", right)]
    assert conflict_components(hits) == ([[0, 1]] if conflict else [])
    assert conflict_kinds(hits) == (["hours"] if conflict else [])


@pytest.mark.parametrize("left,right,conflict", [
    ("联系方式 0000-12345678", "电话 0000-12345679", False),
    ("订座电话 0000-12345678", "客服电话 0000-12345679", False),
    ("周末订座电话 0000-12345678", "工作日订座电话 0000-12345679", False),
    ("订座电话 0000-12345678", "预订邮箱 order@example.test", False),
    ("订座电话 0000-12345678", "预订电话 000012345678", False),
    ("订座电话 0000-12345678、0000-12345679", "预订电话 0000-12345679", False),
    ("订座电话 0000-12345678", "订位电话 0000-12345679", True),
    ("订座电话 0000-12345678，客服电话 0000-12345679", "客服电话 0000-12345679", False),
    ("加盟邮箱 hello@example.test", "加盟邮箱 partner@example.test", True),
])
def test_contacts_by_role_and_channel(left, right, conflict):
    hits = [fact("contact", left), fact("contact", right)]
    assert conflict_kinds(hits) == (["contact"] if conflict else [])


def test_parallel_contact_lists_and_value_derived_entity_keys():
    rows = [fact("contact", phone, evidence="订座热线：" + phone, url=url, entity=phone.replace("-", ""))
            for phone, url in [("0000-12345678", "a"), ("0000-12345679", "a"), ("0000-12345678", "b")]]
    assert not conflict_kinds(rows)
    rows.append(fact("contact", "0000-12345670", evidence="订位电话：0000-12345670", url="c"))
    assert conflict_components(rows) == [[0, 1, 2, 3]]


def test_qa_separates_entities_and_does_not_hide_truncated_or_manual_conflict():
    x = fact("address", "甲路 1 号", merchant="one")
    y = fact("address", "甲路 2 号", merchant="two")
    assert conflict_kinds([x, y]) == []
    x.merchant_id = "two"
    x.entity_key, y.entity_key = "branch:west", "branch:east"
    assert conflict_kinds([x, y]) == []
    assert conflict_kinds([fact("contact", "0000-00000001", trust="manual", group="open")]) == ["contact"]
    assert conflict_kinds([fact("hours", "09:00-18:00", trust="conflict")]) == ["hours"]


def test_synthetic_benchmark_reproduces_conflicts_without_using_fixture_labels():
    path = Path(__file__).resolve().parents[3] / "research/fixtures/retrieval/dining.json"
    data = json.loads(path.read_text(encoding="utf-8"))["evidence"]
    rows = [fact(item["kind"], item["text"], merchant=item["id"][0], url=item["id"]) for item in data]
    groups = {tuple(sorted(data[i]["id"] for i in group)) for group in conflict_components(rows)}
    assert groups == {("a04", "a05"), ("b03", "b04"), ("c01", "c02")}


def test_extractor_keeps_schedule_rows_and_evidence():
    html = ("<p>营业时间：工作日 09:00至18:00，周末 10:00–20:00</p>"
            "<p>优惠券发放：09:00-10:00</p><p>预约页显示周末营业到 21:00。</p>")
    rows = [item for item in extract_items(html) if item.kind == "hours"]
    assert len(rows) == 3
    assert "工作日" in rows[0].content and "周末" in rows[1].content
    assert all(row.evidence in html for row in rows)
    assert conflict_components(rows) == [[1, 2]]


def test_extractor_heading_and_duplicate_values_keep_scope():
    html = "<p>营业时间</p><p>周一至周五：10:00至18:00</p><p>周末：10:00至18:00</p>"
    rows = [item for item in extract_items(html) if item.kind == "hours"]
    assert [item.content for item in rows] == ["周一至周五 10:00至18:00", "周末 10:00至18:00"]
    assert not conflict_components(rows)


def test_schedule_list_does_not_consume_unrelated_time_windows():
    html = ("<h2>营业时间</h2><ul><li>工作日 09:00-18:00</li><li>周末 10:00-19:00</li></ul>"
            "<p>周日优惠活动 13:00-15:00</p><h2>预约方式</h2><p>工作日 06:00-08:00</p>")
    rows = [item for item in extract_items(html) if item.kind == "hours"]
    assert [item.content for item in rows] == ["工作日 09:00-18:00", "周末 10:00-19:00"]


def test_scoped_headings_survive_separate_html_rows():
    html = "<h2>工作日营业时间</h2><p>09:00-18:00</p><h2>周末营业时间</h2><p>10:00-20:00</p>"
    rows = [item for item in extract_items(html) if item.kind == "hours"]
    assert [item.content for item in rows] == ["工作日 09:00-18:00", "周末 10:00-20:00"]
    assert [item.evidence for item in rows] == ["工作日营业时间 09:00-18:00", "周末营业时间 10:00-20:00"]
    assert not conflict_components(rows)


def test_calendar_dates_are_not_interchangeable_and_agree_across_formats():
    html = ("<p>营业时间：1月1日 09:00-18:00，1月2日 10:00-19:00</p>"
            "<p>2026-01-01 营业时间：09:00-18:00</p><p>2026年1月1日 营业到 19:00</p>")
    rows = [item for item in extract_items(html) if item.kind == "hours"]
    assert [item.content.split()[0] for item in rows] == ["1月1日", "1月2日", "2026-01-01", "2026年1月1日"]
    assert conflict_components(rows) == [[2, 3]]


def test_extractor_preserves_contact_role_for_scope_checks():
    def contact(title, number):
        rows = extract_items(f"<h2>{title}</h2><p>{number}</p>")
        return next(item for item in rows if item.kind == "contact")

    rows = [contact("订座电话", "0000-12345678"), contact("加盟电话", "0000-12345679"),
            contact("订位电话", "0000-12345670")]
    assert conflict_components(rows) == [[0, 2]]


def test_contact_role_is_preserved_when_only_the_section_identifies_it():
    rows = [fact("contact", "0000-12345678"), fact("contact", "0000-12345679")]
    rows[0].section_title = "订座电话"
    rows[1].section_title = "加盟电话"
    assert not conflict_components(rows)
    rows[1].section_title = "预订电话"
    assert conflict_components(rows) == [[0, 1]]


def test_independent_scopes_share_one_row_per_kind_and_update_on_rejection_or_deletion():
    # Roll back the entire scenario, including the merchant and its library.
    with SessionLocal() as db:
        m = Merchant(name="冲突范围测试店", site="https://scope.test", industry="餐饮")
        db.add(m)
        db.flush()
        lib = KnowledgeLibrary(merchant_id=m.id)
        db.add(lib)
        db.flush()
        rows = [
            ("hours", "工作日 09:00-18:00"),
            ("hours", "周末 10:00-20:00"),
            ("hours", "周末 10:00-21:00"),
            ("contact", "订座电话 0000-12345678"),
            ("contact", "订座电话 0000-12345679"),
            ("contact", "加盟电话 0000-12345670"),
            ("contact", "加盟电话 0000-12345671"),
        ]
        items = [KnowledgeItem(library_id=lib.id, kind=kind, content=content, evidence=content,
                               source_url=f"https://scope.test/{idx}", review_status="confirmed",
                               trust_status="manual" if idx == 1 else "extracted")
                 for idx, (kind, content) in enumerate(rows)]
        db.add_all(items)
        refresh_conflicts(db, lib.id)
        score_library(db, lib.id)
        group_ids = [item.conflict_group_id for item in items]
        assert group_ids[0] is None
        assert all(group_ids[1:]) and group_ids[1::2] == group_ids[2::2]
        assert len(set(group_ids[1:])) == 2
        assert group_ids[3] == group_ids[5]
        assert set(db.get(KnowledgeConflict, group_ids[3]).item_ids) == {i.id for i in items[3:]}
        assert items[1].trust_status == "manual" and items[2].trust_status == "conflict"
        assert all(item.credibility_score <= 55 for item in items[1:])
        refresh_conflicts(db, lib.id)
        assert [item.conflict_group_id for item in items] == group_ids
        hits = retrieve_adaptive(db, "工作日几点打烊？", m.id).hits
        assert [hit.item_id for hit in hits] == [items[0].id]
        assert conflict_kinds(hits) == []
        weekend = retrieve_adaptive(db, "周末几点打烊？", m.id).hits
        assert {hit.item_id for hit in weekend} == {items[1].id, items[2].id}
        assert conflict_kinds(weekend) == ["hours"]
        items[2].review_status = "rejected"
        db.delete(items[3])
        db.delete(items[4])
        refresh_conflicts(db, lib.id)
        assert items[1].trust_status == "manual" and items[2].trust_status == "extracted"
        assert items[1].conflict_group_id is items[2].conflict_group_id is None
        assert [row.id for row in db.scalars(select(KnowledgeConflict).where(
            KnowledgeConflict.library_id == lib.id, KnowledgeConflict.resolved_at.is_(None)))] == [group_ids[5]]
        assert db.get(KnowledgeConflict, group_ids[1]).resolved_at is not None
        assert set(db.get(KnowledgeConflict, group_ids[3]).item_ids) == {i.id for i in items[5:]}
        for item in items[5:]:
            db.delete(item)
        refresh_conflicts(db, lib.id)
        assert db.get(KnowledgeConflict, group_ids[3]).resolved_at is not None
