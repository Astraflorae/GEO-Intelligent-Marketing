"""Synthetic DE-GEO cases through export parsing, evidence matching, judgment and action."""

import pytest

from tests.test_degeo_gates import decide


CATALOG = "星禾主要提供哪些无线鼠标？"
MODEL = "型号 M185 对应什么产品？"
DPI = "无线鼠标 M185 的 DPI 是多少？"
HISTORY = "星禾公司成立于2011年，专注于办公设备研发。"
MOUSE = "M185 是无线鼠标。"


def assert_abstained(result, actions):
    assert not result["sufficient"]
    assert result["next_action"] == "abstain"
    assert actions[0]["type"] == "investigate"
    assert all(action["type"] != "publish_on_site" and not action.get("site_change") for action in actions)


@pytest.mark.parametrize(("question", "site", "kb"), [
    (CATALOG, "星禾无线鼠标 M185、M300。", "星禾主要提供 M185 和 M300 两款无线鼠标。"),
    (MODEL, "无线鼠标 M185", MOUSE),
    (MODEL, MOUSE, "无线鼠标 M185"),
    ("型号 M400 对应什么产品？", "星禾无线鼠标 M400", "M400 是无线鼠标。"),
], ids=["catalog", "name-first", "model-first", "not-a-400-hotline"])
def test_mouse_catalog_and_model_are_product_facts(question, site, kb):
    result, dual, actions = decide(question=question, site=site, kb=kb)
    assert result["scene_kind"] == "products"
    assert dual["fact_site"] and dual["fact_kb"]
    assert result["sufficient"] and result["verdict"] == "covered"
    assert actions[0]["type"] == "do_not_act"


def test_actual_400_number_remains_a_contact_question():
    number = "星禾客服电话 400-010-0200。"
    result, _, _ = decide(question="星禾的400客服电话是多少？", site=number, kb=number)
    assert result["scene_kind"] == "contact"
    assert result["sufficient"] and result["verdict"] == "covered"


def test_only_confirmed_mouse_mapping_can_propose_manual_site_change():
    result, dual, actions = decide(question=MODEL, site=HISTORY, kb=MOUSE)
    assert result["sufficient"] and result["verdict"] == "missing_site"
    assert dual["fact_kb"] and not dual["fact_site"]
    assert actions[0]["type"] == "publish_on_site"
    assert actions[0]["site_change"]["auto_publish"] is False


@pytest.mark.parametrize(("kb", "metadata"), [
    ("M185 不是无线鼠标。", {}),
    (MOUSE, {"review_status": "pending"}),
    (MOUSE, {"trust_status": "conflict"}),
], ids=["negation", "pending", "flagged-conflict"])
def test_unusable_mouse_mapping_is_not_a_publication_basis(kb, metadata):
    result, dual, actions = decide(question=MODEL, site=HISTORY, kb=kb, **metadata)
    assert_abstained(result, actions)
    assert not dual["fact_kb"] and not dual["supporting_kb_ids"]


def test_mouse_and_charger_mapped_to_the_same_model_conflict():
    result, dual, actions = decide(question=MODEL, site="无线鼠标 M185", kb="M185 是充电器。")
    assert dual["conflict"]
    assert_abstained(result, actions)


@pytest.mark.parametrize(("question", "text"), [
    (CATALOG, HISTORY),
    (CATALOG, "星禾主要提供的产品包括充电器和数据线。"),
    (DPI, "M185 是无线鼠标，M300 的 DPI 为1600。"),
    (DPI, "无线鼠标 M300 的 DPI 为1600。无线鼠标 M185 另有黑色款。"),
    ("无线鼠标 M185 用几节电池？", MOUSE),
], ids=["history", "wrong-catalog",
        "dpi-from-next-model", "dpi-from-previous-model", "battery-needs-count"])
def test_unrelated_or_partial_evidence_on_both_layers_abstains(question, text):
    # Both layers and a strong retrieval hit cannot make evidence address a different fact.
    result, _, actions = decide(question=question, site=text, kb=text)
    assert_abstained(result, actions)


@pytest.mark.parametrize(("question", "claim"), [
    ("星禾无线鼠标的价格是多少？", "星禾{product}的零售价为79元。"),
    ("星禾无线鼠标口碑怎么样？", "消费者反馈星禾{product}轻便小巧，出差携带方便。"),
], ids=["price", "reviews"])
@pytest.mark.parametrize(("product", "prefix", "allowed"), [
    ("无线鼠标", "", True),
    ("充电器", "", False),
    ("充电器", "星禾无线鼠标有三种颜色。", False),
], ids=["mouse", "charger", "mouse-mentioned-elsewhere"])
def test_price_or_feedback_must_describe_the_requested_product(question, claim, product, prefix, allowed):
    text = prefix + claim.format(product=product)
    result, _, actions = decide(question=question, site=text, kb=text)
    if allowed:
        assert result["sufficient"] and result["verdict"] == "covered"
    else:
        assert_abstained(result, actions)


def test_dpi_attached_to_the_requested_model_is_usable():
    text = "无线鼠标 M185 的 DPI 为1600。"
    result, _, actions = decide(question=DPI, site=text, kb=text)
    assert result["sufficient"] and result["verdict"] == "covered"
    assert actions[0]["type"] == "do_not_act"


def test_different_dpi_values_for_one_model_block_site_changes():
    site = "无线鼠标 M185 的 DPI 为1000。"
    kb = "无线鼠标 M185 的 DPI 为1600。"
    result, dual, actions = decide(question=DPI, site=site, kb=kb)
    assert dual["conflict"]
    assert_abstained(result, actions)


def test_unrelated_charger_current_does_not_conflict_with_matching_mouse_dpi():
    site = "无线鼠标 M185 的 DPI 为1000。"
    kb = site + "充电器 C70 的额定输出电流为1600毫安。"
    result, dual, actions = decide(question=DPI, site=site, kb=kb)
    assert not dual["conflict"]
    assert result["sufficient"] and result["verdict"] == "covered"
    assert actions[0]["type"] == "do_not_act"


@pytest.mark.parametrize(("question", "text"), [
    (DPI, "无线鼠标 M185 的 DPI 为800-1600，可调。"),
    (DPI, "无线鼠标 M185 最高 1600 DPI。"),
    (DPI, "无线鼠标 M185 的 DPI 为1000。无线鼠标 M185 的 DPI 为1600。"),
    ("型号 M185 支持蓝牙吗？", MOUSE),
    ("型号 M185 用几节电池？", "无线鼠标 M185 赠送两节电池。"),
    ("星禾无线鼠标垫的售价是多少？", "星禾无线鼠标售价39元。"),
    ("星禾无线鼠标的价格是多少？", "星禾无线鼠标垫价格为39元。"),
    ("星禾有哪些无线鼠标？", "星禾没有无线鼠标 M185。"),
    ("有哪些无线鼠标握起来比较舒适？", "星禾无线鼠标 M185。"),
])
def test_mouse_facts_do_not_extrapolate(question, text):
    result, _, actions = decide(site=text, kb=text, question=question)
    assert_abstained(result, actions)


def test_explicit_denial_and_positive_catalog_mapping_disagree():
    result, dual, actions = decide(site=MOUSE, kb="M185 不是无线鼠标。", question=MODEL)
    assert dual["conflict"]
    assert_abstained(result, actions)


def test_explicit_cell_count_agrees_across_numeral_systems():
    result, dual, _ = decide(site="无线鼠标 M185 需要一节AA电池。", kb="无线鼠标 M185 使用1节电池。",
                             question="型号 M185 用几节电池？")
    assert not dual["conflict"] and result["verdict"] == "covered"
