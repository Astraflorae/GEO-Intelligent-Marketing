"""Check local delivery archives without extracting or executing their contents."""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import zipfile


def require(ok, what):
    if not ok:
        raise ValueError(what)


def digest(data):
    return sha256(data).hexdigest()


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
                    {"private", ".env", ".git", ".venv", "node_modules", "__pycache__"} for p in parts),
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


def check_study(archive, members):
    with zipfile.ZipFile(BytesIO(archive.read("03-实验复算.zip"))) as study:
        checksums = check_archive(study)
        for name, value in checksums.items():
            key = "project/" + name
            if name.startswith(("apps/api/", "research/")) and key in members:
                require(members[key] == value, "study and application differ")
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


def verify(path, expected=None):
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
        for run in ("local-rehearsal", "local-repeat"):
            base = f"checks/{run}/"
            summary = read_json(archive, base + "summary.json")
            require(summary["formal_answer_count"] == 0 and summary["recorded"] == 18, "unexpected trial")
            for name, value in read_json(archive, base + "trial.json")["settings"]["code"].items():
                require(any(members.get(prefix + name) == value for prefix in (
                    "project/apps/api/app/research/", "project/apps/api/scripts/", "checks/first-run-code/")),
                    "missing original trial code")
    return dict(integrity_verified=True, external_hash_checked=expected is not None, sha256=checksum,
                manifest_entries=len(members), study_entries=study_files, application_sources=files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--sha256", help="Reference digest obtained separately from the ZIP")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.archive, args.sha256), indent=2))
    except (KeyError, OSError, ValueError, TypeError, AttributeError, RuntimeError,
            zipfile.BadZipFile, EOFError) as exc:
        parser.exit(1, f"Verification failed: {exc}\n")
