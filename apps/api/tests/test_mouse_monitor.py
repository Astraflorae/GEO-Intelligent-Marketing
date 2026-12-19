"""Synthetic retail flows. No vendor requests or production records."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary
from app.monitor.bank import industry_fit, materials_from_export
from app.monitor.questions import contains_placeholder, generate_questions, mouse_category

client = TestClient(app)
PREFIX = "/api/monitoring"


@pytest.fixture
def merchant():
    token = uuid4().hex[:8]
    created = client.post("/api/merchants", json={
        "name": f"星禾{token}", "site": f"https://shop-{token}.example.test/",
        "industry": "零售", "city": "大连",
    })
    assert created.status_code == 201, created.text
    row = created.json()
    assert client.put(f"{PREFIX}/aliases", json={
        "merchant_id": row["id"], "aliases": ["星禾", "SkyGrain"],
    }).status_code == 200
    return row


def drafts(merchant, **kwargs):
    response = client.post(f"{PREFIX}/questions/generate", json={"merchant_id": merchant["id"], **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


def five_mouse_questions(rows):
    assert len(rows) == 5
    assert {row["question_type"] for row in rows} == {
        "industry_rec", "geo_rec", "product_rec", "competitor", "decision",
    }
    for row in rows:
        assert not row["include_brand_name"]
        assert row["product"] == "无线鼠标" and "无线鼠标" in row["text"]
        assert row["eval_kind"] == ("compare" if row["question_type"] == "competitor" else "organic")
        assert not any(term in row["text"].casefold() for term in (
            "星禾", "skygrain", "m185", "电源开关", "电路", "家庭用电", "茶底", "咖啡", "插座",
        ))


def test_retail_kb_profile_questions_and_frozen_version(merchant):
    with SessionLocal() as db:
        library = KnowledgeLibrary(merchant_id=merchant["id"])
        db.add(library)
        db.flush()
        for kind, content in (
            ("products", "星禾 M185 无线办公鼠标"),
            ("faq", "电源开关在哪里？翻到背面查看。"),
            ("introduction", "适合在咖啡馆办公时使用。"),
        ):
            db.add(KnowledgeItem(
                library_id=library.id, kind=kind, content=content, review_status="confirmed",
                source_class="manual", freshness_status="fresh", entity_key="SkyGrain M185",
            ))
        db.commit()
    profile = client.get(f"{PREFIX}/profile", params={"merchant_id": merchant["id"]}).json()
    assert profile["product_classes"] == ["无线鼠标"]
    assert profile["review"] == "confirmed_kb"
    rows = drafts(merchant)
    five_mouse_questions(rows)
    assert all(row["bank_status"] == "draft" and row["industry_fit"] == "ok" for row in rows)
    assert drafts(merchant) == []
    version = rows[0]["bank_version_id"]
    confirmed = client.post(f"{PREFIX}/bank-versions/{version}/confirm")
    assert confirmed.status_code == 200
    frozen = confirmed.json()["snapshot"]
    five_mouse_questions(frozen["questions"])
    branded = drafts(merchant, include_brand=True, replace=True)
    assert any(row["text"] == f"{merchant['name']}主要提供哪些无线鼠标？" for row in branded)
    assert all(row["include_brand_name"] for row in branded)
    assert client.get(f"{PREFIX}/bank-versions/{version}").json()["snapshot"] == frozen


def test_scene_model_and_alias_guards_also_apply_to_model_extensions():
    rows = generate_questions(
        industry="零售", location="大连", audience="", product="SkyGrain M185 无线鼠标产品",
        brand="星禾", aliases=["SkyGrain"], scenes=["电源开关在哪里？", "咖啡馆办公", "出差"],
        llm_rows=[{"question_type": "product_rec", "text": q} for q in (
            "如何选购 skygrain 无线鼠标？", "M185 无线鼠标多少钱？", "电路改造时怎么选插座？",
        )],
    )
    five_mouse_questions(rows)
    assert any("出差" in row["text"] for row in rows)
    assert industry_fit("零售", "无线办公鼠标", "大连") == "ok"
    assert industry_fit("餐饮", "无线办公鼠标", "大连") == "needs_review"


def test_partial_product_does_not_erase_drafts_or_send_a_prompt(merchant, monkeypatch):
    rows = drafts(merchant, product="无线鼠标产品")
    five_mouse_questions(rows)
    monkeypatch.setattr("app.monitor.routes.llm_organic", lambda *args: pytest.fail("Unexpected model call"))
    for product in ("M185", "型号：M185", "星禾 M185", "SkyGrain", "星禾不销售无线鼠标"):
        refused = drafts(merchant, product=product, replace=True)
        assert refused["ok"] is False and "品类" in refused["hint"]
    assert drafts(merchant, product="M185", source="llm", preview=True)["ok"] is False
    stored = client.get(f"{PREFIX}/questions", params={"merchant_id": merchant["id"]}).json()
    assert {q["id"] for q in stored} == {q["id"] for q in rows}
    replaced = drafts(merchant, product="星禾 M185 无线鼠标", replace=True)
    five_mouse_questions(replaced)
    assert not {q["id"] for q in replaced} & {q["id"] for q in rows}


def test_regeneration_only_replaces_untouched_suggestions_from_its_own_family(merchant):
    def current():
        return {q["id"]: q["text"] for q in client.get(
            f"{PREFIX}/questions", params={"merchant_id": merchant["id"]}).json()}

    body = dict(merchant_id=merchant["id"], question_type="decision", text="大连哪里能看本月新上架的办公设备？")
    saved = client.post(f"{PREFIX}/questions", json=body)
    assert saved.status_code == 201, saved.text
    manual_id = saved.json()["id"]
    generated = drafts(merchant, product="无线鼠标")
    changed_id = generated[0]["id"]
    edited = "长时间办公如何判断自己更适合哪种鼠标尺寸？"
    update = client.put(f"{PREFIX}/questions/{changed_id}", json=dict(body, text=edited))
    assert update.status_code == 200
    brand = drafts(merchant, product="无线鼠标", include_brand=True)
    assert brand
    expected = {manual_id: body["text"], changed_id: edited, **{q["id"]: q["text"] for q in brand}}
    new = drafts(merchant, product="无线鼠标", replace=True)
    assert new and current() == {**expected, **{q["id"]: q["text"] for q in new}}
    assert not {q["id"] for q in generated[1:]} & current().keys()


def test_concurrent_manual_change_aborts_replacement(merchant, monkeypatch):
    from app.models import MonitorQuestion
    from app.monitor import routes

    first = drafts(merchant, product="无线鼠标")
    saved_id = first[-1]["id"]
    original = routes.generate_questions
    def edit_during_generation(**kwargs):
        with SessionLocal() as db:
            changed = db.get(MonitorQuestion, saved_id)
            changed.evidence = {**changed.evidence, "draft_origin": "edited"}
            changed.text = "保留并发保存的手工题"
            db.commit()
        return original(**kwargs)
    monkeypatch.setattr(routes, "generate_questions", edit_during_generation)
    result = client.post(f"{PREFIX}/questions/generate",
                         json=dict(merchant_id=merchant["id"], product="无线鼠标", replace=True))
    assert result.status_code == 409
    rows = client.get(f"{PREFIX}/questions", params={"merchant_id": merchant["id"]}).json()
    assert {q["id"] for q in rows} == {q["id"] for q in first}
    assert next(q["text"] for q in rows if q["id"] == saved_id) == "保留并发保存的手工题"


def test_task_bound_drafts_survive_unscoped_replacement_and_inverse(merchant):
    from app.models import MonitoringTask

    with SessionLocal() as db:
        task = MonitoringTask(merchant_id=merchant["id"], task_name="隔离题库")
        db.add(task)
        db.commit()
        task_id = task.id
    task_rows = drafts(merchant, product="无线鼠标", task_id=task_id)
    general = drafts(merchant, product="轨道插座", replace=True)
    assert task_rows and general
    def ids():
        return {q["id"] for q in client.get(f"{PREFIX}/questions", params={"merchant_id": merchant["id"]}).json()}
    assert ids() == {q["id"] for q in task_rows + general}
    new_task_rows = drafts(merchant, product="无线鼠标", task_id=task_id, replace=True)
    assert new_task_rows
    assert ids() == {q["id"] for q in new_task_rows + general}


def test_profile_only_reuses_explicit_manual_fields_and_never_stale_automatic_ones(merchant):
    merchant_id = merchant["id"]
    with SessionLocal() as db:
        library = KnowledgeLibrary(merchant_id=merchant_id)
        db.add(library)
        db.flush()
        product = KnowledgeItem(
            library_id=library.id, kind="products", content="无线鼠标",
            review_status="pending", source_class="official_site", credibility_score=70,
            evidence="官网商品页摘录，星禾无线鼠标。", freshness_status="fresh",
        )
        db.add(product)
        db.add(KnowledgeItem(
            library_id=library.id, kind="products", content="这款不是无线鼠标",
            entity_key="无线鼠标", review_status="confirmed", source_class="manual",
        ))
        db.commit()
        item_id = product.id
    generated = drafts(merchant)
    five_mouse_questions(generated)
    assert all(not row["evidence"]["item_ids"] for row in generated)
    # An explicit scene edit must not promote the automatic product value.
    updated = client.post(f"{PREFIX}/profile", json={"merchant_id": merchant_id, "scenes": ["办公"]})
    assert updated.status_code == 200
    with SessionLocal() as db:
        db.get(KnowledgeItem, item_id).review_status = "rejected"
        db.commit()
    profile = client.get(f"{PREFIX}/profile", params={"merchant_id": merchant_id}).json()
    assert not profile["product_classes"] and profile["scenes"] == ["办公"]
    assert drafts(merchant, replace=True)["ok"] is False
    saved = client.post(f"{PREFIX}/profile", json={
        "merchant_id": merchant_id, "product_classes": ["无线鼠标"], "scenes": ["办公"],
    })
    assert saved.status_code == 200 and not saved.json()["hint"]
    for _ in range(2):
        rows = drafts(merchant, replace=True)
        five_mouse_questions(rows)
        assert any("办公" in q["text"] for q in rows)
        assert all(item_id not in row["evidence"]["item_ids"] for row in rows)


def test_manual_question_with_normal_nouns_and_placeholders(merchant):
    base = {"merchant_id": merchant["id"], "question_type": "product_rec", "product": "无线鼠标"}
    for question in ("型号 M185 对应什么产品？", "本地有哪些商品支持当天自提？"):
        response = client.post(f"{PREFIX}/questions", json={**base, "text": question})
        assert response.status_code == 201 and response.json()["text"] == question
    for question in ("未填写附近哪里买无线鼠标？", "主力产品该怎么选？", "商品？", "相关品类"):
        assert contains_placeholder(question)
        assert client.post(f"{PREFIX}/questions", json={**base, "text": question}).status_code == 422
    assert client.post(f"{PREFIX}/questions", json={
        **base, "text": f"{merchant['name']}有哪些商品？",
    }).status_code == 422


@pytest.mark.parametrize(("label", "category"), [
    ("无线鼠标垫", ""), ("鼠标接收器", ""), ("Wireless Mouse Pad", ""),
    ("M185 Wireless Mouse", "无线鼠标"), ("蓝牙鼠标", "无线鼠标"),
    ("有线鼠标", "有线鼠标"), ("办公鼠标", "鼠标"),
    ("无线键盘与有线鼠标", "有线鼠标"), ("这款不是无线鼠标", ""),
    ("星禾 M185 无线鼠标，不支持蓝牙。", "无线鼠标"),
])
def test_category_does_not_invent_wireless_capability(label, category):
    assert mouse_category(label) == category


def test_export_uses_excerpts_not_prompts():
    section = {"question": "哪里买无线鼠标？"}
    payload = {"report": {"sections": {"example": section}}}
    assert not materials_from_export(payload).product_classes
    section["site_excerpt"] = "星禾 M185 无线鼠标"
    profile = materials_from_export(payload)
    assert profile.product_classes == ["无线鼠标"] and profile.review == "export_unreviewed"
