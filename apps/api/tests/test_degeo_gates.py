"""Controlled examples. Expected decisions are engineering fixtures, not human labels."""

import json
from pathlib import Path

import pytest

from app.degeo.actions import instantiate
from app.degeo.judge import judge
from app.degeo.replay_export import docs_from_export, match_question
from app.degeo.tasks import fingerprint, priority_summary


QUESTION = "型号 ZX-170 对应什么产品？"
SITE = "示例轨道插座 ZX-170"
KB = "ZX-170 是轨道插座。"


def decide(site=SITE, kb=KB, question=QUESTION, status="completed", hit=True, **metadata):
    passages = [{"id": "p", "source_url": "https://example.test/catalog", "content": site}] if site else []
    items = [{
        "id": "k", "kind": "products", "content": kb, "source_class": "manual",
        "review_status": "confirmed", "freshness_status": "fresh", **metadata,
    }] if kb else []
    docs = docs_from_export({"evidence_sources": {"page_passages": passages, "knowledge_items": items}})
    dual = match_question(question, *docs)
    dual["retrieved_kb_ids"] = ["k"] if hit else ["unrelated"]
    crawl = {"status": status, "pages_ok": int(bool(site)), "bounded": True}
    result = judge(question=question, dual=dual, crawl=crawl, retrieve_score=0.99,
                   retrieve_ids=[], extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(question=question, dual=dual, crawl=crawl, judge_out=result,
                          diagnosis={}, exposure={"valid_n": 4, "mention_n": 4})
    return result, dual, actions




@pytest.mark.parametrize("meta", [
    {"review_status": "pending"}, {"review_status": "needs_review"}, {"review_status": "rejected"},
    {"freshness_status": "stale"}, {"freshness_status": "aging"}, {"trust_status": "conflict"},
])
def test_unsafe_kb_never_routes_to_publication(meta):
    result, dual, actions = decide(site="关于我们", **meta)
    assert not result["sufficient"]
    assert dual["kb_doc"]["reject_reasons"]
    assert actions[0]["abc"] == "C"


def test_duplicate_not_an_independent_source():
    result, dual, _ = decide(source_url="https://example.test/catalog#excerpt")
    assert result["verdict"] == "covered"
    assert dual["duplicate_layers"] and dual["independent_source_n"] == 1
    assert dual["kb_doc"]["duplicate"]


def test_conflicting_and_wrong_facts_abstain():
    result, dual, actions = decide(site="客服电话 400-010-1000", kb="客服电话 400-010-2000", question="客服电话是多少？")
    assert not result["sufficient"] and "冲突" in result["uncertainty"]["reason"]
    assert actions[0]["abc"] == "C"
    for site, question in [
        ("产品型号 ZX-171 是轨道插座。", QUESTION),
        ("营业时间请联系门店", "营业时间是什么？"),
        ("2017年获奖", "公司是哪一年成立？"),
        ("全国热线 400-010-1000", "客服邮箱是什么？"),
        ("宁波荣誉奖。上海消费者反馈服务很好。", "品牌在宁波的口碑如何？"),
        ("口碑好，评分高，人人喜爱。", "品牌口碑怎么样？"),
        ("客服电话 400-010-1000", "客服电话和营业时间是什么？"),
        ("轨道插座 ZX-170 了解更多 墙壁开关 16A HA20", "型号 ZX-170 额定参数是什么？"),
    ]:
        assert not decide(site=site, kb="", question=question)[0]["sufficient"]


def test_priority_uses_maximum_not_first_finisher():
    rows = []
    for i, mentions in enumerate([2, 2, 0]):
        question = f"测试{i}品牌口碑怎么样？"
        actions = instantiate(question=question, dual={"claim_class": "reputation"}, crawl={}, diagnosis={},
                              judge_out={"label": "insufficient", "scene_kind": "reputation", "verdict": "theme_only"},
                              exposure={"valid_n": 2, "mention_n": mentions})
        item = next(a for a in actions if a["type"] == "investigate")
        rows.append({**item, "question": question, "valid_n": 2, "mention_n": mentions})
    assert [row["priority"] for row in rows] == [8, 8, 36]
    assert priority_summary(rows, "investigate") == priority_summary(rows[::-1], "investigate")
    assert priority_summary(rows, "investigate")["priority"] == 36
    assert not priority_summary(rows, "investigate")["priority_detail"]["observed"]
    assert fingerprint("A", "fix_meta", "x", "a" * 200) != fingerprint("A", "fix_meta", "x", "a" * 201)


SITE_CHANGE_KEYS = (
    "schema", "target_url", "target_region", "change_type", "suggested_content", "original_facts",
    "evidence_sources", "review_status", "objective", "implementation_conditions", "acceptance_criteria", "auto_publish",
)


def assert_site_contract(change: dict) -> None:
    assert change["schema"] == "site-change-v1"
    assert set(SITE_CHANGE_KEYS).issubset(change)
    assert change["auto_publish"] is False
    assert change["target_region"]
    assert change["original_facts"]
    assert change["evidence_sources"]
    assert change["implementation_conditions"]
    assert change["acceptance_criteria"]


@pytest.mark.parametrize(("case", "inputs", "verdict", "action"), [
    ("1", {}, "covered", "do_not_act"),
    ("2", {"kb": ""}, "extract_gap", "fix_extract"),
    ("3", {"site": "联系我们，咨询其他信息。"}, "missing_site", "publish_on_site"),
    ("4", {"site": "型号 ZX-170 产品展示，敬请期待", "kb": ""}, "theme_only", "investigate"),
    ("5", {"site": "今天晴朗，明天多云。", "kb": ""}, "insufficient", "investigate"),
    ("6", {"status": "failed", "site": "", "kb": ""}, "crawl_gap", "recrawl"),
    ("6b", {"status": "never", "site": "", "kb": ""}, "crawl_gap", "recrawl"),
    ("7", {"hit": False}, "retrieve_gap", "clarify_entity"),
    ("7b", {"hit": False, "site": "关于我们"}, "retrieve_gap", "clarify_entity"),
    ("9", {"question": "型号 ZX-170 对应什么产品，额定参数是什么？"}, "theme_only", "investigate"),
])
def test_ten_gate_taxonomy(case, inputs, verdict, action):
    result, dual, actions = decide(**inputs)
    assert result["verdict"] == verdict
    assert actions[0]["type"] == action
    if action == "publish_on_site":
        assert_site_contract(actions[0]["site_change"])
    if action in {"recrawl", "investigate"}:
        assert not result["sufficient"]
    if inputs.get("question"):
        assert dual["evidence_layers"]["supports_required_facts"]
        assert not dual["evidence_layers"]["sufficient_to_answer"]


def test_cross_category_model_conflict_blocks_publication():
    result, dual, actions = decide(site="轨道插座 ZX-170", kb="ZX-170 是墙壁开关。")
    assert dual["conflict"]
    assert not result["sufficient"]
    assert actions[0]["type"] == "investigate"
    assert not any(item["type"] == "publish_on_site" for item in actions)


def test_negated_product_mapping_is_not_a_fact():
    result, dual, actions = decide(site="关于我们", kb="ZX-170 不是轨道插座。")
    assert not dual["fact_kb"]
    assert result["verdict"] in {"theme_only", "insufficient", "missing_site"}
    assert actions[0]["type"] == "investigate"


def test_kb_only_confirmed_missing_site_contract():
    result, _, actions = decide(site="联系我们，咨询其他信息。", kb="ZX-170 是轨道插座。")
    assert result["verdict"] == "missing_site"
    change = next(item["site_change"] for item in actions if item["type"] == "publish_on_site")
    assert change["target_url"] is None
    assert change["target_region"] == "待定位"
    assert_site_contract(change)


GONGNIU_EXPORT = Path(
    "/cursor/stores/bc-fd847f27-fa9c-4b73-b4ef-ea138d2c487e/uploads/gongniu-v8-report.json"
)


def test_gongniu_user_confirmed_reputation_negatives():
    if not GONGNIU_EXPORT.exists():
        pytest.skip("offline export not mounted")
    payload = json.loads(GONGNIU_EXPORT.read_text(encoding="utf-8"))
    wanted = ("公牛集团在宁波口碑怎么样？", "公牛集团口碑怎么样？")
    runs = [r for r in payload.get("runs") or [] if str(r.get("question_text") or "") in wanted]
    if len(runs) != 2:
        pytest.skip("export shape differs from validation fixture")
    site_docs, kb_docs = docs_from_export(payload)
    for run in runs:
        question = str(run.get("question_text") or "")
        site_docs, kb_docs = docs_from_export(payload)
        dual = match_question(question, site_docs, kb_docs, merchant_name="公牛集团")
        result = judge(
            question=question, dual=dual, crawl={"status": "completed", "pages_ok": len(site_docs), "bounded": True},
            retrieve_score=0.0, retrieve_ids=[], extra_retrieves_left=0, monitor_valid_n=2,
            question_type=str(run.get("question_type") or ""),
        )
        actions = instantiate(question=question, dual=dual, crawl={"status": "completed", "pages_ok": len(site_docs), "bounded": True},
                              judge_out=result, diagnosis={}, exposure={"valid_n": 2, "mention_n": 2})
        assert result["verdict"] in {"theme_only", "insufficient"}
        assert not result["sufficient"]
        assert not any(item.get("type") == "publish_on_site" for item in actions)


def test_tech_contract_and_absent_site_target():
    actions = instantiate(
        question="服务信息？", dual={"site_n": 1}, crawl={"status": "completed"},
        judge_out={"label": "insufficient"}, exposure={"valid_n": 3},
        diagnosis={"ok": True, "final_url": "https://example.test/service", "checks": [
            {"id": "check-id", "key": "meta", "status": "fail", "title": "标题与描述", "score": 0,
             "max_score": 10, "summary": "缺少标题", "suggestion": "核对标题"}]},
    )
    change = next(a["site_change"] for a in actions if a["abc"] == "A")
    assert change["target_url"] == "https://example.test/service" and change["change_type"] == "fix_meta"
    assert change["evidence_sources"] == ["diagnosis_checks:check-id"]
    assert change["review_status"] and not change["auto_publish"]
    assert all("site_change" not in a for a in actions if a["abc"] != "A")
    assert not any(a.get("site_change") for a in decide(site="关于我们", freshness_status="unknown")[2])
