"""Compare two offline v1 mouse worksheets. This module never approves research records."""
from collections import Counter
from hashlib import sha256
from html import escape
import os
from pathlib import Path
import stat
import unicodedata

from .evaluation_io import _parse


ROOT = Path(__file__).resolve().parents[4]
LIMIT = 128 * 1024
FORMAT = "jianyin-mouse-notes/v1"
STATES = ("待核", "退回", "核对过")
GROUPS = {"missing": "缺行", "pending": "待核", "disputed": "分歧",
          "returned": "均退回", "checked": "均核对过"}


class NotesError(ValueError):
    """Only constant messages from this exception may reach the terminal."""


def _require(ok, message):
    if not ok:
        raise NotesError(message)


def _directory(folder):
    path = Path(folder if folder is not None else ROOT / ".local/goal/review").absolute()
    _require(".." not in path.parts and path.parent != path and not ROOT.is_relative_to(path),
             "请指定独立的本机受控目录。")
    if path.is_relative_to(ROOT):
        _require(any(path.is_relative_to(ROOT / part) for part in (".local/goal", "research/local")),
                 "不能在仓库的公开目录处理私人笔记。")
    if os.name == "nt":
        import ctypes
        _require(len(path.drive) == 2 and path.drive[1] == ":" and path.drive[0].isalpha()
                 and ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 3
                 and all(":" not in name and name.rstrip(" .") == name for name in path.parts[1:]),
                 "请使用本机固定磁盘上的普通目录。")
        _require(not any(name.casefold() in {"public", "all users", "wwwroot", "programdata"}
                         for name in path.parts), "不能使用公用目录。")
    for part in [*reversed(path.parents), path]:
        info = part.lstat()
        _require(stat.S_ISDIR(info.st_mode) and not _linked(info), "目录不可使用链接、联接或占位符。")
    _require(path.resolve(strict=True) == path, "不能使用重定向目录。")
    if os.name == "posix" and not path.is_relative_to(ROOT):
        _require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                 "仓库外仅允许本人独占的目录，请检查访问权限。")
    return path


def _linked(info):
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _member(folder, name, suffix):
    path = Path(name)
    if path.parts == (path.name,):
        path = folder / path
    path = path.absolute()
    reserved = os.name == "nt" and (os.path.isreserved(path.name) if hasattr(os.path, "isreserved")
                                    else path.is_reserved())
    _require(path.parent == folder and path.suffix.lower() == suffix and ":" not in path.name
             and not reserved, "请选择所指定目录内的 JSON 笔记和新 HTML 文件。")
    return path


def _read(path):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and not _linked(info) and info.st_nlink == 1,
             "笔记须为独立普通文件，不接受链接或占位符。")
    with path.open("rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())), "读取时笔记发生变化。")
        raw = stream.read(LIMIT + 1)
    _require(0 < len(raw) <= LIMIT, "每份笔记须为非空文件且不超过 128 KiB。")
    try:
        return _parse(raw.decode("utf-8-sig")), sha256(raw).hexdigest()
    except (ValueError, RecursionError):
        raise NotesError("笔记不是有效的 UTF-8 JSON，或含有重复字段。") from None


def _units(s):
    # Browser maxlength and v1's JavaScript length count UTF-16 code units.
    return sum(2 if ord(c) > 0xffff else 1 for c in s)


def _validate(data, snapshot, pages, ids):
    _require(type(data) is dict and set(data) == {"format", "snapshot", "reviewer", "page", "notes"}
             and data["format"] == FORMAT and data["snapshot"] == snapshot
             and isinstance(data["page"], str) and data["page"] in pages, "格式或候选版本不匹配。")
    name = data["reviewer"]
    _require(isinstance(name, str) and 1 <= _units(name) <= 32
             and all(c.isalnum() or c in "._-" for c in name), "复核人代号无效。")
    notes = data["notes"]
    _require(isinstance(notes, list) and 0 < len(notes) <= len(ids), "笔记行数无效。")
    indexed = {}
    for row in notes:
        _require(type(row) is dict and set(row) == {"fact_id", "status", "note"}, "笔记行字段不符。")
        fid, note = row["fact_id"], row["note"]
        _require(isinstance(fid, str) and fid in ids and fid not in indexed,
                 "笔记含未知或重复事实编号，请重新导出。")
        _require(row["status"] in STATES and isinstance(note, str) and _units(note) <= 280
                 and not any(unicodedata.category(c) in {"Cc", "Cs"} or
                             "\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069" for c in note),
                 "笔记含无效状态、超长备注或控制字符。")
        indexed[fid] = row
    return indexed


def _outcome(left, right):
    if left is None or right is None:
        return "missing"
    if "待核" in (left["status"], right["status"]):
        return "pending"
    if left["status"] != right["status"]:
        return "disputed"
    return "returned" if left["status"] == "退回" else "checked"


def _reason_missing(row):
    return bool(row and row["status"] == "退回" and not any(
        not c.isspace() and unicodedata.category(c) != "Cf" for c in row["note"]))


def _group(tables, opinions):
    """Preserve worksheet order, group by codepoint span, join opinions by ID only."""
    from scripts.build_review_sheet import _fact
    grouped = {}
    stats = Counter(dict.fromkeys(GROUPS, 0))
    stats["returns_without_reason"] = 0
    for doc in tables["documents"]:
        for n, f in enumerate(tables["facts"], 1):
            if f["document_id"] != doc["document_id"]:
                continue
            span = f["evidence_span"]
            a, b = span["start"], span["end"]
            _require(span["offset_unit"] == "unicode_codepoint" and span["scope"] == "short_excerpt"
                     and 0 <= a < b <= len(doc["excerpt"]) and doc["excerpt"][a:b] == span["quote"],
                     "固定候选表的原文区间不一致。")
            votes = [index.get(f["fact_id"]) for index in opinions]
            state = _outcome(*votes)
            stats[state] += 1
            stats["returns_without_reason"] += sum(map(_reason_missing, votes))
            key = (doc["document_id"], a, b)
            grouped.setdefault(key, []).append((n, _fact(f), votes, state))
    return grouped, stats


def compare(left, right, out, *, folder=None):
    """Return non-personal totals only. The private HTML is created exclusively."""
    from scripts import build_review_sheet as sheet
    directory = _directory(folder)
    target = _member(directory, out, ".html")
    tables = sheet._tables()  # Enforces the v1 public metadata allowlist before reading notes.
    docs = [d["document_id"] for d in tables["documents"]]
    ids = [f["fact_id"] for doc in docs for f in tables["facts"] if f["document_id"] == doc]
    _require(len(set(ids)) == len(ids) == len(tables["facts"]), "候选事实编号不完整。")
    originals, opinions = [], []
    for name in (left, right):
        data, digest = _read(_member(directory, name, ".json"))
        index = _validate(data, sheet.SNAPSHOT, docs, ids)
        originals.append((data["reviewer"], digest, list(index) == ids))
        opinions.append(index)
    _require(len({unicodedata.normalize("NFKC", r).casefold() for r, *_ in originals}) == 2,
             "请使用两名不同复核人的笔记，勿比较同一人的两次导出。")
    grouped, stats = _group(tables, opinions)
    stats.update(facts=len(ids), spans=len(grouped), documents=len(docs),
                 nonstandard_files=sum(not item[2] for item in originals))
    content = _render(tables, grouped, originals, stats, sheet.SNAPSHOT).encode()
    try:
        with open(target, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
            stream.write(content)
    except FileExistsError:
        raise NotesError("已有同名文件，请另选新文件名。") from None
    return dict(stats)


CSS = """
*{box-sizing:border-box}
body{max-width:1100px;margin:auto;padding:24px;background:#f4f6f2;color:#1b342b;
  font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
h1,h2,h3,p{margin:0 0 .45rem}h1{font-size:1.7rem}h2{font-size:1.15rem}h3{font-size:1rem}
header,section,nav{background:white;border:1px solid #dbe4da;padding:20px;border-radius:15px;margin-bottom:15px}
small,.secondary{font-size:.88rem;color:#50665a}
.totals,.pair{display:grid;gap:8px}.totals{grid-template-columns:repeat(auto-fit,minmax(108px,1fr));margin:14px 0}
.totals div,.pair div{padding:10px 13px;border-radius:10px;background:#f1f5ee;min-width:0}
.totals strong{font-size:1.35rem;display:block;font-variant-numeric:tabular-nums}
.pair{grid-template-columns:repeat(2,minmax(0,1fr))}
.pair p,blockquote{white-space:pre-wrap;margin:5px 0}
.warn,.totals .warn,.pair .warn{color:#7d2f15;background:#fff0db}
.warn{padding:3px 7px;border-radius:6px}
blockquote{padding:7px 14px;border-left:3px solid #598064;background:#f5f8f5}
article{margin-top:14px;border-top:1px solid #dbe4da;padding-top:12px;break-inside:avoid;scroll-margin:155px}
article:target,section:target{outline:3px solid #bd8744;outline-offset:5px}
a{color:#225e48;display:inline-block;margin:2px 10px 2px 0;text-underline-offset:3px}
nav p:last-child{margin-bottom:0}code{font-size:.85em}summary{cursor:pointer;color:#225e48;margin:7px 0}
@media(max-width:670px){body{padding:9px}header,section,nav{padding:14px}
  .pair{grid-template-columns:1fr}.totals{grid-template-columns:1fr 1fr}h1{font-size:1.35rem}}
@media print{nav,a{display:none}body{padding:0;background:white}}
"""


def _opinion(name, vote):
    status = vote["status"] if vote else "缺行"
    note = escape(vote["note"]) if vote else ""
    warn = '<strong class="warn">退回未写理由</strong>' if _reason_missing(vote) else ""
    body = f"<p>{note}</p>" if note else "<p class=secondary>未写备注</p>" if vote else ""
    return f"<div><bdi>{escape(name)}</bdi> · <b>{status}</b> {warn}{body}</div>"


def _render(tables, grouped, originals, stats, snapshot):
    from base64 import b64encode
    integrity = b64encode(sha256(CSS.encode()).digest()).decode()
    lines = [f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{integrity}';
 base-uri 'none'; form-action 'none'; connect-src 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>无线鼠标 · 两份复核笔记</title><style>{CSS}</style></head>
<body><header><p class="secondary">见引　/　内部核对　/　仅限本机</p>
<h1>无线鼠标 · 两份复核笔记</h1>
<p>{stats['documents']} 个产品页中有 {stats['spans']} 段不同摘录，共 {stats['facts']} 条候选事实。
同段中的事实分别判断。同一来源的多条判断不增加独立证据数量。</p>
<p>两份笔记只用于定位待核事项。代号和核对结果不能证明身份、资料使用许可或正式批准。请勿外传。</p>"""]
    for name, _, standard in originals:
        if not standard:
            lines.append(f'<p class="warn"><bdi>{escape(name)}</bdi> 的文件有缺行或行序改变，'
                         '无法按原表直接续填。仅按事实编号排查，请重新索取原始导出。</p>')
    lines.append('<div class="totals">')
    for key, label in GROUPS.items():
        style = "warn" if stats[key] and key != "checked" else ""
        lines.append(f'<div class="{style}">{label}<strong>{stats[key]}</strong></div>')
    lines.append(f"""</div><p>每条只计一类。先查缺行，再看是否待核。两人均已标记且结论相反才算分歧。
另有 {stats['returns_without_reason']} 份退回意见未写理由，按人次计。</p>
<p class="secondary">序号取自候选事实表。原文区间按 Unicode 码点从 0 开始，左含右不含。
两人状态一致时仍请核对各自的备注。</p><details><summary>查看候选版本和笔记文件摘要</summary>""")
    for name, digest, _ in originals:
        lines.append(f'<p><bdi>{escape(name)}</bdi> · 笔记 SHA-256 <code>{digest}</code></p>')
    lines.append(f'<p class="secondary">候选表版本 <code>{snapshot}</code></p></details></header>')
    products = {p["product_id"]: p for p in tables["products"]}
    brands = {m["merchant_id"]: m["name"] for m in tables["merchants"]}
    docs = {d["document_id"]: d for d in tables["documents"]}
    queue = {k: [] for k in ("分歧", "退回未写理由", "缺行", "待核", "均退回")}
    sections = []
    for (did, start, end), rows in grouped.items():
        doc = docs[did]
        model = products[doc["product_id"]]["model"]
        title = escape(brands[doc["merchant_id"]] + " " + model)
        span_id = f"span-{rows[0][0]}"
        sections.append(f'<section id="{span_id}"><h2>{title}</h2><small>{escape(did)} · [{start}, {end})</small>'
                        f'<blockquote>{escape(doc["excerpt"][start:end])}</blockquote>')
        for n, fact, votes, state in rows:
            label = GROUPS[state]
            link = f'<a href="#item-{n}">{escape(model)} #{n}</a>'
            if label in queue:
                queue[label].append(link)
            if any(map(_reason_missing, votes)):
                queue["退回未写理由"].append(link)
            detail = escape("　".join(fact["conditions"]) or "其他条件未注明")
            title = escape(fact["label"] + " " + fact["value"])
            columns = "".join(_opinion(person[0], vote)
                              for person, vote in zip(originals, votes, strict=True))
            sections.append(f"""<article id="item-{n}"><h3>#{n}　{title} · {label}</h3>
<p class="secondary">{detail}　<code>{escape(fact['id'])}</code></p>
<div class="pair">{columns}</div><a href="#{span_id}">查看本段摘录 ↑</a>
<a href="#queue">返回待核清单 ↑</a></article>""")
        sections.append("</section>")
    lines.append('<nav id="queue" aria-label="待核清单"><h2>待核清单</h2>')
    for label, links in queue.items():
        if len(links) > 8:
            lines.append(f"<details><summary>{label} · {len(links)} 条</summary>{''.join(links)}</details>")
        elif links:
            lines.append(f"<p><b>{label}</b>　{''.join(links)}</p>")
    if not any(queue.values()):
        lines.append("<p>两人均标记为核对过。请继续查看原始判断和备注。</p>")
    return "\n".join([*lines, "</nav><main>", *sections, "</main></body></html>"])
