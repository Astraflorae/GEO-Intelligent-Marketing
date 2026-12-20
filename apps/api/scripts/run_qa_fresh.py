"""Run one development regression from a pinned Git archive."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parents[1]))
from scripts import run_qa_transfer as base

HERE = base.HERE.parent / "qa_fresh"
REV = "ea91b0b100e4cf6d3839fadc1612c3237e9c9984"


INPUTS = {'food.json': 'c57ca468c24a83dfbc43876ad6f59eef25a1b2376a205bdaa77d23db361aac03', 'retail.json': '3b1ffe4e414baae724a7aee34744609fbe128bcc366b8c5dd1fa5b481aab7a36', 'protocol.md': '3ec764f5f769974afbb174836104832d53e921a03dcdf906d57736ab849f15d5'}

_original_documents = base.documents


def documents():
    merchants, items, questions, pairs = _original_documents()
    for filename, keys, sector in (("food.json", "ef", "餐饮"), ("retail.json", "cd", "零售")):
        source = json.loads((HERE / filename).read_bytes())
        base.require(set(source["merchants"]) == set(keys) and len(source["items"]) == 12
                     and len(source["pairs"]) == 8, "bad sector")
        for k in keys:
            merchants[k] = source["merchants"][k], sector
            for i in range(1, 7):
                token = k + f"{i:02d}"
                fact = source["items"][token]
                base.require(set(fact) == {"text", "kind"} and fact["text"]
                             and fact["kind"] in ("faq", "products", "hours", "contact"), "bad fact")
                items[token] = fact
            lengths = []
            for i in range(1, 5):
                prefix = k + str(i)
                pair = source["pairs"][prefix]
                refs = pair["requires"]
                base.require(len(set(refs)) == len(refs) and all(r in items and r.startswith(k) for r in refs)
                             and pair["answer"] and pair["short"] != pair["casual"], "bad question")
                lengths.append(len(refs))
                pairs[prefix] = pair
                for style in (("short", "casual") if i % 2 else ("casual", "short")):
                    questions[prefix + "-" + style] = k, pair[style]
            base.require(sorted(lengths) == [0, 1, 1, 2], "unexpected distribution")
    return merchants, items, questions, pairs


def plan():
    base.require({key: base.replay.digest(HERE / key) for key in INPUTS} == INPUTS, "changed inputs")
    setup = dict(base.header("later"), stage="fresh", application=REV, extra=INPUTS,
                 wrapper=base.replay.digest(SCRIPT))
    return {"fresh": setup}


def execute(dest):
    documents()
    meta = plan()
    dest.mkdir(exist_ok=False)
    (dest / "plan.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    with tempfile.TemporaryDirectory(prefix="geo-fresh-") as folder:
        archive = Path(folder) / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", archive, REV, "apps/api/app",
                        "apps/api/alembic", "apps/api/alembic.ini"], cwd=base.replay.ROOT, check=True)
        with ZipFile(archive) as z:
            z.extractall(folder)
        target = Path(folder) / "apps/api"
        with base.cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=target, env=env, check=True)
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", SCRIPT, "--worker", "--output",
                            dest / "fresh.jsonl"], cwd=target, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.worker:
        # Only the isolated worker binds the combined corpus into the original harness.
        setup = plan()["fresh"]
        base.documents = documents
        base.header = lambda stage: setup
        base.generate("fresh", args.output.resolve())
    else:
        execute(args.output.resolve())
