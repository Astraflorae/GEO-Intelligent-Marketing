"""把检索结果交给模型，并检查回答有没有落到这些证据上。"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace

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
UNVERIFIED_PREFIX = "回答缺少可核对的本轮引用，或含无效编号，不能视为已证实事实。"
BAD_CITATION = "模型没有基于资料给出可用回答。"
LOW_CRED_HINT = "这些资料可信度不足，不能当作已核实事实。"


@dataclass(frozen=True)
class PromptEvidence:
    """本轮真正送入模型的资料行和对应的正文片段。"""

    text: str
    hits: tuple[EvidenceHit, ...]


def prepare_evidence(hits: list[EvidenceHit], *, candidates: list[EvidenceHit] | None = None) -> PromptEvidence:
    # The model cites bare IDs. An ID shared by two candidates would flag both on reload.
    counts = Counter(hit.item_id for hit in (hits if candidates is None else candidates))
    blocks = []
    visible = []
    used = 0
    for hit in hits:
        body = (hit.snippet or hit.content or "")[:CONTEXT_SNIPPET_CHARS]
        if not hit.item_id or counts[hit.item_id] != 1 or not body.strip():
            continue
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
        visible.append(replace(hit, content=body, snippet=body))
        used += len(line) + 1
    return PromptEvidence("\n".join(blocks), tuple(visible))


def context_messages(
    question: str,
    hits: list[EvidenceHit] | PromptEvidence,
    conflicts: list[str],
    low_cred: bool = False,
    history: list[tuple[str, str]] | None = None,
) -> list[dict[str, str]]:
    scope = hits if isinstance(hits, PromptEvidence) else prepare_evidence(hits)
    conflict_line = ""
    if conflicts:
        names = "、".join(LABELS.get(kind, kind) for kind in conflicts)
        conflict_line = f"这些类型存在互相冲突的资料：{names}。必须告诉用户冲突，不能自行选定一条当事实。\n"
    stale_line = ""
    if any(hit.kind in OPERATING_KINDS and hit.freshness_status == "stale" for hit in scope.hits):
        stale_line = "其中包含已过期的经营类资料，回答必须声明资料已过期，不得当作现行事实。\n"
    low_line = f"{LOW_CRED_HINT}\n" if low_cred else ""
    system = (
        "你是商家知识问答助手。只能使用用户消息中的资料回答，不要补充资料里没有的营业时间、地址、价格、产品、数量或历史。"
        "官网高可信且无冲突的资料可以陈述，但仍须在文末列出用到的本轮条目编号。"
        "仅在资料互相冲突、资料已过期、或整体可信度不足时提出警告。"
        "网页若把相关表述写成使命、愿景、理念或价值观，而问题问的是品牌理念，就依据原文回答，并保留原文用词。"
        "资料里已经有能回答问题的语句时，不要因为缺少人工确认或用词不完全相同就拒绝。"
        "资料只覆盖问题的一部分时，回答已有证据的部分，并写明其余没有资料。"
        "直接用 Markdown 写给用户看的正文：段落、列表或表格都可以。不要输出 JSON，不要输出 answer、cited_item_ids 这些字段名。"
        "回答尽量短：事实题两三句；列表每项一行且只写资料里的具体名称；流程按顺序写步骤标题，不要复述全部摘录。"
        "问流程或步骤时，按资料中的先后顺序列出，不要打乱。"
        "问列出若干商品时，只写资料里出现的具体名称；栏目名（如畅销产品）不是商品。数量不足时写明资料里只有这些，不要编造。"
        f"只有没有任何资料涉及这个问题时，才只回答：{NO_KNOWLEDGE}"
        "正文结束后另起一行，写：CITED: 条目编号，用逗号分隔，最多 8 个。每个编号对应的资料须支持相关说法。"
    )
    if history:
        clipped = []
        for role, text in history[-4:]:
            clipped.append(f"{role}: {(text or '')[:QA_HISTORY_CHARS]}")
        if clipped:
            system += "近期对话仅作指代，不能替代本轮资料。\n" + "\n".join(clipped)
    user = f"{conflict_line}{stale_line}{low_line}问题：{question}\n\n资料：\n{scope.text}"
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


def conflicting_hits(hits: list[EvidenceHit]) -> list[EvidenceHit]:
    # One side of a known conflict may be absent from a truncated top-k.
    observed = {i for group in conflict_components(hits) for i in group}
    return [
        hit for i, hit in enumerate(hits)
        if hit.review_status != "rejected"
        and (i in observed or hit.conflict_group_id or hit.trust_status == "conflict")
    ]


def conflict_kinds(hits: list[EvidenceHit]) -> list[str]:
    return list(dict.fromkeys(hit.kind for hit in conflicting_hits(hits)))


# A model can put its footer on the same line, even repeating it later.
# Keep prose such as "excited:" and "请检查引用条目：" intact.
_FOOTER_BOUNDARY = r"(?:^|(?<=[\n\r。！？!?；;]))[ \t]*"
CITED_SPLIT = re.compile(
    _FOOTER_BOUNDARY + r"(?i:CITED|引用条目)\s*[:：]\s*|(?<![a-zA-Z0-9_])CITED\s*[:：]\s*"
)
_PENDING_FOOTER = re.compile(
    _FOOTER_BOUNDARY + r"(?i:C|CI|CIT|CITE|CITED|引|引用|引用条|引用条目)[ \t]*$"
    r"|(?<![a-zA-Z0-9_])(?:C|CI|CIT|CITE|CITED)[ \t]*$"
)


def visible_answer(raw: str, *, streaming: bool = False) -> str:
    text = _strip_fence(raw)
    if _looks_like_json(text) or text.lstrip().startswith("{"):
        match = re.search(r'"answer"\s*:\s*"((?:\\.|[^"\\])*)', text)
        if not match:
            return ""
        text = _decode_partial(match.group(1))
    parts = CITED_SPLIT.split(text, maxsplit=1)
    body = parts[0]
    if streaming and len(parts) == 1:
        # SSE tokens cannot be retracted. Hold an ambiguous prefix until
        # punctuation or the next word disambiguates it.
        body = _PENDING_FOOTER.sub("", body)
    return _looks_clean(body.rstrip(), nested=True)


def parse_output(raw: str) -> dict[str, object]:
    text = _strip_fence(raw)
    # A string inside a valid JSON object can itself contain a footer.
    # Decode first so it cannot hide invalid declared IDs later in that object.
    parsed = None
    if text.startswith("{"):
        try:
            parsed, offset = json.JSONDecoder().raw_decode(text)
        except json.JSONDecodeError:
            pass
    if isinstance(parsed, dict):
        _, footer = _split_footer(text[offset:].strip())
    else:
        body, footer = _split_footer(text)
        parsed = _load_json_object(body) if body.startswith("{") else None
    if isinstance(parsed, dict):
        answer = parsed.get("answer")
        if isinstance(answer, list):
            answer = "\n".join(str(item) for item in answer)
        body, embedded = _split_footer(str(answer or "").strip())
        note, note_ids = _split_footer(str(parsed.get("conflict_note") or ""))
        ids = parsed.get("cited_item_ids", [])
        return {
            "answer": _looks_clean(body),
            "cited_item_ids": ids + embedded + note_ids + footer if isinstance(ids, list) else ids,
            "conflict_note": note,
        }
    # Malformed output with an explicit citation field is not an uncited answer.
    cited = None if '"cited_item_ids"' in text else footer
    extracted = visible_answer(text)
    if _looks_like_json(text) and not extracted:
        return {"answer": "", "cited_item_ids": [], "conflict_note": ""}
    return {"answer": extracted, "cited_item_ids": cited, "conflict_note": ""}


def _split_footer(text: str) -> tuple[str, list[str]]:
    parts = CITED_SPLIT.split(text)
    if len(parts) == 1:
        return text, []
    # Do not drop short or unknown IDs here. They must fail validation, not trigger backfill.
    ids = []
    for chunk in parts[1:]:
        chunk = chunk.rstrip()
        if chunk.endswith("。") and chunk[:-1].strip():
            chunk = chunk[:-1]
        ids.extend(item for item in re.split(r"[,，;；、\s]+", chunk) if item)
    return parts[0].rstrip(), ids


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


def _should_backfill(answer: str, hit: EvidenceHit) -> bool:
    # A contiguous eight-character match associates an excerpt, not a claim's meaning.
    compact = "".join((hit.content or "").split())
    text = "".join(answer.split())
    return any(compact[i:i + 8] in text for i in range(len(compact) - 7))


def _echo_only(answer: str, question: str) -> bool:
    """A valid source ID cannot turn a repeated question into an answer."""
    def normalize(text):
        text = unicodedata.normalize("NFKC", text).strip()
        text = re.sub(r"^(?:[-*>]+\s*)?(?:问题|提问|问|用户问题)\s*:\s*", "", text)
        return "".join(text.split()).strip("“”「」**").rstrip("?。!")

    prompt = normalize(question)
    return bool(prompt and prompt == normalize(answer))


def finalize(raw: str, hits: list[EvidenceHit] | PromptEvidence, *, question: str = "") -> tuple[str, str, list[str], str, str]:
    """'grounded' records an ID/excerpt association or a refusal, never semantic verification."""
    scope = hits if isinstance(hits, PromptEvidence) else prepare_evidence(hits)
    hits = list(scope.hits)
    parsed = parse_output(raw)
    answer = str(parsed.get("answer") or "").strip()
    answer = _looks_clean(answer)
    note = str(parsed.get("conflict_note") or "").strip()
    if _echo_only(answer, question):
        return "模型重复了问题，未给出可核实的答案。请查看本轮资料。", "unverified", [], note, "bad_citation"
    allowed = {hit.item_id for hit in hits}
    declared = parsed.get("cited_item_ids")
    invalid = not isinstance(declared, list)
    cited = []
    if isinstance(declared, list):
        for item_id in declared:
            if not isinstance(item_id, str) or item_id not in allowed:
                invalid = True
            elif item_id not in cited:
                cited.append(item_id)
    refuse_reason = ""
    conflicts = conflict_kinds(hits)
    if not answer and hits:
        answer = BAD_CITATION
        refuse_reason = "bad_citation"
        trust = "unverified"
        return answer, trust, [], note, refuse_reason
    if not answer:
        return NO_KNOWLEDGE, "not_applicable", [], note, "no_knowledge"
    refusal = answer == NO_KNOWLEDGE and not note
    if refusal:
        cited = []
    elif not invalid and not cited:
        cited = [hit.item_id for hit in hits if _should_backfill(answer, hit)]
    if conflicts and "冲突" not in answer and "冲突" not in note:
        names = "、".join(LABELS.get(kind, kind) for kind in conflicts)
        note = f"这些资料存在冲突：{names}。没有自动选择其中一条作为事实。"
    stale_hits = [hit for hit in hits if hit.kind in OPERATING_KINDS and hit.freshness_status == "stale"]
    if stale_hits and "资料已过期" not in answer:
        answer = f"{answer}\n资料已过期，不能当作现行事实。".strip()
    if note and note not in answer:
        answer = f"{answer}\n{note}".strip()
    if refusal:
        # Do not associate a refusal with any of the claimed sources, even
        # when the footer repeats an otherwise valid ID.
        trust = "unverified" if invalid or declared else "grounded"
        refuse_reason = "no_knowledge"
    elif not invalid and cited:
        trust = "grounded"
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
        current = visible_answer(raw, streaming=True)
        if current.startswith(shown):
            fresh = current[len(shown) :]
            shown = current
            if fresh:
                yield fresh, raw
        else:
            shown = current
            yield current, raw
    final = visible_answer(raw)
    if final.startswith(shown) and len(final) > len(shown):
        yield final[len(shown):], raw
