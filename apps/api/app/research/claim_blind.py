"""T07 offline review. The coordinator keeps the ledger, keys and raw ballots."""

from copy import deepcopy
from datetime import datetime
import re

from . import attribution, blind, evaluation as ev
from .evaluation import canonical_hash as digest


VERSION = "claim-review-v1"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(record, names):
    require(type(record) is dict and record.keys() == set(names.split()), "unexpected_fields")


def text(value):
    require(isinstance(value, str) and len(value) <= 2000 and not re.search(
        r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]", value), "invalid_text")


def identity(sheet):
    who = sheet["reviewer"]
    require(isinstance(who, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", who), "invalid_alias")
    return who.lower()


class ReviewRoles:
    """Per command. Compare only the verified roster and the ballots just validated."""

    def __init__(self, roster):
        fields(roster, "development_team development_review facts_or_dev_questions edit_review "
               "holdout_custodian inference_approval")
        self._roster = roster
        self._initial = set()
        self._third = set()

    def register(self, sheet, *, third=False):
        # Ballot aliases are ASCII only. The operator-side roster has already
        # been normalized with intake._reviewer_key (NFKC and case folding).
        (self._third if third else self._initial).add(identity(sheet))

    def prospective(self, record):
        fields(record, "initial adjudicator")
        require(type(record["initial"]) is list and len(record["initial"]) == 2, "invalid_initial_list")
        for alias in record["initial"]:
            self.register(dict(reviewer=alias))
        require(len(self._initial) == 2, "distinct_reviewers_required")
        if record["adjudicator"] is not None:
            self.register(dict(reviewer=record["adjudicator"]), third=True)
            require(not self._third & self._initial, "independent_adjudicator_required")

    def summary(self, *, reviewable):
        matched = set()
        roles = []
        for role, members in self._roster.items():
            shared = (self._initial | self._third) & members
            if shared:
                roles.append(role)
                matched.update(shared)
        status = ("role_overlap" if matched else "manual_verification_required" if self._initial or self._third
                  else "no_ballots_checked" if reviewable else "no_reviewable_answers")
        return dict(status=status, roles=sorted(roles), initial_checked=len(self._initial),
                    initial_overlap=len(matched & self._initial), adjudicator_checked=len(self._third),
                    adjudicator_overlap=len(matched & self._third),
                    count_as_independent_blind_review=False if matched else None)


def check_span(row):
    fields(row, "start end quote")
    return row["start"], row["end"]


def normalize(label, merchants):
    """Reject extra fields before any opinion can enter an adjudication form.

    Sort by location so adding the same spans in a different order does not
    manufacture a disagreement. The caller retains the original submissions.
    """
    fields(label, "refused mentions claims no_claim_reason unattached_markers")
    text(label["no_claim_reason"])
    mentions, claims, stray = (label[k] for k in ("mentions", "claims", "unattached_markers"))
    require(all(type(rows) is list for rows in (mentions, claims, stray)), "invalid_lists")
    require(not claims or not label["no_claim_reason"], "claims_and_no_claim_reason")
    for mention in mentions:
        rec = "recommendation" in mention
        fields(mention, "merchant_id start end quote" + (" recommendation" if rec else ""))
        require(mention["merchant_id"] in merchants, "unrecognized_merchant")
        if rec:
            check_span(mention["recommendation"])
    require(len({(m["start"], m["end"]) for m in mentions}) == len(mentions), "duplicate_mention")
    for marker in stray:
        fields(marker, "start reason" if label["refused"] else "start reason kind")
        require(label["refused"] or marker["kind"] == "unlinked", "invalid_unlinked_kind")
        text(marker["reason"])
    for claim in claims:
        fields(claim, "start end quote relevant correct adopted_fact_ids citations")
        claim["adopted_fact_ids"] = sorted(ev._ids(claim["adopted_fact_ids"], "adopted_fact_ids"))
        require(type(claim["citations"]) is list, "invalid_citations")
        for link in claim["citations"]:
            fields(link, "start support evidence reason")
            text(link["reason"])
            require(type(link["evidence"]) is list, "invalid_evidence")
            positions = [check_span(span) for span in link["evidence"]]
            require(len(set(positions)) == len(positions), "duplicate_evidence")
            link["evidence"].sort(key=check_span)
        claim["citations"].sort(key=lambda link: link["start"])
    stray.sort(key=lambda m: m["start"])
    for rows in (mentions, claims):
        rows.sort(key=lambda item: (item["start"], item["end"]))
    for index, claim in enumerate(claims, 1):
        claim["claim_id"] = f"c{index}"
    return label


def opinion(record):
    """No reviewer metadata or free-form reasons in the third person's copy."""
    label = deepcopy(record["labels"])
    label["no_claim_reason"] = ""
    for marker in label["unattached_markers"]:
        marker["reason"] = ""
    for claim in label["claims"]:
        claim.pop("claim_id")
        for link in claim["citations"]:
            link["reason"] = ""
    return label


class Study:
    """Validated in-memory T07 inputs. Only packet() may be passed to render()."""

    def __init__(self, mode, inputs, tasks, provenance=None, extra_merchants=(), *, repairs=None,
                 completed_at=None, role_check=None):
        plan, audit, contexts, answers = inputs
        require(mode in ("rehearsal", "synthetic", "controlled"), "unsupported_mode")
        self.synthetic = mode != "controlled"
        require(plan["mode"] == ("synthetic" if self.synthetic else "controlled"), "wrong_mode")
        if mode in ("rehearsal", "controlled"):
            require(provenance and provenance["mode"] == ("local_development" if self.synthetic else "controlled")
                    and provenance["state"] == "awaiting_review"
                    and provenance["answer_ledger_hash"] == digest(answers)
                    and provenance["review_tasks_hash"] == digest(tasks)
                    and provenance["formal_answer_count"] == (0 if self.synthetic else len(tasks)), "unverified_ledger")
        require(self.synthetic or isinstance(role_check, ReviewRoles), "verified_roster_required")
        self.role_check = role_check
        generated, ledger = attribution._prepare(plan, audit, contexts, answers)
        require(digest(list(generated.values())) == digest(tasks), "stale_or_empty_tasks")
        self.repairs = repairs
        self.completed_at = completed_at
        self.run_hash = provenance["run_hash"] if mode in ("rehearsal", "controlled") else None
        self.inputs = inputs
        self.tasks = list(generated.values())
        self.questions = ev._index(plan["questions"], "question_id")
        self.context = [ledger[t["probe_id"]] for t in self.tasks]
        self.merchants = {t["target_merchant_id"] for t in plan["targets"]}
        self.merchants.update(ev._ids(list(extra_merchants), "extra_merchants"))
        self.binding = digest([VERSION, mode, inputs, tasks, provenance, sorted(self.merchants)])
        self.order_data = {"items": [dict(qid=row["question_id"]) for row in self.context]}

    def assignments(self):
        return blind.assignments(self.order_data)

    def validate_assignment(self, plans, indices=None):
        adjudicate = indices is not None
        expected = sorted(indices) if adjudicate else list(range(len(self.tasks)))
        require(type(plans) is list and len(plans) == (1 if adjudicate else 2), "invalid_assignment")
        codes = set()
        for plan in plans:
            fields(plan, "adjudicate entries")
            require(plan["adjudicate"] is adjudicate and type(plan["entries"]) is list, "invalid_phase")
            seen = []
            for entry in plan["entries"]:
                fields(entry, "code index swap")
                code = entry["code"]
                require(type(entry["index"]) is int and type(entry["swap"]) is bool
                        and (adjudicate or not entry["swap"]) and re.fullmatch("[0-9a-f]{20}", code)
                        and code not in codes, "invalid_entry")
                codes.add(code)
                seen.append(entry["index"])
            # Same-question adjacency is unavoidable for a one-question
            # fixture or when only one question has surviving responses.
            require(sorted(seen) == expected, "wrong_assignment_coverage")

    def packet(self, plan, pair=None):
        public = []
        require(plan["adjudicate"] is (pair is not None), "invalid_phase")
        for entry in plan["entries"]:
            n = entry["index"]
            task = self.tasks[n]
            row = {k: deepcopy(task[k]) for k in ("question", "answer", "sources", "markers")}
            row["code"] = entry["code"]
            if pair is not None:
                opinions = [opinion(side[n]) for side in pair]
                row["opinions"] = opinions[::-1] if entry["swap"] else opinions
            public.append(row)
        packet = dict(version=VERSION, synthetic=self.synthetic, adjudicate=plan["adjudicate"], tasks=public)
        return {**packet, "ticket": digest([self.binding, packet])}

    def validate(self, plan, sheet, pair=None):
        fields(sheet, "version ticket reviewer reviewed_at cursor rows")
        packet = self.packet(plan, pair)
        require(sheet["version"] == VERSION and sheet["ticket"] == packet["ticket"], "wrong_ticket")
        require(type(sheet["rows"]) is list and len(sheet["rows"]) == len(plan["entries"])
                and sheet["cursor"] in {e["code"] for e in plan["entries"]}, "invalid_progress")
        identity(sheet)
        stamp = sheet["reviewed_at"]
        try:
            when = attribution._verify_time(sheet)
        except ValueError as exc:
            raise ValueError("invalid_timestamp") from exc
        require(self.completed_at is None or when >= self.completed_at, "review_before_answers")
        records = {}
        for i, (entry, row) in enumerate(zip(plan["entries"], sheet["rows"], strict=True), 1):
            try:
                fields(row, "code label reason")
                require(row["code"] == entry["code"], "unexpected_code")
                n = entry["index"]
                label = normalize(deepcopy(row["label"]), self.merchants)
                context = self.context[n]
                attribution._label(label, self.tasks[n], context, self.questions[context["question_id"]],
                                   self.inputs[0].get("source_urls", {}))
                text(row["reason"])
                require(attribution._reason(row["reason"]) if pair is not None else row["reason"] == "",
                        "invalid_reason")
                record = dict(labels=label, reviewer_id=sheet["reviewer"], reviewed_at=stamp)
                if pair is not None:
                    record["reason"] = row["reason"]
                records[n] = record
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"invalid_row_{i}") from exc
        if self.role_check is not None:
            self.role_check.register(sheet, third=pair is not None)
        return records

    def compare(self, plans, sheets):
        self.validate_assignment(plans)
        require(type(sheets) is list and len(sheets) == 2 and len({identity(s) for s in sheets}) == 2,
                "distinct_reviewers_required")
        by_ticket = ev._index(sheets, "ticket")
        pair = []
        for plan in plans:
            ticket = self.packet(plan)["ticket"]
            require(ticket in by_ticket, "wrong_ticket")
            pair.append(self.validate(plan, by_ticket[ticket]))
        disputes = sorted(i for i in pair[0] if pair[0][i]["labels"] != pair[1][i]["labels"])
        return pair, disputes

    def reconcile(self, pair, adjudication, third):
        disputes = sorted(i for i in pair[0] if pair[0][i]["labels"] != pair[1][i]["labels"])
        decisions = {}
        if disputes:
            require(third and adjudication, "adjudication_required")
            self.validate_assignment([adjudication], disputes)
            require(identity(third) not in {side[0]["reviewer_id"].lower() for side in pair},
                    "independent_adjudicator_required")
            decisions = self.validate(adjudication, third, pair)
            require(datetime.fromisoformat(third["reviewed_at"]) >= max(
                datetime.fromisoformat(side[0]["reviewed_at"]) for side in pair), "premature_adjudication")
        else:
            require(third is None and adjudication is None, "unexpected_adjudication")
        reviews = []
        for n, task in enumerate(self.tasks):
            review = dict(probe_id=task["probe_id"], task_hash=task["task_hash"],
                          kind="synthetic" if self.synthetic else "human", reviews=[side[n] for side in pair])
            if n in decisions:
                review["decision"] = decisions[n]
            reviews.append(review)
        return reviews, attribution.adjudicate(*self.inputs, reviews)
