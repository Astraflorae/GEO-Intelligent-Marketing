"""Prepare and reconcile independent local reviews of the pinned public development answers."""
import argparse
import json
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import blind
from app.research.claim_blind import digest, require
from app.research.public_case_review import SCOPE, Study, render
from scripts import claim_blind as archive


def _ordinary(info):
    return not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _local(path, *, create=False):
    if create and not path.exists():
        path.mkdir(mode=0o700)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and _ordinary(info) and path.resolve(strict=True) == path,
            "invalid_private_folder")


def _folder(batch, prepare):
    require(re.fullmatch("[A-Za-z0-9_-]{1,48}", batch), "invalid_batch")
    base = ROOT / ".local/goal"
    _local(base.parent, create=prepare)
    _local(base, create=prepare)
    folder = base / ("public-review-" + batch)
    if prepare:
        folder.mkdir(mode=0o700, exist_ok=False)
    _local(folder)
    for name in ("private", "returns"):
        _local(folder / name, create=prepare)
    return folder


def _ballot(folder, name):
    require(re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,149}\.json", name), "use_returns_filename")
    path = folder / "returns" / name
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and _ordinary(info) and 0 < info.st_size <= 1_000_000,
            "invalid_ballot")
    return archive.member(path)


def prepare(folder, study):
    plans = study.assignments()
    study.validate_assignment(plans)
    forms = []
    for i, plan in enumerate(plans):
        packet = study.packet(plan)
        html = render(packet)
        forms.append(archive.freeze(html, packet))
        archive.write(archive.review_file(folder, i), html)
    archive.store(folder / "private/assignment.json", dict(source=study.binding, plans=plans, forms=forms))


def compare(folder, study, plans, sheets):
    pair, disputes = study.compare(plans, sheets)
    plan, frozen = None, None
    if disputes:
        plan = blind.allocation(study.order_data, disputes, adjudicate=True)
        study.validate_assignment([plan], disputes)
        packet = study.packet(plan, pair)
        html = render(packet)
        frozen = archive.freeze(html, packet)
    require(not (folder / "adjudicate.html").exists(), "existing_decision_form")
    archive.store(folder / "private/initial.json",
                  dict(binding=digest([study.binding, plans]), sheets=sheets, disputes=disputes,
                       plan=plan, form=frozen))
    if plan:
        archive.write(folder / "adjudicate.html", html)
    archive.initial(folder, study, plans)
    return dict(disagreements=len(disputes), adjudication_required=bool(disputes))


def execute(args):
    study = Study()
    command = args.command
    folder = _folder(args.batch, command == "prepare")
    if command == "prepare":
        prepare(folder, study)
    plans = archive.assignment(folder, study)
    if command == "compare":
        result = compare(folder, study, plans, [archive.ballot(_ballot(folder, name)) for name in args.files])
    elif command == "check":
        result = archive.check(folder, study, plans, archive.ballot(_ballot(folder, args.file)))
    elif command == "finalize":
        file = _ballot(folder, args.file) if args.file else None
        result = archive.conclude(folder, study, plans, file=file)
    elif command == "replay":
        _local(folder / "private/final")
        result = archive.conclude(folder, study, plans, replay=True)
    else:
        result = dict(verified_forms=len(plans))
    return dict(scope=SCOPE, command=command, formal_answer_count=0, tasks_per_review=len(study.tasks),
                marker_occurrences=sum(len(t["markers"]) for t in study.tasks),
                identity_verified_by_program=False, **result)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "invalid_arguments_use_help\n")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--batch", required=True, help="private batch name, ASCII letters/numbers/_/-")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "verify", "replay"):
        commands.add_parser(name)
    commands.add_parser("check").add_argument("file", help="JSON filename in this batch's returns directory")
    commands.add_parser("compare").add_argument("files", nargs=2)
    commands.add_parser("finalize").add_argument("file", nargs="?")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(execute(args), sort_keys=True))
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, AttributeError, OverflowError) as exc:
        # Do not echo paths, aliases, source texts or any part of a submitted note.
        code = str(exc) if type(exc) is ValueError else ""
        if isinstance(exc, FileExistsError):
            code = "existing_batch_or_record"
        print(code if re.fullmatch("[a-z][a-z0-9_]{1,64}", code) else "invalid_or_missing_input", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
