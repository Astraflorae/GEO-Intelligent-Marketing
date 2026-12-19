#!/usr/bin/env python3
"""Probe official adapters. Default offline; live calls need a confirmation token from the API preview."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.monitor.adapters import build_adapter, describe_platforms  # noqa: E402
from app.monitor.catalog import PLATFORMS  # noqa: E402
from app.monitor.fake_adapter import FakeSearchAdapter  # noqa: E402


def _adapter(platform_id: str):
    if os.environ.get("MONITOR_FAKE_ADAPTERS", "").lower() in {"1", "true", "yes"}:
        return FakeSearchAdapter(platform_id)
    return build_adapter(platform_id)


def main() -> int:
    parser = argparse.ArgumentParser(description="List monitor platforms; optional offline stub probe.")
    parser.add_argument("prompt", nargs="?", default="杭州有哪些茶饮值得去？")
    parser.add_argument("--live", action="store_true", help="Call vendor APIs. Requires CONFIRMATION_TOKEN from POST /api/monitoring/connection-test preview.")
    parser.add_argument("--confirmation-token", default="", help="Single-use token from server preview.")
    args = parser.parse_args()
    if args.live and not args.confirmation_token:
        print("live 模式需要先通过 API preview 获取 confirmation_token；本次 CLI 拒绝未确认调用。", file=sys.stderr)
        return 2
    report = {"prompt": args.prompt, "platforms": []}
    print(json.dumps(describe_platforms(), ensure_ascii=False, indent=2))
    for spec in PLATFORMS:
        if not args.live:
            row = {
                "platform": spec.id,
                "status": "skipped",
                "note": "默认离线，不调用付费接口。使用 --live 与 --confirmation-token 才会请求。",
            }
            report["platforms"].append(row)
            print(f"{spec.id}\tskipped\toffline")
            continue
        adapter = _adapter(spec.id)
        result = adapter.search(args.prompt)
        row = {
            "platform": spec.id,
            "kind": spec.kind,
            "web_search": spec.web_search,
            "status": result.status,
            "answer_chars": len(result.answer or ""),
            "citations": len(result.citations or []),
            "error": result.error,
            "stub": bool((result.raw or {}).get("stub")),
        }
        report["platforms"].append(row)
        print(f"{spec.id}\t{result.status}\tweb_search={spec.web_search}\tstub={row['stub']}\t{result.error[:80]}")
    Path("/tmp/geo-live-monitor.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
