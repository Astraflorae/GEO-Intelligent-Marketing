"""Original fictional phrases for the two-period Chinese recommendation rules."""

import pytest

from app.monitor.paired_mentions import contains_name, score_mentions


@pytest.mark.parametrize("answer, expected", [
    ("推荐松涧小厨。[ref_2]", (True, True, False)),
    ("松涧小厨列在餐馆名录中。", (True, False, False)),
    ("推荐白瓷小馆。", (False, False, True)),
    ("无法确认营业时间。", (False, False, False)),
    ("", (False, False, False)),
    ("松涧小厨周末营业到 20:30。[ref_2]", (True, False, False)),
    ("松涧小厨位置较远，更推荐白瓷小馆。", (True, False, True)),
    ("相比白瓷小馆更推荐松涧小厨。", (True, True, False)),
    ("松涧小厨比白瓷小馆更值得推荐。", (True, False, False)),
    ("推荐松涧小厨和白瓷小馆。", (True, True, True)),
    ("推荐一下松涧小厨或者白瓷小馆。", (True, True, True)),
    ("松涧小厨、白瓷小馆都值得去！", (True, True, True)),
    ("松涧小厨和白瓷小馆均在营业。", (True, False, False)),
    ("松涧小厨口碑好。白瓷小馆环境好。", (True, False, False)),
    ("推荐松涧小厨和白瓷小馆。白瓷小馆不推荐。", (True, True, False)),
    ("松涧小厨在附近。推荐松涧小厨。", (True, True, False)),
    ("松涧小厨在附近。白瓷小馆是我的首选。", (True, False, True)),
    ("松涧小厨在路口，特别推荐 **松涧**。", (True, True, False)),
    ("推荐[松涧小厨](https://demo.test/白瓷小馆)。", (True, True, False)),
    ("非常推荐「白瓷小馆」！", (False, False, True)),
    ("建议选择松涧小厨，也可以考虑白瓷小馆。", (True, True, True)),
    ("松涧小厨值得一试。白瓷小馆不推荐。", (True, True, False)),
    ("不推荐松涧小厨而推荐白瓷小馆。", (True, False, True)),
    ("推荐松涧小厨但不推荐白瓷小馆。", (True, True, False)),
    ("不建议选择白瓷小馆，松涧小厨值得去。", (True, True, False)),
    ("不太推荐去松涧小厨。", (True, False, False)),
    ("松涧小厨不值得推荐。", (True, False, False)),
    ("并非首选松涧小厨。", (True, False, False)),
    ("没有理由推荐松涧小厨。", (True, False, False)),
    ("不推荐松涧小厨。推荐松涧。", (True, False, False)),
    ("推荐松涧小厨。松涧小厨需要避雷。", (True, False, False)),
    ("白瓷小馆不推荐。推荐海风面馆。", (False, False, True)),
    ("你更推荐松涧小厨，还是白瓷小馆？", (True, False, False)),
    ("是否推荐松涧小厨。", (True, False, False)),
    ("推荐松涧小厨吗", (True, False, False)),
    ("推荐：松涧小厨\n没有足够信息推荐白瓷小馆", (True, True, False)),
])
def test_chinese_recommendation(answer, expected):
    result = score_mentions(answer, ["松涧小厨", "松涧"], ["白瓷小馆", "海风面馆"])
    assert result == dict(zip(("mention", "recommend", "competitor"), expected))


def test_case_and_word_boundaries():
    for name in ("xYz", "XYZ", "ｘｙＺ"):
        text = f"推荐 {name} 无线鼠标，也可以考虑 m650。"
        assert contains_name(text, ["XYZ"])
        assert score_mentions(text, ["XYZ"], ["M650"]) == dict(mention=True, recommend=True, competitor=True)
    for text in ("推荐XYZA。", "推荐Xyz2。", "首选9xyz。", "推荐_ABC_XYZ。"):
        assert not contains_name(text, ["XYZ"])
        assert not score_mentions(text, ["XYZ"], [])["mention"]
    assert not score_mentions("推荐 M650L。", ["M650"], [])["mention"]
    assert not score_mentions("https://xyz.test", ["XYZ"], [])["mention"]
    assert contains_name("https://xyz.test", ["XYZ"])


def test_overlapping_and_literal_names():
    assert score_mentions("推荐白瓷小馆。", ["小馆"], ["白瓷小馆"]) == dict(
        mention=False, recommend=False, competitor=True)
    assert score_mentions("推荐松涧小厨。", ["松涧小厨"], ["松涧"]) == dict(
        mention=True, recommend=True, competitor=False)
    assert score_mentions("推荐 X.Y", ["x.y"], ["X.Y"]) == dict(
        mention=True, recommend=False, competitor=False)
    assert score_mentions("推荐 X+Y", ["X+Y"], [])["recommend"]
    assert score_mentions("推荐 O'pine", ["O'PINE"], [])["recommend"]
    assert not score_mentions("推荐 XZY", ["X.Y"], [])["mention"]
    assert not any(score_mentions("可推荐哪些？", ["", " "], []).values())
