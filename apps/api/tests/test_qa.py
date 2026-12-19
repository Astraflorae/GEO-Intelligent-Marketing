import json

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text

from app.config import settings
from app.db import SessionLocal
from app.main import app
from app.models import KnowledgeItem, KnowledgeLibrary, Merchant
from app.qa.adapter import LanguageModel, ModelCallError
client = TestClient(app)


def setup_module() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    settings.llm_api_base_url = ""
    settings.llm_api_key = ""
    settings.llm_model_name = ""


def _drop(merchant_id: str) -> None:
    engine = create_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text("delete from conversations where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from retrieval_queries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_items where library_id in (select id from knowledge_libraries where merchant_id = :id)"), {"id": merchant_id})
        connection.execute(text("delete from knowledge_libraries where merchant_id = :id"), {"id": merchant_id})
        connection.execute(text("delete from merchants where id = :id"), {"id": merchant_id})


def _events(body: str) -> list[tuple[str, dict]]:
    found = []
    for block in body.split("\n\n"):
        name = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if name and data:
            found.append((name, json.loads(data)))
    return found


def _ask(conversation_id: str, question: str) -> list[tuple[str, dict]]:
    with client.stream("POST", f"/api/qa/conversations/{conversation_id}/messages", json={"question": question}) as response:
        assert response.status_code == 200, response.read()
        return _events("".join(response.iter_text()))


class CitingModel(LanguageModel):
    name = "fixture-model"

    def stream(self, messages):
        raw = messages[-1]["content"]
        ids = []
        for block in raw.split("条目 ")[1:]:
            item_id = block.split()[0].strip()
            if any(word in block for word in ("创始于", "涂氟", "儿童齿科", "学院路", "09:00")):
                ids.append(item_id)
        if "提供哪些服务" in raw:
            answer = "资料中的服务包括涂氟和儿童齿科。"
        elif "学院路" in raw:
            answer = "资料给出了地址。"
        elif "创始于1998" in raw:
            answer = "见引诊所创始于1998年，位于杭州。"
        elif "09:00" in raw:
            answer = "资料中的营业时间是 09:00-18:00。"
        else:
            answer = "已根据资料回答。"
        yield answer
        if ids:
            yield "\nCITED: " + ",".join(ids)


class WildModel(LanguageModel):
    name = "wild-model"

    def stream(self, messages):
        yield json.dumps({"answer": "问答诊所创立于唐朝。", "cited_item_ids": ["00000000-0000-4000-8000-000000009999"], "conflict_note": ""}, ensure_ascii=False)


class BrokenModel(LanguageModel):
    name = "broken-model"

    def stream(self, messages):
        raise ModelCallError("模型服务暂时没有返回。")
        yield ""


def test_provider_never_returns_the_api_key(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_api_base_url", "https://example.invalid")
    monkeypatch.setattr(settings, "llm_api_key", "sk-secret-not-for-frontend")
    monkeypatch.setattr(settings, "llm_model_name", "demo-model")
    response = client.get("/api/qa/provider")
    assert response.status_code == 200
    assert "sk-secret-not-for-frontend" not in response.text
    assert response.json()["configured"] is True
    assert response.json()["model_name"] == "demo-model"
    assert "api_key" not in response.json()


def test_answers_stay_tied_to_retrieved_evidence(monkeypatch) -> None:
    monkeypatch.setattr("app.qa.routes.current_model", lambda: CitingModel())
    db = SessionLocal()
    merchant = Merchant(name="问答诊所", site="https://qa-clinic.example/", industry="医疗", city="杭州")
    db.add(merchant)
    db.flush()
    library = KnowledgeLibrary(merchant_id=merchant.id)
    db.add(library)
    db.flush()
    history = KnowledgeItem(library_id=library.id, kind="history", content="问答诊所创始于1998年，位于杭州。", evidence="问答诊所创始于1998年，位于杭州。", review_status="confirmed", trust_status="extracted", source_url="https://qa-clinic.example/about")
    pending_history = KnowledgeItem(library_id=library.id, kind="history", content="问答诊所成立于1998年。", evidence="问答诊所成立于1998年。", review_status="pending", trust_status="extracted", source_url="https://qa-clinic.example/about")
    fluoride = KnowledgeItem(library_id=library.id, kind="products", content="涂氟", evidence="服务：涂氟", review_status="pending", trust_status="extracted", source_url="https://qa-clinic.example/about")
    dental = KnowledgeItem(library_id=library.id, kind="products", content="儿童齿科", evidence="服务：儿童齿科", review_status="pending", trust_status="extracted", source_url="https://qa-clinic.example/about")
    rejected = KnowledgeItem(library_id=library.id, kind="contact", content="0571-88881234", evidence="电话：0571-88881234", review_status="rejected", trust_status="extracted", source_url="https://qa-clinic.example/contact")
    first_address = KnowledgeItem(library_id=library.id, kind="address", content="杭州市西湖区学院路18号", evidence="地址：杭州市西湖区学院路18号", review_status="needs_review", trust_status="conflict", source_url="https://qa-clinic.example/about")
    second_address = KnowledgeItem(library_id=library.id, kind="address", content="杭州市西湖区学院路18-2号", evidence="地址：杭州市西湖区学院路18-2号", review_status="needs_review", trust_status="conflict", source_url="https://qa-clinic.example/contact")
    db.add_all([history, pending_history, fluoride, dental, rejected, first_address, second_address])
    db.commit()
    merchant_id = merchant.id
    history_id = history.id
    library_id = library.id
    db.close()
    try:
        created = client.post("/api/qa/conversations", json={"merchant_id": merchant_id})
        assert created.status_code == 201
        conversation_id = created.json()["id"]
        founded = _ask(conversation_id, "问答诊所是什么时候创立的？")
        done = next(data for name, data in founded if name == "done")
        assert "1998" in done["content"]
        assert done["trust"] == "grounded"
        assert done["model_name"] == "fixture-model"
        assert history_id in {item["item_id"] for item in done["sources"] if item["cited"]}
        assert all(item["review_status"] != "rejected" for item in done["sources"])
        assert any(item["source_url"].startswith("https://qa-clinic.example/") for item in done["sources"])

        services = _ask(conversation_id, "问答诊所提供哪些服务？")
        service_done = next(data for name, data in services if name == "done")
        assert "涂氟" in service_done["content"]
        assert {item["content"] for item in service_done["sources"]} >= {"涂氟", "儿童齿科"}

        missing = _ask(conversation_id, "0571-88881234")
        missing_done = next(data for name, data in missing if name == "done")
        assert missing_done["status"] == "no_knowledge"
        assert missing_done["content"] == "当前知识库没有找到可靠资料。"
        assert missing_done["sources"] == []

        conflict = _ask(conversation_id, "学院路在哪")
        conflict_done = next(data for name, data in conflict if name == "done")
        assert "冲突" in conflict_done["content"]
        assert conflict_done["trust"] == "unverified" and conflict_done["refuse_reason"] == "conflicting_evidence"
        assert not conflict_done["model_name"] and "18号" not in conflict_done["content"]
        assert not any(name == "delta" or (name == "status" and data.get("stage") == "llm")
                       for name, data in conflict)
        assert {item["content"] for item in conflict_done["sources"]} >= {"杭州市西湖区学院路18号", "杭州市西湖区学院路18-2号"}

        monkeypatch.setattr("app.qa.routes.current_model", lambda: BrokenModel())
        failed = _ask(conversation_id, "问答诊所是什么时候创立的？")
        failed_done = next(data for name, data in failed if name == "done")
        assert failed_done["status"] == "failed"
        assert "1998年，位于杭州" not in failed_done["content"]

        monkeypatch.setattr("app.qa.routes.current_model", lambda: CitingModel())
        retried = _ask(conversation_id, "问答诊所是什么时候创立的？")
        retried_done = next(data for name, data in retried if name == "done")
        assert retried_done["status"] == "completed"
        assert "1998" in retried_done["content"]

        monkeypatch.setattr("app.qa.routes.current_model", lambda: WildModel())
        wild = _ask(conversation_id, "问答诊所是什么时候创立的？")
        wild_done = next(data for name, data in wild if name == "done")
        assert wild_done["trust"] == "unverified"
        assert "不能视为已证实" in wild_done["content"]
        assert all(item["cited"] is False for item in wild_done["sources"])

        stored = SessionLocal()
        count_before = stored.scalar(select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.library_id == library_id))
        assert stored.get(Merchant, merchant_id) is not None
        from app.qa.service import load_conversation

        loaded = load_conversation(stored, conversation_id)
        assert loaded is not None
        assert any("1998" in message.content for message in loaded.messages)
        stored.close()

        removed = client.delete(f"/api/qa/conversations/{conversation_id}")
        assert removed.status_code == 204
        after = SessionLocal()
        count_after = after.scalar(select(func.count()).select_from(KnowledgeItem).where(KnowledgeItem.id == history_id))
        after.close()
        assert count_before == 7
        assert count_after == 1
    finally:
        _drop(merchant_id)


def test_missing_key_does_not_invent_an_answer(monkeypatch) -> None:
    import os

    if os.environ.get("GEO_LIVE_KB") != "1":
        return
    monkeypatch.setattr(settings, "llm_api_base_url", "")
    monkeypatch.setattr(settings, "llm_api_key", "")
    monkeypatch.setattr(settings, "llm_model_name", "")
    merchants = client.get("/api/merchants").json()
    merchant = next((item for item in merchants if item["name"] == "海底捞"), None)
    if merchant is None:
        return
    created = client.post("/api/qa/conversations", json={"merchant_id": merchant["id"]})
    events = _ask(created.json()["id"], "海底捞是什么时候创立的？")
    done = next(data for name, data in events if name == "done")
    assert done["status"] == "unconfigured"
    assert done["content"] == "尚未配置模型服务，没有生成回答。"
    assert done["model_name"] == ""
    assert any("1994" in item["content"] and item["source_url"].startswith("https://www.haidilao.com") for item in done["sources"])
    client.delete(f"/api/qa/conversations/{created.json()['id']}")


def test_refusal_is_not_rewritten_as_pending_evidence() -> None:
    from datetime import UTC, datetime

    from app.qa.grounding import NO_KNOWLEDGE, finalize
    from app.retrieval.evidence_builder import EvidenceHit
    from app.retrieval.query_processor import process_query

    now = datetime.now(UTC)
    hit = EvidenceHit(
        1,
        "passage-1",
        "merchant",
        "蜜雪冰城",
        "passage",
        "网页正文",
        "并确立了蜜雪冰城的使命：“让品牌更强大，让伙伴更富有，让全球每个人享受高质平价的美味”。",
        "pending",
        "extracted",
        "https://www.mxbc.com/about.html",
        "使命",
        now,
        now,
        0.02,
        [],
        "passage",
        "vector",
    )
    raw = json.dumps({"answer": NO_KNOWLEDGE, "cited_item_ids": [], "conflict_note": ""}, ensure_ascii=False)
    answer, trust, cited, _note, _reason = finalize(raw, [hit])
    assert answer == NO_KNOWLEDGE
    assert "待审核" not in answer
    assert cited == []
    assert trust == "grounded"
    processed = process_query("蜜雪冰城的品牌理念是什么", ["蜜雪冰城"])
    assert processed.merchant_hint == "蜜雪冰城"
    assert "使命" in processed.content_terms
    assert "品牌理念" not in [term.text for term in processed.terms if term.role == "token"]


def test_plain_stream_emits_tokens_without_json() -> None:
    from app.qa.grounding import visible_answer

    shown = ""
    tokens = []
    raw = ""
    for piece in ["加盟", "流程：", "\n1. 申请", "\nCITED: abc"]:
        raw += piece
        current = visible_answer(raw)
        if len(current) > len(shown) and current.startswith(shown):
            tokens.append(current[len(shown) :])
            shown = current
    assert "".join(tokens) == "加盟流程：\n1. 申请"
    assert "{" not in "".join(tokens)


def test_truncated_json_is_not_shown_to_users() -> None:
    from app.qa.grounding import finalize, parse_output, visible_answer

    raw = '{"answer": "加盟流程：\\n1. 提交申请\\n2. 面试评估'
    parsed = parse_output(raw)
    assert "提交申请" in str(parsed["answer"])
    assert '"answer"' not in str(parsed["answer"])
    visible = visible_answer(raw)
    assert visible.startswith("加盟流程")
    assert "{" not in visible
    answer, _trust, _cited, _note, _reason = finalize(raw, [])
    assert "提交申请" in answer
    assert "cited_item_ids" not in answer
    assert not answer.strip().startswith("{")


def test_context_is_capped_and_compact() -> None:
    from datetime import UTC, datetime

    from app.qa.grounding import context_messages
    from app.knowledge.limits import QA_CONTEXT_CHARS
    from app.retrieval.evidence_builder import EvidenceHit

    now = datetime.now(UTC)
    hits = []
    for i in range(19):
        hits.append(
            EvidenceHit(
                rank=i + 1,
                item_id=f"hit-{i}",
                merchant_id="m",
                merchant_name="甲",
                kind="products",
                kind_label="产品",
                content=("畅销商品" + str(i)) * 40,
                review_status="pending",
                trust_status="extracted",
                source_url="https://example.test/",
                evidence="摘录" * 80,
                extracted_at=now,
                updated_at=now,
                score=0.5,
                matched_terms=[],
                snippet=("畅销商品" + str(i)) * 40,
                credibility_score=80,
            )
        )
    messages = context_messages("畅销产品有哪些", hits, [], False, [("user", "上一问" * 80), ("assistant", "上一答" * 80)])
    user = messages[1]["content"]
    assert len(user) <= QA_CONTEXT_CHARS + 800
    assert "近期对话" in messages[0]["content"]
    assert "上一问" not in user
    assert user.count("条目 hit-") <= 19


def test_length_truncation_is_continued(monkeypatch) -> None:
    class TruncationModel(LanguageModel):
        name = "truncation-model"
        calls = 0

        def stream(self, messages):
            TruncationModel.calls += 1
            if TruncationModel.calls == 1:
                self.last_finish_reason = "length"
                yield "加盟第一步是在线申请"
                return
            self.last_finish_reason = "stop"
            yield "，随后签约培训。\nCITED: "

    TruncationModel.calls = 0
    monkeypatch.setattr("app.qa.routes.current_model", lambda: TruncationModel())
    db = SessionLocal()
    merchant = Merchant(name="截断加盟店", site="https://join-trunc.example/", industry="餐饮", city="深圳")
    db.add(merchant)
    db.flush()
    library = KnowledgeLibrary(merchant_id=merchant.id)
    db.add(library)
    db.flush()
    db.add(
        KnowledgeItem(
            library_id=library.id,
            kind="faq",
            content="加盟第一步是在线申请，随后签约培训。",
            evidence="加盟流程：在线申请，签约培训。",
            review_status="pending",
            trust_status="extracted",
            source_url="https://join-trunc.example/join",
            section_title="加盟流程",
        )
    )
    db.commit()
    merchant_id = merchant.id
    db.close()
    try:
        created = client.post("/api/qa/conversations", json={"merchant_id": merchant_id})
        conversation_id = created.json()["id"]
        events = _ask(conversation_id, "如何加盟")
        done = next(data for name, data in events if name == "done")
        tokens = "".join(data["text"] for name, data in events if name == "token")
        assert TruncationModel.calls == 2
        assert "在线申请" in done["content"]
        assert "签约培训" in done["content"]
        assert "因长度限制被截断" not in done["content"]
        assert "签约培训" in tokens
        assert done.get("timings", {}).get("llm_continues") == 1
    finally:
        _drop(merchant_id)


def test_reasoner_budget_beats_chat_default() -> None:
    from app.llm.openai_compat import OpenAICompatibleModel

    reasoner = OpenAICompatibleModel("https://api.deepseek.com", "k", "deepseek-reasoner", 10, 4096)
    chat = OpenAICompatibleModel("https://api.deepseek.com", "k", "deepseek-chat", 10, 4096)
    assert reasoner._payload([], False)["max_tokens"] == 8192
    assert chat._payload([], False)["max_tokens"] == 4096


