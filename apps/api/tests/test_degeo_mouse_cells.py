"""Quantity and format must both describe the requested mouse's power requirements."""
import pytest

from app.degeo.product_scope import measurement
from tests.test_degeo_gates import decide

Q = "星禾 ZC409 无线鼠标需要几节几号电池？"
GOOD = "星禾 ZC409 无线鼠标使用两节七号电池。"


@pytest.mark.parametrize("phrase", [
    "星禾 ZC409 无线鼠标安装2节AAA电池。",
    "星禾 ZC409 无线鼠标用两节 7 号碱性电池。",
    "给星禾 ZC409 无线鼠标换电池时，请准备两节 7 号电池。",
    "星禾 ZC409 无线鼠标由二节 aaa 电池供电。",
])
def test_explicit_size_and_quantity_match(phrase):
    assert measurement(Q, phrase) == {"cells": {"2"}, "cell_size": {"7"}}
    result, dual, _ = decide(site=GOOD, kb=phrase, question=Q)
    assert result["verdict"] == "covered" and dual["fact_site"] and dual["fact_kb"]


@pytest.mark.parametrize("phrase", [
    "星禾 ZC409 无线鼠标使用两节电池。",
    "星禾 ZC409 无线鼠标使用七号电池。",
    "星禾 ZC409 无线鼠标包装内含两节七号电池。",
    "星禾 ZC409 无线鼠标赠送备用电池，附带两节七号电池。",
    "星禾 ZC409 无线鼠标无需使用两节七号电池。",
    "星禾 ZC409 无线鼠标请勿装入两节七号电池。",
    "星禾 ZC409 无线鼠标使用两节电池，键盘使用两节七号电池。",
    "星禾 ZC409 无线鼠标使用两节电池。星禾 ZC490 无线鼠标使用两节七号电池。",
    "星禾 ZC409 无线鼠标使用两节电池，电池盒收纳两节七号电池。",
    "星禾 ZC409 无线鼠标使用两节电池。另售七号电池。",
    "星禾 ZC409 无线鼠标需要两节 AAA 或 AA 电池。",
])
def test_unbound_cell_specs_do_not_permit_edit(phrase):
    result, dual, actions = decide(site="星禾电子成立于2018年。", kb=phrase, question=Q)
    assert not dual["fact_kb"] and not result["sufficient"]
    assert all(a["type"] != "publish_on_site" for a in actions)


@pytest.mark.parametrize("wrong", ["两节五号电池", "两节AA电池", "一节7号电池"])
def test_mismatch_is_not_hidden_by_the_other_field(wrong):
    result, dual, actions = decide(site=GOOD, kb="星禾 ZC409 无线鼠标使用" + wrong + "。", question=Q)
    assert dual["conflict"] and not result["sufficient"]
    assert all(a["type"] != "publish_on_site" for a in actions)


def test_question_with_explicit_incompatible_size():
    result, dual, _ = decide(site=GOOD, kb=GOOD, question="星禾 ZC409 无线鼠标使用几节五号电池？")
    assert not dual["fact_site"] and not dual["fact_kb"] and not result["sufficient"]
