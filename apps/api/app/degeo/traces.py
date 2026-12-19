"""Trace and evidence-id bookkeeping. Pointers must round-trip to SQL rows."""

from __future__ import annotations

from time import perf_counter
from typing import Any


class Tracer:
    def __init__(self) -> None:
        self.traces: list[dict[str, Any]] = []
        self.evidence: list[dict[str, Any]] = []
        self._seen: set[tuple[str, str]] = set()

    def add_evidence(
        self,
        *,
        kind: str,
        table: str,
        row_id: str,
        field: str,
        excerpt: str,
        layer: str,
        score: float | None = None,
    ) -> str | None:
        if not row_id:
            return None
        key = (table, str(row_id))
        if key in self._seen:
            for item in self.evidence:
                if item["table"] == table and item["row_id"] == str(row_id):
                    return item["id"]
        eid = f"E{len(self.evidence) + 1}"
        self._seen.add(key)
        self.evidence.append(
            {
                "id": eid,
                "kind": kind,
                "table": table,
                "row_id": str(row_id),
                "field": field,
                "excerpt": " ".join((excerpt or "").split())[:240],
                "layer": layer,
                "score": None if score is None else round(float(score), 4),
            }
        )
        return eid

    def tool(self, name: str, payload: dict[str, Any], output: dict[str, Any], started: float) -> dict[str, Any]:
        ids = list(output.get("evidence_ids") or [])
        row = {
            "step": len(self.traces) + 1,
            "tool": name,
            "input": payload,
            "output_keys": sorted(output.keys()),
            "evidence_ids": ids,
            "error": output.get("error"),
            "ms": int((perf_counter() - started) * 1000),
        }
        self.traces.append(row)
        return row
