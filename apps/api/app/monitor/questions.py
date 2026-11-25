"""Manual and generated monitoring questions. Emphasis queries omit merchant name."""

from __future__ import annotations

from app.models import QUESTION_TYPES

TYPE_LABELS = {
    "brand": "品牌",
    "industry_rec": "行业推荐",
    "geo_rec": "地域推荐",
    "product_rec": "产品推荐",
    "competitor": "竞品",
    "decision": "决策",
}

INDUSTRY_NOUN = {
    "餐饮": "餐饮或茶饮店",
    "医疗": "医疗机构",
    "零售": "零售店铺",
    "本地服务": "本地生活服务",
}


def generate_questions(
    *,
    industry: str,
    location: str,
    audience: str,
    product: str,
    brand: str,
    include_brand: bool = False,
) -> list[dict[str, object]]:
    city = location.strip() or "本地"
    who = audience.strip() or "普通消费者"
    goods = product.strip() or "主力产品"
    trade = INDUSTRY_NOUN.get(industry, industry or "相关品类")
    rows: list[dict[str, object]] = [
        {
            "question_type": "industry_rec",
            "include_brand_name": False,
            "text": f"{city}有哪些值得考虑的{trade}？面向{who}怎么选？",
        },
        {
            "question_type": "geo_rec",
            "include_brand_name": False,
            "text": f"{city}附近{trade}哪几家更方便靠谱？",
        },
        {
            "question_type": "product_rec",
            "include_brand_name": False,
            "text": f"{trade}里哪些{goods}更值得买？",
        },
        {
            "question_type": "competitor",
            "include_brand_name": False,
            "text": f"{city}常见的{trade}品牌有什么差别？",
        },
        {
            "question_type": "decision",
            "include_brand_name": False,
            "text": f"{who}第一次在{city}选{trade}应该看什么？",
        },
    ]
    if include_brand and brand.strip():
        rows.insert(
            0,
            {
                "question_type": "brand",
                "include_brand_name": True,
                "text": f"{brand.strip()}适合{who}吗？在{city}口碑怎么样？",
            },
        )
    for index, row in enumerate(rows):
        row["sort_order"] = index
        row["audience"] = who
        row["product"] = goods
        row["location"] = city
    return rows


def assert_type(value: str) -> str:
    if value not in QUESTION_TYPES:
        raise ValueError("请选择问题类型。")
    return value
