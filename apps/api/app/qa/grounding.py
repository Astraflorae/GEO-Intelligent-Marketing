"""把检索结果交给模型，并检查回答有没有落到这些证据上。"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from app.knowledge.conflicts import conflict_components
from app.knowledge.limits import (
    CONTEXT_SNIPPET_CHARS,
    KINDS,
    OPERATING_KINDS,
    QA_CONTEXT_CHARS,
    QA_HISTORY_CHARS,
)
from app.retrieval.evidence_builder import EvidenceHit

LABELS = {key: title for key, title in KINDS}
NO_KNOWLEDGE = "当前知识库没有找到可靠资料。"
UNCONFIGURED = "尚未配置模型服务，没有生成回答。"
UNVERIFIED_PREFIX = "以下文字没能关联到检索证据，不能视为已证实事实。"
BAD_CITATION = "模型没有基于资料给出可用回答。"
LOW_CRED_HINT = "这些资料可信度不足，不能当作已核实事实。"


def context_messages(
    question: str,
    hits: list[EvidenceHit],
    conflicts: list[str],
    low_cred: bool = False,
    history: list[tuple[str, str]] | None = None,
) -> list[dict[str, str]]:
    blocks = []
    used = 0
    for hit in hits:
        body = (hit.snippet or hit.content or "")[:CONTEXT_SNIPPET_CHARS]
        line = " · ".join(
            part
            for part in (
                f"条目 {hit.item_id}",
                hit.kind_label,
                hit.section_title,
                body,
            )
            if part
        )
        if used + len(line) > QA_CONTEXT_CHARS:
            break
        blocks.append(line)
        used += len(line) + 1
    conflict_line = ""
    if conflicts:
        names = "、".join(LABELS.get(kind, kind) for kind in conflicts)
        conflict_line = f"这些类型存在互相冲突的资料：{names}。必须告诉用户冲突，不能自行选定一条当事实。\n"
    stale_line = ""
    if any(hit.kind in OPERATING_KINDS and hit.freshness_status == "stale" for hit in hits):
        stale_line = "其中包含已过期的经营类资料，回答必须声明资料已过期，不得当作现行事实。\n"
    low_line = f"{LOW_CRED_HINT}\n" if low_cred else ""
    system = (
        "你是商家知识问答助手。只能使用用户消息中的资料回答，不要补充资料里没有的营业时间、地址、价格、产品、数量或历史。"
        "不要要求人工确认；官网高可信且无冲突的资料可以陈述，但仍必须在 cited_item_ids 填写用到的条目编号。"
        "仅在资料互相冲突、资料已过期、或整体可信度不足时提出警告。"
        "网页若把相关表述写成使命、愿景、理念或价值观，而问题问的是品牌理念，就依据原文回答，并保留原文用词。"
        "资料里已经有能回答问题的语句时，不要因为缺少人工确认或用词不完全相同就拒绝。"
        "资料只覆盖问题的一部分时，回答已有证据的部分，并写明其余没有资料。"
        "直接用 Markdown 写给用户看的正文：段落、列表或表格都可以。不要输出 JSON，不要输出 answer、cited_item_ids 这些字段名。"
        "回答尽量短：事实题两三句；列表每项一行且只写资料里的具体名称；流程按顺序写步骤标题，不要复述全部摘录。"
        "问流程或步骤时，按资料中的先后顺序列出，不要打乱。"
        "问列出若干商品时，只写资料里出现的具体名称；栏目名（如畅销产品）不是商品。数量不足时写明资料里只有这些，不要编造。"
        f"只有没有任何资料涉及这个问题时，才只回答：{NO_KNOWLEDGE}"
        "正文结束后另起一行，写：CITED: 条目编号，用逗号分隔，最多 8 个。核对引用由系统完成。"
    )
    if history:
        clipped = []
        for role, text in history[-4:]:
            clipped.append(f"{role}: {(text or '')[:QA_HISTORY_CHARS]}")
        if clipped:
            system += "近期对话仅作指代，不能替代本轮资料。\n" + "\n".join(clipped)
    user = f"{conflict_line}{stale_line}{low_line}问题：{question}\n\n资料：\n" + "\n".join(blocks)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def continue_messages(messages: list[dict[str, str]], partial: str) -> list[dict[str, str]]:
    return [
        *messages,
        {"role": "assistant", "content": partial[:2000]},
        {
            "role": "user",
            "content": "上一轮因长度限制中断。从断开处继续写完，不要重复已写出的句子，不要编造资料里没有的事实。写完后另起一行给出 CITED: 编号。",
        },
    ]


def conflict_kinds(hits: list[EvidenceHit]) -> list[str]:
    # One side of a known conflict may be absent from a truncated top-k.
    observed = {i for group in conflict_components(hits) for i in group}
    return list(dict.fromkeys(
        hit.kind for i, hit in enumerate(hits)
        if hit.review_status != "rejected"
        and (i in observed or hit.conflict_group_id or hit.trust_status == "conflict")
    ))


CITED_SPLIT = re.compile(r"\n(?:CITED|引用条目)\s*[:：]\s*", re.I)


def visible_answer(raw: str) -> str:
    text = _strip_fence(raw)
    if _looks_like_json(text) or text.lstrip().startswith("{"):
        match = re.search(r'"answer"\s*:\s*"((?:\\.|[^"\\])*)', text)
        if not match:
            return ""
        return _looks_clean(_decode_partial(match.group(1)), nested=True)
    body = CITED_SPLIT.split(text, maxsplit=1)[0]
    return _looks_clean(body.rstrip(), nested=True)


def parse_output(raw: str) -> dict[str, object]:
    text = _strip_fence(raw)
    parsed = _load_json_object(text) if _looks_like_json(text) or text.lstrip().startswith("{") else None
    if isinstance(parsed, dict):
        answer = parsed.get("answer")
        if isinstance(answer, list):
            answer = "\n".join(str(item) for item in answer)
        return {
            "answer": _looks_clean(str(answer or "").strip()),
            "cited_item_ids": parsed.get("cited_item_ids") or [],
            "conflict_note": parsed.get("conflict_note") or "",
        }
    parts = CITED_SPLIT.split(text, maxsplit=1)
    cited = _ids_from_cited(parts[1]) if len(parts) > 1 else _ids_from_text(text)
    extracted = visible_answer(text)
    if _looks_like_json(text) and not extracted:
        return {"answer": "", "cited_item_ids": [], "conflict_note": ""}
    return {"answer": extracted, "cited_item_ids": cited, "conflict_note": ""}


def _ids_from_cited(blob: str) -> list[str]:
    return [item.strip(" ,;，") for item in re.split(r"[,\s]+", blob.strip()) if len(item.strip(" ,;，")) >= 8]


def _strip_fence(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    return text


def _looks_like_json(text: str) -> bool:
    compact = text.lstrip()
    return compact.startswith("{") and '"answer"' in compact[:80]


def _looks_clean(text: str, nested: bool = False) -> str:
    value = (text or "").strip()
    if _looks_like_json(value):
        if nested:
            return ""
        inner = visible_answer(value)
        return inner if inner and not _looks_like_json(inner) else ""
    if value.startswith('"answer"') or value.startswith("'answer'"):
        return ""
    return value


def _load_json_object(text: str) -> dict | None:
    start = text.find("{")
    if start < 0:
        return None
    snippet = text[start:]
    try:
        parsed, _index = json.JSONDecoder().raw_decode(snippet)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        pass
    repaired = _repair_json(snippet)
    if repaired:
        try:
            parsed = json.loads(repaired)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _repair_json(text: str) -> str:
    if not text.lstrip().startswith("{"):
        return ""
    body = text.rstrip()
    if body.count('"') % 2 == 1:
        body += '"'
    opens = body.count("{") - body.count("}")
    opens = max(opens, 0)
    brackets = body.count("[") - body.count("]")
    brackets = max(brackets, 0)
    return body + ("]" * brackets) + ("}" * max(opens, 1))


def _ids_from_text(text: str) -> list[str]:
    match = re.search(r'"cited_item_ids"\s*:\s*\[([^\]]*)', text)
    if not match:
        return []
    return [item.strip(' "') for item in match.group(1).split(",") if item.strip(' "')]


def _overlap_chars(answer: str, content: str) -> int:
    left = "".join(answer.split())
    right = "".join(content.split())
    if not left or not right:
        return 0
    best = 0
    for i in range(len(left)):
        for j in range(i + 8, len(left) + 1):
            piece = left[i:j]
            if piece in right and len(piece) > best:
                best = len(piece)
    return best


def _should_backfill(answer: str, hit: EvidenceHit) -> bool:
    compact = "".join((hit.content or "").split())
    if not compact:
        return False
    overlap = _overlap_chars(answer, hit.content)
    if overlap >= 8:
        return True
    return overlap / max(len(compact), 1) >= 0.30


def finalize(raw: str, hits: list[EvidenceHit]) -> tuple[str, str, list[str], str, str]:
    parsed = parse_output(raw)
    answer = str(parsed.get("answer") or "").strip()
    answer = _looks_clean(answer)
    cited = [str(item) for item in parsed.get("cited_item_ids") or [] if str(item)]
    note = str(parsed.get("conflict_note") or "").strip()
    allowed = {hit.item_id for hit in hits}
    cited = [item_id for item_id in cited if item_id in allowed]
    refuse_reason = ""
    conflicts = conflict_kinds(hits)
    if not answer and hits:
        answer = BAD_CITATION
        refuse_reason = "bad_citation"
        trust = "unverified"
        return answer, trust, [], note, refuse_reason
    if not answer:
        return NO_KNOWLEDGE, "not_applicable", [], note, "no_knowledge"
    refusal = NO_KNOWLEDGE in answer
    if not refusal and not cited:
        cited = [hit.item_id for hit in hits if _should_backfill(answer, hit)]
    if conflicts and "冲突" not in answer and "冲突" not in note:
        names = "、".join(LABELS.get(kind, kind) for kind in conflicts)
        note = f"这些资料存在冲突：{names}。没有自动选择其中一条作为事实。"
    stale_hits = [hit for hit in hits if hit.kind in OPERATING_KINDS and hit.freshness_status == "stale"]
    if stale_hits and "资料已过期" not in answer:
        answer = f"{answer}\n资料已过期，不能当作现行事实。".strip()
    if note and note not in answer:
        answer = f"{answer}\n{note}".strip()
    cited_hits = [hit for hit in hits if hit.item_id in set(cited)]
    if cited or refusal:
        trust = "grounded"
        if refusal:
            refuse_reason = refuse_reason or "no_knowledge"
    else:
        trust = "unverified"
        refuse_reason = "bad_citation"
        if answer and not answer.startswith(UNVERIFIED_PREFIX) and answer != BAD_CITATION:
            answer = f"{UNVERIFIED_PREFIX}\n{answer}"
    return answer, trust, cited, note, refuse_reason


def _decode_partial(body: str) -> str:
    characters: list[str] = []
    index = 0
    while index < len(body):
        if body[index] != "\\":
            characters.append(body[index])
            index += 1
            continue
        if index + 1 >= len(body):
            break
        escaped = body[index + 1]
        mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}
        if escaped in mapping:
            characters.append(mapping[escaped])
            index += 2
            continue
        if escaped == "u" and index + 6 <= len(body):
            try:
                characters.append(chr(int(body[index + 2 : index + 6], 16)))
            except ValueError:
                break
            index += 6
            continue
        break
    return "".join(characters)


def chunk_text(chunks: Iterator[str]) -> Iterator[tuple[str, str]]:
    """产出新增的可见回答片段，以及到目前为止的原始文本。"""
    raw = ""
    shown = ""
    for chunk in chunks:
        raw += chunk
        current = visible_answer(raw)
        if current.startswith(shown):
            fresh = current[len(shown) :]
            shown = current
            if fresh:
                yield fresh, raw
        else:
            shown = current
            yield current, raw
