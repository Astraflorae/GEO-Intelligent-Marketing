"""Scope narrow hardware claims to one product, one catalog entry and one attribute."""
from __future__ import annotations

import re

from app.knowledge import warranty

MODEL_RE = re.compile(r"(?<![a-z0-9])(?!dpi\d)[a-z]+(?:-[a-z]*)?\d[\da-z-]*(?![a-z0-9])", re.I)
MOUSE = r"(?:无线|有线|蓝牙)?鼠标(?!垫|包|脚贴|接收器|充电器|配件)"
PRODUCT_NAME_RE = re.compile(r"插座|开关|转换器|排插|断路器|数据线|充电器|茶饮|套餐|" + MOUSE)
_UNCERTAIN = re.compile(r"不是|不属于|并非|不提供|不销售|不含|非无线|暂无|没有|未确认|可能|疑似|待核|已停售|仅适用|适配|兼容|不支持|已下架|不再|停售|不卖|无货")
_BOUNDARY = re.compile(r"[；;。！？!?\n]|了解更多|查看详情")
_DPI = re.compile(r"(?:DPI|分辨率)\s*(?:是|为|[:：])?\s*(\d{2,6})(?![\d.])|(?<![\d.])(\d{2,6})\s*DPI", re.I)
_SIZE = r"(?:[57五七]\s*号|AAA?)"
_CELLS = re.compile(
    rf"(?:用|需|配备|配有|装入|使用|需要|安装|由|[:：]|(?:换|更换)电池时[，,]?\s*请?准备)"
    rf"\s*([一二两三四五六七八九1-9])\s*节\s*({_SIZE})?\s*(?:碱性|干)?电池", re.I)
_NOT_POWER = re.compile(r"附送|随赠|包装|备用|附带|赠品|内含|礼品|套装|键盘|遥控|适用|建议|无需|并非|不应|切勿|请勿|不要|禁止|不得|不可|不能|不需|不用|不装|不适|非标|收纳|充电器|电池盒|接收器")
_SIZE_CUE = re.compile(rf"几号|多少号|{_SIZE}\s*(?:碱性|干)?电池", re.I)
_SIZE_LOOKUP = {"五号": "5", "5号": "5", "AA": "5", "七号": "7", "7号": "7", "AAA": "7"}
_ACCESSORY = re.compile(r"鼠标(?:垫|包|脚贴|接收器|充电器|配件)|(?:的|配套)(?:电池|接收器|充电器)(?:售价|价格|卖|为)")


def product_claims(text: str, model: str) -> set[str]:
    """Accept an explicit name next to this exact model. Ignore adjacent accessories."""
    key = re.escape(model)
    name = PRODUCT_NAME_RE.pattern
    bindings = re.compile(
        rf"(?:{key}\s*(?:是|为|对应)\s*[\u4e00-\u9fff]{{0,12}}?|{key}\s+)(?P<after>{name})"
        rf"|(?P<before>{name})\s*{key}(?![a-z0-9-])", re.I)
    claims = set()
    for span in _BOUNDARY.split(text):
        if [m.casefold() for m in MODEL_RE.findall(span)] != [model.casefold()] or _UNCERTAIN.search(span):
            continue
        for match in bindings.finditer(span):
            claims.add(match["after"] or match["before"])
    return claims


def mouse_request(question: str) -> bool:
    return bool(re.search(r"鼠标|DPI|几节电池", question, re.I))


def catalog_conflict(question: str, entries: list[str]) -> bool:
    """Do not hide a conflict behind a higher-ranked item or a different product name."""
    if warranty.TERM.search(question):
        lengths = {}
        for text in entries:
            if warranty.eligible(text, question) and (policy := warranty.parse_policy(text)):
                lengths.setdefault(policy.scope, set()).add(policy.months)
        if any(len(values) > 1 for values in lengths.values()):
            return True
    for model in set(MODEL_RE.findall(question)):
        products, denied = set(), set()
        for text in entries:
            products.update(product_claims(text, model))
            for span in _BOUNDARY.split(text):
                if [m.casefold() for m in MODEL_RE.findall(span)] == [model.casefold()]:
                    denied.update(re.findall(rf"{re.escape(model)}\s*(?:不是|并非|不属于)\s*({PRODUCT_NAME_RE.pattern})",
                                             span, re.I))
        if any(p.endswith("鼠标") and p != "鼠标" for p in products):
            products.discard("鼠标")
        if len(products) > 1 or any(p.endswith(negated) for negated in denied for p in products):
            return True
    seen = {}
    for text in entries:
        for key, values in measurement(question, text).items():
            seen.setdefault(key, set()).update(values)
    return any(len(v) > 1 for v in seen.values())


def _bound(span, question, models):
    if _UNCERTAIN.search(span) or _ACCESSORY.search(span):
        return False
    names = PRODUCT_NAME_RE.findall(span)
    requested = [p for p in PRODUCT_NAME_RE.findall(question) if p.endswith("鼠标")] or ["鼠标"]
    if not names or any(not p.endswith("鼠标") for p in names):
        return False
    if not all(any(p.endswith(q) for p in names) for q in requested):
        return False
    return not models or (len(models) == 1 and any(
        name.endswith(requested[0]) for name in product_claims(span, models[0])))


def measurement(question: str, text: str) -> dict[str, set[str]]:
    """Only use explicit values for the requested SKU. Multiple values need review."""
    models = MODEL_RE.findall(question)
    fields = {}
    sized = bool(_SIZE_CUE.search(question))
    if sized:
        fields["cell_size"] = set()
    for key, cue, pattern in (("dpi", "DPI|分辨率", _DPI), ("cells", "几节|电池数量|多少节", _CELLS)):
        if not re.search(cue, question, re.I) and not (key == "cells" and sized):
            continue
        values = fields[key] = set()
        for span in _BOUNDARY.split(text):
            if len(models) != 1 or not _bound(span, question, models):
                continue
            if re.search(r"不需要|无需|不使用|不能|并不|不含|不配|不等于|不超过|最多|最高|可选|另购|备用|赠送|可调|[~～]|\d\s*[-至到/]\s*\d", span):
                continue
            if key == "cells" and _NOT_POWER.search(span):
                continue
            for match in pattern.finditer(span):
                if key == "cells" and sized:
                    # Count and format must be bound in one expression, never
                    # assembled from an accessory, another SKU or another sentence.
                    if not match[2]:
                        continue
                    fields["cell_size"].add(_SIZE_LOOKUP[re.sub(r"\s", "", match[2]).upper()])
                value = next(v for v in match.groups() if v)
                values.add(value.translate(str.maketrans("一二两三四五六七八九", "1223456789")))
    return fields


def mouse_scope(question: str, text: str, kind: str, price, feedback) -> str:
    """Return only passages whose item and requested fact can be checked together."""
    models = MODEL_RE.findall(question)
    if _ACCESSORY.search(question):
        return ""
    if kind in {"price", "reputation"}:
        if re.search(r"DPI|分辨率|电池|几节|接收器|续航|配对|质保|保修|重量|连接", question, re.I):
            return ""
        pattern = price if kind == "price" else feedback
        return "。".join(s for s in re.split(r"[，,。；;\n]", text)
                        if _bound(s, question, models) and pattern.search(s))
    spans = [s for s in _BOUNDARY.split(text) if _bound(s, question, models)]
    if kind == "products":
        if re.search(r"蓝牙|接收器|连接|重量|多重|续航|保修|质保|兼容|配对|颜色|充电|几克|尺寸|按键|回报率|值得|适合|握感|舒适|静音|试用", question):
            return ""
        fields = measurement(question, text)
        if fields and not all(len(v) == 1 for v in fields.values()):
            return ""
        if "cell_size" in fields:
            sizes = {_SIZE_LOOKUP[re.sub(r"\s", "", v).upper()]
                     for v in re.findall(rf"({_SIZE})\s*(?:碱性|干)?电池", question, re.I)}
            if sizes and sizes != fields["cell_size"]:
                return ""
        if "电池" in question and "cells" not in fields:
            return ""
        if not models and re.search("哪些|哪几|型号|系列|清单", question):
            spans = [s for s in spans if MODEL_RE.search(s)]
    return "。".join(spans)
