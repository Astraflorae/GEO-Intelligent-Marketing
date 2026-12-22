"""Audit first decisions, proposed drafts, reversions and revoked references independently."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import preview_followup as earlier
from scripts.preview_transfer import bookings, digest, require, read_json
from scripts.twin_run import save

ROOT = earlier.ROOT.parent / "linked_review"
INPUTS = {
    "dining": "1cff529202ff2f927fca3f32597fbb625d6c880a305140014e1da86a54177b17",
    "mouse": "14157c48b83557464e7778a6f4a86bf82e507dc0e9cf7a492458d855583941b7",
}
PAGES = ("gap", "conflict", "covered")
EXPECTED = dict(gap="missing_site", conflict="defer", covered="covered")


def inputs():
    seen, second, _, old = earlier.cases()
    fresh, key = [], {}
    for sector, checksum in INPUTS.items():
        data = read_json(ROOT / (sector + ".json"))
        require(checksum == digest(data) and data["split"] == "development"
                and data["origin"] == "synthetic" and len(data["cases"]) == 4, "unexpected material")
        for i, item in enumerate(data["cases"]):
            for j in range(3):
                page = PAGES[(i + j) % 3]
                qid = f"x{1+len(fresh):02d}"
                fresh.append(dict(id=qid, merchant=item["merchant"], question=item["question"],
                                  page=item[page], knowledge=item["knowledge"],
                                  industry="餐饮" if sector == "dining" else "零售",
                                  kind="contact" if sector == "dining" else "products"))
                key[qid] = dict(case=item["id"], sector=sector, condition=page, expected=EXPECTED[page])
    require(all(len({r[k] for r in old + fresh}) == 56 for k in ("question", "merchant")), "unexpected overlap")
    return {**seen, **second}, old, fresh, key


def measure(previous, dest):
    from scripts.linked_observe import collect
    _, old, fresh, _ = inputs()
    collect(previous, dest, bookings.inputs(old), fresh)
