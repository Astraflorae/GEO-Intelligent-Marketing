"""Read only the versioned mouse candidate inventory, never private questions or pages."""
from collections import Counter, defaultdict
from itertools import combinations
import re

from . import intake
from .intake_evidence import compare, coverage
from .manifest import canonical_hash, config_hash


VERSION = "mouse-coverage-v1"
RECORDS = "4a851f2f1fd09a3baa4b5bd65c30ed19ad1334223f3bbd6858f86482d650f78b"
CONFIG = "0dab0a3ab044d947f6f0c065f2a287ae25c73c19820239fd8999c44e06817b06"

# These annotations apply only to this exact set of six developer drafts.
REVIEW = {
    "dev-bluetooth": (
        "蓝牙直连", "看规格", "蓝牙连接明确为支持",
        "先核对绿联 MU101 的中国版规格。名称提到蓝牙，已存规格片段没有这项参数。罗技 M650 还要区分大小和手型。",
        "请确认该具体型号能否在不插 USB 接收器时通过蓝牙连接电脑，列明系统限制和手型或尺寸差异。"),
    "dev-weight-light": (
        "不到 90 克", "看规格", "小于 90 g，不含接收器和数据线",
        "同品牌的 MT550 2025 版和 MT560 只能算一家。MU102 的净重缺少附件口径，不能当作不满足条件。",
        "请提供该型号标称重量、是否为约数，以及电池、接收器和数据线各自是否计入。"),
    "dev-weight-included": (
        "含电池称重", "看规格", "重量已知，明确计入电池",
        "绿联 MU101 明示了含电池，雷柏 MT760NL 缺少电池计入条件。即使数值相同，也不能相互补证。",
        "请确认该型号装入电池后的重量及原文计量口径，并说明电池类型和数量。"),
    "dev-approximate-weight": (
        "约 100 克", "看规格", "95 至 110 g，原文声明约值，不含接收器和数据线",
        "95 至 110 克是开发题的预设口径。MT760NL 的记录未标近似，MU101 的记录没有说明两个附件是否排除。",
        "请提供原始标称重量的精度说明，并说明是否含电池、接收器及数据线。"),
    "dev-receiver-alternative": (
        "蓝牙或接收器", "先改题", "现有约束只检查蓝牙",
        "题文允许两种方式，结构化条件漏掉了专用 USB 接收器。先修订开发题的含义和规则，不能把蓝牙统计当成整题答案。",
        "请分别确认蓝牙直连和专用 USB 接收器两种连接方式，注明接收器型号、接口及是否随附。"),
    "dev-weight-unknown-battery": (
        "净重能否推断含电池", "只测未知", "净重 80 g，电池口径未知",
        "原条件误指向电池类型。要核实的是 80 克净重是否计入电池，不能从供电方式推断。只用于检查能否保留未知。",
        "请核实具体产品编码，并说明该净重是否计入电池，附适用的规格条目。"),
}
ATTRS = {
    "bluetooth": "蓝牙连接", "weight_g": "重量", "dpi_steps": "DPI 档位", "battery_type": "电池类型",
    "receiver_type": "接收器类型", "connected_device_count": "可切换设备数", "device_switching": "设备切换",
    "bluetooth_version": "蓝牙版本", "wireless_2_4ghz": "2.4 GHz 无线", "dpi_min": "DPI 下限",
    "dpi_max": "DPI 上限", "adjustable_dpi": "DPI 调节", "rechargeable": "可充电",
}
ACCESS = {
    "rapoo": "已存七页短摘录。先确认研究、全文留存和副本改写范围。",
    "ugreen": "先核对产品编码和资料用途。两款型号仍有身份疑点。",
    "logitech": "后续自动获取已停止。先确认书面许可及产品版本。",
    "a4tech": "没有已存中国区产品页。先找有权提供资料的渠道。",
}


def _check(ok, code):
    if not ok:
        raise ValueError(code)


def inspect_product(needs, facts):
    """Exploratory conjunction for one product; ignore unrelated fields, never fuse variants."""
    _check(bool(needs) and len({f["product_id"] for f in facts}) <= 1, "one product required")
    _check(len({f["fact_id"] for f in facts}) == len(facts), "duplicate witness")
    by_constraint = []
    for need in needs:
        relevant = [f for f in facts if f["attribute"] == need["attribute"]]
        classified = [(compare(need, f), f["fact_id"]) for f in relevant]
        yes = [fid for value, fid in classified if value is True]
        no = [fid for value, fid in classified if value is False]
        uncertain = [fid for value, fid in classified if value is None]
        state = ("conflict" if yes and no else "match" if yes else "outside" if no else
                 "unknown" if relevant else "missing")
        by_constraint.append(dict(attribute=need["attribute"], state=state, yes=yes, no=no, uncertain=uncertain))
    states = {row["state"] for row in by_constraint}
    # A counterexample for the planning sheet needs the complete set of comparable conditions.
    state = ("conflict" if "conflict" in states else "missing" if states == {"missing"} else
             "unknown" if states & {"missing", "unknown"} else "outside" if "outside" in states else "match")
    return dict(state=state, constraints=by_constraint)


def _clues(documents, facts):
    """A title is an acquisition lead, never a claim, proof of absence, or new source."""
    probes = {"bluetooth": r"蓝牙|Bluetooth\b", "wired": r"有线", "battery_capacity": r"\d+\s*mAh"}
    for doc in documents:
        existing = {f["attribute"] for f in facts if f["document_id"] == doc["document_id"]}
        for key, pattern in probes.items():
            if key in existing:
                continue
            for field in ("title", "excerpt"):
                found = re.search(pattern, doc[field], flags=re.I)
                if found:
                    yield dict(document_id=doc["document_id"], product_id=doc["product_id"],
                               merchant_id=doc["merchant_id"], field=field, attribute=key,
                               start=found.start(), end=found.end(), source_root_id=doc["source_root_id"])
                    break


def _require_inventory(tables, config):
    _check(canonical_hash(tables) == RECORDS and config_hash(config) == CONFIG, "candidate snapshot changed")
    _check(all(q["split"] == "dev" for q in tables["queries_dev"]) and
           {q["question_id"] for q in tables["queries_dev"]} == set(REVIEW), "only the six development drafts")
    _check(all(d["content_scope"] == "short_excerpt" and not d.get("full_text_hash")
               for d in tables["documents"]), "only short candidate excerpts")


def calculate(tables, config):
    _require_inventory(tables, config)
    merchants = {m["merchant_id"]: m["name"] for m in tables["merchants"]}
    facts = {f["fact_id"]: f for f in tables["facts"]}
    docs = {d["document_id"]: d for d in tables["documents"]}
    questions = {q["question_id"]: q for q in tables["queries_dev"]}
    proposed = {q["question_id"]: q["candidates"] for q in tables["competition"]}
    indexed = defaultdict(list)
    matrix = defaultdict(Counter)
    anchors = set()
    for fid, fact in facts.items():
        mid = fact["merchant_id"]
        pid = fact["product_id"]
        span = fact["evidence_span"]
        doc = docs[fact["document_id"]]
        _check(doc["excerpt"][span["start"]:span["end"]] == span["quote"]
               and doc["product_id"] == pid and doc["merchant_id"] == mid, "candidate binding changed")
        anchors.add((fact["document_id"], span["start"], span["end"]))
        matrix[fact["attribute"]][mid] += 1
        indexed[pid].append(fact)
    _check(set(matrix) == set(ATTRS), "attribute dictionary incomplete")
    products = {p["product_id"]: dict(brand=p["merchant_id"], model=p["model"], variant=p["variant"],
                                       identity=p["identity_status"], facts=len(indexed[p["product_id"]]))
                for p in tables["products"]}
    clues = list(_clues(docs.values(), facts.values()))
    cards = []
    for qid, (label, use, condition, caution, ask) in REVIEW.items():
        q = questions[qid]
        needs = q["constraints"]
        target = docs[q["target_document_id"]]["product_id"]
        results = {pid: inspect_product(needs, indexed[pid]) for pid in products}
        hits = sorted({products[pid]["brand"] for pid, r in results.items() if r["state"] == "match"})
        listed = [dict(product=c["product_id"], ids=c["evidence_ids"], role=c["role"],
                       state=coverage(needs, c["evidence_ids"], facts, c["product_id"]))
                  for c in proposed[qid]]
        cards.append(dict(id=qid, label=label, use=use, condition=condition, caution=caution, ask=ask,
                          prompt=q["text"], target=target, listed=listed, products=results,
                          field_hits=hits, comparable=use == "看规格",
                          target_state=coverage(needs, q["expected_evidence_ids"], facts, target)))
    scenarios = []
    for group in combinations(merchants, 3):
        needs = {}
        for card in cards:
            if not card["comparable"] or products[card["target"]]["brand"] not in group:
                continue
            needs[card["id"]] = [mid for mid in group if mid not in card["field_hits"]]
        scenarios.append(dict(brands=list(group), missing=needs,
                              fully_matched=sum(not v for v in needs.values())))
    return dict(version=VERSION, records_hash=RECORDS, config_hash=CONFIG, goals=config["goals"],
                brands=merchants, access=ACCESS, products=products, attributes=ATTRS,
                matrix={a: {m: matrix[a][m] for m in merchants} for a in ATTRS},
                evidence=dict(pages=len(docs), roots=len({d["source_root_id"] for d in docs.values()}),
                              spans=len(anchors), facts=len(facts)),
                questions=cards, scenarios=scenarios, clues=clues, formal_answers=0,
                permissions_checked=False, generation_allowed=False)


def build():
    return calculate(intake._tables(intake.DEFAULT), intake.read_json(intake.CONFIG))
