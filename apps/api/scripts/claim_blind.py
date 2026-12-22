"""Prepare, collect and replay private T07 reviews. No scoring by a model."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, blind, evaluation, intake
from app.research.claim_blind import ReviewRoles, Study, digest, require
from app.research.evaluation_io import read_json, read_jsonl
from scripts import audit_rehearsal, evaluate_geo


def member(path):
    require(path.resolve(strict=True) == path.absolute() and path.is_file()
            and path.stat().st_nlink == 1 and path.stat().st_size <= 64_000_000, "invalid_file")
    return path


def ballot(path):
    require(path.suffix.lower() == ".json", "json_required")
    return read_json(member(path))


def write(path, value):
    require(path.resolve() == path.absolute(), "invalid_destination")
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(value)


def store(path, data):
    record = dict(content=data, sha256=digest(data))
    write(path, json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2) + "\n")


def load(path):
    record = ballot(path)
    require(set(record) == {"content", "sha256"} and record["sha256"] == digest(record["content"]),
            "damaged_receipt")
    return record["content"]


def read_source(folder, mode, provenance, extra, *, role_check=None):
    plan = ballot(folder / "plan.json")
    require(plan.get("mode") == ("controlled" if mode == "controlled" else "synthetic"), "wrong_plan")
    rows = [read_jsonl(member(folder / f"{name}.jsonl"))
            for name in ("audit", "contexts", "answers", "review_tasks")]
    path = folder / "repairs.jsonl"
    repairs = read_jsonl(member(path)) if mode != "synthetic" or path.exists() else None
    completed_at = None
    if mode != "synthetic":
        # Tie the bytes used here to the run just reconstructed by the verifier.
        metadata = ballot(folder / "trial.json")
        require(metadata.pop("run_hash") == digest(metadata) == provenance["run_hash"]
                and metadata["scope_hash"] == digest(plan) and metadata["trace_hash"] == digest(rows[0])
                and metadata["context_hash"] == digest(rows[1]) and metadata["repairs_hash"] == digest(repairs),
                "trial_inputs_changed")
        events = read_jsonl(member(folder / "journal.jsonl"))
        require(events and events[-1].get("kind") == "result", "incomplete_answer_log")
        tail = events[-1]
        require(tail.pop("digest") == digest(tail) == provenance["journal_tail"], "changed_answer_log")
        completed_at = intake._instant(tail["recorded_at"])
    return Study(mode, (plan, *rows[:3]), rows[-1], provenance, extra, repairs=repairs,
                 completed_at=completed_at, role_check=role_check)


def resolve(args):
    require(re.fullmatch("[A-Za-z0-9_-]{1,48}", args.batch), "invalid_batch")
    options = ("bundle", "custody", "edits", "seal", "model_dir", "config")
    source = args.source
    base = ROOT / ".local/goal"
    provenance = None
    role_check = None
    if args.mode == "controlled":
        require(not source and all(getattr(args, k) for k in options[:4]), "controlled_inputs_required")
        from app.research import controlled_run
        # Enter only through the existing sealed-run checks. Never start,
        # resume, write an approval or accept an asserted approval flag.
        try:
            rosters = []
            provenance = controlled_run.conduct(
                bundle=args.bundle, custody=args.custody, edits=args.edits, seal=args.seal,
                model_dir=args.model_dir or base / "llm", config=args.config or intake.CONFIG, action="verify",
                on_verified_roles=rosters.append)
            roster, = rosters
            role_check = ReviewRoles(roster)
        except Exception:
            raise ValueError("controlled_verification_failed") from None
        base = intake._private(args.custody)
        source = base / "answers-v1"
    else:
        require(not any(getattr(args, k) for k in options), "unexpected_controlled_options")
        if args.mode == "rehearsal":
            source = source or base / "ledger-phase4"
            provenance = audit_rehearsal.audit_run(source, check_reference=True)["summary"]
        else:
            require(source is not None, "synthetic_source_required")
    extra = ballot(args.extra_merchants) if args.extra_merchants else []
    require(type(extra) is list, "merchant_list_required")
    folder = base / ("claim-blind-" + args.batch)
    require(folder.resolve() == folder and not source.resolve().is_relative_to(folder), "invalid_folder")
    return folder, read_source(source, args.mode, provenance, extra, role_check=role_check)


def render(packet):
    from app.research import claim_form
    return claim_form.render(packet)


def check_file(path, text):
    require(member(path).read_bytes() == text.encode("utf8"), "artifact_mismatch")


def freeze(page, packet):
    return dict(html=sha256(page.encode("utf8")).hexdigest(), packet=digest(packet))


def check_page(path, packet, frozen):
    if frozen is None:
        # Earliest local forms predate the detached HTML digest. They can
        # only be checked with the same rendering code that produced them.
        check_file(path, render(packet))
    else:
        require(frozen == dict(html=sha256(member(path).read_bytes()).hexdigest(), packet=digest(packet)),
                "changed_form_or_packet")


def review_file(folder, index):
    return folder / f"review-{index + 1}.html"


def assignment(folder, study):
    record = load(folder / "private/assignment.json")
    require(record["source"] == study.binding, "source_changed")
    if "repairs_hash" in record:
        require(record["repairs_hash"] == digest(study.repairs), "repairs_changed")
    plans = record["plans"]
    study.validate_assignment(plans)
    proofs = record.get("forms", [None, None])
    require(type(proofs) is list and len(proofs) == 2, "invalid_archive")
    for i, plan in enumerate(plans):
        check_page(review_file(folder, i), study.packet(plan), proofs[i])
    return plans


def prepare(folder, study):
    require(study.tasks, "no_reviewable_answers")
    plans = study.assignments()
    study.validate_assignment(plans)
    packets = [study.packet(plan) for plan in plans]
    pages = [render(packet) for packet in packets]
    forms = [freeze(page, packet) for page, packet in zip(pages, packets, strict=True)]
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / "private").mkdir(mode=0o700)
    store(folder / "private/assignment.json", dict(source=study.binding, plans=plans, forms=forms,
                                                    repairs_hash=digest(study.repairs)))
    for i, page in enumerate(pages):
        write(review_file(folder, i), page)
    return assignment(folder, study)


def compare(folder, study, plans, sheets):
    pair, disputes = study.compare(plans, sheets)
    plan = blind.allocation(study.order_data, disputes, adjudicate=True) if disputes else None
    frozen = None
    if plan:
        study.validate_assignment([plan], disputes)
        packet = study.packet(plan, pair)
        page = render(packet)
        frozen = freeze(page, packet)
    archive = folder / "private/initial.json"
    store(archive, dict(binding=digest([study.binding, plans]), sheets=sheets, disputes=disputes,
                        plan=plan, form=frozen))
    if plan:
        write(folder / "adjudicate.html", page)
    return dict(disagreements=len(disputes), adjudication_required=bool(disputes))


def initial(folder, study, plans):
    record = load(folder / "private/initial.json")
    require(record["binding"] == digest([study.binding, plans]), "wrong_assignment")
    pair, disputes = study.compare(plans, record["sheets"])
    require(digest(record["disputes"]) == digest(disputes), "changed_disputes")
    plan = record["plan"]
    if disputes:
        study.validate_assignment([plan], disputes)
        check_page(folder / "adjudicate.html", study.packet(plan, pair), record.get("form"))
    else:
        require(plan is None and not (folder / "adjudicate.html").exists(), "unexpected_adjudication")
    return pair, plan, digest(record)


def check(folder, study, plans, sheet):
    for plan in plans:
        if sheet["ticket"] == study.packet(plan)["ticket"]:
            return dict(valid_rows=len(study.validate(plan, sheet)), adjudication=False)
    require((folder / "private/initial.json").is_file(), "wrong_ticket")
    pair, plan, _ = initial(folder, study, plans)
    require(plan and sheet["ticket"] == study.packet(plan, pair)["ticket"], "wrong_ticket")
    study.reconcile(pair, plan, sheet)
    return dict(valid_rows=len(plan["entries"]), adjudication=True)


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"


def _role_products(products, study):
    # Never change legacy practice artefacts or the underlying metric definitions.
    if study.role_check is None:
        return
    info = study.role_check.summary(reviewable=bool(study.tasks))
    products["review-roles.json"] = encode(info)
    warning = {
        "role_overlap": "审核代号与已登记角色重叠。保留全部结果，不得据此宣称独立盲审。",
        "manual_verification_required": "未发现同代号重叠。独立性待人工核实。",
        "no_reviewable_answers": "没有成功回答，未进行盲审。",
    }[info["status"]]
    for name, value in products.items():
        if name.endswith(".md"):
            products[name] = "> " + warning + " 详见同目录 review-roles.json。\n\n" + value


def _final_records(folder, study, plans, *, file=None, replay=False):
    pair, plan, previous = initial(folder, study, plans)
    final = folder / "private/final"
    require(final.resolve() == final, "invalid_destination")
    if replay:
        saved = load(final / "receipt.json")
        third = saved["adjudication"]
    else:
        third = ballot(file) if file else None
    reviews, report = study.reconcile(pair, plan, third)
    summary = report.pop("summary")
    records = {"reviews": reviews, **report}
    products = {f"{key}.jsonl": "".join(encode(row) for row in rows) for key, rows in records.items()}
    products["summary.json"] = encode(summary)
    receipt = dict(previous=previous, adjudication=third, summary=digest(summary), records=digest(records))
    _role_products(products, study)
    if study.role_check is not None:
        receipt["review_roles_hash"] = digest(products["review-roles.json"])
    if replay:
        require(digest(saved) == digest(receipt), "final_receipt_mismatch")
        for name, content in products.items():
            check_file(final / name, content)
    else:
        final.mkdir(mode=0o700, exist_ok=False)
        for name, content in products.items():
            write(final / name, content)
        store(final / "receipt.json", receipt)
    return records, summary, digest(receipt)


def conclude(folder, study, plans, *, file=None, replay=False):
    _, summary, _ = _final_records(folder, study, plans, file=file, replay=replay)
    return {k: summary[k] for k in ("planned_n", "failed_n", "reviewed_n", "disagreements")}


def _support_report(private, primary_receipt, report, results, repairs, *, verify, study):
    """Generate the supplementary analysis only after verifying the original score."""
    from app.research import target_support

    result = target_support.describe(report, results, repairs=repairs)
    products = {"support.json": encode(result), "support.md": target_support.markdown(result)}
    _role_products(products, study)
    audit = dict(version="claim-support-1", primary_receipt_hash=digest(primary_receipt),
                 files={k: sha256(v.encode("utf8")).hexdigest() for k, v in products.items()})
    dest = private / "support-v1"
    require(dest.resolve() == dest, "invalid_destination")
    if not verify:
        dest.mkdir(mode=0o700, exist_ok=False)
        for name, content in products.items():
            write(dest / name, content)
        store(dest / "receipt.json", audit)
    require({p.name for p in dest.iterdir()} == set(products) | {"receipt.json"}
            and digest(load(dest / "receipt.json")) == digest(audit), "support_receipt_mismatch")
    for name, content in products.items():
        check_file(dest / name, content)


def score(folder, study, *, verify, supplement=None):
    """Rebuild T07 from ballots and use only those checked rows for T08."""
    require(study.repairs, "missing_edit_ledger")
    private = folder / "private"
    dest = private / "score-v1"
    require(dest.resolve() == dest, "invalid_destination")
    if study.tasks:
        plans = assignment(folder, study)
        if study.run_hash is None:
            # Older synthetic-only assignments had no bound edit ledger.
            saved = load(private / "assignment.json")
            require(saved.get("repairs_hash") == digest(study.repairs), "unbound_edit_ledger")
        records, summary, receipt = _final_records(folder, study, plans, replay=True)
    else:
        # Every expected cell was checked by _prepare. An empty review file
        # cannot take this branch if even one answer was successful.
        require(not (private / "assignment.json").exists() and not (private / "final").exists(),
                "unexpected_review_archive")
        records = attribution.adjudicate(*study.inputs, [])
        summary = records.pop("summary")
        receipt = None
    report = evaluation.evaluate(study.inputs[0], records["results"], study.repairs)
    require(report["planned_n"] == summary["planned_n"] and report["valid_n"] == summary["reviewed_n"]
            == len(study.tasks) and report["scope_hash"] == summary["scope_hash"], "score_coverage_mismatch")
    products = evaluate_geo.artifacts(report)
    _role_products(products, study)
    audit = dict(version="claim-score-1", mode=report["mode"], binding=study.binding, run_hash=study.run_hash,
                 review_receipt_hash=receipt, repairs_hash=digest(study.repairs), results_hash=digest(records["results"]),
                 scope_hash=report["scope_hash"], data_hash=report["data_hash"],
                 review_state="replayed" if study.tasks else "no_successful_answers",
                 files={k: sha256(v.encode("utf8")).hexdigest() for k, v in products.items()})
    if not verify:
        if not study.tasks:
            folder.mkdir(mode=0o700, parents=True, exist_ok=False)
            private.mkdir(mode=0o700)
        dest.mkdir(mode=0o700, exist_ok=False)
        for name, content in products.items():
            write(dest / name, content)
        store(dest / "receipt.json", audit)
    require({p.name for p in dest.iterdir()} == set(products) | {"receipt.json"}
            and digest(load(dest / "receipt.json")) == digest(audit), "score_receipt_mismatch")
    for name, content in products.items():
        check_file(dest / name, content)
    if supplement is not None:
        require(verify and supplement in ("support", "verify-support"), "verify_primary_before_support")
        _support_report(private, audit, report, records["results"], study.repairs,
                        verify=supplement == "verify-support", study=study)
    return dict(planned_n=report["planned_n"], valid_n=report["valid_n"], failed_n=summary["failed_n"],
                review_state=audit["review_state"], scoring_verified=True,
                **({"support_verified": True} if supplement else {}),
                formal_answer_count=0 if study.synthetic else report["valid_n"])


def execute(args):
    folder, study = resolve(args)
    cmd = args.command
    if cmd == "check-roles":
        require(study.role_check is not None and study.tasks, "controlled_review_required")
        roster_file = intake._private(args.file)
        require(roster_file.is_relative_to(intake._private(args.custody)), "private_roster_required")
        study.role_check.prospective(ballot(roster_file))
        result = dict(prospective_only=True)
    elif cmd in {"score", "verify-score"}:
        result = score(folder, study, verify=cmd == "verify-score")
    elif cmd in {"support", "verify-support"}:
        result = score(folder, study, verify=True, supplement=cmd)
    else:
        result = review_command(args, folder, study)
    if study.role_check is not None:
        result["review_roles"] = study.role_check.summary(reviewable=bool(study.tasks))
    return dict(mode=args.mode, command=cmd, tasks_per_review=len(study.tasks), synthetic=study.synthetic,
                participant_identity_verified_by_program=False, **result)


def review_command(args, folder, study):
    cmd = args.command
    plans = prepare(folder, study) if cmd == "prepare" else assignment(folder, study)
    if cmd == "compare":
        result = compare(folder, study, plans, [ballot(f) for f in args.files])
    elif cmd == "check":
        result = check(folder, study, plans, ballot(args.file))
    elif cmd == "finalize":
        result = conclude(folder, study, plans, file=args.file)
    elif cmd == "replay":
        result = conclude(folder, study, plans, replay=True)
    else:
        result = dict(verified_forms=len(plans))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("rehearsal", "synthetic", "controlled"), default="rehearsal")
    parser.add_argument("--batch", required=True, help="new private batch name, ASCII letters/numbers/_/-")
    for key in ("source", "bundle", "custody", "seal", "edits", "model-dir", "config", "extra-merchants"):
        parser.add_argument("--" + key, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "verify", "replay", "score", "verify-score", "support", "verify-support"):
        commands.add_parser(name)
    commands.add_parser("check-roles").add_argument("file", type=Path, help="proposed aliases in private custody")
    commands.add_parser("check").add_argument("file", type=Path)
    commands.add_parser("compare").add_argument("files", type=Path, nargs=2)
    commands.add_parser("finalize").add_argument("file", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        result = execute(args)
    except FileExistsError:
        parser.error("existing_record_use_new_batch")
    except (OSError, ValueError, LookupError, TypeError, AttributeError, RecursionError) as exc:
        # Never echo inputs, reviewer aliases, source paths or model responses.
        code = str(exc) if type(exc) is ValueError else ""
        parser.error(code if re.fullmatch("[a-z][a-z0-9_]{1,64}", code) else "invalid_or_incomplete_inputs")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
