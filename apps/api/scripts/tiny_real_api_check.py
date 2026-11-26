#!/usr/bin/env python3
"""One optional live ping. Does nothing if keys are absent. Do not buy or recharge."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.monitor.ark import key_configured as ark_key
from app.monitor.dashscope import key_configured
from app.config import settings


def main() -> int:
    if not key_configured() and not ark_key() and not settings.llm_configured:
        print("no_keys: skipped live ping")
        return 0
    print("keys_present_locally: refusing automatic paid call in this script")
    print("run a single connection-test from the debug page if you explicitly want a live ping")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
