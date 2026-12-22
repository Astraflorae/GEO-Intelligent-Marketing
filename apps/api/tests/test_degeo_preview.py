"""The single-question preview must not change stored merchant or evaluation records."""
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.db import get_db
from app.main import app
from app.models import Merchant


PATH = "/api/degeo/preview"
ID = str(uuid4())
FORM = dict(merchant_id=ID, question="下午几点起能打 0000-6285810 订晚餐？",
            page="晚餐订位请拨 0000-6285810。晚市十七点半迎客。",
            knowledge="晚餐订位专线 0000-6285810 每天下午三点起接听。")


@pytest.fixture
def endpoint():
    db = Mock(spec=Session)
    db.get.return_value = SimpleNamespace(name="虚构餐馆")
    with patch.dict(app.dependency_overrides, {get_db: lambda: db}):
        yield TestClient(app), db
    # Disallow even implicit history writes or queries for unrelated data.
    assert all(method == "get" and args[0] is Merchant for method, args, _ in db.method_calls)


def test_inputs_are_ephemeral_and_bound_to_the_requested_merchant(endpoint):
    client, db = endpoint
    response = client.post(PATH, json=FORM)
    db.get.assert_called_once_with(Merchant, ID)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    packet = response.json()
    assert packet["merchant_id"] == ID
    assert packet["verdict"] == "missing_site" and packet["proposes_change"]
    assert not packet["site"]["sufficient"] and packet["knowledge"]["sufficient"]
    assert packet["knowledge"]["checks"][1]["value"] == "15:00 起"
    assert "接听" in packet["site"]["reasons"][0]
    assert "0000-6285810" not in response.text and FORM["page"] not in response.text
    db.get.return_value = None
    assert client.post(PATH, json=FORM).status_code == 404


@pytest.mark.parametrize("changes", [
    {"page": "  "}, {"knowledge": ""}, {"question": "？"}, {"page": "页" * 1501},
    {"knowledge": "文" * 1501}, {"question": "问" * 301}, {"persist": True}, {"auto_publish": True},
    {"merchant_id": "unknown"}, {"confirmed": True}, {"site_url": "https://demo.test/"},
])
def test_empty_oversized_or_additional_parameters_are_not_processed(endpoint, changes):
    client, db = endpoint
    assert client.post(PATH, json={**FORM, **changes}).status_code == 422
    db.get.assert_not_called()


@pytest.mark.parametrize("page", [
    "晚餐订位专线 0000-6285810 每天16:00起接听。",
    "晚餐订位专线 0000-6285810 停用，改拨前台。",
    "晚餐订位专线 0000-6285810 每天15:00起接听，周末除外。",
])
def test_conflict_does_not_turn_into_permission_to_edit(endpoint, page):
    client, _ = endpoint
    result = client.post(PATH, json={**FORM, "page": page}).json()
    assert result["conflict"] and not result["proposes_change"] and result["verdict"] != "covered"
    assert not result["site"]["sufficient"] and not result["knowledge"]["sufficient"]


@pytest.mark.parametrize("page,verdict", [
    ("星竹 QD-658S 无线鼠标使用两节七号电池。", "missing_site"),
    ("星竹 QD-658 无线鼠标由 2 节七号电池供电。", "covered"),
])
def test_different_sku_and_same_value_are_independent(endpoint, page, verdict):
    client, _ = endpoint
    body = dict(merchant_id=ID, question="星竹 QD-658 无线鼠标要准备几节几号电池？",
                page=page, knowledge="星竹 QD-658 无线鼠标使用两节 AAA 规格的七号电池。")
    packet = client.post(PATH, json=body).json()
    assert packet["verdict"] == verdict
    assert packet["proposes_change"] == (verdict == "missing_site")
    assert packet["site"]["checks"][0]["ok"] == (verdict == "covered")
    assert packet["knowledge"]["checks"][1]["value"] == "2 节 7 号电池"


def test_partial_schedule_cannot_borrow_booking_horizon_from_knowledge(endpoint):
    client, _ = endpoint
    data = dict(merchant_id=ID, question="周五晚八点打 0000-6285810 订下周的位子，还接电话吗？",
                page="订位电话 0000-6285810 每天 10:00 至 21:00 接听。",
                knowledge="订位电话 0000-6285810 每天 10:00 至 21:00 接听，可预约本周和下周的餐位。")
    packet = client.post(PATH, json=data).json()
    assert packet["verdict"] in ("insufficient", "theme_only") and not packet["proposes_change"]
    assert [c["ok"] for c in packet["site"]["checks"]] == [True, True, False]
    assert packet["knowledge"]["sufficient"]
