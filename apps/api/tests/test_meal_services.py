"""Isolated item-level checks, with no database, network or language model."""
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.meal_services import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit


NAME = "月篓九角小食堂"
MEAL = "本店的双人套餐包含饮料。"
ROOM = "本店可以打电话预订包间。"
NO_DRINK = NAME + "的双人套餐不含饮料。"
CALL = NAME + "的包间只接受电话预订。"


def fact(text, kind="faq", key="item", **changes):
    now = datetime.now(UTC)
    hit = EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name=NAME,
        kind=kind, kind_label="资料", content=text, review_status="confirmed", trust_status="manual",
        source_url="https://shop.example/", evidence=text, extracted_at=now, updated_at=now,
        score=.91, matched_terms=[], credibility_score=80, freshness_status="fresh", snippet=text,
    )
    return replace(hit, **changes)


def abstain(q, items, *, conflict=False):
    answer, ids, reason = reply(q, NAME, items)
    assert answer and not ids
    assert reason == ("conflicting_scoped_evidence" if conflict else "insufficient_scoped_evidence")


@pytest.mark.parametrize("q,source,kind,explanation", [
    (MEAL, NO_DRINK, "products", "2人套餐不含饮料"),
    ("两人套餐含饮品吗？", "本店的２人套餐包含饮料。", "faq", "2人套餐包含饮料"),
    ("这家店的单人套餐有没有饮料？", "一人套餐内不包含饮品。", "products", "1人套餐不含饮料"),
    (NAME + "的四人套餐是否包含饮料？", "4人套餐包括饮料。", "products", "4人套餐包含饮料"),
    ("三人套餐是不是不含饮料？", "3人套餐里有饮品。", "faq", "3人套餐包含饮料"),
    (ROOM, CALL, "contact", "仅接受电话预订"),
    ("包厢可不可以电话预约？", "这家店的包间不支持电话预订。", "faq", "不接受电话预订"),
    ("能否通过微信预约包间？", "包厢支持微信预约。", "contact", "可通过微信预订"),
    ("包间可以现场预定吗？", "可以到店预订包间。", "contact", "可到店预订"),
    ("可以打电话订包厢吗？", "不允许电话订包间。", "contact", "不接受电话预订"),
    ("双人套餐不包括饮品吗？", "二人套餐不包括饮料。", "products", "2人套餐不含饮料"),
    ("如何预订包间？", "本店仅允许打电话预定包间。", "contact", "仅接受电话预订"),
    ("包间预订方式有哪些？", "包厢支持电话预约。", "faq", "一种可用方式"),
])
def test_explicit_policy_with_unchanged_quote(q, source, kind, explanation):
    assert request(q) and related(source, q)
    text, ids, reason = reply(q, NAME, [fact("每周二店休。", "hours", "x"), fact(source, kind)])
    assert source in text and explanation in text and ids == ["item"] and not reason


@pytest.mark.parametrize("q", [
    "本店的南瓜面可以提前一天预订。", "本店的儿童餐椅必须提前预约。", "每周三的包间怎么收费？",
    "周五20:40还能预订包间吗？", "还有包间吗？", "怎么预订早餐？", "套餐价格是多少？", "饮料免费吗？",
])
def test_unrelated_topics_stay_out_of_scope(q):
    assert not request(q)


@pytest.mark.parametrize("q,source", [
    (MEAL, "单人套餐包含饮料。"), (MEAL, "晚市双人套餐包含饮品。"),
    (MEAL, "双人套餐不含酒精饮料。"), (MEAL, "双人套餐包含饮料，节日除外。"),
    (MEAL, "据说双人套餐包含饮料。"), (MEAL, "双人套餐含饮料吗？"),
    (MEAL, "双人套餐含饮品券。"), (MEAL, "双人套餐的饮料要另付费。"),
    (ROOM, "电话可咨询包间。"), (ROOM, "包间支持微信预约。"),
    (ROOM, "本店包间周末只接受电话预订。"), (ROOM, "电话预订包间须交订金。"),
    (ROOM, "包间可能仅接受电话预订。"), (ROOM, "不接受电话取消预订包间。"),
    (ROOM, "包间只接受电话预订？"), (ROOM, "邻店的包间只接受电话预订。"),
    ("三人套餐含饮料吗？", NO_DRINK), ("双人套餐免费续饮料吗？", NO_DRINK),
    ("双人套餐饮料？", NO_DRINK),
    ("儿童双人套餐含饮料吗？", NO_DRINK), ("双人套餐包含饮料和主食吗？", NO_DRINK),
    ("周日可以打电话预订包间吗？", CALL), ("包间预订电话是多少？", CALL),
    ("包间可以打电话预约并免订金吗？", CALL), ("包间必须电话预订吗？", "包间可电话预订。"),
])
def test_other_sizes_availability_qualifications_and_other_claims(q, source):
    abstain(q, [fact(source)])


@pytest.mark.parametrize("q,original,exception", [
    (ROOM, CALL, "节假日暂停预订。"), (ROOM, CALL, "包厢只在周二开放。"),
    (MEAL, NO_DRINK, "本周套餐调整。"), (MEAL, NO_DRINK, "晚市饮品免费。"),
])
def test_possible_exceptions_veto_the_quote(q, original, exception):
    assert related(exception, q)
    abstain(q, [fact(original), fact(exception, key="extra")])


@pytest.mark.parametrize("q,first,second", [
    (MEAL, NO_DRINK, "2人套餐包含饮料。"),
    (ROOM, CALL, "包间可微信预订。"),
    (ROOM, "包间支持电话预约。", "包间不接受电话预定。"),
])
def test_conflicts_in_either_order(q, first, second):
    rows = [fact(first), fact(second, key="other")]
    abstain(q, rows, conflict=True)
    abstain(q, rows[::-1], conflict=True)


def test_separate_sizes_and_channels_do_not_change_scope():
    answer, ids, reason = reply(MEAL, NAME, [fact("四人套餐包括饮料。", key="other"), fact(NO_DRINK)])
    assert NO_DRINK in answer and ids == ["item"] and not reason
    answer, ids, reason = reply(ROOM, NAME, [fact("包间支持微信预订。", key="other"), fact("包间可电话预订。")])
    assert "可通过电话" in answer and ids == ["item"] and not reason


@pytest.mark.parametrize("changes", [
    {"source_kind": "passage"}, {"review_status": "pending"}, {"trust_status": "conflict"},
    {"conflict_group_id": "c"}, {"freshness_status": "stale"}, {"credibility_score": 0},
    {"merchant_name": "其他店"}, {"section_title": "节假日"}, {"section_path": "西街店/常见问题"},
    {"entity_key": "branch:west"}, {"evidence": "缺失限定"}, {"snippet": "截断"},
])
def test_only_eligible_unchanged_facts_can_be_quoted(changes):
    for q, text in ((MEAL, NO_DRINK), (ROOM, CALL)):
        abstain(q, [fact(text, **changes)])
        abstain(q, [fact(text, "hours")])
        abstain(q, [])


def test_booking_channel_and_cutoff_must_share_period_and_source():
    q = "午餐包厢怎么预约，最迟几点前联系？"
    text = "午餐包厢只接受微信预约，最迟须在用餐前一天18:30前联系前台。"
    body, refs, reason = reply(q, NAME, [fact(text)])
    assert request(q) and refs == ["item"] and not reason and text in body and "空位" in body
    for rule in [text.replace("午餐", "晚餐"), text.replace("18:30", "29:69"),
                 text.split("，")[0], text + "节假日除外。"]:
        assert reply(q, NAME, [fact(rule)])[2]
    assert reply(q, NAME, [fact(text), fact("包厢周末另行预约。", key="extra")])[2]


def test_dining_room_paraphrase_without_hotel_or_calendar_inference():
    q = "中午吃饭要个单间，怎么预订，最迟什么时候联系你们？"
    t = "午餐包间仅接受电话预订，最晚请在当天上午十点前联系门店。"
    assert request(q) and related(t, q)
    body, ids, reason = reply(q, NAME, [fact(t)])
    assert not reason and ids == ["item"] and t in body
    assert not request("住酒店怎么订个单间？")
    assert reply("节假日" + q, NAME, [fact(t)])[2]
    assert reply(q, NAME, [fact(t.replace("午餐", "晚餐"))])[2]


@pytest.mark.parametrize("q", ["能单点酸梅汤吗？", "酸梅汤可以单独买吗？", "酸梅汤单卖吗？"])
def test_independent_sale_needs_a_separate_policy(q):
    included = fact("套餐每份38元，含酸梅汤。")
    abstain(q, [included])
    yes = fact("酸梅汤可以单点。", key="a")
    no = fact("酸梅汤不可单独购买。", key="b")
    assert request(q) and related(yes.content, q)
    for hit in (yes, no):
        answer, refs, reason = reply(q, NAME, [included, hit])
        assert refs == [hit.item_id] and not reason and hit.content in answer and "38" not in answer
    abstain(q, [yes, no], conflict=True)
    abstain(q, [yes, fact("周末不能单点酸梅汤。")])
    abstain(q, [replace(yes, review_status="pending")])
    abstain(q, [fact("酸梅汁可以单点。")])
