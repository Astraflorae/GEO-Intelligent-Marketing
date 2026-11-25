#!/usr/bin/env python3
"""Probe official adapters. Never invent succeeded answers."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.monitor.adapters import build_adapter, describe_platforms  # noqa: E402
from app.monitor.catalog import PLATFORMS  # noqa: E402


def main() -> int:
    prompt = sys.argv[1] if len(sys.argv) > 1 else "杭州有哪些茶饮值得去？"
    report = {"prompt": prompt, "platforms": []}
    print(json.dumps(describe_platforms(), ensure_ascii=False, indent=2))
    for spec in PLATFORMS:
        adapter = build_adapter(spec.id)
        result = adapter.search(prompt)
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
        if result.status == "succeeded" and not result.web_search and spec.kind == "plain_llm":
            print("  note: this is plain LLM, not consumer AI search.")
    Path("/tmp/geo-live-monitor.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
