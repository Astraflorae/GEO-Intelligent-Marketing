"""An exact merchant title cannot transfer a reservation schedule to another subject."""
import pytest

from app.degeo.preview import PreviewIn, preview


MERCHANT = "松照砂锅"
QUESTION = "每天几点到几点能打电话订座？"
GAP = "订位请拨0000-9175386。"
LINE = "堂食订座专线0000-9175386。"
HOURS = "堂食订座专线0000-9175386，每天08:20至19:10接听。"
STAFF = "该电话每天08:20至19:10由前台接听。"


def compare(page, knowledge, question=QUESTION):
    form = PreviewIn(merchant_id="878492e3-2c99-40ab-9146-a17cb6be884a", question=question,
                     page=page, knowledge=knowledge)
    return preview(form, MERCHANT)


def assert_unresolved(result, layer):
    assert not result["proposes_change"]
    assert result["verdict"] != "covered"
    assert not result[layer]["sufficient"]


@pytest.mark.parametrize("title", [MERCHANT, MERCHANT + "的", MERCHANT + "：", "每日" + MERCHANT])
def test_registered_merchant_can_be_omitted_from_question(title):
    detail = title + (HOURS.replace("每天", "") if title.startswith("每日") else HOURS)
    review = compare(GAP, detail)
    assert review["knowledge"]["sufficient"] and review["proposes_change"]
    assert all(c["ok"] for c in review["knowledge"]["checks"])
    covered = compare(MERCHANT + LINE + STAFF, detail)
    assert covered["verdict"] == "covered" and not covered["proposes_change"]
    conflict = compare(MERCHANT + LINE + STAFF.replace("19:10", "20:00"), detail)
    assert conflict["conflict"] and not conflict["proposes_change"]


@pytest.mark.parametrize("query", ["想问新松照砂锅", "松照砂锅对面的店", "给青栖饭堂", "松照砂锅东区分店"])
def test_matching_knowledge_cannot_mask_other_target_in_question(query):
    check = compare(GAP, MERCHANT + HOURS, query + QUESTION)
    assert_unresolved(check, "knowledge")


def test_regular_assignment_is_a_real_gap_control():
    result = compare(GAP, HOURS)
    assert result["proposes_change"] and result["knowledge"]["sufficient"]
    assert compare(LINE + STAFF, HOURS)["verdict"] == "covered"
    matched = compare(MERCHANT + LINE + STAFF, HOURS, MERCHANT + QUESTION)
    assert matched["verdict"] == "covered" and matched["site"]["sufficient"]
    earlier = compare(MERCHANT + LINE + STAFF.replace("19:10", "17:40"), HOURS, MERCHANT + QUESTION)
    assert earlier["conflict"] and not earlier["proposes_change"]


@pytest.mark.parametrize("prefix", ["松照", "砂锅", "青栖饭堂", "松照砂锅东院", "松照砂锅隔壁的青栖饭堂",
                                  "松照砂锅海角分店", "松照砂锅会员专享", "松照砂锅原为"])
def test_subject_must_not_be_a_fragment_neighbor_or_branch(prefix):
    question = MERCHANT + QUESTION
    assert_unresolved(compare(GAP, prefix + HOURS, question), "knowledge")
    assert_unresolved(compare(prefix + GAP, HOURS, question), "site")
    assert_unresolved(compare(prefix + LINE + STAFF, HOURS, question), "site")


def test_mention_in_a_question_does_not_confirm_a_neighboring_merchant():
    question = "松照砂锅旁的青栖饭堂" + QUESTION
    assert_unresolved(compare(GAP, "青栖饭堂" + HOURS, question), "knowledge")
    assert_unresolved(compare("青栖饭堂" + LINE + STAFF, HOURS, question), "site")


@pytest.mark.parametrize("detail", [
    "该电话已停用。", "该号码目前不接受订座。", "暂不接听这条专线。", "节假日暂停接听。",
    "该号码每天08:20至19:10接听外送电话。", "该号码每天08:20至19:10接听，仅限会员。",
    "另一条订座专线每天08:20至19:10由前台接听。", "青栖饭堂的前台每天08:20至19:10接听该电话。",
    "该电话每天08:20至19:10由前台接听。实际接听时间另行通知。",
    "该号码的原接听时间是每天08:20至19:10。", "该电话每周三08:20至19:10接听。",
    "每天08:20至19:10前台值班。", "前台排班时间每天08:20至19:10。",
    "营业安排见下页。" + STAFF, "接线员中午休息。" + STAFF, "该电话每天08:20至19:10接听吗？",
    "送餐请拨0000-9175386。" + STAFF, "另一条订位专线0000-9175387。" + STAFF,
    "接听电话需拨分机207。" + STAFF, "该电话每天08:20至19:10由前台接听，周四改为下午。",
])
@pytest.mark.parametrize("owner", ["", MERCHANT])
def test_conflicting_or_uncertain_follow_up_is_not_evidence_or_permission(owner, detail):
    excerpt = owner + LINE + detail
    assert_unresolved(compare(excerpt, HOURS), "site")
    assert_unresolved(compare(GAP, excerpt), "knowledge")


@pytest.mark.parametrize("question, schedule", [
    ("松照砂锅周四打电话订桌，几点到几点有人接？", STAFF.replace("每天", "周三")),
    ("松照砂锅每天几点打电话订晚餐？", STAFF),
    ("松照砂锅每天打电话订桌，上午和下午分别几点能打？", STAFF),
    ("松照砂锅节假日几点到几点接订座电话？", STAFF),
    ("松照砂锅订位电话几点有人接，还得提前几天预约？", STAFF),
])
def test_name_match_cannot_supply_missing_conditions(question, schedule):
    limited = MERCHANT + LINE + schedule
    assert_unresolved(compare(GAP, limited, question), "knowledge")
    assert_unresolved(compare(limited, HOURS, question), "site")


@pytest.mark.parametrize("shifts", [
    "每天08:20至11:00、10:30至19:10", "每天08:20至11:00、13:10至13:05",
    "每天08:20至11:00、13:10至25:00", "每天08:20至11:00，周三13:10至19:10",
    "每天08:20至11:00", "每天08:20至19:10",
])
def test_two_shifts_must_be_complete_and_for_the_same_scope(shifts):
    question = MERCHANT + "每天订座电话有哪两个时段有人接听？"
    broken = MERCHANT + LINE + f"该电话{shifts}由前台接听。"
    good = "堂食订座专线0000-9175386，每天08:20至11:00、13:10至19:10接听。"
    assert compare(GAP, good, question)["proposes_change"]
    assert_unresolved(compare(GAP, broken, question), "knowledge")
    assert_unresolved(compare(broken, good, question), "site")
