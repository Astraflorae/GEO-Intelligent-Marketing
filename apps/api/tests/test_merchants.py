from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config import settings
from app.main import app

client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")


def test_seed_competitors_are_separate_rows() -> None:
    response = client.get("/api/merchants", params={"q": "南山茶事"})
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["competitors"] == ["湖心茶寮", "松间"]

    engine = create_engine(settings.database_url)
    with engine.connect() as connection:
        columns = connection.execute(
            text("select column_name from information_schema.columns where table_name = 'merchants'")
        ).scalars().all()
        rows = connection.execute(
            text(
                """
                select c.name
                from competitors c
                join merchants m on m.id = c.merchant_id
                where m.name = '南山茶事'
                order by c.sort_order
                """
            )
        ).scalars().all()
    assert "rivals" not in columns
    assert rows == ["湖心茶寮", "松间"]


def test_create_search_and_reject_bad_site() -> None:
    created = client.post(
        "/api/merchants",
        json={
            "name": "接口测试茶社",
            "site": "https://api-test.example",
            "industry": "餐饮",
            "city": "杭州",
            "competitors": ["青石", "白露", "青石"],
        },
    )
    assert created.status_code == 201
    payload = created.json()
    merchant_id = payload["id"]
    assert payload["competitors"] == ["青石", "白露"]
    try:
        found = client.get("/api/merchants", params={"q": "api-test.example", "industry": "餐饮"})
        assert found.status_code == 200
        assert any(item["id"] == merchant_id for item in found.json())
        medical = client.get("/api/merchants", params={"industry": "医疗"})
        assert all(item["industry"] == "医疗" for item in medical.json())
        assert all(item["id"] != merchant_id for item in medical.json())
        updated = client.put(
            f"/api/merchants/{merchant_id}",
            json={"name": "接口测试茶社改", "site": "https://api-test.example", "industry": "餐饮", "city": "宁波", "competitors": ["青石"]},
        )
        assert updated.status_code == 200
        assert updated.json()["city"] == "宁波"
        rejected = client.post(
            "/api/merchants",
            json={"name": "无效官网", "site": "notaurl", "industry": "餐饮", "city": "杭州", "competitors": []},
        )
        assert rejected.status_code == 422
    finally:
        engine = create_engine(settings.database_url)
        with engine.begin() as connection:
            connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})
