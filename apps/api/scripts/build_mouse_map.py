"""生成或只读校验 .local/goal/review 下的无线鼠标选材页。"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import mouse_coverage, mouse_map_form
from app.research.manifest import canonical_hash


def _safe(info, check):
    if not check(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("unexpected link or type")


def generate(check=False):
    data = mouse_coverage.build()
    payload = mouse_map_form.render(data).encode("utf8")
    folder = ROOT
    for part in (".local", "goal", "review"):
        folder = folder / part
        if not check:
            folder.mkdir(exist_ok=True)
        _safe(folder.lstat(), stat.S_ISDIR)
    files = {"无线鼠标选材.html": payload,
             "无线鼠标选材.json": (json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()}
    missing = []
    for name, content in files.items():
        path = folder / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            if check:
                raise
            missing.append(name)
            continue
        _safe(info, stat.S_ISREG)
        if info.st_nlink != 1 or info.st_size != len(content):
            raise ValueError("output mismatch")
        with path.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())) or stream.read(len(content) + 1) != content:
                raise ValueError("output mismatch")
    for name in missing:
        with (folder / name).open("xb") as stream:
            stream.write(files[name])
    return dict(snapshot_hash=data["records_hash"], coverage_hash=canonical_hash(data),
                html_sha256=sha256(payload).hexdigest(), html_bytes=len(payload), counts=data["evidence"],
                matched=[[g["fully_matched"], len(g["missing"])] for g in data["scenarios"]],
                formal_answers=data["formal_answers"], generation_allowed=data["generation_allowed"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="只比对原有的 HTML 和 JSON，不写文件")
    args = parser.parse_args(argv)
    try:
        summary = generate(args.check)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print("请核查候选快照、普通目录和输出版本。程序不会覆盖旧文件。", file=sys.stderr)
        return 2
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
