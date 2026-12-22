"""Build a local question-writing aid without touching the candidate tables or any private bank."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.research import intake, mouse_coverage as corpus, mouse_draft_rules as rules
from app.research.manifest import canonical_hash
from app.research.intake_evidence import compare

VERSION = "mouse-dev-workshop-v3"
DRAFTS = intake.ROOT / "research/fixtures/mouse_dev_workshop/drafts.json"
SPECIAL = {rules.LINK: "蓝牙或具名专用 USB 接收器", rules.WEIGHT: "净重 80 g 的电池计入口径"}
OP = {"eq":"等于", "gte":"至少", "lte":"至多", "lt":"低于", "contains":"列出"}
CONDITIONS = {"count_semantics":"数量口径", "receiver_included":"计入接收器", "cable_included":"计入线缆",
              "battery_included":"计入电池", "approximate":"约值", "scope":"范围", "driver_required":"需要驱动",
              "adjustment_increment_dpi":"调节步长", "bound":"数值口径"}
WARNINGS = {
    rules.M520: "需核实商品编码与配置。设备数量有分歧，暂不据此筛选。",
    rules.MU102: "需先确认具体商品编码与供电配置，净重未说明电池口径。",
    "logitech-m650-family-cn": "仅有系列线索，手型和尺寸未核实。未获准自动访问。",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def display(value):
    if type(value) is bool:
        return "是" if value else "否"
    if isinstance(value, list):
        return "、".join(map(str, value))
    return {"switchable_devices":"切换台数", "listed_steps":"明列档位", "unknown":"未说明",
            "at_most":"标明的上限"}.get(value, str(value))


def describe(need):
    attr = need["attribute"]
    text = corpus.ATTRS[attr] + " " + OP[need["operator"]] + " " + display(need["value"])
    if need.get("unit"):
        text += " " + need["unit"]
    for key, value in need.get("condition", {}).items():
        text += "，" + CONDITIONS[key] + "为" + display(value)
    return text


def validate(drafts, originals, products):
    require(isinstance(drafts, list) and len(drafts) == 12, "need twelve additional drafts")
    families = {q["query_family_id"] for q in originals}
    prompts = {q["text"] for q in originals}
    for i, q in enumerate(drafts, 1):
        require(set(q) == {"id","family","text","target","needs","boundary","witness"} and
                q["id"] == f"n{i:02}" and q["target"] in products, "draft fields or identity")
        require(all(isinstance(q[k], str) and q[k].strip() == q[k] and q[k] for k in ("family","text","boundary"))
                and re.fullmatch(r"[a-z][a-z0-9-]+", q["family"]) and q["family"] not in families
                and q["text"] not in prompts, "duplicate or incomplete draft")
        families.add(q["family"])
        prompts.add(q["text"])
        require(isinstance(q["witness"], list) and len(set(q["witness"])) == len(q["witness"]) > 0,
                "missing or repeated candidate references")
        require(isinstance(q["needs"], list) and 1 <= len(q["needs"]) <= 6, "empty or oversized constraint")
        for need in q["needs"]:
            require({"attribute","operator","value"} <= set(need) <= {"attribute","operator","value","unit","condition"}
                    and need["attribute"] in corpus.ATTRS and need["operator"] in OP
                    and set(need.get("condition", {})) <= CONDITIONS.keys(), "unsupported constraint")
            attr, op, val = need["attribute"], need["operator"], need["value"]
            require((attr == "dpi_steps") == (op == "contains"), "DPI membership and scalar limits differ")
            if attr.startswith("dpi_") or attr in ("weight_g", "connected_device_count"):
                require(type(val) is int and val > 0 and need.get("unit") ==
                        ("dpi" if attr.startswith("dpi_") else "g" if attr == "weight_g" else None), "unit or number")
            elif attr in ("bluetooth_version", "battery_type", "receiver_type"):
                require(op == "eq" and type(val) is str and val.strip(), "text required")
            else:
                require(op == "eq" and type(val) is bool, "boolean required")
            if attr == "connected_device_count":
                require(need.get("condition", {}).get("count_semantics") == "switchable_devices", "ambiguous count")


def vote(need, fact):
    attr, x, cond = fact["attribute"], fact["normalized_value"], fact["condition"]
    if attr != need["attribute"]:
        return None
    if (attr == "weight_g" and need.get("condition") == {"approximate":False}
            and cond.get("approximate") is True):
        # For the two label screens, the explicit qualifier alone fails the question.
        return False
    if any(type(cond.get(k)) is not type(v) or cond.get(k) != v
           for k, v in need.get("condition", {}).items()):
        return None
    if attr == "receiver_type" and need["value"] == "Type-C":
        # Branding or a protocol name cannot determine the physical connector.
        if need["operator"] != "eq" or not isinstance(x, str):
            return None
        return {"Type-C":True, "USB-C":True, "Type-A":False, "USB-A":False}.get(x)
    if attr == "dpi_steps":
        if (need["operator"] != "contains" or need.get("unit") != fact.get("unit") or fact.get("unit") != "dpi"
                or cond.get("scope") != "listed_steps" or not isinstance(x, list) or not x
                or not all(type(v) is int and v > 0 for v in x)):
            return None
        return need["value"] in x
    if attr == "connected_device_count" and cond.get("bound"):
        # A ceiling alone does not guarantee support for that many simultaneous devices.
        if cond["bound"] != "at_most" or type(x) is not int:
            return None
        if need.get("condition", {}).get("bound") == "at_most":
            return compare(need, fact)
        if need["operator"] in ("eq", "gte") and need["value"] > x:
            return False
        return None
    if attr == "battery_type":
        # Cell size (AA) and chemistry (lithium) can both apply to the same cell.
        def battery_label(value):
            return {"锂电池":"锂电", "AA电池（5号电池）":"AA"}.get(value, value)
        if need["operator"] == "eq" and battery_label(x) == battery_label(need["value"]):
            return True
        return None
    return compare(need, fact)


def value_of(f):
    c = f["condition"]
    qualifier = "最多" if c.get("bound") == "at_most" else "约" if c.get("approximate") else ""
    data = qualifier + display(f["normalized_value"]) + (" " + f["unit"] if f.get("unit") else "")
    if f["attribute"] == "weight_g":
        data += "（" + "，".join(CONDITIONS[k] + " " + display(c.get(k, "unknown"))
                              for k in ("battery_included", "receiver_included", "cable_included")) + "）"
    if f["fact_id"] == "fact-rapoo-mt750-adjustable_dpi":
        data += "（驱动支持微调，是否必需待核）"
    elif c.get("driver_required"):
        data += "（需要驱动）"
    return data


def judge_field(need, facts):
    relevant = [f for f in facts if f["attribute"] == need["attribute"]]
    if not relevant:
        return dict(state="unknown", reason="没有对应候选字段，不能据此排除", value="未记录", ids=[])
    values = sorted(set(value_of(f) for f in relevant))
    votes = {vote(need, f) for f in relevant}
    if ({"fact-ugreen-m520-connected_device_count"} & {f["fact_id"] for f in relevant}
            or any(f.get("conflict_status") == "conflict" for f in relevant)
            or {True, False} <= votes or len(values) > 1):
        state, reason = "conflict", "同项资料存在分歧，须复核版本或数值"
    elif votes == {True}:
        state, reason = "match", "候选字段符合本项，尚待核对原页"
    elif votes == {False}:
        state, reason = "different", "记录的取值或明列档位不同，不能据此判定实际能力"
        if need.get("condition") == {"approximate":False} and relevant[0]["condition"].get("approximate") is True:
            reason = "参数标有约值，不符合本题的文字筛选条件。实际重量仍须核实"
    elif need["attribute"] == "receiver_type" and need["value"] == "Type-C":
        state, reason = "unknown", "接收器的名称不能说明插头是否为 Type-C，需核实接口规格"
    elif need["attribute"] == "battery_type":
        state, reason = "unknown", "电池尺寸与化学成分需分开核实，不能相互推断"
    else:
        state, reason = "unknown", "记录条件、精度或上限不足以完成核对"
    return dict(state=state, reason=reason, value=" / ".join(values), ids=[f["fact_id"] for f in relevant])


def special(qid, facts):
    if qid == rules.LINK:
        result = rules.connection(facts)
        found = result["witnesses"]
        ids = sorted({fid for group in found.values() for fid in group})
        return dict(state={"outside":"different"}.get(result["state"], result["state"]),
                    reason="采用包含式或，只核连接方式，不推断接收器随附",
                    value="、".join(tag for k, tag in (("bluetooth","蓝牙"), ("dedicated_usb","具名接收器"))
                                   if result[k] == "yes") or "尚无肯定记录", ids=ids)
    record = rules.battery(facts)
    ids = record["witnesses"] + record["other"] + record["uncertain"]
    state = {"conflict":"conflict", "other_value":"different"}.get(record["state"], "unknown")
    return dict(state=state, reason="只核对原重量记录中的含电池说明，不从供电方式推断",
                value=" / ".join(value_of(f) for f in facts if f["fact_id"] in ids) or "未记录", ids=ids)


def assess(qid, needs, facts):
    rules._one_scope(facts)
    checks = [special(qid, facts)] if qid in SPECIAL else [judge_field(n, facts) for n in needs]
    states = {r["state"] for r in checks}
    return next(k for k in ("conflict","different","unknown","match") if k in states), checks


def priorities(questions):
    queue = defaultdict(lambda: (set(), set()))
    for q in questions:
        if q["gap"] in (None, 0):
            continue
        for row in q["rows"]:
            if row["brand"] in q["matched_brands"] or any(c["state"] == "different" for c in row["checks"]):
                continue
            for label, check in zip(q["fields"], row["checks"], strict=True):
                if check["state"] in ("unknown", "conflict"):
                    qs, ps = queue[row["brand"], label]
                    qs.add(q["id"])
                    ps.add(row["product"])
    return sorted([dict(brand=b, attribute=k, questions=len(qs), products=len(ps),
                        question_ids=sorted(qs), product_ids=sorted(ps)) for (b,k),(qs,ps) in queue.items()],
                  key=lambda r: (-r["questions"], -r["products"], r["brand"], r["attribute"]))


def build():
    tables = intake._tables(intake.DEFAULT)
    inventory = corpus.calculate(tables, intake.read_json(intake.CONFIG))
    products, brands = inventory["products"], inventory["brands"]
    drafts = intake.read_json(DRAFTS)
    validate(drafts, tables["queries_dev"], products)
    questions = []
    target_by_id = {q["id"]: q["target"] for q in inventory["questions"]}
    original = [dict(id=q["question_id"], text=q["text"], family=q["query_family_id"],
                     target=target_by_id[q["question_id"]], boundary=corpus.REVIEW[q["question_id"]][3],
                     witness=q["expected_evidence_ids"], needs=q["constraints"]) for q in tables["queries_dev"]]
    for item in original + drafts:
        qid = item["id"]
        new = qid.startswith("n")
        labels = [describe(w) for w in item["needs"]] if new else [SPECIAL.get(qid,corpus.REVIEW[qid][2])]
        fields = [corpus.ATTRS[n["attribute"]] for n in item["needs"]] if qid not in SPECIAL else [SPECIAL[qid]]
        rows = []
        for pid, p in products.items():
            facts = [f for f in tables["facts"] if f["product_id"] == pid]
            state, checks = assess(qid, item["needs"], facts)
            require(len(checks) == len(labels), "constraint arity")
            if new and pid == item["target"]:
                require(state == "match" and set(item["witness"]) == {v for x in checks for v in x["ids"]},
                        "target evidence mismatch " + qid)
            brand = brands[p["brand"]]
            name = brand + " " + p["model"] + (" 2025版" if p["variant"] == "2025版" else "")
            rows.append(dict(product=pid, name=name, brand=brand, state=state, checks=checks,
                             caution=WARNINGS.get(pid, inventory["access"][p["brand"]])))
        rows.sort(key=lambda r: (r["product"] != item["target"], r["state"] != "match", r["name"]))
        hits = sorted({r["brand"] for r in rows if r["state"] == "match"})
        questions.append(dict(id=qid, family=item["family"], text=item["text"], source="draft" if new else "original",
                              boundary=item["boundary"], target=item["target"], needs=labels, fields=fields, rows=rows,
                              matched_brands=hits, gap=None if qid == rules.WEIGHT else max(0, 3-len(hits))))
    require(len(questions) == inventory["goals"]["dev_questions"], "draft count")
    result = dict(version=VERSION, approved=0, formal=0, generation_allowed=False, split="dev_draft_only",
                  records=inventory["records_hash"], config=inventory["config_hash"], drafts=canonical_hash(drafts),
                  questions=questions, priorities=priorities(questions),
                  absent_brands=[name for k,name in brands.items() if all(p["brand"] != k for p in products.values())])
    return dict(result, digest=canonical_hash(result))


def export(dest):
    from app.research.mouse_workshop_view import render
    result = build()
    html = render(result).encode("utf8")
    dest.mkdir(exist_ok=False, parents=True)
    with (dest / "无线鼠标开发题核查.html").open("xb") as f:
        f.write(html)
    with (dest / "matrix.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, ensure_ascii=False, allow_nan=False, indent=2)
    return dict(sha256=sha256(html).hexdigest(), digest=result["digest"], questions=len(result["questions"]),
                approved=0, formal=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new private local folder, do not redistribute candidate details")
    args = parser.parse_args()
    if args.out:
        print(json.dumps(export(args.out)))
    else:
        matrix = build()
        print(json.dumps(dict(digest=matrix["digest"], questions=len(matrix["questions"]), approved=0, formal=0,
                              candidate_brand_counts=[len(q["matched_brands"]) for q in matrix["questions"]])))
