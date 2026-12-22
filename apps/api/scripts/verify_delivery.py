"""Check local delivery archives without extracting or executing their contents."""
from __future__ import annotations

import argparse
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import zipfile


RETRIEVAL = "research/fixtures/retrieval/"
# Canonical hashes bind the frozen runs, independently of ZIP compression and
# JSON formatting. v6 remains the source for the earlier 96 model responses.
RUN_DIGESTS = {
    6: "0839a60d4b53288bd532a98d28de71f136cf6b2127080c77db6d0848580bb215",
    7: "a549edb4081d60d72916917f9a1aaac576e70c50c6623217006530e9324719ea",
    8: "7051725740d89e01c55beae494624e9d477bdf2c7f80d0d915123661d72ed5a5",
}
SUPPORT_DIGEST = "06eb8feeaf748df662dfa6288f231abc72f89f4e31c7bd17a4c7e8fb118e6023"
SUPPORT_FILES = {
    RETRIEVAL + "result_v7.json", RETRIEVAL + "result_v8.json", RETRIEVAL + "support_v1.json",
    "apps/api/scripts/retrieval_support.py", "apps/api/app/retrieval/dietary.py",
    "research/reports/retrieval_support.md",
    "checks/retrieval_v7.json", "checks/retrieval_v8.json",
    "checks/retrieval_support_v7.json", "checks/retrieval_support_v8.json",
}
# A local Git tree whose 18 relevant blobs match the measured v8 sources,
# modulo whole-file checkout line endings. This identifies the copy source,
# not a claim about the commit checked out on the original measurement day.
V8_COPY_REVISION = "3fdaa3116158d186501494e850bed5793c3d98c3"
V8_HISTORY = RETRIEVAL + "source_v8/"
V8_COPY_ROOT = V8_HISTORY + V8_COPY_REVISION[:7] + "/"
V8_COPIES = {
    "app/knowledge/conflicts.py", "app/knowledge/service.py",
    "app/retrieval/adapt.py", "app/retrieval/hybrid.py", "app/retrieval/routing.py", "scripts/benchmark_retrieval.py",
}
V8_INDEX = "checks/retrieval_v8_sources.json"
POST_V8_SOURCE = "apps/api/app/knowledge/warranty.py"


def require(ok, what):
    if not ok:
        raise ValueError(what)


def digest(data):
    return sha256(data).hexdigest()


def canonical(value):
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf8"))


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def read_json(archive, key):
    return json.loads(archive.read(key), object_pairs_hook=unique)


def check_archive(archive):
    items = archive.infolist()
    require(len(items) <= 3000 and sum(x.file_size for x in items) <= 256_000_000,
            "unexpected archive size")
    names = set()
    for item in items:
        name = item.filename
        parts = name.split("/")
        require(not item.is_dir() and not stat.S_ISLNK(item.external_attr >> 16) and
                item.orig_filename == name and name.casefold() not in names and
                not re.search(r'[\\:\x00-\x1f]', name) and
                all(p and p[-1] not in " ." and p.casefold() not in
                    {"private", ".local", ".env", ".git", ".venv", "node_modules", "__pycache__"}
                    and not p.casefold().startswith(".env.") for p in parts)
                and not name.casefold().endswith((".sqlite", ".sqlite3", ".db", ".pem", ".key", ".gguf", ".onnx")),
                "unexpected archive member")
        names.add(name.casefold())
    require("SHA256.json" in archive.namelist(), "no file manifest")
    expected = read_json(archive, "SHA256.json")
    require(type(expected) is dict and set(expected) == set(archive.namelist()) - {"SHA256.json"},
            "file manifest mismatch")
    for key, value in expected.items():
        require(digest(archive.read(key)) == value, "file checksum mismatch")
    return expected


def check_sources(archive, members):
    key = "checks/sources.json"
    sources = read_json(archive, key)
    require(type(sources) is dict and bool(sources) and all(
        members.get("project/" + name) == value and isinstance(value, str)
        for name, value in sources.items()), "installed source mismatch")
    reports = [read_json(archive, filename) for filename in (
        "checks/verification.json", "checks/uncached/verification.json")]
    require(reports[0]["offline"] is True and reports[1]["empty_package_cache"] is True,
            "install methods not separated")
    for report in reports:
        require(report["stage"] == "complete" and report["source_drift"] == []
                and report["files"] == len(sources) and report["sources_sha256"] == members[key],
                "installation does not cover the same sources")
        steps = report["checks"]
        require({"web_build", "browser_smoke", "pinned_install", "pip_check", "npm_ci"} <= steps.keys()
                and all(check.get("exit_code", 0) == 0 for check in steps.values()),
                "incomplete installation checks")
    require({"practice", "replay_390", "replay_1440", "public_wheels"} <= reports[1]["checks"].keys(),
            "incomplete cold start checks")
    require(all("checks/screens/" + f in members for f in reports[0]["screens"]), "missing screenshots")
    return len(sources)


def expected_coverage(record, labels):
    """Independently count evidence inclusion without loading code from the ZIP."""
    claims = {q["id"]: q["claims"] for q in labels["questions"]}
    methods = {}
    for method, rows in record["traces"].items():
        ranks = {}
        for k in range(1, record["k"] + 1):
            direct = complete = pairs = 0
            for row in rows:
                found = set(row["evidence"][:k])
                required = [c for c in claims[row["qid"]] if c["status"] != "unknown"]
                covered = [c["status"] for c in required if set(c["requires"]) <= found]
                direct += covered.count("supported")
                pairs += covered.count("conflict")
                complete += covered.count("supported") == sum(c["status"] == "supported" for c in required)
            ranks[str(k)] = dict(supported_covered=direct, all_direct_covered=complete, conflict_pairs=pairs)
        methods[method] = dict(status=record["summary"][method]["status"], ranks=ranks if rows else None)
    return dict(scope="synthetic_development_retrieval_only", labels=SUPPORT_DIGEST, inputs=record["inputs"],
                run=record["identity_hash"], traces=record["trace_hash"], methods=methods,
                denominators=dict(questions=24, supported=41, conflicts=3), unknown_excluded=10, answers_scored=0)


def source_matches(checksums, read, name, reference):
    """A Git checkout can convert an entire Python file between LF and CRLF.

    The file's own manifest always binds the actual bytes. For comparison to
    the older run, accept exactly its digest or that of the opposite EOL form.
    """
    if name not in checksums or not name.endswith(".py"):
        return False
    data = read(name)
    actual = digest(data)
    if actual != checksums[name]:
        return False
    if actual == reference:
        return True
    bare = data.replace(b"\r\n", b"")
    if b"\r" in bare or (b"\r\n" in data and b"\n" in bare):
        return False
    alternate = data.replace(b"\r\n", b"\n") if b"\r\n" in data else data.replace(b"\n", b"\r\n")
    return digest(alternate) == reference


def v8_source_index(record, checksums):
    """Derive the only accepted mapping. Never follow paths supplied by an index."""
    require(canonical(record) == RUN_DIGESTS[8], "retrieval v8 reference mismatch")
    sources = record["sources"]
    require(len(sources) == 18 and V8_COPIES <= sources.keys(), "invalid v8 source list")
    rows = {}
    for path, reference in sources.items():
        current = "apps/api/" + path
        saved = V8_COPY_ROOT + path if path in V8_COPIES else current
        require(current in checksums and saved in checksums, "missing v8 or current application source")
        rows[path] = dict(measured_sha256=reference, source=saved, source_sha256=checksums[saved],
                          current=current, current_sha256=checksums[current])
    require(POST_V8_SOURCE in checksums, "missing current application source")
    return dict(protocol="retrieval-v8-source-map-v1", copy_revision=V8_COPY_REVISION,
                recorded_run=RUN_DIGESTS[8], sources=rows,
                current_only={POST_V8_SOURCE: checksums[POST_V8_SOURCE]})


def _has_snapshot(names):
    return any(name in (V8_INDEX, POST_V8_SOURCE) or name.startswith(V8_HISTORY) for name in names)


def check_retrieval(checksums, read, *, latest=False, snapshot=False):
    def value(key):
        require(key in checksums, "missing retrieval record")
        return json.loads(read(key), object_pairs_hook=unique)

    snapshot = snapshot or _has_snapshot(checksums)
    latest = latest or snapshot or bool(SUPPORT_FILES.intersection(checksums))
    if latest:
        require(SUPPORT_FILES <= checksums.keys(), "incomplete retrieval support release")
        labels = value(RETRIEVAL + "support_v1.json")
        require(canonical(labels) == SUPPORT_DIGEST, "wrong support checklist")
    inputs = dict(fixture=canonical(value(RETRIEVAL + "dining.json")),
                  relevance=canonical(value(RETRIEVAL + "relevance.json")))
    for version in ((6, 7, 8) if latest else (6,)):
        record = value(RETRIEVAL + f"result_v{version}.json")
        require(canonical(record) == RUN_DIGESTS[version] and record["inputs"] == inputs,
                f"retrieval v{version} reference mismatch")
        key = "checks/retrieval.json" if version == 6 else f"checks/retrieval_v{version}.json"
        summary = {method: {k: v for k, v in stats.items() if k != "by_group"}
                   for method, stats in record["summary"].items()}
        require(canonical(value(key)) == canonical(summary), f"retrieval v{version} summary mismatch")
        if version > 6:
            result = value(f"checks/retrieval_support_v{version}.json")
            require(canonical(result) == canonical(expected_coverage(record, labels)),
                    f"retrieval v{version} coverage mismatch")
        if version == 8:
            if not snapshot:
                # Earlier bundles used the app tree itself for all 18 sources.
                require(all(source_matches(checksums, read, "apps/api/" + path, sha)
                            for path, sha in record["sources"].items()), "retrieval v8 source mismatch")
                continue
            require({key for key in checksums if key.startswith(V8_HISTORY)}
                    == {V8_COPY_ROOT + path for path in V8_COPIES}, "unexpected v8 snapshot members")
            index = v8_source_index(record, checksums)
            for row in index["sources"].values():
                require(source_matches(checksums, read, row["source"], row["measured_sha256"]),
                        "retrieval v8 source mismatch")
                require(digest(read(row["current"])) == row["current_sha256"], "current application source mismatch")
            require(digest(read(POST_V8_SOURCE)) == checksums[POST_V8_SOURCE], "current application source mismatch")
            require(value(V8_INDEX) == index, "retrieval v8 source index mismatch")


def check_study(archive, members):
    with zipfile.ZipFile(BytesIO(archive.read("03-实验复算.zip"))) as study:
        checksums = check_archive(study)
        latest = any(name in checksums or "project/" + name in members for name in SUPPORT_FILES)
        snapshot = _has_snapshot(name.removeprefix("project/") for name in members)
        check_retrieval(checksums, study.read, latest=latest, snapshot=snapshot)
        for name, value in checksums.items():
            key = "project/" + name
            if name.startswith(("apps/api/", "research/fixtures/", "research/configs/", "research/reports/")):
                if latest or key in members:
                    require(members.get(key) == value, "study and application differ")
        require(checksums["逐题核查.html"] == members["05-逐题核查.html"], "pilot page mismatch")
        for name in ("diagnosis_before", "diagnosis_after", "diagnosis_combined", "retrieval", "pilot",
                     "local_llm", "synthetic"):
            require(f"checks/{name}.json" in checksums, "missing study record")
        synthetic = read_json(study, "checks/synthetic.json")
        manifest = read_json(study, "research/local/synthetic/manifest.json")
        require(synthetic["verified"] is True and synthetic["mode"] == "synthetic" and
                synthetic["model_calls"] == 0 and synthetic["reproduction_hash"] == manifest["reproduction_hash"],
                "wrong synthetic record")
        return len(checksums)


def check_constraints(archive, members):
    page = "11-双行业逐题核查.html"
    bundle = "12-双行业陈述核查.zip"
    if not ({page, bundle, "project/apps/api/scripts/constraint_score.py",
             "project/apps/api/app/degeo/product_scope.py"} & members.keys()):
        return 0
    require({page, bundle} <= members.keys(), "missing claim study or viewer")
    with zipfile.ZipFile(BytesIO(archive.read(bundle))) as study:
        checksums = check_archive(study)
        require(checksums.get("双行业逐题核查.html") == members[page], "claim viewer mismatch")
        for name, checksum in checksums.items():
            if name.startswith(("apps/api/", "research/")):
                require(members.get("project/" + name) == checksum, "claim study and application differ")
        for folder, raw, count, expected in (
            ("constraint_dev", "answers.jsonl", 144, "09ed0718d45e73a2e89974034be4c31ad5bd08347df7b93086ba6ecb2fdfb378"),
            ("constraint_probe", "responses.jsonl", 72, "8dd20566977f59c023cee9f884cf810dc6932b156c70d228e91c18c4b6870c47"),
        ):
            prefix = f"research/fixtures/{folder}/"
            summary = read_json(study, prefix + "summary.json")
            prev = canonical(read_json(study, prefix + "plan.json"))
            require(canonical(summary) == expected and prev == summary["plan"], "unexpected claim study")
            records = study.read(prefix + raw).decode("utf-8").splitlines()
            require(len(records) == count, "unexpected claim count")
            for n, line in enumerate(records, 1):
                row = json.loads(line, object_pairs_hook=unique)
                require(row["index"] == n and row["prev"] == prev, "claim order changed")
                prev = row.pop("sha256")
                require(canonical(row) == prev, "claim response changed")
            require(prev == summary["terminal"], "wrong final claim")
    return len(checksums)


SCOPE_PAGE = "13-问答分流回放.html"
SCOPE_ROOT = "project/research/fixtures/scoped_qa/"
SCOPE_RECORDS = {
    "before.json": "d8745adca630262e40959b3d973e2c81f2f735678dd2f124e2837cb076b81e9d",
    "after.json": "0332d5239ffa2c9fc4fa3d6e28a7197045e65e81c69fd3e87dbcc52b18031016",
}


def check_scoped_qa(archive, members):
    # Never run a viewer or Python script from an incoming ZIP.
    runner = "project/apps/api/scripts/check_scoped_qa.py"
    required = {runner, SCOPE_PAGE, "project/apps/api/scripts/scoped_qa_view.py",
                "project/apps/api/app/qa/scoped_facts.py", "project/apps/api/app/knowledge/warranty.py",
                "project/research/reports/scoped_qa.md", *(SCOPE_ROOT + k for k in SCOPE_RECORDS)}
    if not required.intersection(members):
        return 0
    require(required <= members.keys(), "incomplete scoped QA study")
    require(members[SCOPE_PAGE] == "510c5a105e0edcf262e8038069e80c2e6bf2b9d9ec0a96990446250197911add",
            "scoped QA viewer mismatch")

    def normalized(name):
        return digest(archive.read(name).replace(b"\r\n", b"\n"))

    for name, expected in SCOPE_RECORDS.items():
        data = read_json(archive, SCOPE_ROOT + name)
        require(canonical(data) == expected, "scoped QA trace mismatch")
        require(data["script"] == normalized(runner), "scoped QA runner mismatch")
        for fixture, checksum in data["inputs"].items():
            require(normalized("project/research/fixtures/constraint_dev/" + fixture) == checksum,
                    "scoped QA development input mismatch")
    return len(data["rows"])


def check_web_build(folder, members):
    """Compare an independently built dist with validated archive bytes, without executing either."""
    prefix = "project/apps/web/dist/"
    expected = {k[len(prefix):]: v for k, v in members.items() if k.startswith(prefix)}
    require("index.html" in expected and any(k.endswith(".js") for k in expected)
            and any(k.endswith(".css") for k in expected), "no complete packaged web build")
    # Walk only the operator-specified local directory. Never use a ZIP member
    # name to construct a local path or follow links out of this directory.
    pending = [folder]
    observed = set()
    while pending:
        current = pending.pop()
        require(not current.is_symlink() and not current.is_junction(), "linked web build entry")
        if current.is_dir():
            pending.extend(current.iterdir())
            continue
        name = current.relative_to(folder).as_posix()
        require(current.is_file() and name in expected, "unexpected web build file")
        with current.open("rb") as stream:
            require(file_digest(stream, "sha256").hexdigest() == expected[name], "web build bytes differ")
        observed.add(name)
    require(observed == expected.keys(), "missing web build files")
    return len(observed)


def verify(path, expected=None, *, dist=None):
    require(path.is_file() and path.stat().st_size <= 256_000_000, "missing or oversized file")
    data = path.read_bytes()
    checksum = digest(data)
    if expected is not None:
        require(checksum == expected.lower(), "archive checksum mismatch")
    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = check_archive(archive)
        for key in ("01-答辩稿.pptx", "02-阶段演示.mp4", "04-副本审核与事实核查.mp4",
                    "06-两期对照与复算.mp4", "07-申请与校选准备材料.zip",
                    "08-五例实测.html", "09-答案与来源.mp4"):
            require(key in members, "incomplete delivery")
        files = check_sources(archive, members)
        study_files = check_study(archive, members)
        claim_files = check_constraints(archive, members)
        scoped_pairs = check_scoped_qa(archive, members)
        for run in ("local-rehearsal", "local-repeat"):
            base = f"checks/{run}/"
            summary = read_json(archive, base + "summary.json")
            require(summary["formal_answer_count"] == 0 and summary["recorded"] == 18, "unexpected trial")
            for name, value in read_json(archive, base + "trial.json")["settings"]["code"].items():
                require(any(members.get(prefix + name) == value for prefix in (
                    "project/apps/api/app/research/", "project/apps/api/scripts/", "checks/first-run-code/")),
                    "missing original trial code")
    result = dict(integrity_verified=True, external_hash_checked=expected is not None, sha256=checksum,
                manifest_entries=len(members), study_entries=study_files, application_sources=files,
                claim_study_entries=claim_files, scoped_qa_pairs=scoped_pairs)
    if dist is not None:
        result["matching_web_files"] = check_web_build(dist, members)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", help="Reference digest obtained separately from the ZIP")
    parser.add_argument("--dist", type=Path, help="compare every file in a separate local web build")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.archive, args.sha256, dist=args.dist), indent=2))
    except (KeyError, OSError, ValueError, TypeError, AttributeError, RuntimeError,
            zipfile.BadZipFile, EOFError) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
