"""Offline what-if analysis of two frozen developer questions. No approvals or data writes."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.research import mouse_coverage as coverage
from app.research.manifest import canonical_hash


VERSION = "mouse-draft-rules-v1"
LINK = "dev-receiver-alternative"
WEIGHT = "dev-weight-unknown-battery"
M520 = "ugreen-m520-cn"
MU102 = "ugreen-mu102-cn"


def _one_scope(facts):
    ids = {f["fact_id"] for f in facts}
    if len(ids) != len(facts):
        raise ValueError("duplicate witness")
    scopes = {(f["product_id"], f.get("merchant_id"), f.get("document_id"), f.get("region"),
               f.get("sku"), f.get("condition", {}).get("variant")) for f in facts}
    if len(scopes) > 1:
        raise ValueError("mixed product, document or variant")


def _state(votes):
    known = {v for v in votes if type(v) is bool}
    if len(known) > 1:
        return "conflict"
    return ("yes" if True in known else "no") if known else "unknown"


def connection(facts, *, accept_named=True):
    """OR over independently evidenced branches. Only two explicit negatives exclude."""
    _one_scope(facts)
    votes = {"bluetooth": [], "dedicated_usb": []}
    leads = []
    for f in facts:
        key, value = f["attribute"], f["normalized_value"]
        if key in votes and type(value) is bool:
            votes[key].append((f["fact_id"], value))
        elif key == "receiver_type":
            # This is a documented development interpretation of one named receiver.
            # No general inference from connector shape, RF band, USB text or bundling.
            if accept_named and value == "Logi Bolt USB 接收器":
                votes["dedicated_usb"].append((f["fact_id"], True))
            else:
                leads.append(f["fact_id"])
    states = {name: _state(v for _, v in values) for name, values in votes.items()}
    observed = set(states.values())
    state = ("conflict" if "conflict" in observed else "match" if "yes" in observed
             else "outside" if observed == {"no"} else "unknown")
    return dict(state=state, **states, both_known=observed <= {"yes", "no"},
                witnesses={name: sorted(fid for fid, _ in values) for name, values in votes.items()},
                leads=sorted(leads))


def battery(facts):
    """Answer inclusion only on the exact 80 g net-weight record itself."""
    _one_scope(facts)
    weights = [f for f in facts if f["attribute"] == "weight_g"]
    selected, other, uncertain = [], [], []
    conflicting_net = False
    for f in weights:
        value, cond = f["normalized_value"], f.get("condition", {})
        if (type(value) not in (int, float) or not 0 < value < float("inf")
                or f.get("unit") != "g" or cond.get("approximate") is not False):
            uncertain.append(f["fact_id"])
            continue
        basis = cond.get("weight_basis")
        net = basis == "net" if basis is not None else f.get("raw_value", "").startswith(("产品净重", "净重"))
        if value == 80 and net:
            selected.append(f)
        elif value == 80:
            uncertain.append(f["fact_id"])
        else:
            other.append(f["fact_id"])
            conflicting_net |= net
    if not selected:
        state = "unverified_measurement" if uncertain else "other_value" if other else "missing"
    elif conflicting_net:
        # Same product and scope, different exact values. Never choose a convenient row.
        state = "conflict"
    else:
        vote = _state(f["condition"].get("battery_included") for f in selected)
        state = {"yes": "included", "no": "excluded"}.get(vote, vote)
    return dict(state=state, witnesses=sorted(f["fact_id"] for f in selected),
                other=sorted(other), uncertain=sorted(uncertain))


def _compare(needs, classify, facts):
    old = coverage.inspect_product(needs, facts)["state"]
    return dict(old=old, **classify(facts))


def _summarize(rows):
    return {key: dict(sorted(Counter(row[key] for row in rows.values()).items())) for key in ("old", "state")}


def _probe(needs):
    """Construct synthetic cases in memory, never append them to the source tables."""
    def fact(attr, value, **cond):
        return dict(fact_id="synthetic-" + attr, product_id="synthetic", attribute=attr,
                    normalized_value=value, condition=cond, unit="g" if attr == "weight_g" else None)

    bt_no = fact("bluetooth", False)
    links = {
        "usb_only": [bt_no, fact("dedicated_usb", True)],
        "both_no": [bt_no, fact("dedicated_usb", False)],
        "radio_only": [bt_no, fact("wireless_2_4ghz", True)],
        "connector_only": [fact("receiver_type", "Type-C")],
    }
    weights = {
        name: [fact("weight_g", 80, approximate=False, weight_basis="net", battery_included=value),
               fact("battery_type", "synthetic")]
        for name, value in (("included", True), ("excluded", False), ("unspecified", "unknown"))
    }
    return {
        LINK: {key: _compare(needs[LINK], connection, facts) for key, facts in links.items()},
        WEIGHT: {key: _compare(needs[WEIGHT], battery, facts) for key, facts in weights.items()},
    }


def calculate(tables, config):
    # Verify the unmodified frozen inventory first. The returned questions contain
    # excerpts of the protocol and must not flow into the printable result.
    frozen = coverage.calculate(tables, config)
    needs = {q["question_id"]: q["constraints"] for q in tables["queries_dev"]}
    old_targets = {q["id"]: dict(product=q["target"], listed_evidence_state=q["target_state"])
                   for q in frozen["questions"] if q["id"] in (LINK, WEIGHT)}
    products = frozen["products"]
    indexed = defaultdict(list)
    for f in tables["facts"]:
        indexed[f["product_id"]].append(f)
    links = {pid: _compare(needs[LINK], connection, indexed[pid]) for pid in sorted(products)}
    weights = {pid: _compare(needs[WEIGHT], battery, indexed[pid]) for pid in sorted(products)}
    strict = {pid: connection(indexed[pid], accept_named=False) for pid in sorted(products)}

    def scope(rows):
        matches = [pid for pid, item in rows.items() if item["state"] == "match"]
        return dict(products=sorted(matches), brands=sorted({products[pid]["brand"] for pid in matches}),
                    both_known=sum(item["both_known"] for item in rows.values()))

    # Alter one variable at a time in private copies. Do not promote a clue to a recorded fact.
    conditional = {"m520_dedicated_usb": {}, "mu102_battery_included": {}}
    # Keep hypothetical values separate from the captured quotes, URLs and evidence IDs.
    def inputs(pid):
        return [{k: f[k] for k in ("product_id", "attribute", "fact_id", "normalized_value", "unit", "condition")}
                for f in indexed[pid]]

    for value in (True, False):
        extra = dict(product_id=M520, attribute="dedicated_usb", fact_id="hypothetical-usb",
                     normalized_value=value, unit=None)
        test_link = _compare(needs[LINK], connection, [*inputs(M520), extra])
        key = str(value).lower()
        conditional["m520_dedicated_usb"][key] = dict(
            old=test_link["old"], state=test_link["state"], **scope({**links, M520: test_link}))
        battery_rows = inputs(MU102)
        for fact in battery_rows:
            if fact["attribute"] == "weight_g":
                fact.update(fact_id="hypothetical-net-weight", condition={
                    **fact["condition"], "weight_basis": "net", "battery_included": value,
                })
        conditional["mu102_battery_included"][key] = _compare(needs[WEIGHT], battery, battery_rows)

    result = dict(version=VERSION, records_hash=frozen["records_hash"], config_hash=frozen["config_hash"],
                  development_only=True, formal_answers=0, permissions_checked=False, generation_allowed=False,
                  snapshot={
                      LINK: dict(target=old_targets[LINK], rows=links, counts=_summarize(links), any_supported=scope(links),
                                 explicit_boolean_only=scope(strict)),
                      WEIGHT: dict(target=old_targets[WEIGHT], rows=weights, counts=_summarize(weights)),
                  },
                  hypothetical=conditional, synthetic=_probe(needs))
    return {**result, "result_hash": canonical_hash(result)}


def build():
    source = coverage.intake
    return calculate(source._tables(source.DEFAULT), source.read_json(source.CONFIG))


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, ensure_ascii=True, sort_keys=True, allow_nan=False))
