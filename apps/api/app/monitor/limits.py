"""Official-ish RPM/TPM ceilings. Do not raise product call/budget caps."""

from __future__ import annotations

import threading
import time

# Conservative public free/entry quotas. Account-specific limits still surface as HTTP 429.
PLATFORM_QUOTAS: dict[str, dict[str, int]] = {
    "qwen-web-search": {"rpm": 60, "tpm": 300_000, "max_inflight": 8},
    "qwen-chat": {"rpm": 60, "tpm": 300_000, "max_inflight": 8},
    "doubao-web-search": {"rpm": 60, "tpm": 300_000, "max_inflight": 8},
    "doubao-chat": {"rpm": 60, "tpm": 300_000, "max_inflight": 8},
    "deepseek-chat": {"rpm": 60, "tpm": 80_000, "max_inflight": 8},
    "openai-chat": {"rpm": 60, "tpm": 60_000, "max_inflight": 8},
    "openai-web-search": {"rpm": 60, "tpm": 60_000, "max_inflight": 4},
    "perplexity-sonar": {"rpm": 20, "tpm": 40_000, "max_inflight": 4},
    "tavily-search": {"rpm": 20, "tpm": 20_000, "max_inflight": 4},
    "gemini-grounding": {"rpm": 15, "tpm": 40_000, "max_inflight": 4},
}

DEFAULT_QUOTA = {"rpm": 20, "tpm": 40_000, "max_inflight": 4}

RETRYABLE_CODES = {"Throttling", "Throttling.RateQuota", "Throttling.AllocationQuota", "InternalError", "ServiceUnavailable"}
PAUSE_CODES = {
    "AccessDenied",
    "AccessDenied.Unpurchased",
    "Forbidden",
    "Forbidden.Unpurchased",
    "InvalidApiKey",
    "InvalidApiKey.Disable",
    "Arrearage",
    "ModelNotExist",
    "AuthenticationError",
    "InvalidEndpointOrModel.NotFound",
}

GLOBAL_MAX = 16
DEFAULT_TARGET = 8
MAX_ATTEMPTS = 3
RAMP_SUCCESSES = 2


def clamp_target(value: int | None) -> int:
    if value is None:
        return DEFAULT_TARGET
    return max(1, min(GLOBAL_MAX, int(value)))


def quota_of(platform: str) -> dict[str, int]:
    return PLATFORM_QUOTAS.get(platform, DEFAULT_QUOTA)


def is_rate_limited(http_status: int | None, code: str, message: str = "") -> bool:
    if http_status == 429:
        return True
    blob = f"{code} {message}".lower()
    return "throttl" in blob or "rate limit" in blob or "too many" in blob


def is_timeout(http_status: int | None, code: str, message: str = "") -> bool:
    blob = f"{code} {message}".lower()
    return "timeout" in blob or "timed out" in blob or http_status == 408


def is_retryable(http_status: int | None, code: str, message: str = "") -> bool:
    if code in RETRYABLE_CODES:
        return True
    if is_rate_limited(http_status, code, message) or is_timeout(http_status, code, message):
        return True
    if http_status is not None and http_status >= 500:
        return True
    return False


def is_pause(http_status: int | None, code: str, message: str = "") -> bool:
    if code in PAUSE_CODES or code.startswith("AccessDenied") or code.startswith("Forbidden"):
        return True
    blob = f"{code} {message}".lower()
    return "unpurchased" in blob or "arrearage" in blob or "invalidapikey" in blob


class TokenBucket:
    def __init__(self, rpm: int) -> None:
        self.capacity = max(1, rpm)
        self.tokens = float(self.capacity)
        self.rate = self.capacity / 60.0
        self.updated = time.monotonic()
        self.lock = threading.Lock()

    def try_acquire(self) -> bool:
        with self.lock:
            now = time.monotonic()
            self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            if self.tokens >= 1:
                self.tokens -= 1
                return True
            return False


class AdaptiveGate:
    """Start low; ramp toward 16 when stable; honor a user cap in fixed mode."""

    def __init__(self, mode: str, target: int) -> None:
        self.mode = "fixed" if mode == "fixed" else "adaptive"
        self.target = clamp_target(target)
        self.ceiling = self.target if self.mode == "fixed" else GLOBAL_MAX
        self.current = 1 if self.mode == "adaptive" else self.target
        self.success_streak = 0
        self.timeout_streak = 0
        self.backoff_until = 0.0
        self.backoff_exp = 0
        self.lock = threading.Lock()
        self.inflight = 0

    def limit(self) -> int:
        return max(1, min(self.ceiling, self.current))

    def can_dispatch(self) -> bool:
        with self.lock:
            if time.monotonic() < self.backoff_until:
                return False
            return self.inflight < self.limit()

    def acquire_slot(self) -> bool:
        with self.lock:
            if time.monotonic() < self.backoff_until:
                return False
            if self.inflight >= self.limit():
                return False
            self.inflight += 1
            return True

    def release_slot(self) -> None:
        with self.lock:
            self.inflight = max(0, self.inflight - 1)

    def on_success(self) -> None:
        with self.lock:
            self.success_streak += 1
            self.timeout_streak = 0
            self.backoff_exp = 0
            if self.mode == "adaptive" and self.success_streak >= RAMP_SUCCESSES and self.current < self.ceiling:
                self.current += 1
                self.success_streak = 0

    def on_rate_limit(self) -> None:
        with self.lock:
            self.success_streak = 0
            self.current = max(1, self.current // 2)
            self.backoff_exp = min(6, self.backoff_exp + 1)
            self.backoff_until = time.monotonic() + (2**self.backoff_exp)

    def on_timeout(self) -> None:
        with self.lock:
            self.timeout_streak += 1
            self.success_streak = 0
            if self.timeout_streak >= 2:
                self.current = max(1, self.current // 2)
                self.backoff_exp = min(6, self.backoff_exp + 1)
                self.backoff_until = time.monotonic() + (2**self.backoff_exp)
                self.timeout_streak = 0

    def on_platform_error(self) -> None:
        with self.lock:
            self.success_streak = 0
            self.backoff_exp = min(6, self.backoff_exp + 1)
            self.backoff_until = time.monotonic() + (2**self.backoff_exp)


class BudgetGuard:
    def __init__(self, cap_cny: float) -> None:
        self.cap = max(0.0, float(cap_cny))
        self.reserved = 0.0
        self.spent = 0.0
        self.lock = threading.Lock()

    def try_reserve(self, amount: float) -> bool:
        need = max(0.0, float(amount))
        with self.lock:
            if self.reserved + self.spent + need > self.cap + 1e-9:
                return False
            self.reserved += need
            return True

    def settle(self, reserved: float, actual: float) -> None:
        with self.lock:
            self.reserved = max(0.0, self.reserved - max(0.0, reserved))
            self.spent += max(0.0, actual)

    def snapshot(self) -> dict:
        with self.lock:
            return {"cap": self.cap, "reserved": round(self.reserved, 4), "spent": round(self.spent, 4)}
