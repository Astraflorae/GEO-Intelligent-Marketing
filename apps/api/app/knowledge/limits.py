"""采集边界。只覆盖商家官网的少量页面，不是通用搜索。"""

MAX_PAGES = 10
MAX_DEPTH = 1
MAX_RENDERS = 6

KINDS: tuple[tuple[str, str], ...] = (
    ("brand_name", "品牌名称"),
    ("introduction", "品牌介绍"),
    ("industry", "所属行业"),
    ("history", "品牌历史"),
    ("products", "产品及服务"),
    ("stores", "门店信息"),
    ("hours", "营业时间"),
    ("contact", "联系方式"),
    ("address", "地址"),
    ("faq", "常见问题"),
)

CONFLICT_KINDS = {"brand_name", "introduction", "industry", "history", "hours", "address", "contact"}
KIND_KEYS = {key for key, _title in KINDS}
REVIEW_STATES = {"pending", "confirmed", "rejected", "needs_review"}
SOURCE_CLASSES = {"official_site", "same_brand_host", "manual", "off_site", "unknown"}
FRESHNESS_STATES = {"fresh", "aging", "stale", "unknown"}
OPERATING_KINDS = {"hours", "address", "contact", "stores"}
QA_MIN_CREDIBILITY = 40
BASELINE_TOP_K = 6
PRODUCT_ITEM_CAP = 40
QA_STALE_KIND_BLOCK = True
QA_CONFLICT_MUST_DISCLOSE = True
QA_REFUSE_IF_NO_HIT = True
CONTEXT_SNIPPET_CHARS = 180
RETRIEVAL_SNIPPET_CHARS = 160
QA_LLM_HIT_CAP = 8
QA_CONTEXT_CHARS = 5000
QA_HISTORY_TURNS = 2
QA_HISTORY_CHARS = 240
QA_CONTINUE_LIMIT = 2
CONFLICT_SCORE_CAP = 55
STALE_OPERATING_CAP = 50
DISPLAY_UNKNOWN_BELOW = 40
FRESHNESS_TTL: dict[str, tuple[int, int]] = {
    "hours": (30, 90),
    "address": (30, 90),
    "contact": (30, 90),
    "stores": (30, 90),
    "products": (90, 180),
    "faq": (90, 180),
    "passage": (90, 180),
    "introduction": (365, 730),
    "brand_name": (365, 730),
    "industry": (365, 730),
    "history": (365, 730),
}
