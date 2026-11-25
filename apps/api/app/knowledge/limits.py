"""采集边界。只覆盖商家官网的少量页面，不是通用搜索。"""

MAX_PAGES = 6
MAX_DEPTH = 1
MAX_RENDERS = 2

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

CONFLICT_KINDS = {"brand_name", "introduction", "industry", "history", "hours", "address"}
KIND_KEYS = {key for key, _title in KINDS}
REVIEW_STATES = {"pending", "confirmed", "rejected", "needs_review"}
