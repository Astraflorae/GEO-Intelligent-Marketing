"""Join verified historical answers with the uniform-punctuation order experiment."""

from functools import lru_cache

from . import case_order_reading as reading, case_order_report as report, case_questions as qa
from .evaluation_io import _parse


BASE = qa.BASE / "order"
RELEASE = "6658717c7c0631966a340acd417aad7e746c8a078ecd0b609b848fd6761dd26b"
FILES = ("mixed.json", "uniform.json", "reader-a.json", "reader-b.json", "summary.json")


def _project(row, state, cases):
    sources = []
    for source in row["sources"]:
        item = cases[source["id"]]
        sources.append(dict(citation_id=source["citation_id"], text=source["text"],
                            target=source["id"] == row["case_id"], title=item["title"],
                            url=item["source_url"], author=item["source_author"], source_title=item["source_title"]))
    target = sources[row["position"] - 1]
    qa.require(target["target"] and target["citation_id"] == f"S{row['number']}", "incorrect target mapping")
    keys = ("ordinal", "text", "position", "number", "answer", "status", "reason", "usage",
            "prompt_hash", "target_marker")
    return dict(sources=sources, target_rank=row["position"], reading=state,
                **{k: row[k] for k in keys})


@lru_cache(maxsize=1)
def _verified(contents, release):
    # Use the exact bytes as the cache key. A replaced or removed file must not
    # silently keep its predecessor's AI labels on screen.
    first, uniform, a, b, saved = (_parse(raw.decode("utf-8-sig")) for raw in contents)
    packets, readers = [first, uniform], [a, b]
    qa.require(qa.digest([packets, readers]) == release, "changed order study")
    bundle = report.data(*packets)
    stats = report.summary(bundle)
    checks = reading.review(packets, bundle, readers)
    stats["developer_checks"] = checks
    qa.require(qa.digest(stats) == qa.digest(saved), "changed order summary")

    cases = {item["id"]: item for item in bundle["cases"]}
    groups = {}
    for row, check in zip(bundle["cells"], checks["cells"], strict=True):
        if row["uniform"]:
            key = (row["case_id"], row["kind"], row["question"])
            groups.setdefault(key, []).append(_project(row, check["state"], cases))
    return uniform["run_hash"], groups


def _match(record, cells):
    # Several unchanged controls share one prompt. Match each original response
    # independently, including its exact source order, labels and text.
    matches = [cell for cell in cells if cell["prompt_hash"] == record["prompt_hash"]]
    qa.require(len(matches) == 1, "ambiguous order replay")
    cell = matches[0]
    qa.require(all(cell[k] == record[k] for k in ("answer", "status", "reason", "sources", "target_rank")),
               "historical answer differs from replay")
    return {**record, **{k: cell[k] for k in ("ordinal", "number", "target_marker", "reading")}}


def enrich(case_id, original):
    """Create a new view without ever updating either verified cache in place."""
    run_hash, groups = _verified(tuple((BASE / name).read_bytes() for name in FILES), RELEASE)
    questions = []
    for question in original["questions"]:
        cells = groups[case_id, question["kind"], question["question"]]
        records = [_match(record, cells) for record in question["records"]]
        questions.append({**question, "records": records, "order": dict(run_hash=run_hash, cells=cells)})
    return {**original, "questions": questions}
