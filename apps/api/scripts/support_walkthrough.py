"""Recalculate one deliberately synthetic example with six citation arrangements."""
import argparse
from copy import deepcopy
from html import escape
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.research import attribution, evaluation, target_support
from app.research.evaluation_io import read_json, read_jsonl
from scripts.attribute_geo import demo_probe


DATA = ROOT / "research/fixtures/attribution"
CASES = (
    ("base", "原句", "20:00 与资料一致。两个口径均达标，但回答没有说明儿童餐椅，不能据此判定完整回答了问题。"),
    ("repeat", "重复角标", "同一主张连续引用两次相同来源。两处都核对，同一主张与同一来源只计一对。"),
    ("extra", "末尾再列来源", "第一处角标有依据。末尾的 [S2] 前有独立的资料标题，无法挂到主张上。主指标仍达标，逐项核查未通过。"),
    ("conflict", "另加错误时间", "20:00 打烊有依据。第二句写 10:00 开门，而原文为 09:00。主指标会保留第一句的支持，逐项核查会发现第二句的矛盾。"),
    ("alone", "只列来源", "20:00 与资料一致，但角标只出现在末尾的来源列表中。正确的事实也可能没有合格的引用。"),
    ("unmapped", "多出未知编号", "多出的 [S99] 不在模型输入中。它被单独登记，但不指向目标页。两个口径都通过也不能保证所有来源都可靠。"),
)


def _variant(case, answer, labels):
    # Only fixed synthetic text from the checked-in fixture. No uploaded answers or ballots.
    claim, = labels["claims"]
    link, = claim["citations"]
    if case == "repeat":
        answer = answer.replace("[S2]", "[S2][S2]")
        claim["citations"].append(dict(link, start=answer.rindex("[S2]")))
    elif case == "conflict":
        sentence = "周末10:00开门"
        start = len(answer)
        answer += sentence + "[S2]。"
        labels["claims"].append(dict(claim_id="c2", start=start, end=start+len(sentence), quote=sentence,
                                     relevant=True, correct=False, adopted_fact_ids=[],
                                     citations=[dict(link, start=answer.rindex("[S2]"), support="contradicted")]))
    elif case in ("extra", "alone", "unmapped"):
        if case == "alone":
            answer = answer.replace("[S2]", "")
            claim["citations"] = []
        answer += "参考资料 " + ("[S99]" if case == "unmapped" else "[S2]")
        labels["unattached_markers"] = [dict(start=answer.rindex("["), reason="单列的资料编号", kind="unlinked")]
    elif case != "base":
        raise ValueError("unknown synthetic case")
    return answer, labels


def build():
    plan = read_json(DATA / "plan.json")
    answers = read_jsonl(DATA / "answers.jsonl")
    reviews = read_jsonl(DATA / "reviews.jsonl")
    repairs = read_jsonl(DATA / "repairs.jsonl")
    probe = demo_probe()
    if plan["mode"] != "synthetic" or any(r["kind"] != "synthetic" for r in reviews):
        raise ValueError("requires the synthetic fixture")
    pid, = (r["probe_id"] for r in probe.audit if r["arm"] == "D")
    # Verify the unchanged fixture before building separate, in-memory examples.
    attribution.adjudicate(plan, probe.audit, probe.contexts, answers, reviews)
    cases = []
    for case, title, note in CASES:
        rows, annotations = deepcopy(answers), deepcopy(reviews)
        d, = (r for r in rows if r["probe_id"] == pid)
        original = d["answer"]
        review, = (r for r in annotations if r["probe_id"] == pid)
        for entry in review["reviews"]:
            d["answer"], entry["labels"] = _variant(case, original, entry["labels"])
        inputs = plan, probe.audit, probe.contexts, rows
        task, = (t for t in attribution.build_review_tasks(*inputs) if t["probe_id"] == pid)
        review["task_hash"] = task["task_hash"]
        result = attribution.adjudicate(*inputs, annotations)
        score = evaluation.evaluate(plan, result["results"], repairs)
        summary = target_support.describe(score, result["results"], repairs=repairs)
        arm = summary["groups"][0]["arms"]["D"]
        unmapped = score["groups"][0]["arms"]["D"]["unmapped_citations"]
        cases.append(dict(case=case, title=title, note=note, answer=d["answer"], markers=len(task["markers"]),
                          unmapped=unmapped, scoring_digest=score["data_hash"], counts=arm))
    source, = (s["text"] for s in task["sources"] if s["citation_id"] == "S2")
    return dict(mode="synthetic", formal_answer_count=0, question=task["question"], source=source, cases=cases)


def render(data):
    controls, panels = [], []
    for i, row in enumerate(data["cases"], 1):
        arm = row["counts"]
        pairs = arm["target_pairs"]
        checked = " checked" if i == 1 else ""
        controls.append(f'<label><input type="radio" name="demo" value="{i}"{checked}>'
                        f'<span>{i}　{escape(row["title"])}</span></label>')
        answer = re.sub(r"\[S[0-9]+\]", lambda m: "<mark>"+m[0]+"</mark>", escape(row["answer"]))
        metrics = []
        for label, value in (("至少一条相关主张有充分支持", arm["primary_n"]),
                             ("逐项核查目标页引用", arm["all_supported_n"])):
            metrics.append(f'<div class="m v{value}"><span>{label}</span><b>{"通过" if value else "未通过"}</b></div>')
        panels.append(f"""<article id="view{i}"><h2>{escape(row["title"])}</h2><p class="answer">{answer}</p>
        <div class="scores">{''.join(metrics)}</div><p class="note">{escape(row["note"])}</p>
        <div class="ledger">
        <span>目标页主张与来源 {sum(pairs.values())} 对</span>
        <span>充分支持 {pairs['supported']} 对</span><span>矛盾 {pairs['contradicted']} 对</span>
        <span>孤立角标 {arm['unattached_markers']} 个</span>
        <span>其中指向目标页 {arm['target_unattached_markers']} 个</span>
        <span>未入模编号 {row['unmapped']} 个</span></div></article>""")
    rules = "".join(f'main:has(input[value="{i}"]:checked) #view{i}{{display:block}}'
                    for i in range(1, len(panels)+1))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>见引 · 一条回答里的引用</title><style>{CSS}
@supports selector(main:has(input:checked)){{article{{display:none}}{rules}}}
@media print{{article{{display:block!important;break-inside:avoid}}fieldset{{display:none}}}}
</style><main><header>见引　/　引用核查　　·　　合成教学样例</header>
<h1>一句话有依据，整条回答的引用都可靠吗？</h1>
<p class="intro">同一道题，只改变回答里的主张和角标。切换写法，查看两种计分方式的差异。</p>
<section><p><b>用户问</b>　{escape(data['question'])}</p>
<p><b>目标页 [S2]</b>　{escape(data['source'])}</p></section>
<fieldset><legend>选择回答写法</legend><div class="choices">{''.join(controls)}</div></fieldset>
{''.join(panels)}
<footer><b>如何判读</b>　主指标检查目标页是否充分支持至少一条相关主张。逐项核查还要求引用目标页的主张全部获得充分支持，且没有指向该页的孤立角标。核查范围仅限实际入模的目标页。<br>
示例来自一条虚构餐饮回答的六种写法。预置判断由程序复算，未调用模型，无人工评审，正式样本为 0。六种写法不能当作六次独立实验。</footer></main></html>"""


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f6f5ee;color:#173c38;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1024px;margin:auto;padding:28px 32px}header{font-size:14px;font-weight:650;letter-spacing:.05em}
h1{font-size:clamp(25px,3vw,34px);line-height:1.3;margin:.5em 0 .3em}p{margin:5px 0}.intro,footer,.ledger{color:#465e59}
section{border-left:4px solid #297464;padding:6px 18px;background:#e7efe9;margin:15px 0}
fieldset{border:0;margin:0 0 15px;padding:0;min-width:0}legend{font-size:14px;margin-bottom:7px;font-weight:650}
.choices{display:grid;grid-template-columns:repeat(6,1fr);gap:6px}label{position:relative}
input{position:absolute;opacity:0}label span{display:block;text-align:center;font-size:14px;padding:10px 1px;
border:1px solid #adc1b9;border-radius:6px;cursor:pointer;background:white}
input:checked+span{color:white;background:#12564b}input:focus-visible+span{outline:3px solid #986017;outline-offset:2px}
article{background:#fff;border:1px solid #d4ded6;padding:18px 24px;margin:15px 0;border-radius:12px}
h2{font-size:15px;margin:0;color:#476965}.answer{font-size:21px;line-height:1.55;margin:6px 0 16px;font-weight:600}
mark{color:#704314;background:#fff0ca;font-size:.84em;padding:0 4px;margin-left:3px;white-space:nowrap}
.scores{display:grid;grid-template-columns:1fr 1fr;gap:10px}.m{display:flex;justify-content:space-between;align-items:center;
padding:10px 14px;font-size:15px;border-radius:5px;gap:6px}.m b{white-space:nowrap;font-size:17px}
.v1{color:#125646;background:#e2f2ec}.v0{color:#993e1b;background:#fcece2}
.note{margin:12px 0}.ledger{font-size:14px;border-top:1px solid #d7dfd9;padding-top:10px;
display:grid;grid-template-columns:repeat(3,1fr);gap:3px 8px}footer{font-size:14px}
@media(max-width:850px){.choices{grid-template-columns:repeat(3,1fr)}.scores{grid-template-columns:1fr}}
@media(max-width:560px){main{padding:18px 14px}article{padding:15px}.choices{grid-template-columns:repeat(2,1fr)}
.ledger{grid-template-columns:repeat(2,1fr);font-size:13px}
.m{padding:8px;font-size:14px}.answer{font-size:18px}section{padding:6px 10px}.m b{font-size:15px}}
"""


def export(folder):
    data = build()
    folder.mkdir(exist_ok=False, parents=True)
    for name, content in (("引用核查演示.html", render(data)), ("counts.json", json.dumps(data, ensure_ascii=False, indent=2))):
        with (folder / name).open("x", encoding="utf8", newline="\n") as out:
            out.write(content+"\n")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    result = export(parser.parse_args().out)
    print(json.dumps(dict(cases=len(result["cases"]), digest=evaluation.canonical_hash(result),
                          formal_answer_count=result["formal_answer_count"])))
