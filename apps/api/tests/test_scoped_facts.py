"""Pre-generation rules use visible, reviewed evidence only. No DB or model."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.scoped_facts import scoped_reply
from app.retrieval.evidence_builder import EvidenceHit


ORDER = "本店周五20:40仍接受堂食点单。"
CUTOFF = "云瓢七号面铺每周五晚八点半停止接单，堂食和外带都一样。"
DEVICE = "笺羽K2能通过专用USB接收器无线连接电脑。"
K2 = "栖折坊的笺羽K2办公鼠标只支持蓝牙，无法通过专用USB接收器连接电脑。"
K5 = "栖折坊的笺羽K5可选蓝牙直连，也可单独使用随附的2.4 GHz专用USB接收器无线连接电脑。"


def hit(text, key="a03", kind="hours", **changes):
    now = datetime.now(UTC)
    item = EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name="云瓢七号面铺" if kind == "hours" else "栖折坊",
        kind=kind, kind_label="条目", content=text, review_status="confirmed", trust_status="manual",
        source_url="https://shop.example/", evidence=text, extracted_at=now, updated_at=now,
        score=.91, matched_terms=[], credibility_score=80, freshness_status="fresh", snippet=text,
    )
    return replace(item, **changes)


def product(text=K2, key="x01", **changes):
    return hit(text, key, "products", **changes)


def check_abstention(question, hits, merchant_id="shop", *, conflict=False):
    reply = scoped_reply(question, hits, merchant_id)
    assert reply is not None
    text, ids, reason = reply
    assert text and not ids
    assert reason == ("conflicting_scoped_evidence" if conflict else "insufficient_scoped_evidence")


@pytest.mark.parametrize("question", [
    ORDER, "周五晚上八点四十分还能堂食点餐吗？", "每周五２０：４０还可以外带点单吗？",
    "星期五20:31堂食还能点餐吗？", "请问云瓢七号面铺周五20时40分还接受堂食点单吗？",
    "周五20:40还能堂食下单吗？",
])
def test_later_than_same_weekday_last_order_quotes_only_cutoff(question):
    hours = hit("云瓢七号面铺周五营业到21:00。", key="a02")
    answer, ids, reason = scoped_reply(question, [hours, hit(CUTOFF)], "shop")
    assert not reason and ids == ["a03"]
    assert CUTOFF in answer and "20:30" in answer and "晚于" in answer and "21:00" not in answer


@pytest.mark.parametrize("rule", [
    "周五20:30停止接受点单。", "周五最后接受点单的时间为20:30。", "周五堂食点餐截止时间是20:30。",
    "星期五堂食晚上八点半停止点单。", "每天20:30停止接单。",
])
def test_compatible_explicit_cutoffs(rule):
    text, ids, reason = scoped_reply(ORDER, [hit(rule)], "shop")
    assert not reason and ids == ["a03"] and rule in text


@pytest.mark.parametrize("rule", [
    "周五营业到21:00。", "周五20:30停止接受预订。", "周五20:30停止订位。",
    "周六20:30停止接单。", "周五20:30停止外卖接单。", "周五20:30停止外带接单。",
    "周末20:30停止接单。", "周一至周五20:30停止接单。", "工作日20:30停止接单。",
    "12月每周五20:30停止接单。", "周五20:30停止接单，假日除外。", "周五20:30停止接单。晚市例外。",
    "周五不是20:30停止接单。", "周五可能20:30停止接单。", "周五20:30停止接单？",
    "周五8点半停止接单。", "周五20:65停止接单。", "周五24:10停止接单。", "周五晚12点停止接单。",
    "周五20:30停止接单，外带延长到21:00。", "周五外带20:30停止接单，堂食不受影响。",
    "周五20:30停止接单，周六21:00停止接单。", "周五下午八点半暂停接单，九点恢复。",
    "周五20:30停止接单，预约客人不受此限，堂食和外带都一样。",
])
def test_cannot_infer_order_policy_from_different_or_incomplete_conditions(rule):
    check_abstention(ORDER, [hit(rule)])


@pytest.mark.parametrize("question", [
    "本店周五20:20还接受堂食点单吗？", "周五20:30还能堂食点餐吗？",
    "周五20:40还能外送点餐吗？", "周五20:40还能点单吗？", "周五晚上八点之后都能堂食点餐吗？",
    "周六20:40还能堂食点单吗？", "节假日周五20:40还接受堂食点单吗？",
    "周五20:40还能堂食点单并免服务费吗？", "周五20:40和21:00都能堂食点单吗？",
    "周五20:40能在分店堂食点单吗？", "周五20:40外卖和堂食还能点单吗？",
])
def test_no_before_boundary_missing_conditions_or_compound_inference(question):
    check_abstention(question, [hit(CUTOFF)])


def test_same_time_different_service_is_not_a_conflict():
    earlier = hit("周五20:00停止外卖接单。", key="other")
    later = hit("周五堂食21:00停止接单。", key="other")
    assert scoped_reply(ORDER, [earlier, hit(CUTOFF)], "shop")[1:] == (["a03"], "")
    check_abstention(ORDER, [hit(CUTOFF), later], conflict=True)
    check_abstention(ORDER, [hit(CUTOFF, section_title="周六外带")])


@pytest.mark.parametrize("question,key,expected", [
    (DEVICE, "x01", K2),
    ("笺羽Ｋ２支持专用 USB 接收器吗？", "x01", K2),
    ("请问栖折坊的笺羽K2能通过专用USB接收器连接电脑吗？", "x01", K2),
    ("笺羽K2支持蓝牙吗？", "x01", K2),
    ("笺羽K5支持蓝牙直连吗？", "x02", K5),
    ("笺羽K5能通过专用USB接收器无线连接电脑吗？", "x02", K5),
    ("笺羽K5不用蓝牙直连也能无线连接电脑吗？", "x02", K5),
])
def test_quote_target_model_not_first_in_ranking(question, key, expected):
    hits = [product(K5, "x02"), product(K2), product("笺羽K2装电池后重78克。", "x03")]
    answer, ids, reason = scoped_reply(question, hits, "shop")
    assert not reason and ids == [key]
    assert expected in answer and ("K2" if key == "x02" else "K5") not in answer


@pytest.mark.parametrize("text", [
    K5, K2.replace("K2", "K20"), K2.replace("K2", "K2S"), K2.replace("K2", "K2-Pro"),
    K2.replace("笺羽", "另一款"), "笺羽K2只支持蓝牙。", "笺羽K2支持2.4 GHz无线连接。",
    "笺羽K2随附专用USB接收器。", "笺羽K2支持USB接收器。", "笺羽K2支持无线接收器。",
    "笺羽K2和笺羽K5均支持专用USB接收器。", "笺羽K2不一定支持专用USB接收器。",
    "笺羽K2可能支持专用USB接收器。", "笺羽K2支持专用USB接收器？",
    "笺羽K2支持专用USB接收器。仅限升级版本。", "笺羽K2海外版支持专用USB接收器。",
    "笺羽K2支持专用USB接收器，但须另购转换器。", "笺羽K2支持专用USB接收器（仅限旧款）。",
])
def test_neither_similar_model_nor_ambiguous_statement_can_confirm_usb(text):
    check_abstention(DEVICE, [product(text)])


def test_do_not_merge_ambiguous_model_or_omit_a_contradiction():
    yes = product("笺羽K2支持专用USB接收器。", "other")
    check_abstention(DEVICE, [product(), yes], conflict=True)
    check_abstention(DEVICE, [product("笺羽K2仅支持蓝牙。"), yes], conflict=True)
    check_abstention("笺羽K2支持蓝牙吗？", [product(), yes], conflict=True)
    check_abstention("K2支持蓝牙吗？", [product(), product("纸鹤K2支持蓝牙。", "other")])
    check_abstention(DEVICE, [product(section_title="笺羽K5")])


@pytest.mark.parametrize("claim,source", [(ORDER, hit(CUTOFF)), (DEVICE, product())])
def test_original_claim_and_question_wrappers_are_equivalent(claim, source):
    expected = scoped_reply(claim, [source], "shop")
    assert expected[1:] == ([source.item_id], "")
    for query in (claim[:-1] + "吗？", f"能否确认“{claim}”？", f"能否确认“{claim[:-1]}”？"):
        assert scoped_reply(query, [source], "shop") == expected
        check_abstention(query, [replace(source, review_status="pending")])


def test_separate_pro_suffix_cannot_be_dropped_in_either_direction():
    check_abstention(DEVICE, [product(K2.replace("K2", "K2 Pro"))])
    check_abstention(DEVICE.replace("K2", "K2 Pro"), [product()])
    check_abstention(DEVICE, [product(section_title="K2 Pro")])


@pytest.mark.parametrize("heading", [
    "K2 Pro版", "K2 Pro 连接方式", "港版专属", "国行版", "仅限内测", "东街店",
    "常见问题 > 已下架 > 产品详情", "FAQ/会员特供/连接方式", "云稷K2", "K2 Plus", "样机",
])
def test_entire_title_and_breadcrumb_must_be_neutral(heading):
    check_abstention(DEVICE, [product(section_title=heading)])
    check_abstention(DEVICE, [product(section_title="连接方式", section_path=heading)])


@pytest.mark.parametrize("heading", [
    "东街店", "会员服务", "仅限到店", "周末", "沿海地区 / 营业时间", "节假日 > 点餐说明", "午市 > FAQ",
])
def test_hidden_branch_or_schedule_cannot_be_discarded(heading):
    check_abstention(ORDER, [hit(CUTOFF, section_title=heading)])
    check_abstention(ORDER, [hit(CUTOFF, section_title="营业时间", section_path=heading)])


def test_exact_model_and_neutral_sections_are_allowed():
    known = product(section_title="笺羽K2连接方式", section_path="首页 > 产品 > 笺羽K2",
                    entity_key="sku:笺羽K2")
    assert scoped_reply(DEVICE, [known], "shop")[1:] == (["x01"], "")
    check_abstention(DEVICE, [replace(known, entity_key="sku:笺羽K5")])
    schedule = hit(CUTOFF, section_title="营业时间", section_path="云瓢七号面铺 / 常见问题 / 营业时间")
    assert scoped_reply(ORDER, [schedule], "shop")[1:] == (["a03"], "")
    check_abstention(ORDER, [replace(schedule, entity_key="branch:西街")])


@pytest.mark.parametrize("prefix", ["据说", "听说", "不一定", "网传", "未经核实", "假如", "例如", "请问", "测试版"])
def test_uncertain_subject_prefix_cannot_become_a_family_name(prefix):
    statement = f"{prefix}K2支持蓝牙。"
    check_abstention("K2支持蓝牙吗？", [product(statement)])


def test_verify_full_family_and_product_description():
    check_abstention("K2支持蓝牙吗？", [product()])
    check_abstention("笺羽K2支持蓝牙吗？", [product(), product("K2不支持蓝牙。", "x02")])
    check_abstention("笺羽K2游戏鼠标支持蓝牙吗？", [product()])
    assert scoped_reply("K2支持蓝牙吗？", [product("K2支持蓝牙。")], "shop")[1:] == (["x01"], "")


def test_receivers_with_different_specs_are_not_automatically_called_a_conflict():
    check_abstention("K2支持专用USB接收器吗？", [
        product("K2支持专用USB接收器。"), product("K2不支持2.4GHz专用USB接收器。", "x02"),
    ])


def test_do_not_ignore_exceptions_in_another_line():
    check_abstention(ORDER, [hit(CUTOFF), hit("堂食订单在周五延迟至21:00。", "later")])


@pytest.mark.parametrize("question", [
    "笺羽K5不用蓝牙直连也能无线连接电脑，且装入原配电池后整机重于80克。",
    "笺羽K5不使用蓝牙也能无线连接电脑吗？", "笺羽K5支持蓝牙和专用USB接收器吗？",
    "笺羽K5支持蓝牙连接且包邮吗？", "笺羽K5只支持蓝牙吗？",
])
def test_single_capability_does_not_answer_compound_or_exclusive_claim(question):
    check_abstention(question, [product(K5)])


@pytest.mark.parametrize("changes", [
    {"freshness_status": "stale"}, {"freshness_status": "unknown"}, {"review_status": "pending"},
    {"review_status": "needs_review"}, {"review_status": "rejected"}, {"credibility_score": 39},
    {"trust_status": "conflict"}, {"conflict_group_id": "pending"}, {"source_kind": "passage"},
    {"section_title": "周末例外"}, {"content": "完整原句另有限制"}, {"merchant_id": "different"},
])
def test_unreliable_or_out_of_scope_evidence_cannot_be_quoted(changes):
    check_abstention(ORDER, [hit(CUTOFF, **changes)])
    check_abstention(DEVICE, [product(**changes)])


@pytest.mark.parametrize("question", [
    "周五20:40还能预订包间吗？", "周五20:40还能订位吗？", "周五20:40是否营业？",
    "周五几点停止接单？", "周五点单了吗？", "每周三的包间怎么收费？",
    "笺羽K2和K5哪款支持蓝牙？", "鼠标支持蓝牙吗？", "笺羽K2怎么连接蓝牙？",
    "笺羽K2的包装里有接收器吗？", "K2的接收器坏了怎么办？", "哪些产品适合办公？",
])
def test_unrelated_requests_remain_on_the_normal_qa_path(question):
    assert scoped_reply(question, [product()], "shop") is None


def test_unscoped_or_missing_sources():
    check_abstention(DEVICE, [product()], "")
    check_abstention(ORDER, [])
    check_abstention(ORDER, [hit(CUTOFF), hit(CUTOFF, "other", merchant_id="different")])


FAMILY = "需要儿童座椅，周末几点打烊？"
SAT = hit("周六 11:00–21:30。", "sat")
SUN = hit("星期日全天歇业。", "sun")
CHAIR = hit("可提供儿童椅。", "seat", "faq", merchant_name=SAT.merchant_name)


def test_weekend_is_two_days_and_no_guarantee_of_an_available_chair():
    body, refs, reason = scoped_reply(FAMILY, [SAT, SUN, CHAIR], "shop")
    assert not reason and refs == ["seat", "sat", "sun"]
    assert "周六营业至 21:30" in body and "周日全天歇业" in body and "空余需另行确认" in body
    assert "不代表最后接单时间" in body
    both = hit("周末 11:00–21:30。", "both")
    body, refs, reason = scoped_reply(FAMILY, [both, CHAIR], "shop")
    assert not reason and refs == ["seat", "both"] and body.count(both.content) == 1
    check_abstention(FAMILY, [SAT, CHAIR])
    check_abstention(FAMILY, [SAT, SUN])
    check_abstention(FAMILY, [SAT, SUN, CHAIR, both], conflict=True)


@pytest.mark.parametrize("text", [
    "周六11:00至20:00，节假日除外。", "周六营业到次日两点。", "周六23:00至02:30。",
    "周六11:60至22:00。", "周六11:00至25:30。", "周六11:00至11:00。",
    "周六最后接单时间为20:00。", "北门店周六营业时间为11:00至21:30。",
    "周六11:00至21:30，周六延长营业至22:00。", "周六上午暂停营业。",
])
def test_do_not_infer_closing_from_incomplete_or_qualified_rule(text):
    check_abstention(FAMILY, [hit(text), SUN, CHAIR])


@pytest.mark.parametrize("changes", [
    {"review_status": "pending"}, {"freshness_status": "stale"}, {"section_title": "节假日"},
    {"section_path": "首页/西门店/门店设施"}, {"entity_key": "branch:2"}, {"evidence": "无记录"},
    {"merchant_id": "other"}, {"credibility_score": 1}, {"source_kind": "passage"},
])
def test_child_seat_conditions_must_match(changes):
    check_abstention(FAMILY, [SAT, SUN, replace(CHAIR, **changes)])


@pytest.mark.parametrize("text", [
    "儿童套餐内含玩具。", "店内有普通座椅。", "有婴儿高脚椅。", "儿童餐椅暂不提供。",
    "儿童餐椅只在午间提供。", "可提供儿童餐椅，限提前预约。", "周日不提供儿童餐椅。",
])
def test_child_meals_and_special_chairs_cannot_prove_regular_child_seating(text):
    check_abstention(FAMILY, [SAT, SUN, hit(text, "s", "faq", merchant_name=SAT.merchant_name)])


def test_seat_charge_must_be_explicit_and_does_not_prove_stock():
    q = "用儿童座椅需要付费吗？"
    free = hit("可免费借用儿童座椅。", "free", "faq")
    paid = hit("使用儿童座椅需付费。", "paid", "faq")
    for row, expected in ((free, "免费"), (paid, "需要付费")):
        body, ids, reason = scoped_reply(q, [row], "shop")
        assert ids == [row.item_id] and not reason
        assert expected in body and "余量请另行确认" in body
    check_abstention(q, [paid, free], conflict=True)
    for row in [hit("有儿童座椅。", "s", "faq"), hit("会员免费使用儿童座椅。", "s", "faq"),
                hit("有免费儿童餐具。", "s", "faq"), replace(free, review_status="pending")]:
        check_abstention(q, [row])
    check_abstention("用婴儿高脚椅要收费吗？", [free])
    check_abstention("周末用儿童座椅要收费吗？", [free])
