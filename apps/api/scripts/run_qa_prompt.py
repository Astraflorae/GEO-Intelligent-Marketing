"""Controlled 2 x 2 first-turn generation on identical archived evidence."""
import argparse
import json
from pathlib import Path
import re
import sys
from time import perf_counter

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parents[1]))
from scripts import score_qa_fresh as archive

base = archive.base
runner = archive.run.base
cpu = runner.cpu
HERE = archive.run.HERE.parent / "qa_prompt"
PIN = "5697fd8fece8c788266d17aeb1db7c2868e004690b51abd4ee04cceb05a09f7d"
ARMS = ("original", "numbers", "short", "both")
SHORT = (
    "只根据所列资料回答最后这个问题。先写一句简洁的中文答案，保留适用条件，"
    "再另起一行写 CITED: 后接实际用到的条目编号，多个用英文逗号隔开。"
    "资料完全无法回答时只写“当前知识库没有找到可靠资料。”。不要复述问题或续写对话。"
)


def source():
    base.require(base.digest(archive.summarize()) == PIN, "input changed")
    rows = {q: r for q, r in archive.verify().items() if r["requests"]}
    base.require(len(rows) == 28, "incorrect population")
    return rows


def plan():
    return dict(archive=PIN, script=runner.replay.digest(SCRIPT), protocol=runner.replay.digest(HERE / "protocol.md"),
                arms=list(ARMS), model=cpu.MODEL_HASH, runtime=cpu.ARCHIVE_HASH, flags=cpu.FLAGS,
                settings=runner.SETTINGS, short=SHORT)


def trials(rows):
    _, items, _, _ = archive.run.documents()
    lookup = {runner.uid("item-" + key): key for key in items}
    for i, (qid, row) in enumerate(rows.items()):
        system, user = row["requests"][0]["messages"]
        uuids = re.findall(r"^条目 ([a-f0-9-]{36}) · ", user["content"], re.M)
        base.require(uuids and len(set(uuids)) == len(uuids), "unexpected prompt")
        start = i % len(ARMS)
        for arm in ARMS[start:] + ARMS[:start]:
            numbers = arm in ("numbers", "both")
            refs = {(str(n) if numbers else u): lookup[u] for n, u in enumerate(uuids, 1)}
            text = user["content"]
            if numbers:
                for u, n in zip(uuids, refs, strict=True):
                    text = text.replace("条目 " + u + " · ", "条目 " + n + " · ")
            messages = [dict(system, content=SHORT) if arm in ("short", "both") else system,
                        dict(user, content=text)]
            yield dict(question=qid, arm=arm, refs=refs, messages=messages)


def execute(dest):
    rows, meta = source(), plan()
    dest.mkdir(exist_ok=False)
    base.save(dest / "plan.json", meta)
    previous = base.digest(meta)
    cpu.GENERATION = dict(runner.SETTINGS)
    with cpu.local_server() as port, (dest / "calls.jsonl").open("x", encoding="utf8", newline="\n") as out:
        for trial in trials(rows):
            started = perf_counter()
            try:
                response = cpu.request(port, trial["messages"])
                choice = response["choices"][0]
                result = dict(raw=choice["message"]["content"], finish=choice["finish_reason"],
                              usage=response.get("usage"), model=response["model"])
            except (OSError, ValueError, TypeError, IndexError, KeyError) as error:
                result = dict(failure=type(error).__name__)
            record = dict(**trial, previous=previous, result=result, elapsed_ms=round((perf_counter()-started)*1000, 2))
            previous = record["sha256"] = base.digest(record)
            out.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            out.flush()
            print(record["question"], record["arm"], result.get("finish", "failed"), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    execute(parser.parse_args().output)
