"""Turn a human's declarations and two pasted snapshots into a review input.

No URL is fetched. A digest detects edits to an exported form but cannot prove
that its submitter owns the material or has a genuine permission record.
"""

import re
from datetime import date
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, model_validator

from . import patches, scoped_copy
from .dataset import canonical_url, normalized_text, text_hash
from .manifest import canonical_hash


class CopyIntake(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["hours", "mouse", "quantity"]
    brand: str
    page_url: str
    page_text: str
    anchor: str
    source_url: str
    source_text: str
    quote: str
    valid_from: str
    valid_until: str
    site: Literal["unknown", "missing", "present"]
    kb: bool | None
    retrieval: bool | None
    context: bool | None
    verifier: str
    page_ref: str
    source_ref: str
    page_confirmed: bool
    source_confirmed: bool
    fact_confirmed: bool
    practice: bool

    @model_validator(mode="before")
    @classmethod
    def _check_keys(cls, data):
        # The application's global validation handler prints unknown key names.
        if not isinstance(data, dict) or data.keys() != cls.model_fields.keys():
            raise ValueError("请使用完整的录入表单，未核实的内部环节请选“未知”。")
        return data


class IntakeError(ValueError):
    """Only fixed, value-free feedback is suitable for the HTTP response."""


_DECLARATIONS = {"kind", "brand", "verifier", "page_ref", "source_ref",
                 "page_confirmed", "source_confirmed", "fact_confirmed", "practice"}
_PRACTICE_NAMES = ("青铃小馆", "云芽面屋", "豆灯粥铺", "晴葵茶屋", "木梢工坊")
_SENSITIVE = re.compile(
    r"api[_ -]?key|password|passwd|cookie|secret|authorization|bearer\s|access[_ -]?token|"
    r'token\s*["\']?\s*[:=]|sk-[a-z0-9_-]{8,}|private key|密码|口令|密钥|身份证|'
    r"(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)|(?<!\d)\d{17}[\dx](?!\d)|"
    r"@|https?://[^\s。]{0,2048}[?#]", re.I,
)
_QUANTITY = re.compile(
    r"(周末|工作日|平日|节假日)(儿童餐椅数量|停车位数量)为([1-9][0-9]{0,8})(把|个|位)。"
)
_HEADING = re.compile(
    r"的|本店|周末|工作日|平日|节假日|服务|堂食|午间|提供|设有|备有|配有|位于|公告|提示|须知|通知|介绍|营业"
)
_DENIAL = re.compile(r"无(?!障碍)|没有|不|未|拒绝|禁止|已满|已尽|借出|限制|限量|缺少|缺货|不足")
_HOURS = re.compile(r"（(?P<branch>[^（）]+)）(?P<condition>.+)的营业时段为(?P<value>.+)。")
_MOUSE = re.compile(
    r" (?P<model>\S+) 无线鼠标（中国版，(?P<variant>\S+)，货号 (?P<sku>\S+)）"
    r"在(?P<condition>.+)上支持的连接方式包括(?P<value>.+)。"
)


def _check_form(form, day):
    if len(form.model_dump_json().encode()) > 512_000:
        raise IntakeError("单份材料上限为 512 KB，请勿截断原文以通过核对。")
    if not (form.page_confirmed and form.source_confirmed and form.fact_confirmed):
        raise IntakeError("请逐项核实两份全文的使用许可和事实依据。未获许可的材料不能录入。")
    if not scoped_copy._NAME.fullmatch(form.brand):
        raise IntakeError("请输入原文中的完整中文品牌名，当前支持 2 至 16 个汉字。")
    if not form.practice and any(name in text for name in _PRACTICE_NAMES
                                 for text in (form.brand, form.page_text, form.source_text)):
        raise IntakeError("内置虚构商家只能用于练习，请切换到练习模式。")
    for label in (form.verifier, form.page_ref, form.source_ref):
        if not re.fullmatch(r"[A-Za-z0-9\u4e00-\u9fff._-]{1,60}", label):
            raise IntakeError("核验人和许可记录请填写 1 至 60 位代号，可用汉字、字母、数字、点、短横线和下划线。")
    for value in form.model_dump().values():
        if isinstance(value, str) and _SENSITIVE.search(normalized_text(value)):
            raise IntakeError("材料疑似含凭证、个人信息或带参数的链接，请回到获准的公开资料核对。")
    try:
        start, end = date.fromisoformat(form.valid_from), date.fromisoformat(form.valid_until)
        if start.isoformat() != form.valid_from or end.isoformat() != form.valid_until:
            raise ValueError
    except ValueError:
        raise IntakeError("请填写完整的有效日期，格式为 YYYY-MM-DD。") from None
    if not start <= day <= end:
        raise IntakeError("事实有效期未覆盖复核日，请核实当前有效的来源。")


def _sources(form):
    hosts, paths = [], []
    for url in (form.page_url, form.source_url):
        try:
            parsed = urlsplit(canonical_url(url))
            host = parsed.hostname.encode("idna").decode("ascii")
            plain = unquote(url)
            if (len(url) > 2048 or re.search(r"[\s\x00-\x1f?#@\\]", plain) or _SENSITIVE.search(plain)
                    or not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z][a-z0-9-]*", host)
                    or parsed.port == 0 or parsed.netloc.endswith(":")):
                raise ValueError
        except ValueError:
            raise IntakeError("请填写完整的 HTTP(S) 来源地址，不得含账号、参数或片段。") from None
        if host.endswith(".test") != form.practice:
            raise IntakeError("练习必须使用 .test 地址，真实材料不得使用练习地址。")
        hosts.append(host)
        paths.append("/" + scoped_copy._source_path(url).lstrip("/"))
    if hosts[0] != hosts[1] or paths[0] == paths[1]:
        raise IntakeError("请核对两份独立的第一方资料，当前支持同一主机下的不同页面。")
    locations = [re.findall(r"/(?:stores?|shops?|branch(?:es)?)/([^/]+)", path) for path in paths]
    if locations[0] != locations[1] or len(set(locations[0])) > 1:
        raise IntakeError("两份资料地址所指分店不一致，请核实同一门店的资料。")
    return hosts[0], paths


def _locate(text, sentence, message):
    start = text.find(sentence)
    if (not re.fullmatch(r"[^<>。！？\r\n]+。", sentence)
            or start < 0 or start != text.rfind(sentence)
            or (start and text[start - 1] not in "。！？\n")):
        raise IntakeError(message)
    return start


def _quantity_subject(form, atom):
    """Quantity quotes omit the merchant. Check both complete texts, not just neighboring sentences."""
    subjects = []
    topic = atom["attribute"].removesuffix("数量")
    aliases = next((names for names in patches._ALIASES if topic in names), (topic,))
    for text in (form.page_text, form.source_text):
        normalized = normalized_text(text)
        name = re.match(re.escape(form.brand) + r"(?:\(([\u4e00-\u9fff]{1,15}店)\))?", normalized)
        if not name:
            raise IntakeError("数量核验要求两份全文均以同一完整品牌和门店名开头。")
        branch = name.group(1)
        if branch and re.search(r"各店|各门店|分店|其他|其余|全部|所有|多家|部分", branch):
            raise IntakeError("数量依据须明确指向同一门店，请核对适用范围。")
        subjects.append(form.brand + (f"（{branch}）" if branch else ""))
        # A common prefix of two different merchant names does not establish identity.
        body = normalized[name.end():]
        if body[:1].isalnum() and not _HEADING.match(body):
            raise IntakeError("无法确认完整品牌名与正文的分界，请核对名称和标题，保留原文交人工判断。")
        body = body.replace(form.quote, "", 1)
        # Only unambiguous generic references are safe outside the heading.
        locations = re.sub(r"(?:^|[。！？,:\s])(?:到店|本店|店内|店外)", "", body)
        if re.search(r"店|分馆|门市|连锁", locations) or body.startswith("("):
            raise IntakeError("数量依据中还出现了其他门店或范围说明，请保留全文交人工核对。")
        compact = "".join(body.split())
        denied = any(_DENIAL.search(sentence) and any(name in sentence for name in aliases)
                     for sentence in re.split(r"[。!?]", compact))
        if denied or patches._QUALIFIER.search(compact) or patches._possible_quantity(body, atom):
            raise IntakeError("全文另有数量、限制或时效说明，请先核对冲突与适用范围。")
    if subjects[0] != subjects[1]:
        raise IntakeError("两份数量资料的品牌或分店不一致，请核实完整主体。")
    return subjects[0]


def _extract(form):
    """Recognize the original sentence first. Never synthesize missing evidence."""
    atom = {"negated": False, "operator": "eq", "unit": None}
    if form.kind == "quantity":
        match = _QUANTITY.fullmatch(form.quote)
        if not match:
            raise IntakeError("数量须有明确的适用日期、儿童餐椅或停车位数量及计量单位，其他表述请人工核对。")
        condition, attribute, value, unit = match.groups()
        if (attribute == "儿童餐椅数量") != (unit == "把"):
            raise IntakeError("儿童餐椅以把计，停车位以个或位计，请核实来源。")
        atom.update(condition=condition, attribute=attribute, normalized_value=int(value), unit=unit)
        return {}, atom, f"{_quantity_subject(form, atom)}{condition}{attribute}是多少？"

    hours = form.kind == "hours"
    pattern = _HOURS if hours else _MOUSE
    match = pattern.fullmatch(form.quote, len(form.brand))
    if not match or not form.quote.startswith(form.brand):
        raise IntakeError("原句需完整列明品牌、具体分店或型号版本、适用条件和事实。请勿为匹配规则改写证据。")
    fields = match.groupdict()
    atom.update(attribute=scoped_copy.HOURS if hours else scoped_copy.LINK,
                condition=fields.pop("condition"), normalized_value=fields.pop("value"))
    scope = dict(fields, kind=form.kind, brand=form.brand, region="CN")
    subject = scoped_copy._subject(scope)
    if not subject or not form.anchor.startswith(subject):
        raise IntakeError("请核对插入位置与原句中的完整门店或鼠标型号、版本和货号是否一致。")
    statements = scoped_copy._statements(scope, subject, atom)
    if not statements or statements[0] != form.quote:
        raise IntakeError("当前规则无法确认原句中的条件和取值，请保留原文交由人工核验。")
    return {"copy_scope": scope}, atom, statements[1]


def build(form: CopyIntake, day: date) -> dict:
    _check_form(form, day)
    host, paths = _sources(form)
    position = _locate(form.page_text, form.anchor, "请选择目标全文中只出现一次、以句号结尾的完整插入位置。")
    start = _locate(form.source_text, form.quote, "请选择证据全文中只出现一次、以句号结尾的完整原句。")
    if len(form.quote) > 121:
        raise IntakeError("当前支持含句号不超过 121 字的证据原句，请勿截断原文。")
    scope, atom, question = _extract(form)
    merchant_id = canonical_hash([host, form.brand])
    roots = [canonical_hash([host, path]) for path in paths]
    identity = dict(scope, origin="synthetic" if form.practice else "user_attested",
                    merchant_id=merchant_id, product_id=canonical_hash([merchant_id, scope or paths[0]]))
    document_id = "intake-" + roots[0]
    page = dict(identity, document_id=document_id, role="target", content_scope="full_text",
                source_url=form.page_url, canonical_url=canonical_url(form.page_url), source_root_id=roots[0],
                text=form.page_text, normalized_text_hash=text_hash(form.page_text),
                intake_hash=canonical_hash([day.isoformat(), form.model_dump()]))
    evidence = dict(identity, source_url=form.source_url, source_root_id=roots[1], content_scope="full_text",
                    party="first_party", relation="supports", conflict_status="clear", atom=atom,
                    fact_id=canonical_hash([roots[1], atom, form.source_text]), source_text=form.source_text,
                    source_hash=text_hash(form.source_text), raw_source_hash=patches._raw(form.source_text),
                    evidence_span={"start": start, "end": start + len(form.quote), "quote": form.quote},
                    valid_from=form.valid_from, valid_until=form.valid_until)
    case = dict(identity, document_id=document_id, as_of=day.isoformat(), atom=atom, evidence=evidence,
                intake=form.model_dump(include=_DECLARATIONS), parent_hash=page["normalized_text_hash"],
                raw_parent_hash=patches._raw(form.page_text), protected_claims=[form.anchor],
                layers=form.model_dump(include={"site", "kb", "retrieval", "context"}),
                anchor={"block_id": f"sentence-{position}", "text": form.anchor})
    if not form.practice:
        # These fields reflect only the explicit declarations above. The server
        # did not crawl the site, approve rights or review the proposed edit.
        for row in (page, evidence):
            row.update(usage_status="approved", reviewer_id=form.verifier, capture_method="manual_paste",
                       rights=dict(research_use="approved", local_retention="approved", adaptation="approved"))
        page.update(review_status="approved", fetch_status="success", content_status="readable")
        case.update(review_status="approved", reviewer_id=form.verifier)
        evidence.update(verification_status="verified")
    return dict(page=page, case=case, question=question)


def recheck(page, case, question, today):
    """Reconstruct form imports at every preview, review, restoration and replay."""
    if ("intake" not in case and "intake_hash" not in page
            and not re.fullmatch(r"intake-[a-f0-9]{64}", page["document_id"])):
        return
    day = date.fromisoformat(case["as_of"])
    evidence = case["evidence"]
    form = CopyIntake.model_validate({
        **case["intake"], **case["layers"], "page_url": page["source_url"], "page_text": page["text"],
        "anchor": case["anchor"]["text"], "source_url": evidence["source_url"],
        "source_text": evidence["source_text"], "quote": evidence["evidence_span"]["quote"],
        "valid_from": evidence["valid_from"], "valid_until": evidence["valid_until"],
    })
    if day > today or canonical_hash(build(form, day)) != canonical_hash(
            dict(page=page, case=case, question=question)):
        raise IntakeError("表单声明、材料或问题发生变化，请重新录入并核验。")
