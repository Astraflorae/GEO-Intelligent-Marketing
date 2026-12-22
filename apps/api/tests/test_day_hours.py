"""One weekday per question. Do not infer hours from a different service or day."""

import pytest

from app.degeo.day_hours import conflict, may_answer, requested, values

FULL = "礼拜四从几点营业到几点？"
OPEN = "周四几点开门？"
CLOSE = "星期四晚上几点打烊？"


@pytest.mark.parametrize("question", [
    "营业时间是几点？", "周六和周日几点关门？", "工作日营业时间？", "每周三订座时间是什么？",
    "星期一外卖营业到几点？", "周末营业时间？", "周六晚上关门前几点停止接单？",
    "周四有儿童餐椅，几点打烊？", "周三几点开门，地址在哪里？", "星期三午餐供应时间呢？",
])
def test_single_weekday_only(question):
    assert not requested(question)
    assert not values(question, "每天10:00-18:00。")


@pytest.mark.parametrize("statement", [
    "星期四10:15–20:30。", "礼拜四，上午十点一刻开门，晚上八点半关门。",
    "周四营业时间为１０：１５～２０：３０。", "每天从上午十时十五分到晚上八时三十分。",
    "每周四上午10点15分开始营业，晚上8点半打烊。", "周一至周五 10:15-20:30。",
    "周六和周日11:00-19:00，星期四10:15至20:30。", "周四和周日 10:15-20:30。",
    "工作日 10:15-20:30，周末 08:00-15:00。", "周四上午十点十五分开店、晚八点半闭店。",
    "周四的营业时间是从上午十点十五分开始到晚上八点半结束。",
])
def test_same_interval_in_spoken_and_digital_notation(statement):
    for question, expected in [(FULL, "10:15-20:30"), (OPEN, "10:15"), (CLOSE, "20:30")]:
        assert requested(question)
        assert values(question, statement) == {expected}
        assert not conflict(question, [statement, "每周四营业时间10:15至20:30", "周日全天休息"])


@pytest.mark.parametrize("statement", [
    "周末09:00-17:00", "周二、周三09:00-17:00", "周四休息，周五09:00-17:00。",
    "周四不能保证营业时间为09:00-17:00。", "周四据说上午九点营业，晚上七点闭店。",
    "周四营业时间另行通知，外卖10:15-20:30。", "配送时间周四10:15-20:30。",
    "周四营业时间另行通知，游乐场10:15-20:30。", "优惠活动每周四09:00-18:00。",
    "周四预约时间09:00-18:00。", "冬季周四营业时间09:00-18:00。", "周四营业时间09:61-20:00。",
    "本店09:00-17:00。周四详情见公告。", "周四营业09:00-17:00吗？", "周四不营业09:00-22:00。",
    "周四九点开门，八点关门。", "周四上午九点开门。每周四晚上八点关门。", "周四上午九点开门，周五下午三点关门。",
    "周四营业时间9:00-9:00", "周四营业时间9:00-24:30", "周四18:00至次日02:00。", "周四12:00到08:30。",
    "配送时间为周一10:00-18:00，周四13:00-17:00。", "周一10:00-18:00，派送时间周四13:00-17:00。",
])
def test_no_scope_or_time_assembly(statement):
    assert not values(FULL, statement)


def test_consistent_partial_facts_do_not_prove_an_interval():
    assert values(OPEN, "每周四上午九点开门。") == {"09:00"}
    assert values(CLOSE, "周四营业到18:00。") == {"18:00"}
    assert not values(CLOSE, "星期四上午十点开门。")
    assert not values(OPEN, "周四晚上九点关门。")
    assert not values(CLOSE, "周四9点打烊。")
    assert not values("周四几点开始营业，几点结束？", "周四上午九点开门。")
    assert not values(FULL, "每周四上午九点开门。周四18:00闭店。")
    assert conflict(FULL, ["周四09:00-18:00", "周四晚上七点钟关门。"])
    assert not conflict(OPEN, ["周四09:00-18:00", "周四晚上七点关门。"])


def test_branch_date_and_exception():
    question = "请问松柏路店星期四营业时间？"
    actual = "周四，松柏路店上午十点开门，晚上七点打烊。"
    assert values(question, actual) == {"10:00-19:00"}
    assert not values(question, "槐花街店周四10:00-19:00。")
    assert not values(question, "周四10:00-19:00。")
    assert not conflict(question, [actual, "松柏路店周五店休。", "槐花街店周四店休。"])
    assert conflict(question, [actual, "松柏路店周四店休。"])


def test_incompatible_schedules_or_explicit_closure_block_support():
    base = "每天24小时营业。"
    assert values(FULL, base) == {"00:00-24:00"}
    assert values(FULL, base + "周四11:00-17:00。") == {"00:00-24:00", "11:00-17:00"}
    assert conflict(FULL, [base, "星期四11:00-17:00。"])
    for closed in ("周四不营业。", "礼拜四全天休息。", "周四暂停营业。", "周四公休。"):
        assert not values(FULL, base + closed)
        assert conflict(FULL, [base, closed])
        assert not conflict(FULL, [closed])


@pytest.mark.parametrize("statement", [
    "周四营业时间待定。", "每周四休息。", "工作日临时提前关门。", "礼拜四八点开门，九点打烊。",
    "周五10:00-17:00，周四的营业时间另行通知。", "营业时段调整为上午十点至晚上九点。",
])
def test_plausible_evidence_only_vetoes_a_site_change(statement):
    assert may_answer(FULL, statement)
    assert not values(FULL, statement)


@pytest.mark.parametrize("statement", [
    "周五10:00-17:00。", "周四配送时间10:00-17:00。", "周日晚上九点打烊。", "周四优惠11:00-15:00。",
    "周四外卖营业时间待定。", "周四面条每碗十元。", "松林店周四上午九点开门，晚上七点关门。",
])
def test_other_scope_does_not_veto_a_site_change(statement):
    assert not may_answer("松柏路店周四营业时间？", statement)


@pytest.mark.parametrize("question", [
    "知鹭食堂周五最早几点能进去用餐，开到几点？",
    "礼拜五想去知鹭食堂，最早能几点进店、晚上几点打烊？",
    "知鹭食堂每周五最早什么时候可以进门，营业到几点？",
])
def test_earliest_entry_and_closing_require_both_clocks(question):
    oral = "星期五，知鹭食堂早晨七点三刻开门，下午五点一刻闭店。"
    numeric = "知鹭食堂周五营业时间07:45-17:15。"
    assert requested(question)
    assert values(question, oral) == values(question, numeric) == {"07:45-17:15"}
    assert not conflict(question, [oral, numeric])
    assert conflict(question, [oral, "周五08:00开门。"])
    assert conflict(question, [oral, "周五下午六点关门。"])
    for partial in ("周五上午七点四十五分开门。", "周五17:15打烊。"):
        assert may_answer(question, partial)
        assert not values(question, partial)
    assert not values(question, oral.replace("知鹭", "雁桥"))
    assert not values(question, oral.replace("开门", "开始送餐"))
    assert not values(question, oral.replace("星期五", "星期六"))


def test_last_admission_is_not_closing():
    statement = "周二营业时间为09:00至21:00。"
    assert values("周二最早几点可以进去？", statement) == {"09:00"}
    assert not values("周二最晚几点可以进店，几点关门？", statement)


@pytest.mark.parametrize("history", [
    "本店于1998年开张。", "云桥餐厅从2009年开始营业。", "岭北面坊2018年1月6日正式开业。",
])
def test_founding_year_alone_is_not_a_weekly_schedule(history):
    assert not values(FULL, history)
    assert not may_answer(FULL, history)
    assert may_answer(FULL, history + "周四营业时段暂时调整。")
    assert may_answer(FULL, "本店周四上午九点开始营业。")
