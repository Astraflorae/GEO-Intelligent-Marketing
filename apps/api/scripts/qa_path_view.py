"""Recompute frozen results before rendering a separate, post-observation QA replay."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import score_qa_path as audit

POST = "2c6b6fa3832957854fa747662b776f1352713c29"
BASE_DIGEST = "afdafe68dce06f941487a50037bd12c6a41307d79aac6467a448bc53dd651a46"
TERMINALS = {"known":"876842593a93ffc61a4b5d942fa91c7365d2526c1101c37eed545a9c5c569dd3",
             "new":"ac87e252a80afaacd6c0c1cce1a0d930e5a7401303f37916f983728283974488"}
VERDICTS = {"correct":"正确","partial":"部分正确","wrong":"有误","abstain":"未答"}
LABELS = ("旧版", "冻结版", "事后回归")
NOTES = {
    "i1-casual": "冻结版引齐两条资料，却把底部圆键答成左侧前键。对照 i02 的操作说明与 i04 的侧键用途。",
    "j3-casual": "冻结版说对了布质，却只引了蓝牙记忆位。真正的依据是 j04 中的包装清单。",
    "g1-casual": "两公里半在 3 公里内。两份餐品共 56 元，只需加一次 6 元配送费。",
    "h1-short": "超过首段 1.2 公里，按两公里加收。餐费 135 元，加首段 4 元和续段 6 元。",
    "j4-short": "随盒附带充电线并不说明线长。回答保留未知时也要检查是否给了无关的引用。",
    "e3-short": "已见开发题。资料列出门店单价，没有写明外送同价。估算应说明前提。",
}


def _panel(row, judgment):
    last = row["views"][-1]["keys"] if row["views"] else []
    calls = row["requests"]
    usages = [r.get("usage") for r in calls]
    tokens = sum(u["total_tokens"] for u in usages) if all(usages) else None
    declared, _ = audit._declarations(row)
    return dict(answer=row["content"], initial=row["retrieved"], displayed=row["sources"],
                visible=last, cited=row["cited"], declared=sorted(declared), calls=len(calls),
                tokens=tokens, status=row["status"], method=("模型" if calls else
                "本地核对" if row["provider"]=="local_evidence" else "未生成"), judgment=judgment,
                trust=row["trust"], reason=row["refuse_reason"])


def build():
    frozen = audit.summarize()
    audit.require(audit.digest(frozen) == audit.digest(audit.read(audit.ROOT/"summary.json")) == BASE_DIGEST,
                  "frozen comparison changed")
    report = dict(frozen_digest=BASE_DIGEST, version=POST, mode="development_repeat", formal_answer_count=0)
    data = {}
    for group in ("new","known"):
        merchants,items,questions,pairs = audit.run.corpus(group)
        stages = audit.observed(group)
        labels = audit.review(stages,audit.ROOT) if group=="new" else {}
        rerun = audit.load(audit.ROOT/"regression"/group, POST, group)
        audit.require(list(rerun.values())[-1]["sha256"] == TERMINALS[group], "rerun mismatch")
        report[group] = {"terminal":TERMINALS[group], "metrics":audit.arm(rerun,pairs),
                         "changed_text":[k for k,r in rerun.items() if r["content"] != stages["after"][k]["content"]]}
        for q,(owner,question) in questions.items():
            panels = []
            for stage,rows in {**stages,"repeat":rerun}.items():
                verdict = ("　".join(k+" "+VERDICTS[v[stage+"/"+q]] for k,v in labels.items())
                           if labels and stage!="repeat" else "")
                panels.append(_panel(rows[q],verdict))
            data[q] = dict(merchant=merchants[owner][0],question=question,group=group,
                           requires=pairs[q.split("-")[0]]["requires"],panels=panels,
                           facts={k:item["text"] for k,item in items.items() if k[0]==owner},
                           note=NOTES.get(q,""))
    return frozen,report,data


def _ids(keys):
    return "、".join(escape(x) for x in keys) or "—"


def _panel_html(i, panel, required):
    evidence = set(panel["cited"])
    satisfied = bool(required) and set(required) <= evidence
    if not required:
        badge = "有引用，需复核" if evidence else "未附引用"
    else:
        badge = "必要引用齐全" if satisfied else "必要引用未齐"
    tags = "good" if satisfied else "waiting" if required or evidence else "plain"
    stats = [("初检",panel["initial"]),("展示",panel["displayed"]),
             ("末次入模" if panel["calls"] else "本地核对范围",panel["visible"])]
    if panel["calls"]:
        stats.append(("模型列出的有效编号",panel["declared"]))
    stats.append(("最终引用",panel["cited"]))
    trace = "".join(f'<dt>{k}</dt><dd>{_ids(vals)}</dd>' for k,vals in stats)
    ver = (*audit.VERSIONS.values(),POST)[i][:7]
    tokens = "未知" if panel["tokens"] is None else str(panel["tokens"])
    decision = ("AI 判读　"+panel["judgment"]) if panel["judgment"] else "未另评正文"
    return f"""<section class="arm v{i}"><div class="top"><strong>{LABELS[i]}</strong><code>{ver}</code></div>
    <div><span class="flag {tags}">{badge}</span> <small>{decision}</small></div>
    <div class="answer">{escape(panel['answer']) or '未生成正文'}</div><dl>{trace}</dl>
    <div class="tail">{panel['method']}　{panel['calls']} 次请求　{tokens} token</div></section>"""


def render(frozen,report,data):
    choices,articles = [],[]
    for key,info in data.items():
        short = "简短" if key.endswith("short") else "口语"
        title = info["merchant"]+" · "+short+" · "+info["question"]
        choices.append(f'<option value="{key}">{escape(title)}</option>')
        facts = "".join(f'<li class="{"selected" if k in info["requires"] else ""}"><code>{k}</code>'
                        f'<span>{escape(text)}</span></li>' for k,text in info["facts"].items())
        panels = "".join(_panel_html(i,p,info["requires"]) for i,p in enumerate(info["panels"]))
        group = "冻结后新编" if info["group"]=="new" else "此前已见"
        expected = _ids(info["requires"]) if info["requires"] else "资料不足，未指定必要引文"
        hint = f'<aside>{escape(info["note"])}</aside>' if info["note"] else ""
        articles.append(f"""<article id="{key}" hidden><div class="context">{group}　/　{escape(info['merchant'])}
       　/　{short}问法　·　预设依据 {expected}</div><h2>{escape(info['question'])}</h2>
        {hint}<div class="arms">{panels}</div>
        <h3>同店原始资料 <small>底色标出预设依据</small></h3><ul>{facts}</ul></article>""")
    stats = []
    for group,caption in (("new","冻结后新编"),("known","已有开发题")):
        section = frozen[group]["all"]
        before,after = (section[k]["both"] for k in audit.VERSIONS)
        n = section["after"]["intents"]
        repeated = report[group]["metrics"]["both"]
        stats.append(f'<div><b>{caption}</b> <span>旧版 {before}/{n}　→　冻结版 {after}/{n}</span>'
                     f'<em>事后回归 {repeated}/{n}</em></div>')
    shortcuts = "".join(f'<button data-case="{k}">{title}</button>' for k,title in zip(
        NOTES, ["引齐仍答错","答对却引错","按单收费","超距进位","资料不足","有条件估算"],strict=True))
    script_hash = b64encode(sha256(SCRIPT.encode()).digest()).decode()
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{script_hash}'">
<title>见引 · 问答证据回放</title><style>{CSS}</style><main>
<header>见引　/　开发实验　·　餐饮与无线鼠标 <span>12 家虚构商户　96 问　288 条记录</span></header>
<h1>引用齐了，回答就对了吗？</h1>
<p>每个可答意图各问两次，简短和口语问法都引齐预设依据才计一次。开发人员看过新题后才做事后回归。</p>
<div class="summary">{''.join(stats)}</div>
<nav aria-label="典型问题">{shortcuts}</nav>
<div class="picker"><button id="back" aria-label="上一问">‹</button>
<select id="question" aria-label="切换问题">{''.join(choices)}</select><button id="next" aria-label="下一问">›</button>
<small id="idx" aria-live="polite"></small></div><noscript>请允许页面运行本地脚本，以便切换记录。</noscript>
{''.join(articles)}
<footer>仅用于开发复核。新题的旧版与冻结版正文由两次 AI 判读，未做独立人工评审。编号齐全不保证每句得到支持。
显示为“本地核对范围”的资料未发送给模型。末次入模显示实际送入最后一次请求的资料。
旧题 f1 沿用原参考 f02，若要判断当日是否营业，另查 f01。正式样本为 0，未测量平台曝光或推荐率。</footer>
</main><script>{SCRIPT}</script></html>"""


SCRIPT = """
const pick=document.querySelector('#question'), btns=[...document.querySelectorAll('[data-case]')];
function show(key) {
 const target=document.getElementById(key);
 if(!target || target.tagName!=='ARTICLE')return;
 const last=document.querySelector('article:not([hidden])');
 if(last)last.hidden=true;
 target.hidden=false;pick.value=key;
 document.querySelector('#idx').textContent=(pick.selectedIndex+1)+' / '+pick.length;
 btns.forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.case===key)));
}
function step(d){show(pick.options[(pick.selectedIndex+pick.length+d)%pick.length].value)}
pick.onchange=()=>show(pick.value);
btns.forEach(b=>b.onclick=()=>show(b.dataset.case));
document.querySelector('#back').onclick=()=>step(-1);
document.querySelector('#next').onclick=()=>step(1);
show('i1-casual');
"""


CSS = """
*{box-sizing:border-box}body{margin:0;background:#f6f6f1;color:#183a39;font:16px/1.56 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:1260px;margin:auto;padding:22px 30px}header,.top,.picker,nav{display:flex;align-items:center;gap:8px}
header,.top{justify-content:space-between}header{font-size:14px;color:#496461;font-weight:600}
h1{margin:10px 0 2px;line-height:1.28;font-size:clamp(26px,3vw,34px)}
h2{font-size:clamp(19px,2vw,24px);line-height:1.42;margin:5px 0 10px}h3{font-size:16px;margin:16px 0 6px}
p,small,.tail,.context,footer{color:#506967}small,.tail{font-size:13px}p{margin:2px 0 13px;font-size:15px}
.summary,.arms,ul{display:grid;gap:12px;grid-template-columns:repeat(2,minmax(0,1fr))}
.summary>div{display:flex;align-items:center;gap:12px;flex-wrap:wrap;background:#163f3d;color:white;padding:12px 16px;border-radius:9px}
.summary em{margin-left:auto;color:#ffe5ad;font-style:normal;font-size:14px}nav{flex-wrap:wrap;margin:16px 0 8px}
button,select{font:inherit;color:inherit;background:white;border:1px solid #bbccc6;border-radius:7px;padding:7px 13px;cursor:pointer}
button[aria-pressed=true]{background:#176456;border-color:#176456;color:white}button:hover{border-color:#176456}
button:focus-visible,select:focus-visible{outline:3px solid #a76c20;outline-offset:2px}.picker select{flex:1;min-width:0;text-overflow:ellipsis}
.picker small{min-width:54px;text-align:right}.picker button{font-size:23px;line-height:1.1}.context{margin-top:17px;font-size:14px}
aside{border-left:4px solid #b47522;background:#fff0d3;padding:8px 14px;border-radius:3px;margin-bottom:12px}
.arms{grid-template-columns:repeat(3,minmax(0,1fr))}.arm{background:white;border:1px solid #d5dfd7;border-radius:10px;
padding:14px 16px;display:flex;flex-direction:column;gap:9px;overflow-wrap:anywhere}
.top{font-size:18px}.v2{border-color:#b78a51}.v2 strong{color:#895118}code{color:#486764;font-size:13px}
.flag{display:inline-block;font-size:13px;padding:3px 8px;border-radius:5px}.good,.selected{background:#e3f2eb;color:#125b49}
.waiting{color:#954321;background:#ffede2}.plain{background:#eef2ef}.answer{white-space:pre-wrap;margin-bottom:5px}
dl{margin:auto 0 0;display:grid;grid-template-columns:auto 1fr;gap:2px 13px;font-size:14px;padding-top:8px;border-top:1px solid #dde6df}
dt{color:#516966}dd{margin:0}ul{margin:0;padding:0;gap:6px}li{display:flex;gap:10px;padding:8px 12px;list-style:none;
background:#fff;border-radius:5px;font-size:14px}footer{font-size:14px;margin:18px 0}
@media(max-width:1000px){.arms,.summary,ul{grid-template-columns:1fr}.summary>div{gap:7px}.picker small{min-width:40px}}
@media(max-width:580px){main{padding:14px}header{display:block}header span{display:block}button{font-size:14px;padding:8px}
.summary>div{display:grid;grid-template-columns:1fr auto;padding:11px 12px;font-size:14px}.summary span{grid-column:1/-1;grid-row:2}
.summary em{font-size:13px}.picker{gap:5px}.picker select{font-size:14px}.arm{padding:13px}}
"""


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output",type=Path)
    args = cli.parse_args()
    parts = build()
    if args.output:
        with args.output.open("x",encoding="utf8",newline="\n") as out:
            out.write(render(*parts)+"\n")
    print(json.dumps({"questions":len(parts[2]),"repeat":audit.digest(parts[1]),"formal":0}))
