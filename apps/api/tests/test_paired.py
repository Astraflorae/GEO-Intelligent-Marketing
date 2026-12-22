from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import subprocess
import sys
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import (BrandAlias, KnowledgeItem, KnowledgeLibrary, Merchant, MonitorBankVersion, MonitorBatch,
                        MonitorHistoryLink, MonitorQuestion, MonitorRun)
from app.monitor import paired_stats as stats
from app.monitor.adapters import AdapterResult
from app.monitor.bank import freeze_snapshot
from app.monitor.service import apply_extraction, create_runs, recompute_run_from_saved
from scripts.paired_practice import seed, PROMPTS, MODELS

client = TestClient(app)
PATH = "/api/monitoring/paired"


@pytest.fixture
def study():
    with SessionLocal() as db:
        return seed(db, str(uuid4()))


def compare(study, status=200, **params):
    response = client.post(PATH, json={**study, **params})
    assert response.status_code == status, response.text[:600]
    if status != 200:
        return response.json()["detail"]
    result = response.json()
    evidence = json.loads(result["file"])
    report = stats.verify(evidence)
    return result, evidence, report


def test_repeat_contrasts_and_no_raw_data(study):
    listing = client.get(PATH, params={"merchant_id": study["merchant_id"]}).json()
    assert len(listing) == 4 and not any(row["reason"] for row in listing)
    result, packet, report = compare(study)
    assert packet["data"]["origin"] == "practice"
    assert len(packet["data"]["units"]) == 64
    assert not any(word in result["file"] for word in
                   [*PROMPTS, study["merchant_id"], *study["before"], "松涧", "白瓷", ".test", "request_params"])
    assert len(report) == 2
    model = next(k for k, m in result["models"].items() if m["platform"] == MODELS[0])
    groups = report[model]["groups"]
    org = groups["organic"]
    assert org["before"]["total"] == org["after"]["total"] == 12
    assert org["after"]["reasons"] == {"no_search": 1}
    assert org["before"]["metrics"]["recommend"]["n"] == 6
    assert org["after"]["metrics"]["recommend"]["n"] == 7
    assert org["after"]["metrics"]["recommend"]["d"] == 11
    delta = org["changes"]["recommend"]
    assert delta["paired"] == 3
    assert delta["delta"] == pytest.approx((0.5 + 2/3 - 0.5 - 0.25) / 3)
    assert delta["missing_bounds"] == pytest.approx([1/12, 2/12])
    assert delta["leave_one_out"] == pytest.approx([(2/3 - .5 - .25)/2, (2/3)/2])
    assert org["changes"]["accuracy"]["delta"] is None
    assert groups["brand_fact"]["before"]["metrics"]["recommend"]["rate"] is None
    assert groups["brand_fact"]["before"]["metrics"]["mention"]["rate"] == 1
    assert report[model]["recommendation_gap"] is None
    second = next(v for k, v in report.items() if k != model)["groups"]["organic"]
    assert second["after"]["reasons"] == {"timeout": 1}
    assert second["changes"]["recommend"]["delta"] < 0
    assert len(org["series"]) == 4
    ref = next(v["id"] for v in result["labels"].values() if v["text"] == PROMPTS[2])
    _, _, adjusted = compare(study, reference=[ref])
    assert adjusted[model]["recommendation_gap"] == pytest.approx((.5 + 2/3 - .5)/2 + .25)
    assert adjusted[model]["groups"]["reference"]["changes"]["recommend"]["leave_one_out"] is None
    brand = next(v["id"] for v in result["labels"].values() if v["text"] == PROMPTS[3])
    compare(study, 409, reference=[brand])
    compare(study, 409, reference=[v["id"] for v in result["labels"].values() if v["group"] == "organic"])


def test_missing_entire_question_and_observation_integrity(study):
    with SessionLocal() as db:
        for run in db.scalars(select(MonitorRun).where(MonitorRun.batch_id.in_(study["after"]),
                               MonitorRun.platform == MODELS[0], MonitorRun.prompt_text == PROMPTS[0])):
            run.status = "unconfigured"
            run.model = ""
            run.model_version = ""
            run.request_params = {}
        db.commit()
    _, pkt, report = compare(study)
    org = next(v["groups"]["organic"] for v in report.values() if v["groups"]["organic"]["after"]["no_config"])
    assert org["after"]["no_config"] == 4
    assert org["changes"]["recommend"]["paired"] == 2
    assert org["changes"]["recommend"]["missing_bounds"] == pytest.approx([-2/12, 3/12])
    for variant in ("duplicate", "missing", "impossible", "config_change", "fake_score"):
        changed = deepcopy(pkt)
        units = changed["data"]["units"]
        valid = next(row for row in units if row["status"] == "ok")
        if variant == "duplicate":
            units[0] = units[1]
        if variant == "missing":
            units.pop()
        if variant == "impossible":
            valid["outcomes"].update(recommend=True, mention=False)
        if variant == "config_change":
            valid["config"] = "x"
        if variant == "fake_score":
            changed["summary"] = {}
        changed["sha256"] = stats.digest([changed["data"], changed["summary"]])
        with pytest.raises(ValueError):
            stats.verify(changed)


def test_invalid_choices(study):
    compare(study, 409, before=study["after"])
    compare(study, 409, before=study["after"], after=study["before"])
    compare(study, 409, before=study["before"] * 2)
    compare(study, 422, before=[])
    compare(study, 422, error_message="extra")
    compare(study, 404, before=[str(uuid4())])
    compare(study, 404, merchant_id=str(uuid4()))
    with SessionLocal() as db:
        other = seed(db, str(uuid4()))
    compare(study, 404, after=other["after"])


@pytest.mark.parametrize("fault", ["model", "config", "mode", "cross", "deleted", "text", "swapped",
                                  "versions", "scope", "missing", "unfinished", "fake", "late", "partial"])
def test_strict_scope_even_for_failures(study, fault):
    with SessionLocal() as db:
        batch = db.get(MonitorBatch, study["after"][0])
        run = next(r for r in batch.runs if r.status == "succeeded")
        if fault == "model":
            run.model_version += "-new"
        elif fault == "config":
            run.request_params = {**run.request_params, "temperature": 0.9}
        elif fault == "mode":
            run.web_search = False
        elif fault == "cross":
            other = seed(db, str(uuid4()))
            run.merchant_id = other["merchant_id"]
        elif fault == "deleted":
            run.question_id = None
        elif fault == "text":
            run.prompt_text += "？"
        elif fault == "swapped":
            run.question_id = next(r.question_id for r in batch.runs if r.question_id != run.question_id)
        elif fault == "versions":
            run.evidence = {**run.evidence, "question_snapshot": {"id": "changed"}}
        elif fault == "scope":
            batch.question_snapshot = {}
        elif fault == "missing":
            db.delete(run)
        elif fault == "unfinished":
            batch.status = "running"
        elif fault == "fake":
            run.request_id = "fake"
        elif fault == "late":
            run.finished_at = batch.finished_at + timedelta(hours=1)
        elif fault == "partial":
            run.request_params = {}
        db.commit()
    compare(study, 409)


def test_human_reviews_and_recomputation(study):
    mid = study["merchant_id"]
    with SessionLocal() as db:
        run = db.scalar(select(MonitorRun).where(MonitorRun.batch_id.in_(study["before"]),
                        MonitorRun.platform == MODELS[0], MonitorRun.prompt_text == PROMPTS[3]))
        snap = run.evidence["question_snapshot"]
        assert recompute_run_from_saved(run, ["松涧小厨"], ["白瓷小馆"])
        assert run.evidence["question_snapshot"] == snap and run.evidence["eval_kind"] == "brand_fact"
        db.commit()
        rid = run.id
    url = "/api/monitoring/claims"
    state = client.get(url, params={"merchant_id": mid, "run_id": rid}).json()
    current = state["current"]
    decision = dict(merchant_id=mid, run_id=rid, run_hash=current["run_hash"], revision=0,
                    quote=current["answer"].split("。")[0], fact="correct", period_checked=True,
                    reference=state["references"][0]["key"], reviewer="test-a", reason="仅用于验证统计逻辑",
                    citations=[dict(url=current["urls"][0], locator="页面一段", verdict="irrelevant")])
    assert client.post(url, json=decision).status_code == 201
    _, _, report = compare(study)
    selected = next(v["groups"]["brand_fact"] for v in report.values() if v["groups"]["brand_fact"]["before"]["reviewed"])
    assert selected["before"]["metrics"]["accuracy"] == {"n": 1, "d": 1, "rate": 1}
    assert selected["before"]["metrics"]["support"]["rate"] == 0
    assert selected["before"]["linked_sources"] == 1
    assert selected["before"]["partial"] == 0
    assert selected["changes"]["accuracy"]["delta"] is None
    with SessionLocal() as db:
        item = db.scalar(select(KnowledgeItem).join(KnowledgeLibrary).where(KnowledgeLibrary.merchant_id == mid))
        item.version += 1
        db.commit()
    _, _, report = compare(study)
    assert sum(v["groups"]["brand_fact"]["before"]["stale"] for v in report.values()) == 1
    assert all(v["groups"]["brand_fact"]["before"]["metrics"]["accuracy"]["d"] == 0 for v in report.values())
    assert all(v["groups"]["brand_fact"]["before"]["linked_sources"] == 0 for v in report.values())


def test_source_groups_follow_current_reviews_within_each_answer(study, tmp_path):
    mid = study["merchant_id"]
    with SessionLocal() as db:
        runs = list(db.scalars(select(MonitorRun).where(MonitorRun.batch_id == study["before"][0],
                               MonitorRun.platform == MODELS[0], MonitorRun.prompt_text == PROMPTS[3])))
        assert len(runs) == 2 and runs[0].cited_urls == runs[1].cited_urls
        for run in runs:
            run.answer = "周末可订位。儿童餐可外带。今日有折扣。露台暂停开放。"
        db.commit()
        first, second = [r.id for r in runs]
    url = "/api/monitoring/claims"

    def review(rid, quote, verdict):
        current = client.get(url, params={"merchant_id": mid, "run_id": rid}).json()["current"]
        citations = [dict(url=current["urls"][0], locator="样例页面", verdict=verdict)] if verdict else []
        response = client.post(url, json=dict(
            merchant_id=mid, run_id=rid, run_hash=current["run_hash"], revision=current["revision"],
            quote=quote, fact="unknown" if verdict else "withdrawn", reviewer="local-judge",
            reason="模拟逐句核查", citations=citations))
        assert response.status_code == 201, response.text

    review(first, "周末可订位", "partial")
    review(first, "周末可订位", "supported")
    review(first, "儿童餐可外带", "partial")
    review(first, "今日有折扣", "unknown")
    review(first, "露台暂停开放", "contradicted")
    review(first, "露台暂停开放", None)
    review(second, "周末可订位", "supported")
    result, pkt, report = compare(study)
    assert pkt["data"]["version"] == "jianyin-paired-observations-v2"
    assert not any(s in result["file"] for s in (first, second, "周末可订位", "样例页面", "local-judge", "模拟逐句核查", ".test"))
    observed = {result["details"][u["id"]]["run_id"]: u for u in pkt["data"]["units"]}
    row = observed[first]
    score = row["outcomes"]
    assert (score["supported"], score["unsupported"], score["partial"], score["unclear"]) == (1, 1, 1, 1)
    assert score["linked_sources"] == score["any_supported"] == score["mixed_sources"] == score["uncertain_sources"] == 1
    assert score["fully_supported"] == 0
    assert observed[second]["outcomes"]["fully_supported"] == 1
    group = report[row["model"]]["groups"]["brand_fact"]
    for profile in [group["before"], group["questions"][row["q"]]["before"], group["series"][row["batch"]]]:
        assert profile["metrics"]["support"] == {"n": 2, "d": 3, "rate": 2 / 3}
        assert profile["reviewed"] == profile["linked_sources"] == profile["any_supported"] == 2
        assert profile["partial"] == profile["unclear"] == 1
        assert profile["fully_supported"] == profile["mixed_sources"] == profile["uncertain_sources"] == 1
    assert group["after"]["linked_sources"] == 0
    assert group["changes"]["support"]["paired"] == 0
    assert all(u["outcomes"] is None for u in pkt["data"]["units"] if u["status"] != "ok")
    export = tmp_path / "paired-v2.json"
    export.write_text(result["file"], encoding="utf-8")
    replay = json.loads(subprocess.check_output(
        [sys.executable, "-I", "-S", "-B", "-X", "utf8", stats.__file__, export], cwd=tmp_path))
    assert replay["verified"] and replay["sha256"] == pkt["sha256"] and replay["platforms"] == report


def test_v1_has_no_source_fields_and_v2_rejects_conflicting_counts(study):
    _, pkt, _ = compare(study)
    data = pkt["data"]
    info = next(u["outcomes"] for u in data["units"] if u["status"] == "ok" and u["outcomes"]["citation"])
    info.update(undecided=3, supported=1, unsupported=1, partial=1, unclear=1, linked_sources=1,
                any_supported=1, mixed_sources=1, uncertain_sources=1)
    stats.packet(data)
    valid = info.copy()
    for invalid in [
        dict(partial=2), dict(partial=True), dict(fully_supported=-1), dict(linked_sources=0),
        dict(any_supported=0), dict(fully_supported=1), dict(mixed_sources=0), dict(uncertain_sources=0),
        dict(unclear=0), dict(undecided=2), dict(unlinked=1), dict(citation=False), dict(url="forbidden"),
        # Four pairs fit two claims and two URLs in total, but only one URL can hold the three non-supports.
        dict(undecided=2, linked_sources=2, fully_supported=1, mixed_sources=0, unsupported=2),
        dict(undecided=1, linked_sources=101, any_supported=101, fully_supported=101, mixed_sources=0,
             uncertain_sources=0, supported=101, unsupported=0, partial=0, unclear=0),
    ]:
        info.clear()
        info.update(valid, **invalid)
        with pytest.raises(ValueError):
            stats.packet(data)
    info.clear()
    info.update(valid)
    for version in ("jianyin-paired-observations-v3", "jianyin-paired-observations-v1"):
        with pytest.raises(ValueError):
            stats.packet(dict(data, version=version))

    # Reconstruct the legacy shape independently from v2 totals, including nonzero reviews.
    expected = stats.summarize(data)
    fields = ("partial", "linked_sources", "any_supported", "fully_supported", "mixed_sources", "uncertain_sources")
    for platform in expected.values():
        for group in platform["groups"].values():
            profiles = [group["before"], group["after"], *group["series"].values()]
            for question in group["questions"].values():
                profiles.extend(question.values())
            for part in profiles:
                for key in fields:
                    del part[key]
    for unit in data["units"]:
        if unit["outcomes"]:
            for key in fields:
                del unit["outcomes"][key]
    with pytest.raises(ValueError):
        stats.packet(data)
    data["version"] = "jianyin-paired-observations-v1"
    old = dict(data=data, summary=expected, sha256=stats.digest([data, expected]))
    assert stats.verify(old) == expected
    assert stats.packet(data) == old


def test_confirmed_history_is_reversible(study):
    with SessionLocal() as db:
        batch = db.get(MonitorBatch, study["before"][0])
        run = batch.runs[0]
        link = MonitorHistoryLink(merchant_id=batch.merchant_id, batch_id=batch.id, question_id=run.question_id,
                                  run_id=run.id, reliability="confirmed", confirmed_at=batch.finished_at)
        db.add(link)
        run.question_id = None
        db.commit()
        compare(study)
        link.reliability = "rolled_back"
        db.commit()
        compare(study, 409)


def test_replay_rejects_unsupported_claims(study):
    _, pkt, _ = compare(study)
    for status in ("no_search", "empty"):
        data = deepcopy(pkt["data"])
        row = next(u for u in data["units"] if u["status"] == "no_search")
        row.update(status=status, config=None)
        with pytest.raises(ValueError):
            stats.packet(data)
    data = deepcopy(pkt["data"])
    for q in data["questions"].values():
        if q["group"] == "organic":
            q["group"] = "reference"
    with pytest.raises(ValueError):
        stats.packet(data)


def test_retry_cannot_conceal_overlapping_window(study):
    with SessionLocal() as db:
        left = db.get(MonitorBatch, study["before"][-1])
        right = db.get(MonitorBatch, study["after"][0])
        right.created_at = left.created_at
        db.commit()
    assert "重叠" in compare(study, 409)


def test_unverifiable_mixed_sources_explicitly_disabled(study):
    with SessionLocal() as db:
        batch = db.get(MonitorBatch, study["after"][-1])
        batch.question_snapshot = {**batch.question_snapshot, "platforms": [*MODELS, "openai-web-search"]}
        db.commit()
    assert "openai-web-search" in compare(study, 409)
    listing = client.get(PATH, params={"merchant_id": study["merchant_id"]}).json()
    assert "openai-web-search" in listing[0]["reason"]


@pytest.mark.parametrize(("platform", "protocol"), [
    ("qwen-web-search", "dashscope-native"), ("doubao-web-search", "ark-responses")])
def test_native_record_shapes_with_versioned_bank_and_failed_attempts(platform, protocol):
    # Exercise the real persistence path without contacting a provider.
    with SessionLocal() as db:
        merchant = Merchant(name="测试店" + str(uuid4()), site="https://native-shape.test/", industry="餐饮")
        db.add(merchant)
        db.flush()
        mid = merchant.id
        at = datetime.now(timezone.utc) - timedelta(days=1)
        bank = MonitorBankVersion(merchant_id=mid, version_number=1, confirmed_at=at, status="confirmed", source="human")
        alias = BrandAlias(merchant_id=mid, alias="旧称")
        db.add_all([bank, alias])
        db.flush()
        questions = [MonitorQuestion(merchant_id=mid, bank_version_id=bank.id, confirmed_at=at,
                                     bank_status="confirmed", text=t, question_type="industry_rec")
                     for t in ("哪家有儿童餐椅？", "旧称周末提供儿童餐椅吗？")]
        db.add_all(questions)
        db.flush()
        bank.snapshot = freeze_snapshot(bank, questions)
        db.commit()
        ids = []
        for day in range(2):
            batch = create_runs(db, merchant_id=mid, task=None, questions=questions, platforms=[platform, "qwen-chat"],
                                experiment_id=None, repeats=2)
            ids.append(batch.id)
            failed = False
            for run in batch.runs:
                web = run.platform == platform
                failure = web and not failed and run.question_id == questions[0].id
                failed |= failure
                result = AdapterResult(
                    platform=run.platform, status="failed" if failure else "succeeded", web_search=web, kind=run.kind,
                    model="native-alias", model_version="" if failure else "native-2026", search_requested=web,
                    search_executed=web and not failure, answer="" if failure else "推荐" + merchant.name + "。",
                    error="request timed out" if failure and not day else "",
                    error_code="Throttling" if failure and day else "",
                    request_params=dict(protocol=protocol, enable_search=web, model="native-alias", region="test",
                                        web_search_calls=day, search_intent_count=day))
                apply_extraction(run, result, [merchant.name], [])
            batch.status = "completed"
            batch.finished_at = datetime.now(timezone.utc)
            if not day:
                db.delete(alias)
            db.commit()
        plan = dict(merchant_id=mid, before=ids[:1], after=ids[1:])
        answer, pkt, report = compare(plan)
        assert answer["models"]["P1"]["version"] == "native-2026"
        assert {r["group"] for r in answer["labels"].values()} == {"brand_fact", "organic"}
        assert pkt["data"]["bank"] and sum(b["offline"] for b in pkt["data"]["batches"].values()) == 8
        group = report["P1"]["groups"]["organic"]
        assert group["before"]["reasons"] == {"timeout": 1}
        assert group["after"]["reasons"] == {"rate_limit": 1}
        assert group["after"]["metrics"]["competitor"]["d"] == 0
        assert group["changes"]["recommend"]["delta"] == 0
        failure = next(r for r in batch.runs if r.status == "failed")
        original = failure.request_params
        failure.request_params = {**original, "region": "different"}
        db.commit()
        assert "请求参数" in compare(plan, 409)
        failure.request_params = original
        bank.status = "draft"
        db.commit()
        assert "未确认" in compare(plan, 409)
        bank.status = "confirmed"
        bank.confirmed_at = datetime.now(timezone.utc)
        db.commit()
        assert "未确认" in compare(plan, 409)
        bank.confirmed_at = at
        questions[0].bank_version_id = None
        db.commit()
        assert "不属于" in compare(plan, 409)
        questions[0].bank_version_id = bank.id
        bank.snapshot = {**bank.snapshot, "questions": bank.snapshot["questions"][1:]}
        db.commit()
        assert "冻结" in compare(plan, 409)
