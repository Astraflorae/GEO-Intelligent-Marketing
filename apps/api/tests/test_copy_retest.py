import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.research import review
from app.research.copy_retest import _retrieve, _spans, retest


def test_retest_http_replays_each_decision_before_ranking():
    client = TestClient(app)
    url = "/api/research/review/retest"
    material, records = _checked(3, "accept", undo=True)
    response = client.post(url, json=dict(material=material, records=records)).raise_for_status()
    assert response.json() == retest(material, records)
    assert "acceptance_receipt" not in response.text
    records[0]["after"]["text"] += "未经审核的补充。"
    assert client.post(url, json=dict(material=material, records=records)).status_code == 409
    report = review.samples()[1]
    diagnosis = dict(material=report.model_dump(), preview=review.preview(report))
    assert client.post(url, json=diagnosis).status_code == 422


def _checked(index, action, undo=False):
    item = review.samples(extended=True)[index]
    args = dict(material=item, reviewer="tester", preview_id=review.preview(item)["preview_id"])
    first = review.decide(review.Decision(**args, action=action))
    records = [first]
    if undo:
        records.append(review.decide(review.Decision(
            **args, action="undo", candidate_hash=first["after"]["hash"],
            candidate_text=first["after"]["text"], acceptance_receipt=first["acceptance_receipt"],
        )))
    result = review.replay(review.Replay(material=item, records=records))
    return result["material"].model_dump(), result["records"]


@pytest.mark.parametrize("index", [0, 3, 4, 5])
def test_local_bm25_on_checked_restaurant_and_mouse_copies(index):
    material, records = _checked(index, "accept", undo=True)
    result = retest(material, records)
    assert result["method"] == "BM25" and result["question"] == material["question"]
    before, after, restored = result["rows"]
    assert before["stage"] == "before" and after["stage"] == "after"
    assert restored == {**before, "stage": "restored"}
    assert before["contains_quote"] is False and after["contains_quote"] is True
    assert before["count"] == 2 and after["count"] == 3
    assert after["hit"]["text"] == material["case"]["evidence"]["evidence_span"]["quote"]
    for row in result["rows"]:
        hit = row["hit"]
        assert row["ties"] == 1 and hit["score"] > 0
        assert hit["text"] == records[-1][row["stage"]]["text"][hit["start"]:hit["end"]]


def test_rejected_copy_does_not_include_proposed_text_or_supplied_scores():
    material, records = _checked(0, "reject")
    result = retest(material, records)
    before, after = result["rows"]
    assert before["contains_quote"] is False and after == {**before, "stage": "after"}
    # The HTTP layer rejects changes on replay. The retriever itself only consumes
    # the checked question and version texts. No unindexed evidence enters ranking.
    records[0]["after"].update(score=1000, matches=["儿童餐椅"], exact_quote=True)
    material["case"]["evidence"]["source_text"] = "与目标页无关的内容。"
    assert retest(material, records) == result


def test_score_ties_include_all_original_occurrences_and_keep_first_raw_offset():
    text = "🍃\r\n  店Ａ。店B。店A。店B。"
    count, hit, ties = _retrieve(text, "店")
    assert count == ties == 4
    assert hit["text"] == "店Ａ。" and hit["start"] == 5 and hit["end"] == 8
    assert hit["score"] == _retrieve("店A。店B。", "店")[1]["score"]
    # The BM25 default depth must not truncate the count of tied first places.
    assert _retrieve("".join(f"店{i}。" for i in range(42)), "店")[2] == 42


def test_only_literal_complete_quote_in_first_hit_counts():
    material, records = _checked(0, "accept")
    evidence = material["case"]["evidence"]
    evidence["evidence_span"]["quote"] = "周末儿童餐椅数量为６把。"
    after = retest(material, records)["rows"][1]
    assert after["hit"]["text"] == "周末儿童餐椅数量为6把。"
    assert after["contains_quote"] is False
    # A verbatim but unrelated passage elsewhere must not count or affect the query.
    evidence["evidence_span"]["quote"] = "到店可借用小朋友的高脚椅。"
    assert retest(material, records)["rows"][1] == after


def test_no_fallback_when_no_match_or_no_indexable_content():
    assert _retrieve("？！。❤️\n", "儿童餐椅") == (0, None, 0)
    assert _retrieve("售后须知。", "儿童餐椅") == (1, None, 0)
    assert _retrieve("售后须知。", "？") == (1, None, 0)


def test_long_sentence_windows_overlap_without_crossing_sentence_boundaries():
    text = "甲" * 255 + "无线鼠标" + "丙" * 222 + "。\n  蓝牙5.2。"
    assert list(_spans(text)) == [(0, 256), (224, 480), (448, 482), (485, len(text))]
    count, hit, ties = _retrieve(text, "无线鼠标")
    assert (count, ties) == (4, 1)
    assert hit["text"] == text[224:480]
    assert _retrieve(text, "5.2")[1]["text"] == "蓝牙5.2。"
    assert list(_spans("甲" * 256)) == [(0, 256)]


def test_excess_fragmentation_is_rejected_instead_of_silently_truncating():
    with pytest.raises(ValueError, match="fragment limit"):
        _retrieve("甲。" * 4097, "甲")
    with pytest.raises(ValueError, match="reviewed copy"):
        retest({}, [])
