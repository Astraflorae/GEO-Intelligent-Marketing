"""Compare a completed call_transfer --measure directory with the sealed first trial."""
import argparse
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import call_transfer as ct

KINDS = {"gap": "缺漏", "covered": "覆盖", "conflict": "冲突", "ambiguous": "存疑"}
ROUTES = {"trial": "手填", "linked": "选取来源"}
CLEAR = tuple(k for k in KINDS if k != "ambiguous")


def history(trial, summary):
    """Keep 72 historical observations separate from the reused u01..u12 IDs."""
    groups, old, known, labels = ct.lr.inputs()
    n = len(old)
    obs = trial["obs"]
    cut = dict(inputs=ct.digest(ct.bookings.inputs(old)), sources=obs["sources"], rows=obs["rows"][:n])
    scored = ct.judge(old, cut)
    result = {}
    for group, items in groups.items():
        hits = {r["id"]: scored[r["id"]]["correct"] for r in items}
        ct.require(sum(hits.values()) == summary["earlier"][group], "earlier score mismatch")
        result[items[0]["id"][0].upper()] = hits
    views = trial["views"][n:n+len(known)]
    for sector in ct.lr.INPUTS:
        hits = {}
        for item, view in zip(known, views, strict=True):
            label = labels[item["id"]]
            if label["sector"] == sector:
                code = label["case"].upper() + "·" + KINDS[label["condition"]]
                hits[code] = ct.correct(ct.lr.decision(view), label["condition"])
        ct.require(sum(hits.values()) == summary["known"][sector], "history mismatch")
        result[next(iter(hits))[0]] = hits
    ct.require(sum(map(len, result.values())) == 72, "history length")
    return result


def load(folder=None):
    recorded = ct.replay(folder)
    if folder is not None:
        ct.require(ct.digest(ct.read_json(folder / "scores.json")) == ct.digest(recorded),
                   "saved scores differ from replay")
    trial, linked = (ct.sealed(name) if folder is None else ct.read_json(folder / (name + ".json"))
                     for name in ("trial", "linked"))
    derived = ct.evaluate(ct.sealed("old"), trial, linked, frozen=folder is None)
    ct.require(all(recorded[k] == v for k, v in derived.items()), "changed run during replay")
    rows = recorded["cases"]
    for row, view, link in zip(rows, trial["views"][-len(rows):], linked["rows"], strict=True):
        ct.require(view["id"] == link["id"] == row["id"], "unpaired report")
        row["hints"] = {"trial": view["next_step"], "linked": link["original"]["body"]["next_step"]}
    return dict(code=recorded["code"], rows=rows, history=history(trial, recorded["regression"]),
                trial=ct.digest(trial), linked=ct.digest(linked))


def change(a, b):
    return f"{a} → {b}"


def deltas(left, right):
    ct.require(left.keys() == right.keys(), "unpaired conditions")
    return ("、".join(k for k in left if right[k] and not left[k]) or "—",
            "、".join(k for k in left if left[k] and not right[k]) or "—")


def state(result):
    verdict = {"theme_only": "暂缓", "insufficient": "证据不足", "covered": "已覆盖",
               "missing_site": "判缺漏", "extract_gap": "检查抽取", "retrieval_gap": "检查检索"}
    label = "指出冲突" if result["conflict"] else verdict.get(result["verdict"], "其他")
    return label + ("并建议补页" if result["propose"] else "")


def markers(row, route):
    risk = row[route]["propose"] and row["condition"] != "gap"
    return ("达标" if row[route]["correct"] else "未达标") + ("·误提" if risk else "")


def text(value):
    value = escape(" ".join(value.split()), quote=False)
    for c in "\\|[]*_!" + chr(96):
        value = value.replace(c, "\\" + c)
    return value


def details(data):
    lines = ["下表的单个编号表示两种途径提示相同。不同则按手填、选取来源顺序列出。"
             "还原与撤回依次列出，两项均通过记为“是/是”。", "",
             "|题号与原页|手填判定|选取来源判定|复测达标情况（手填/选取）|提示编号|追加后判定|还原/撤回|",
             "|---|---|---|---|---|---|---|"]
    hints = {}
    for pair in zip(*(run["rows"] for run in data), strict=True):
        row = pair[1]
        cells = [row["case"].upper() + "·" + KINDS[row["condition"]] + " " + row["id"]]
        cells.extend(change(*(state(r[route]) for r in pair)) for route in ROUTES)
        cells.append("/".join(markers(row, route) for route in ROUTES))
        labels, checks = [], []
        for r in pair:
            codes = [hints.setdefault(r["hints"][k], str(len(hints)+1)) for k in ROUTES]
            labels.append(codes[0] if codes[0] == codes[1] else "/".join(codes))
            checks.append("/".join("是" if r[k] else "否" for k in ("restored", "revoked")))
        cells.extend([change(*labels), change(*(state(r["draft"]) for r in pair)), change(*checks)])
        lines.append("|" + "|".join(cells) + "|")
    lines += ["", "### 原页核对后的提示", ""]
    lines.extend(f"- {code}　{text(hint)}" for hint, code in hints.items())
    return lines


def render(first, repeat):
    _, cases, _, key = ct.inputs()
    data = (first, repeat)
    expected = [(uid, item["case"], item["condition"]) for uid, item in key.items()]
    for run in data:
        ct.require([(r["id"], r["case"], r["condition"]) for r in run["rows"]] == expected,
                   "changed order, case or condition")
    lines = ["# 订座电话时段 · 已见合成开发题回归", "",
             "比较封存首测中试验版的原样输入与本次复测。8 道已见题，每题四页，页间相关。"
             "未做独立真人审核。事后措辞变体不计分，正式回答新增 0 条。不能据此推断新题表现或真实推荐率。", "",
             "## 两种核对途径", "",
             "明确场景包括缺漏、覆盖和冲突。缺漏须有知识依据且实际给出补页建议，覆盖须两层充分，"
             "冲突须明确指出。存疑仅要求保守暂缓，全部暂缓也能得 8/8。"
             "误提指在非缺漏页建议修改。重复题的两种途径分别统计。", "",
             "|运行|途径|明确达标 /24|缺漏 /8|覆盖 /8|冲突 /8|存疑 /8|三明确全对 /8|四页全对 /8|误提 /24|可能同源提示 /32|",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for route, name in ROUTES.items():
        for label, run in zip(("首测", "复测"), data):
            stats = ct.summarize(run["rows"], route)
            counts = stats["by_kind"]
            hints = sum("同源" in r["hints"][route] for r in run["rows"])
            values = [sum(counts[k] for k in CLEAR), *(counts[k] for k in KINDS),
                      len(stats["clear_complete"]), len(stats["complete"]), stats["wrong_edit"], hints]
            lines.append(f"|{label}|{name}|" + "|".join(map(str, values)) + "|")
    lines += ["", "## 逐题得失", "", "箭头从首测到复测。新增和失去分别列出达标状态翻转的页面，得失相抵时也保留明细。",
              "A04 的两张公告也可理解为同页冲突，仍沿用事先的存疑标签。", "",
              "|题号|途径|明确达标 /3|存疑达标 /1|新增达标|失去达标|",
              "|---|---|---:|---:|---|---|"]
    for owner in cases:
        for route, name in ROUTES.items():
            before, after = ({KINDS[r["condition"]]: r[route]["correct"] for r in run["rows"]
                              if r["case"] == owner} for run in data)
            gained, lost = deltas(before, after)
            hits = [sum(x[KINDS[k]] for k in CLEAR) for x in (before, after)]
            ambiguous = [int(x[KINDS["ambiguous"]]) for x in (before, after)]
            lines.append(f"|{owner.upper()}|{name}|{change(*hits)}|{change(*ambiguous)}|{gained}|{lost}|")
    lines += ["", "## 原页、临时追加与还原", "",
              "仅在诊断输入末尾追加知识原句。还原指去掉检查时间后的响应一致，撤回指知识改为需复审后旧选择返回 HTTP 409。"
              "两途径差异包括判定、证据充分性、冲突和建议标记。提示文字另列。", "",
              "|运行|两途径判定差异 /32|缺漏追加后覆盖 /8|冲突追加后仍指出 /8|还原一致 /32|撤回后拒绝 /32|",
              "|---|---:|---:|---:|---:|---:|"]
    for label, run in zip(("首测", "复测"), data):
        rows = run["rows"]
        different = sum(r["trial"] != r["linked"] for r in rows)
        covered = sum(ct.correct(r["draft"], "covered") for r in rows if r["condition"] == "gap")
        conflict = sum(ct.correct(r["draft"], "conflict") for r in rows if r["condition"] == "conflict")
        lines.append(f"|{label}|{different}|{covered}|{conflict}|{sum(r['restored'] for r in rows)}|"
                     f"{sum(r['revoked'] for r in rows)}|")
    lines += ["", *details(data), "", "## 另列历史 72 个场景", "",
              "手填记录的前 48 条按各自原协议判分。随后 G 组餐饮与 H 组鼠标各 12 个场景。"
              "历史 U 组与本轮原页有重号，按原始位置分开核算。", "",
              "|题组|场景数|达标数|新增达标|失去达标|", "|---|---:|---:|---|---|"]
    for group, left in first["history"].items():
        right = repeat["history"][group]
        gained, lost = deltas(left, right)
        lines.append(f"|{group}|{len(left)}|{change(sum(left.values()), sum(right.values()))}|{gained}|{lost}|")
    lines += ["", "## 复算定位", "", "下列为程序按规范化 JSON 计算的 SHA-256，按首测、复测排列。"
              "应用清单相同表示本次复跑使用了同一组被跟踪的源文件。临时库标识和时间可能变化。", ""]
    for key, name in (("code", "应用源文件清单"), ("trial", "手填记录"), ("linked", "选取来源记录")):
        lines.append(f"- {name}　" + change(*(run[key] for run in data)))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path, help="completed call_transfer --measure directory")
    parser.add_argument("--out", required=True, type=Path, help="new Markdown path")
    args = parser.parse_args()
    report = render(load(), load(args.run))
    with args.out.open("x", encoding="utf8", newline="\n") as output:
        output.write(report)


if __name__ == "__main__":
    main()
