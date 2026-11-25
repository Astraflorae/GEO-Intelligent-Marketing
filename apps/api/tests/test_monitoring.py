from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.adapters import PLATFORMS
from app.config import settings
from app.main import app

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def _merchant_id() -> str:
    response = client.get("/api/merchants", params={"q": "澄明口腔"})
    assert response.status_code == 200
    return response.json()[0]["id"]


def _counts(task_id: str) -> tuple[int, int, int]:
    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        prompts = connection.execute(text("select count(*) from monitoring_prompts where task_id = :id"), {"id": task_id}).scalar_one()
        platforms = connection.execute(text("select count(*) from monitoring_platforms where task_id = :id"), {"id": task_id}).scalar_one()
        merchants = connection.execute(text("select count(*) from merchants where name = '澄明口腔'")).scalar_one()
    return prompts, platforms, merchants


def test_platforms_are_reserved_and_not_connected() -> None:
    response = client.get("/api/monitoring/platforms")
    assert response.status_code == 200
    body = response.json()
    assert [item["name"] for item in body] == ["示意模型 A", "示意模型 B", "示意模型 C"]
    assert all(item["connected"] is False for item in body)
    try:
        PLATFORMS[0].search("儿童齿科哪家更适合？")
    except RuntimeError as error:
        assert "尚未接入" in str(error)
    else:
        raise AssertionError("reserved adapter returned a result")


def test_task_prompts_platforms_and_delete_keep_merchant() -> None:
    merchant_id = _merchant_id()
    first = client.post(
        "/api/monitoring/tasks",
        json={
            "merchant_id": merchant_id,
            "task_name": "接口儿童齿科",
            "description": "只保存配置",
            "prompts": ["哪家儿童齿科更适合？", "涂氟价格是多少？", "哪家儿童齿科更适合？"],
            "platforms": ["示意模型 A", "示意模型 B"],
        },
    )
    assert first.status_code == 201
    first_id = first.json()["id"]
    assert first.json()["status"] == "configured"
    assert first.json()["prompts"] == ["哪家儿童齿科更适合？", "涂氟价格是多少？"]
    assert first.json()["platforms"] == ["示意模型 A", "示意模型 B"]
    second = client.post(
        "/api/monitoring/tasks",
        json={
            "merchant_id": merchant_id,
            "task_name": "接口周末到店",
            "description": "",
            "prompts": ["周末能否预约？"],
            "platforms": ["示意模型 C"],
        },
    )
    assert second.status_code == 201
    second_id = second.json()["id"]
    try:
        listed = client.get("/api/monitoring/tasks", params={"merchant_id": merchant_id})
        assert listed.status_code == 200
        ids = {item["id"] for item in listed.json()}
        assert first_id in ids and second_id in ids
        found = client.get("/api/monitoring/tasks", params={"q": "涂氟价格"})
        assert any(item["id"] == first_id for item in found.json())
        assert all(item["id"] != second_id for item in found.json())
        configured = client.get("/api/monitoring/tasks", params={"status": "configured", "q": "接口周末"})
        assert any(item["id"] == second_id for item in configured.json())
        updated = client.put(
            f"/api/monitoring/tasks/{first_id}",
            json={
                "merchant_id": merchant_id,
                "task_name": "接口儿童齿科",
                "description": "补充问题",
                "prompts": ["哪家儿童齿科更适合？", "是否提供涂氟？"],
                "platforms": ["示意模型 A"],
            },
        )
        assert updated.status_code == 200
        assert updated.json()["prompts"] == ["哪家儿童齿科更适合？", "是否提供涂氟？"]
        assert updated.json()["platforms"] == ["示意模型 A"]
        assert _counts(first_id) == (2, 1, 1)
        rejected = client.post(
            "/api/monitoring/tasks",
            json={"merchant_id": merchant_id, "task_name": "无效平台", "description": "", "prompts": ["问题"], "platforms": ["真实模型"]},
        )
        assert rejected.status_code == 422
        deleted = client.delete(f"/api/monitoring/tasks/{second_id}")
        assert deleted.status_code == 204
        assert client.get(f"/api/monitoring/tasks/{second_id}").status_code == 404
        assert _counts(second_id) == (0, 0, 1)
        assert client.get("/api/merchants", params={"q": "澄明口腔"}).json()[0]["competitors"] == ["青梧口腔", "和熙"]
    finally:
        client.delete(f"/api/monitoring/tasks/{first_id}")
        client.delete(f"/api/monitoring/tasks/{second_id}")
