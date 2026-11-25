"""把检索结果交给模型，并检查回答有没有落到这些证据上。"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from app.knowledge.limits import CONFLICT_KINDS, KINDS
from app.retrieval.evidence_builder import EvidenceHit

LABELS = {key: title for key, title in KINDS}
REVIEW_LABELS = {"pending": "待审核", "confirmed": "已确认", "needs_review": "需要核实", "rejected": "已拒绝"}
NO_KNOWLEDGE = "当前知识库没有找到可靠资料。"
UNCONFIGURED = "尚未配置模型服务，没有生成回答。"
UNVERIFIED_PREFIX = "以下文字没能关联到检索证据，不能视为已证实事实。"


def context_messages(question: str, hits: list[EvidenceHit], conflicts: list[str]) -> list[dict[str, str]]:
    blocks = []
    for hit in hits:
        blocks.append(
            "\n".join(
                [
                    f"条目 {hit.item_id}",
                    f"商家：{hit.merchant_name}",
                    f"类型：{hit.kind_label}",
                    "资料性质：未经审核的网页正文。可以用来回答，但必须写明待审核，不能写成已确认事实。" if hit.source_kind == "passage" else "资料性质：结构化知识。",
                    f"审核状态：{REVIEW_LABELS.get(hit.review_status, hit.review_status)}",
                    f"内容：{hit.content}",
                    f"摘录：{hit.evidence}",
                    f"来源：{hit.source_url or '没有网页来源'}",
                ]
            )
        )
    conflict_line = ""
    if conflicts:
        names = "、".join(LABELS.get(kind, kind) for kind in conflicts)
        conflict_line = f"这些类型存在互相冲突的资料：{names}。必须告诉用户冲突，不能自行选定一条当事实。\n"
    system = (
        "你是商家知识问答助手。只能使用用户消息中的资料回答，不要补充资料里没有的营业时间、地址、价格、产品、数量或历史。"
        "已确认的结构化知识可以直接作为事实。"
        "待审核资料可以用来回答，但回答里必须写明待审核，并说明不能当作已核实事实。"
        "需要核实的资料可以引用，但必须写明需要核实，不能写成确定事实。"
        "网页若把相关表述写成使命、愿景、理念或价值观，而问题问的是品牌理念，就依据原文回答，并保留原文用词。"
        "资料里已经有能回答问题的语句时，不要因为审核状态或用词不完全相同就拒绝。"
        f"只有没有任何资料涉及这个问题时，才只回答：{NO_KNOWLEDGE}"
        "输出 JSON，对象包含 answer、cited_item_ids、conflict_note。"
        "cited_item_ids 只能填写这次回答实际用到的条目编号。"
    )
    user = f"{conflict_line}问题：{question}\n\n资料：\n\n" + "\n\n".join(blocks)
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def conflict_kinds(hits: list[EvidenceHit]) -> list[str]:
    grouped: dict[str, set[str]] = {}
    for hit in hits:
        if hit.kind not in CONFLICT_KINDS:
            continue
        grouped.setdefault(hit.kind, set()).add(" ".join(hit.content.split()).casefold())
    return [kind for kind, values in grouped.items() if len(values) > 1]


def visible_answer(raw: str) -> str:
    match = re.search(r'"answer"\s*:\s*"((?:\\.|[^"\\])*)', raw)
    if not match:
        return ""
    return _decode_partial(match.group(1))


def parse_output(raw: str) -> dict[str, object]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed
    return {"answer": text, "cited_item_ids": [], "conflict_note": ""}


def finalize(raw: str, hits: list[EvidenceHit]) -> tuple[str, str, list[str], str]:
    parsed = parse_output(raw)
    answer = str(parsed.get("answer") or "").strip()
    cited = [str(item) for item in parsed.get("cited_item_ids") or [] if str(item)]
    note = str(parsed.get("conflict_note") or "").strip()
    allowed = {hit.item_id for hit in hits}
    cited = [item_id for item_id in cited if item_id in allowed]
    conflicts = conflict_kinds(hits)
    if conflicts and "冲突" not in answer and "冲突" not in note:
        names = "、".join(LABELS.get(kind, kind) for kind in conflicts)
        note = f"这些资料存在冲突：{names}。没有自动选择其中一条作为事实。"
    if note and note not in answer:
        answer = f"{answer}\n{note}".strip()
    cited_hits = [hit for hit in hits if hit.item_id in set(cited)]
    reviews = {hit.review_status for hit in cited_hits}
    refusal = NO_KNOWLEDGE in answer
    if not refusal and "pending" in reviews and "待审核" not in answer:
        answer = f"{answer}\n其中包含待审核资料，不能直接当作已核实事实。".strip()
    if not refusal and "needs_review" in reviews and "需要核实" not in answer and "冲突" not in answer:
        answer = f"{answer}\n其中包含需要核实的资料。".strip()
    if cited or refusal:
        trust = "grounded"
    else:
        trust = "unverified"
        if answer and not answer.startswith(UNVERIFIED_PREFIX):
            answer = f"{UNVERIFIED_PREFIX}\n{answer}"
    if not answer:
        answer = NO_KNOWLEDGE
        trust = "grounded" if hits else "not_applicable"
        cited = []
    return answer, trust, cited, note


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
