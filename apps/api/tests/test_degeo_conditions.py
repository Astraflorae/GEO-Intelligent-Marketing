"""Conditions must be attached to evidence, independently of the diagnosis benchmark."""

import pytest

from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, match_documents
from app.degeo.facts import evaluate_layers
from app.degeo.judge import judge
from app.degeo.scenes import detect_scene


@pytest.mark.parametrize("question,excerpt,allowed", [
    ("订座电话是多少？", "加盟电话 0000-88880001。", False),
    ("订餐电话是多少？", "仅供加盟的电话 0000-88880001，不接受订餐。", False),
    ("订位电话呢？", "电话 0000-88880003。", False),
    ("预订电话呢？", "预订详情见网站，招商电话 0000-88880003。", False),
    ("订餐电话是多少？", "电话 0000-88880001，订餐尚未开放。", False),
    ("订餐电话呢？", "订餐电话 0000-88880002 已停用。", False),
    ("订餐电话呢？", "订餐邮箱 order@example.test，加盟电话 0000-88880003。", False),
    ("订座电话是多少？", "订位热线 0000-88880003，加盟电话 0000-88880004。", True),
    ("加盟电话呢？", "招商电话 0000-88880003，不接受订餐。", True),
    ("售后客服电话？", "报修热线 0000-88880003。", True),
    ("客服电话呢？", "0000-88880003", True),
    ("客服电话呢？", "招聘电话 0000-88880003。", False),
    ("加盟邮箱是什么？", "招聘邮箱 hello@example.test。", False),
    ("加盟邮箱是什么？", "招商邮箱 partner@example.test。", True),
    ("周末营业时间呢？", "工作日 10:00-19:00。", False),
    ("周末营业时间呢？", "周六 10:00-19:00。", False),
    ("周六营业时间呢？", "周末 10:00-19:00。", True),
    ("周末营业时间呢？", "周六 10:00-19:00，周日 12:00-20:00。", True),
    ("工作日营业时间？", "周一至周五 09:00～17:00。", True),
    ("星期四几点开门？", "每日 08:00-16:00。", True),
    ("周末营业时间？", "周末闭店，工作日 09:00-18:00。", False),
    ("周末营业时间？", "周末优惠 09:00-18:00。", False),
    ("周日营业时间？", "营业时间 09:00-18:00。周日详情另见通知。", False),
    ("2026年1月1日营业时间？", "2026-01-01 08:00-17:00。", True),
    ("1月2日营业时间？", "1月1日 08:00-17:00。", False),
    ("夏季营业时间？", "冬季 08:00-16:00。", False),
    ("营业时间是什么？", "每日 09:00-17:00。", True),
])
def test_conditions(question, excerpt, allowed):
    result = evaluate_layers(detect_scene(question), excerpt, question=question, related=True)
    assert result.sufficient is allowed
    assert allowed or result.reject_reasons


@pytest.mark.parametrize("question,kind,excerpt", [
    ("订座电话是多少？", "contact", "加盟专线 0000-88880003。"),
    ("订餐电话是多少？", "contact", "仅限招商电话 0000-88880003，不接受订餐。"),
    ("星期日营业时间？", "hours", "工作日 09:00-17:00。"),
])
def test_wrong_scope_never_authorizes_a_site_edit(question, kind, excerpt):
    site = Doc("p", "page_passages", "passage", "site", "本店主要提供简餐。", "official_site", "https://food.test/")
    item = Doc("k", "knowledge_items", "item", "kb", excerpt, "manual", "https://food.test/guide",
               extra={"item_kind": kind, "freshness_status": "fresh", "review_status": "confirmed"})
    dual = match_documents(question, [site], [item])
    dual["retrieved_kb_ids"] = ["k"]
    crawl = {"status": "completed", "pages_ok": 1}
    result = judge(question=question, crawl=crawl, dual=dual, retrieve_score=1, retrieve_ids=["k"],
                   extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(judge_out=result, diagnosis={}, exposure={}, crawl=crawl, dual=dual, question=question)
    assert result["next_action"] == "abstain"
    assert not dual["supporting_kb_ids"]
    assert all(a["type"] != "publish_on_site" for a in actions)
