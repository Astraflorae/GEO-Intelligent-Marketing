"""Cross-document conditions must never imply cross-store or cross-merchant facts."""

import json
from pathlib import Path

import pytest

from app.degeo.actions import instantiate
from app.degeo.evidence import Doc, match_documents
from app.degeo.judge import judge
from app.degeo.traces import Tracer

LOCATION = "周末营业时间和门店地址是什么？"
FAMILY = "带孩子周六晚上来，需要儿童座椅，几点关门？"


def doc(key, text, kind, *, merchant="one", store="east", **metadata):
    site = key.startswith("s")
    return Doc(key, "page_passages" if site else "knowledge_items", "passage" if site else "item",
               "site" if site else "kb", text, "official_site", "https://sun.test/" + key,
               extra={"merchant_id": merchant, "store_id": store, "item_kind": kind, "review_status": "confirmed",
                      "freshness_status": "fresh", **metadata})


def evidence(service=False):
    rows = []
    for prefix in ("s", "k"):
        rows.append(doc(prefix + "1", "晨星小馆周末营业时间 09:00-21:00。", "hours"))
        rows.append(doc(prefix + "2", "提供儿童高脚椅。" if service else "门店地址位于南风区玉兰路21号。",
                        "faq" if service else "address"))
    return rows


def diagnose(rows, question=LOCATION, retrieved=("k1", "k2"), *, merchant="晨星小馆"):
    tracer = Tracer()
    dual = match_documents(question, [r for r in rows if r.layer == "site"], [r for r in rows if r.layer == "kb"],
                           merchant_name=merchant, tracer=tracer)
    if retrieved is not None:
        dual["retrieved_kb_ids"] = list(retrieved)
    crawl = {"status": "completed", "pages_ok": 2}
    result = judge(question=question, crawl=crawl, dual=dual, retrieve_score=1, retrieve_ids=[],
                   extra_retrieves_left=0, monitor_valid_n=None)
    actions = instantiate(judge_out=result, diagnosis={}, exposure={}, crawl=crawl, dual=dual, question=question)
    assert all(action["type"] != "publish_on_site" and not action["auto_publish"] for action in actions)
    return result, dual, tracer


def test_actual_d06_trace_does_not_drop_second_kb_or_site_evidence():
    base = Path(__file__).resolve().parents[3] / "research/fixtures/diagnosis_dev"
    data = json.loads((base / "inputs.json").read_text(encoding="utf-8"))
    old = json.loads((base / "after.json").read_text(encoding="utf-8"))["traces"]["full"][5]
    assert old["id"] == "d06" and old["verdict"] == "theme_only" and old["retrieved"] == ["a11", "a12"]
    rows = {}
    for layer in ("site", "kb"):
        rows[layer] = [Doc(d["id"], layer, layer, layer, d["text"], "official_site", "https://a.test/" + d["id"],
                           extra={"merchant_id": "a", "freshness_status": "fresh", "item_kind": d.get("kind"),
                                  "review_status": "confirmed"}) for d in data[layer] if d["id"].startswith("a")]
    text = data["questions"][5]["text"]
    dual = match_documents(text, rows["site"], rows["kb"], merchant_name=data["merchants"]["a"])
    assert dual["scope_check"]["basis"] == "corroborated_single_address"
    assert dual["fact_site"] and dual["fact_kb"] and set(dual["evidence_ids"]) == {"a01", "a02", "a11", "a12"}
    assert dual["independent_source_n"] == 1


def test_archived_combined_trace_has_the_same_queries_and_rejects_partial_coverage():
    from scripts import benchmark_diagnosis as bench

    def load(name):
        return json.loads((bench.FIXTURE / (name + ".json")).read_text(encoding="utf-8"))

    old, new = load("after"), load("combined")
    assert (new["inputs_hash"], new["gold_hash"]) == (old["inputs_hash"], old["gold_hash"])
    metrics = bench.replay(new)
    assert metrics["full"]["diagnosis_accuracy"] == bench.ratio(28, 28)
    assert metrics["full"]["evidence_coverage"] == bench.ratio(25, 25)
    for method, traces in new["traces"].items():
        changed = [row["id"] for row, prev in zip(traces, old["traces"][method], strict=True) if row != prev]
        assert changed == ["d06"]
        assert traces[5]["retrieved"] == old["traces"][method][5]["retrieved"]
    partial = new["traces"]["no_graph"][5]
    assert partial["retrieved"] == ["a12"] and partial["verdict"] == "retrieve_gap"
    assert partial["missing_requirements"]["retrieval"] == ["营业时间"]
    partial["verdict"] = "covered"
    data = bench.load_inputs()
    with pytest.raises(ValueError, match="unsupported joint coverage"):
        bench.summarize(data, bench.gold_for(data), new["traces"])
    partial["missing_requirements"]["retrieval"] = []
    with pytest.raises(ValueError, match="incorrect unmet requirements"):
        bench.summarize(data, bench.gold_for(data), new["traces"])


@pytest.mark.parametrize("family", [False, True])
def test_every_requirement_has_its_own_source_and_retrieval_id(family):
    q = FAMILY if family else LOCATION
    rows = evidence(family)
    result, dual, tracer = diagnose(rows, q)
    assert result["verdict"] == "covered" and dual["scope_check"]["basis"] == "store_id"
    assert set(result["evidence_ids"]) == {e["id"] for e in tracer.evidence}
    assert {e["row_id"] for e in tracer.evidence} == {"s1", "s2", "k1", "k2"}
    assert all(r["site_evidence_id"] and r["kb_evidence_id"] for r in result["requirements"])
    for row, slot in [(("k2",), 0), (("k1",), 1)]:
        result, _, _ = diagnose(rows, q, row)
        assert result["verdict"] == "retrieve_gap"
        assert result["missing_requirements"]["retrieval"] == [dual["requirements"][slot]["label"]]
        assert not result["evidence_layers"]["sufficient_to_answer"]
    result, _, _ = diagnose(rows, q, None)
    assert result["next_action"] == "abstain"
    assert result["missing_requirements"]["retrieval"] == [r["label"] for r in dual["requirements"]]


@pytest.mark.parametrize("mutation", ["merchant", "unidentified", "branch", "unnamed", "different_names",
                                      "source", "schedule", "location", "conflict", "unrelated", "extra"])
def test_incompatible_scope_conflict_or_extra_demand_prevents_coverage(mutation):
    rows = evidence()
    question = LOCATION
    if mutation == "merchant":
        rows[1].extra["merchant_id"] = "other"
    if mutation == "unidentified":
        for r in rows:
            r.extra.pop("merchant_id")
    if mutation == "branch":
        rows[-1].extra["store_id"] = "west"
    if mutation == "unnamed":
        rows[-1].extra.pop("store_id")
    if mutation == "different_names":
        rows[0].content = "东街店：" + rows[0].content
        rows[1].content = "南街店：" + rows[1].content
    if mutation == "source":
        for r in rows:
            r.extra.pop("store_id")
        rows[-1].source_url = "https://another.test/info"
    if mutation == "schedule":
        rows[-2].content = "周末营业时间 10:00-20:00。"
    if mutation == "location":
        rows[1].content = "地址位于南风区玉兰路23号。"
    if mutation == "conflict":
        rows[-1].extra["conflict_group_id"] = "dispute"
    if mutation == "unrelated":
        for r in rows:
            r.extra.pop("store_id")
            r.content = r.content.replace("晨星小馆", "")
    if mutation == "extra":
        question = "周末营业时间和门店地址及电话是什么？"
    result, _, _ = diagnose(rows, question)
    assert result["verdict"] not in {"covered", "missing_site"}
    assert result["missing_requirements"]["site"] or result["missing_requirements"]["kb"]


@pytest.mark.parametrize("content", [
    "只在工作日提供儿童座椅。", "工作日提供儿童座椅。", "本店没有儿童座椅。", "欢迎带孩子来用餐。",
    "周末营业时间 09:00-21:00。工作日设有儿童座椅。", "儿童座椅暂停借用。", "提供儿童套餐。",
    "是否提供儿童座椅？", "暂时不提供儿童座椅。",
    "午餐提供儿童椅。", "周六上午提供儿童餐椅。", "据说有儿童座椅。", "提供儿童椅，晚间除外。",
])
def test_family_service_requires_a_positive_in_scope_statement(content):
    rows = evidence(True)
    rows[1].content = rows[3].content = content
    result, _, tracer = diagnose(rows, FAMILY)
    assert result["verdict"] != "covered" and "儿童餐椅" in result["missing_requirements"]["kb"]
    rejected = next(r for r in result["requirements"] if r["key"] == "child_seat")["kb_rejected"]
    assert rejected["evidence_id"] in {e["id"] for e in tracer.evidence}
    assert rejected["reasons"]


@pytest.mark.parametrize("url", [
    "https://sun.test/stores/west/details", "https://sun.test/stores/east/?branch_id=west",
    "https://sun.test/contact", "https://[broken", "https://sun.test/list?storeId=",
])
def test_url_specific_branch_must_be_consistent_and_explicit(url):
    rows = evidence()
    for r in rows:
        r.source_url = "https://sun.test/stores/east/" + r.row_id
    rows[-1].source_url = url
    result, dual, _ = diagnose(rows)
    assert not dual["scope_check"]["linked"] and result["next_action"] == "abstain"


def test_two_family_needs_are_verified_separately():
    rows = evidence(True)
    q = "周末有儿童餐椅和儿童套餐吗？"
    result, _, _ = diagnose(rows, q)
    assert result["missing_requirements"]["site"] == ["儿童餐"]
    assert result["missing_requirements"]["kb"] == ["儿童餐"]
    rows.extend([doc(k, "周末提供儿童套餐。", "faq") for k in ("s3", "k3")])
    result, _, _ = diagnose(rows, q, ("k2", "k3"))
    assert result["verdict"] == "covered"
    assert [r["kb_id"] for r in result["requirements"]] == ["k2", "k3"]


def test_family_visit_uses_concrete_amenity_not_a_promise():
    result, _, _ = diagnose(evidence(True), "周末几点关门，适合带孩子用餐吗？")
    assert result["verdict"] == "covered"
    assert [r["key"] for r in result["requirements"]] == ["hours", "family"]
    assert "不保证实时可用" in result["uncertainty"]["reason"]
    nearby, _, _ = diagnose(evidence(True), "附近哪家适合带孩子用餐，周末营业到几点？")
    assert nearby["scope_check"]["basis"] == "other_constraints"
    assert nearby["next_action"] == "abstain"


@pytest.mark.parametrize("exception", ["周六店休。", "周日不营业。", "周日营业时间 10:00-17:00。"])
def test_partial_weekend_exception_outside_winners_blocks_coverage(exception):
    result, dual, _ = diagnose(evidence() + [doc("s3", exception, "hours")])
    assert dual["conflict"] and result["next_action"] == "abstain"
    result, _, _ = diagnose(evidence() + [doc("s3", "工作日营业时间 10:00-17:00。", "hours")])
    assert result["verdict"] == "covered"


def test_q24_children_and_hours_with_explicit_shared_store_and_disjoint_schedule():
    base = Path(__file__).resolve().parents[3] / "research/fixtures/retrieval"
    data = json.loads((base / "dining.json").read_text(encoding="utf-8"))
    q = next(q["text"] for q in data["queries"] if q["id"] == "q24")
    docs = {d["id"]: d for d in data["evidence"]}
    rows = [doc(prefix + key, docs[key]["text"], docs[key]["kind"]) for prefix in ("s", "k")
            for key in ("a01", "a02", "a08")]
    result, _, _ = diagnose(rows, q, ("ka02", "ka08"), merchant=data["merchants"]["a"])
    assert result["verdict"] == "covered"
    assert {r["kb_id"] for r in result["requirements"]} == {"ka02", "ka08"}


def test_static_facility_does_not_prove_realtime_stock_or_survive_a_negative_counterclaim():
    rows = evidence(True)
    result, _, _ = diagnose(rows, "带孩子用餐，周末一定有儿童座椅吗，几点打烊？")
    assert result["verdict"] != "covered"
    rows.append(doc("s3", "周六暂停提供儿童高脚椅。", "faq"))
    result, dual, _ = diagnose(rows, FAMILY)
    assert dual["conflict"] and result["next_action"] == "abstain"


def test_shared_domain_without_merchant_and_store_links_is_not_enough():
    rows = evidence(True)
    for r in rows:
        r.extra.pop("store_id")
    result, _, _ = diagnose(rows, FAMILY)
    assert result["next_action"] == "abstain"
    for r in rows:
        r.extra["page_id"] = "same-page"
    result, _, _ = diagnose(rows, FAMILY)
    assert result["verdict"] == "covered"


@pytest.mark.parametrize("flag", [{"review_status": "pending"}, {"freshness_status": "stale"},
                                  {"freshness_status": "unknown"}, {"review_status": "rejected"}])
def test_unverified_kb_item_cannot_complete_the_pair(flag):
    rows = evidence()
    rows[-1].extra.update(flag)
    result, dual, _ = diagnose(rows)
    assert result["verdict"] != "covered" and not dual["fact_kb"]
    assert result["missing_requirements"]["kb"] == ["门店地址"]


def test_missing_site_part_keeps_verified_kb_but_does_not_issue_a_composite_patch():
    rows = evidence()
    rows.pop(1)
    result, dual, _ = diagnose(rows)
    assert result["verdict"] == "missing_site"
    assert result["missing_requirements"]["site"] == ["门店地址"]
    assert dual["fact_kb"] and not dual["fact_site"]
