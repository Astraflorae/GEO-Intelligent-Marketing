"""Validate saved AI development labels and rebuild the public sentence-level citation audit."""
import argparse
import csv
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import replay_case_order
from app.research import case_links as audit, case_questions as qa
from app.research.evaluation_io import read_json

READERS = "9c8d0e2c6de6c5e195ed42831c6980410b932a80bf1394da0f0b0a79c9aebf7a"
SUMMARY = "333a5e17ab1214c07d79bb4a4689e28e7a2fe7d92a69b95591af3eff21aa0096"
BUNDLE = "345cd17c0f456dec872b5eba33267fec33b759e3b57e5c5c0269c096b11e4344"


def replay():
    _, original = replay_case_order.replay()
    readers = [read_json(qa.BASE / "links" / f"reader-{key}.json") for key in "ab"]
    qa.require(qa.digest(readers) == READERS, "changed developer votes")
    summary, data = audit.review(original, *readers)
    qa.require(qa.digest(summary) == SUMMARY and qa.digest(data) == BUNDLE, "changed citation audit")
    return summary, data


def table(data):
    # Keep free-form model and source strings in JSON. The CSV indexes the original offsets.
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["round", "ordinal", "case", "question", "version", "position", "target_number",
                     "occurrence", "marker", "marker_start", "marker_end", "sentence_start", "sentence_end",
                     "source", "target", "task", "vote_a", "vote_b", "support", "core", "prompt_hash"])
    for row in data["cells"]:
        for n, link in enumerate(row["links"], 1):
            writer.writerow(["uniform" if row["uniform"] else "mixed", row["ordinal"], row["case_id"],
                             row["kind"], row["text"], row["position"], row["number"], n, link["citation"],
                             link["start"], link["end"], *link["span"], link["source"], int(link["target"]),
                             link["id"], link["a"], link["b"], link["state"], row["reading"]["state"],
                             row["prompt_hash"]])
    return "\ufeff" + stream.getvalue()


def export(folder, summary, data):
    from app.research.case_links_view import render
    content = {"见引-逐句查引用.html": render(summary, data), "occurrences.csv": table(data)}
    for name, value in (("summary.json", summary), ("answers.json", data)):
        content[name] = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    folder.mkdir(parents=True, exist_ok=False)
    for name, text in content.items():
        with (folder / name).open("xb") as out:
            out.write(text.encode("utf8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new directory for the offline reader, JSON and CSV")
    args = parser.parse_args()
    stats, verified = replay()
    if args.out:
        export(args.out, stats, verified)
    print(json.dumps(dict(verified=True, summary_hash=SUMMARY, distinct_tasks=stats["distinct"],
                          disputed_tasks=len(stats["disputed_ids"]), formal_answers=stats["formal_answers"],
                          human_reviews=stats["human_reviews"], **stats["combined"]), indent=2))
