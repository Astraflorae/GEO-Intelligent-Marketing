"""Two offline returns for the existing public development corpus. No identity inference."""
from collections import Counter
from pathlib import Path
import re
import secrets

from . import case_links as links
from .case_questions import digest, require
from .evaluation_io import read_json

PROTOCOL = "open-links-human-1"
BUNDLE = "4e8067bc4d8c5355e6d4f0913ab2dcb684b460d1e9b0978d2d953cead4c54076"
TASKS = "ef37b994a2ca79b046ad7420507b172338ac3f93e19f2892822335aad3258ab5"
EVENTS = "52b7b9b103646106f3756004d43f0c568ce2a1cb70d4dc3801768a9f71e95cb7"
CREDITS = """五例开发资料，可能有误。中文摘要经翻译、节选与改写。答句摘自本地模型输出。案例文字沿用 CC BY-SA 4.0（https://creativecommons.org/licenses/by-sa/4.0/）。原条目及作者如下。
Wikivoyage 贡献者，Dalian/Zhongshan，Eat
https://en.wikivoyage.org/w/index.php?title=Dalian/Zhongshan&oldid=5457003
Wikipedia 贡献者，Arc Mouse
https://en.wikipedia.org/w/index.php?title=Arc_Mouse&oldid=1336537962
Wikipedia 贡献者，Magic Mouse
https://en.wikipedia.org/w/index.php?title=Magic_Mouse&oldid=1371314094
Wikipedia 贡献者，List of Logitech products
https://en.wikipedia.org/w/index.php?title=List_of_Logitech_products&oldid=1384625181"""


def source(bundle):
    require(digest(bundle) == BUNDLE, "原始开发记录与固定版本不同")
    tasks, events = links.prepare(bundle)
    require(digest(tasks) == TASKS and digest(events) == EVENTS, "题目、引文或位置映射与固定版本不同")
    return tasks, events


def forms(tasks, batch):
    """Rebuild two independently ordered anonymous forms from a host-held batch."""
    require(isinstance(batch, str) and re.fullmatch("[0-9a-f]{32}", batch), "批号无效")
    require(digest(tasks) == TASKS, "任务摘要不符")
    result = []
    used = set()
    for side in ("a", "b"):
        seed = [PROTOCOL, batch, side]
        ordered = sorted(tasks, key=lambda k: digest([seed, "order", k]))
        mapping = {digest([seed, "code", k])[:10]: k for k in ordered}
        require(len(mapping) == len(tasks) and used.isdisjoint(mapping), "题号冲突，请重新生成")
        used.update(mapping)
        form = digest([seed, "form"])[:16]
        rows = [dict(code=c, **tasks[k]) for c, k in mapping.items()]
        packet = dict(protocol=PROTOCOL, form=form, binding=digest([PROTOCOL, form, rows]), tasks=rows)
        result.append((packet, mapping))
    require(result[0][0]["form"] != result[1][0]["form"]
            and list(result[0][1].values()) != list(result[1][1].values()), "表单顺序冲突，请重新生成")
    return result


def issue(bundle):
    tasks, _ = source(bundle)
    batch = secrets.token_hex(16)
    packets = [p for p, _ in forms(tasks, batch)]
    host = dict(protocol=PROTOCOL, batch=batch, bindings=[p["binding"] for p in packets])
    return host, packets


def load(path: Path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1_048_576, "需要不超过 1 MiB 的普通 JSON 文件")
    return read_json(path)


def validate(data, packet, mapping):
    require(isinstance(data, dict) and set(data) == {"protocol", "form", "binding", "reviewer", "entries"},
            "回收文件字段不符")
    require(all(data[k] == packet[k] for k in ("protocol", "form", "binding")), "回收文件与此批次或表单不符")
    person = data["reviewer"]
    require(isinstance(person, str) and re.fullmatch("[a-zA-Z0-9_-]{2,16}", person), "请核实代号")
    rows = data["entries"]
    require(isinstance(rows, list) and len(rows) == len(mapping), "题目数量不完整，不能使用未完成的草稿")
    votes = {}
    for row in rows:
        require(isinstance(row, dict) and set(row) == {"code", "label", "note"}, "题目字段不符")
        code, note = row["code"], row["note"]
        require(isinstance(code, str) and code in mapping and mapping[code] not in votes, "题号缺失、重复或无效")
        require(row["label"] in links.LABELS and isinstance(note, str)
                and 4 <= len(note.strip()) <= 240 and "\0" not in note and not re.search(r"[\ud800-\udfff]", note), "请检查判定和理由")
        votes[mapping[code]] = row["label"]
    return person.casefold(), votes


def agreement(pairs, labels):
    """Unweighted Cohen's kappa on distinct tasks, never on repeated occurrences."""
    counts = Counter(pairs)
    n = counts.total()
    left, right = Counter(), Counter()
    for (a, b), value in counts.items():
        left[a] += value
        right[b] += value
    matches = sum(counts[k, k] for k in labels)
    chance_n = sum(left[k] * right[k] for k in labels)
    return dict(n=n, matched=matches, observed=matches / n if n else None,
                expected=chance_n / (n * n) if n else None,
                kappa=(matches * n - chance_n) / (n * n - chance_n) if n * n > chance_n else None,
                matrix={a: {b: counts[a, b] for b in labels} for a in labels})


def compare(bundle, host, first, second):
    tasks, events = source(bundle)
    require(isinstance(host, dict) and set(host) == {"protocol", "batch", "bindings"}
            and host["protocol"] == PROTOCOL, "主持文件格式不符")
    issued = forms(tasks, host["batch"])
    require(host["bindings"] == [p["binding"] for p, _ in issued], "主持文件与任务不匹配")
    users, votes, codes = [], [], []
    for data, (packet, mapping) in zip((first, second), issued, strict=True):
        user, labels = validate(data, packet, mapping)
        users.append(user)
        votes.append(labels)
        codes.append({v: k for k, v in mapping.items()})
    require(users[0] != users[1], "两份代号重复，请核实独立性")
    pairs = {k: (votes[0][k], votes[1][k]) for k in tasks}
    binary = [tuple("full" if value == "full" else "rest" for value in pair) for pair in pairs.values()]
    positions = {k: [] for k in pairs}
    rows = []
    for cell, occurrences in zip(bundle["cells"], events, strict=True):
        for i, item in enumerate(occurrences, 1):
            key = item["id"]
            a, b = pairs[key]
            item["state"] = a if a == b else "disputed"
            positions[key].append(dict(round="uniform" if cell["uniform"] else "mixed", ordinal=cell["ordinal"],
                                       occurrence=i, target=item["target"], start=item["start"], end=item["end"]))
        flags = links.flags(occurrences, cell["reading"]["state"]) if cell["status"] == "succeeded" else None
        rows.append({**cell, "links": occurrences, "flags": flags})
    rounds = {}
    for uniform, group in ((False, "mixed"), (True, "uniform")):
        current = [r for r in rows if r["uniform"] == uniform]
        rounds[group] = dict(**links.describe(current), cases={
            c["id"]: links.summarize([r for r in current if r["case_id"] == c["id"]]) for c in bundle["cases"]})
    review = [dict(task=k, a=codes[0][k], b=codes[1][k], labels=pairs[k], **tasks[k], positions=positions[k])
              for k in pairs if pairs[k][0] != pairs[k][1]]
    return dict(protocol=PROTOCOL, scope="posthoc_development_only", identity_verified=False,
                formal_answers=0, core_reading_origin="existing_ai_development", bundle_hash=BUNDLE,
                tasks_hash=TASKS, events_hash=EVENTS,
                bindings=host["bindings"], receipt_hashes=[digest(first), digest(second)],
                six_labels=agreement(pairs.values(), links.LABELS), full_vs_rest=agreement(binary, ("full", "rest")),
                combined=links.describe(rows), rounds=rounds, disagreements=review, credits=CREDITS)
