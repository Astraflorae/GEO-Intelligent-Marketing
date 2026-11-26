"""Map vendor HTTP/error codes to Chinese copy. Do not treat account-open state as a protocol bug."""

from __future__ import annotations

PERMISSION_CODES = {
    "AccessDenied",
    "AccessDenied.Unpurchased",
    "Forbidden",
    "Forbidden.Unpurchased",
    "InvalidApiKey",
    "InvalidApiKey.Disable",
    "AuthenticationError",
    "InvalidEndpointOrModel.NotFound",
    "Arrearage",
    "Throttling.AllocationQuota",
}

CODE_COPY = {
    "AccessDenied.Unpurchased": "账号尚未开通该服务。请在阿里云百炼控制台开通后再试。这不是接口协议错误。",
    "Forbidden.Unpurchased": "账号尚未开通该服务。请在控制台开通后再试。这不是接口协议错误。",
    "AccessDenied": "账号没有调用该能力的权限。请检查开通状态与业务空间。",
    "Forbidden": "账号被拒绝访问该能力。请检查权限与开通状态。",
    "InvalidApiKey": "密钥无效或已失效。请在服务端更换对应平台密钥。",
    "AuthenticationError": "方舟密钥无效。请检查 ARK_API_KEY，不要和百炼或 DeepSeek 密钥混用。",
    "InvalidEndpointOrModel.NotFound": "方舟模型未开通或名称不正确。请在控制台开通模型后再试。这不是接口协议错误。",
    "InvalidApiKey.Disable": "通义密钥已停用。请在服务端更换密钥。",
    "Arrearage": "账号欠费，服务已暂停。请充值后再试。",
    "Throttling.AllocationQuota": "调用额度已用尽。请稍后再试或提升配额。",
    "Throttling": "请求过于频繁。请稍后再试。",
    "ModelNotExist": "所选模型不可用。请在服务端检查模型名称。",
    "InvalidParameter": "请求参数不被接受。请保留现有联网协议，不要改成兼容模式。",
    "InternalError": "平台内部错误。请稍后重试失败项。",
    "PAUSED_ACCOUNT_PERMISSION": "因账号权限问题已暂停该平台后续请求，避免继续消耗次数。",
}

OUTCOME_LABEL = {
    "waiting": "等待中",
    "running": "运行中",
    "web_search_ok": "联网检索成功",
    "search_not_executed": "联网未实际执行",
    "offline_ok": "离线对照完成",
    "call_failed": "调用失败",
    "cancelled": "已取消",
    "unconfigured": "尚未配置",
}


def official_code(raw: dict | None, body: dict | None = None) -> str:
    payload = body or {}
    extra = raw or {}
    code = extra.get("code") or payload.get("code") or extra.get("error_code")
    if code:
        return str(code)
    return ""


def request_id_of(raw: dict | None, body: dict | None = None) -> str:
    payload = body or {}
    extra = raw or {}
    value = extra.get("request_id") or payload.get("request_id") or extra.get("requestId")
    return str(value or "")


def is_account_permission(code: str, http_status: int | None = None, message: str = "") -> bool:
    if code in PERMISSION_CODES:
        return True
    if code.startswith("AccessDenied") or code.startswith("Forbidden"):
        return True
    blob = f"{code} {message}".lower()
    if "unpurchased" in blob or "accessdenied" in blob.replace(" ", ""):
        return True
    if http_status in {401, 403} and code:
        return True
    return False


def user_message(*, code: str, http_status: int | None, vendor_message: str, web_search: bool) -> str:
    if code in CODE_COPY:
        return CODE_COPY[code]
    if is_account_permission(code, http_status, vendor_message):
        return CODE_COPY["AccessDenied"]
    if vendor_message and not _looks_like_env_jargon(vendor_message):
        prefix = "调用失败。"
        if web_search:
            prefix = "联网调用失败。"
        return f"{prefix}{vendor_message}"
    if http_status:
        return f"调用失败（HTTP {http_status}）。"
    return "调用失败。"


def _looks_like_env_jargon(text: str) -> bool:
    markers = ("DASHSCOPE_", "ARK_", "MONITOR_BUDGET", "MONITOR_MAX", "API_KEY", "enable_search")
    return any(item in text for item in markers)


def run_outcome(*, status: str, web_search: bool, search_executed: bool, search_requested: bool) -> str:
    if status == "queued":
        return "waiting"
    if status == "running":
        return "running"
    if status == "cancelled":
        return "cancelled"
    if status == "unconfigured":
        return "unconfigured"
    if status == "failed":
        return "call_failed"
    if status == "succeeded":
        if web_search or search_requested:
            return "web_search_ok" if search_executed else "search_not_executed"
        return "offline_ok"
    return status


def web_search_label(*, web_search: bool, search_requested: bool, search_executed: bool, status: str) -> str:
    requested = web_search or search_requested
    if requested:
        if status in {"queued", "running"}:
            return "联网任务（尚未完成）"
        if search_executed:
            return "已实际执行联网检索"
        if status == "succeeded":
            return "已请求联网但未实际检索"
        return "联网任务未完成（不可当作对照）"
    return "离线对照（未请求联网）"
