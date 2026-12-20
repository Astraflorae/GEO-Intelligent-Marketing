"""Create an offline public worksheet or read only the metadata in a private intake."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import intake, rights_check, rights_form


def worksheet(check=False):
    data = rights_check.candidates()
    content = rights_form.render(data).encode("utf8")
    parent = intake.ROOT / ".local/goal/review"
    for directory in (parent.parent.parent, parent.parent, parent):
        if not check:
            directory.mkdir(exist_ok=True)
        info = directory.lstat()
        intake._check(stat.S_ISDIR(info.st_mode) and not (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT), "unsafe_directory")
    path = parent / "见引-资料准入清单.html"
    if not check and not path.exists():
        with path.open("xb") as stream:
            stream.write(content)
    info = path.lstat()
    intake._check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.resolve() == path
                  and info.st_size == len(content) and path.read_bytes() == content, "worksheet_changed")
    return dict(stage="candidate_only", pages=len(data["pages"]),
                pending_facts=sum(page["pending_facts"] for page in data["pages"]),
                sha256=sha256(content).hexdigest(), generation_allowed=False, approved=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--worksheet", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--bundle", type=Path)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    if not args.bundle and args.config:
        parser.error("custom configurations require a private bundle")
    try:
        if args.bundle:
            result = rights_check.preflight(args.bundle, args.config or intake.CONFIG)
        else:
            result = worksheet(args.check)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(bool(result.get("issues") or result.get("counts")))
    except (OSError, ValueError, KeyError, TypeError, OverflowError, AttributeError, RecursionError) as exc:
        reason = str(exc) if isinstance(exc, intake.IntakeError) else "invalid_input"
        print(json.dumps(dict(status="blocked", reason=reason, generation_allowed=False, approved=False)))
        return 2


if __name__ == "__main__":
    sys.exit(main())
