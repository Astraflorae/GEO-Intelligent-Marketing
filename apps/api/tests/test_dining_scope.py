"""A match is a relevant lead. Ambiguity must not become a negative fact."""
import pytest

from app.retrieval.dining_scope import dining_match


@pytest.mark.parametrize("question", [
    "这家门店的地址？",
    "实体店具体位置在哪儿？",
    "附近有店吗？",
    "有哪些门店？",
    "金树林饭店地址在哪儿？",
    "想比较东街店和西街店的地址。",
    "东街店、北街店地址？",
    "总店和东街店怎么走？",
    "东街店地址和订座电话是多少？",
    "东街店地址的说法有冲突吗？",
    "南街店在哪里停车？",
    "东北店哪天营业？",
    "双人套餐和三人套餐各多少钱？",
    "双人套餐价格和会员价差多少元？",
    "双人套餐多少钱，包含饮料吗？",
    "双人套餐多少钱，几点打烊？",
    "双人套餐两套多少钱？",
    "2-4人套餐多少钱？",
    "团购套餐多少钱？",
    "四人套餐包括哪些菜？",
    "Q-51 无线鼠标的价格是多少元？",
])
def test_leave_unsupported_queries_to_the_original_retriever(question):
    assert dining_match(question, "东街店位于木堤路18号。", "金树林饭店") is None


@pytest.mark.parametrize("branch", ["春水店", "三道街店", "水岸1店"])
def test_use_the_whole_branch_name_and_the_address_in_one_sentence(branch):
    merchant = "溪至饭店"
    question = f"打车去{merchant}（{branch}），地址具体到门牌号是多少？"
    assert dining_match(question, "", merchant) == 0
    assert dining_match(question, f"{merchant}{branch}位于花灯街７８号。", merchant) == 1
    assert dining_match(question, f"花灯街78号是{merchant}{branch}的门店地址。", merchant) == 1
    assert dining_match(question, f"{merchant}新{branch}位于花灯街78号。", merchant) == -1
    assert dining_match(question, f"{merchant}{branch}门牌号待定。外卖地址为花灯街78号。", merchant) == 0
    assert dining_match(question, f"{merchant}{branch}位于绿园广场二楼。", merchant) == 0


@pytest.mark.parametrize("text,expected", [
    ("溪至饭店的来春桥店位于长石大道68号。", 1),
    ("请前往溪至饭店来春桥店，导航至东明大道30号。", 1),
    ("溪至饭店隆溪店位于长石大道68号。", -1),
    ("溪至饭店的地址为长石大道68号。", 0),
    ("本店在长石大道68号。", 0),
    ("来春桥店的旧址为长石大道68号。", 0),
    ("来春桥店的停车场在长石大道68号。", 0),
    ("来春桥店位于长石大道68号。隆溪店位于花灯街78号。", 0),
    ("来春桥店的双人套餐每套120元。", 0),
    ("来春桥店于2019年开业。", 0),
])
def test_named_address_with_generic_branch_count_in_question(text, expected):
    q = "溪至饭店有多家分店，约的是来春桥店，具体在哪条路几号？"
    assert dining_match(q, text, "溪至饭店") == expected
    assert dining_match(q, text) == expected


@pytest.mark.parametrize("text,expected", [
    ("淡桐馆的「清荷」套餐两人份总价158元。", 1),
    ("淡桐馆双人清荷套餐，一套售价格为158元。", 0),
    ("淡桐馆双人清荷套餐，一套售价158元。", 1),
    ("淡桐馆清荷２人套餐每份一百二十九元。", 1),
    ("在淡桐馆，一套供四人享用的「清荷」套餐售价298元。", -1),
    ("淡桐馆清荷十二人套餐每套898元。", -1),
    ("淡桐馆「清荷鲜蔬」双人套餐标价149元。", -1),
    ("淡桐馆早春清荷双人套餐标价166元。", -1),
    ("淡桐馆双人套餐总价98元。", 0),
    ("淡桐馆清荷套餐每套108元。", 0),
    ("淡桐馆清荷双人套餐人均54元。", 0),
    ("淡桐馆清荷双人套餐会员价108元。", 0),
    ("淡桐馆清荷双人套餐108元起。", 0),
    ("淡桐馆清荷双人套餐。饮品109元。", 0),
    ("淡桐馆清荷双人套餐暂时售罄。杏仁四人套餐208元。", 0),
])
def test_meal_size_name_and_full_price(text, expected):
    q = "淡桐馆的「清荷」双人套餐整套多少钱？"
    assert dining_match(q, "", "淡桐馆") == 0
    assert dining_match(q, text, "淡桐馆") == expected


def test_diners_and_named_order_with_matching_size():
    q = "我们八个人想吃《京味》，按菜单上八人套餐的标价，一桌合计多少元？"
    assert dining_match(q, "一整套八人份的「京味」套餐售价768元。") == 1
    assert dining_match(q, "一整套六人份的「京味」套餐售价578元。") == -1
    assert dining_match(q.replace("八个人", "六个人"), "八人京味套餐768元。") is None


def test_named_meal_and_store_both_have_to_match():
    q = "晴湾东店的暖锅套餐，两人份一套多少钱？"
    assert dining_match(q, "晴湾东店暖锅双人套餐每套99元。") == 1
    assert dining_match(q, "晴湾西店暖锅双人套餐每套99元。") == -1
    assert dining_match(q, "暖锅双人套餐每套99元。") == 0
