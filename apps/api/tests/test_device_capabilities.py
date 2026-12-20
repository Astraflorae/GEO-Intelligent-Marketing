"""Boundary checks for the single-model device rules, without a model or DB."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest

from app.qa.device_capabilities import related, reply, request
from app.retrieval.evidence_builder import EvidenceHit

MEMORY = "墨籽N3能同时保留三台设备的蓝牙配对记录。"
TWO = "雾箔社的墨籽N3最多能记住两台蓝牙设备，配对第三台前必须删除一条旧记录。"
WIRED = "云稷V2仅靠随附充电线就能作为有线鼠标操作电脑。"
POWER_ONLY = "榛格铺的云稷V2随附充电线只能供电，无法向电脑传输鼠标操作信号。"


def item(text, key="fact", **changes):
    now = datetime.now(UTC)
    hit = EvidenceHit(
        rank=1, item_id=key, merchant_id="shop", merchant_name="榛格铺" if "云稷" in text else "雾箔社",
        kind="faq", kind_label="常见问题", content=text, review_status="confirmed", trust_status="manual",
        source_url="https://shop.example/", evidence=text, extracted_at=now, updated_at=now,
        score=.91, matched_terms=[], credibility_score=80, freshness_status="fresh", snippet=text,
    )
    return replace(hit, **changes)


@pytest.mark.parametrize("question,code,fact,expected", [
    (MEMORY, "n3", TWO, "3 台超过上限"),
    ("墨籽N3最多能记住几台蓝牙设备？", "n3", TWO, "上限为 2 台"),
    ("羽叶Ａ８能同时保留4台设备的蓝牙配对记录吗？", "a8",
     "羽叶A8最多可以保存四台设备的蓝牙配对记录。", "4 台未超过上限"),
    ("B73可以记住两台蓝牙设备吗？", "b73", "B73最多能记住12台蓝牙设备。", "2 台未超过上限"),
    ("B73最多能同时连接几台蓝牙设备？", "b73", "B73最多能同时连接一台蓝牙设备。", "上限为 1 台"),
    (WIRED, "v2", POWER_ONLY, "不能仅靠这根线"),
    ("云稷V2随附充电线能否向电脑传输鼠标操作信号？", "v2", POWER_ONLY, "不能传输鼠标操作信号"),
    ("云稷V2的随附充电线能供电吗？", "v2", POWER_ONLY, "可以供电"),
    ("Z12随附充电线能供电吗？", "z12", "Z12随附充电线无法供电。", "不能供电"),
    ("竹影G6只靠原配充电线可以作为有线鼠标使用吗？", "g6",
     "竹影G6只靠原配充电线就能作为有线鼠标使用。", "可以仅靠这根线"),
    ("竹影G6原配充电线可以传输鼠标操作信号吗？", "g6",
     "竹影G6原配充电线可向电脑传输鼠标操作信号。", "可以传输鼠标操作信号"),
])
def test_quote_only_the_matching_capability(question, code, fact, expected):
    hit = item(fact, kind="products")
    assert request(question) and related(fact, code, question)
    other = item(fact.replace(code.upper(), code.upper() + "0"), "other")
    assert not related(other.content, code, question)
    answer, ids, reason = reply(question, code, hit.merchant_name, [other, hit])
    assert not reason and ids == ["fact"]
    assert fact in answer and expected in answer and other.content not in answer


@pytest.mark.parametrize("question,code,fact", [
    (MEMORY, "n3", "墨籽N3可记住两台蓝牙设备。"),
    (MEMORY, "n3", "墨籽N3最多能同时连接三台蓝牙设备。"),
    (MEMORY, "n3", TWO.replace("第三台", "第四台")),
    (MEMORY, "n3", TWO.replace("最多", "可能最多")),
    (MEMORY, "n3", TWO.replace("N3", "N3-Pro")),
    (MEMORY, "n3", TWO.replace("墨籽", "另款")),
    (MEMORY, "n3", TWO.replace("两台", "零台")),
    ("墨籽N3能同时连接两台蓝牙设备吗？", "n3", TWO),
    ("墨籽N3能记住两台蓝牙设备且左右键都静音吗？", "n3", TWO),
    (WIRED, "v2", "云稷V2随附充电线可以供电。"),
    (WIRED, "v2", "云稷V2随附充电线可以传输数据。"),
    (WIRED, "v2", "云稷V2随附充电线可以传输鼠标操作信号。"),
    ("云稷V2随附充电线能否传输鼠标操作信号？", "v2", "云稷V2仅靠随附充电线无法作为有线鼠标操作电脑。"),
    (WIRED, "v2", "云稷V2另购充电线可以传输鼠标操作信号。"),
    (WIRED, "v2", POWER_ONLY.replace("无法", "可以")),
    (WIRED, "v2", POWER_ONLY.replace("V2", "V2和V3")),
    (WIRED, "v2", POWER_ONLY + "仅限旧款。"),
    ("云稷V2随附充电线能供电吗？", "v2", "云稷V2随附充电线可以传输鼠标操作信号。"),
    ("云稷V2仅靠随附充电线就能作为有线鼠标操作手机吗？", "v2", POWER_ONLY),
])
def test_related_claim_is_not_enough(question, code, fact):
    assert request(question)
    hit = item(fact)
    assert reply(question, code, hit.merchant_name, [hit])[1:] == ([], "insufficient_scoped_evidence")


@pytest.mark.parametrize("question,code,fact,opposite", [
    (MEMORY, "n3", TWO, "墨籽N3最多能记住三台蓝牙设备。"),
    (WIRED, "v2", POWER_ONLY, "云稷V2随附充电线能传输鼠标操作信号。"),
])
def test_counterevidence_and_hidden_exceptions_block_quote(question, code, fact, opposite):
    hit, other = item(fact), item(opposite, "other")
    assert related(opposite, code, question)
    for hits in ([hit, other], [other, hit]):
        assert reply(question, code, hit.merchant_name, hits)[1:] == ([], "conflicting_scoped_evidence")
    for changes in (dict(review_status="pending"), dict(freshness_status="stale"), dict(credibility_score=1),
                    dict(source_kind="passage"), dict(snippet=fact[:8]), dict(evidence=fact + "仅适用于样机。"),
                    dict(section_path="产品 > 海外版"), dict(entity_key="sku:other"), dict(conflict_group_id="c")):
        hidden = replace(other, **changes)
        assert reply(question, code, hit.merchant_name, [hit, hidden])[1:] == ([], "insufficient_scoped_evidence")


def test_other_bluetooth_questions_remain_with_connection_rules():
    assert not request("墨籽N3支持蓝牙直连吗？")
    assert not request("云稷V2可通过专用USB接收器连接电脑吗？")
