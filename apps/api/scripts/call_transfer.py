"""Independently recompute which booking questions transfer to unfamiliar wording."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import linked_review as lr
from scripts.preview_transfer import bookings, digest, read_json, require, verify_display, judge
from scripts.twin_run import save

ROOT = lr.ROOT.parent / "call_transfer"
SOURCES = ("9f3a94bdb9db2a80de5e0da850e78cb2424a4c7fb9e09d560dd91d808b171fa9",
           "38d3836535b0f3c4c6f80737b3a05b9c18d282642e9823408fb9e61fc59de33a")
INPUTS = dict(a="c78c7f3b2a6532afd854ffc355f08980a079b12f8403d26659745f8826350cb3",
              b="57460e33d8056e77236d33587781e09e2a03dba64181dd0d25dd05ab5ab53007")
KINDS = ("gap", "conflict", "covered", "ambiguous")


def inputs():
    _, earlier, known, _ = lr.inputs()
    used = bookings.inputs(earlier + known)
    cases, key, items = {}, {}, []
    for group, checksum in INPUTS.items():
        records = read_json(ROOT / f"{group}.json")
        require(digest(records) == checksum and len(records) == 4, "changed questions")
        for i, r in enumerate(records, 1):
            case = r["id"]
            require(case == f"{group}{i:02}" and len(set(r[k] for k in KINDS)) == 4, "invalid case")
            cases[case] = r
            for pos in range(4):
                kind = KINDS[(pos + i) % 4]
                ident = f"u{len(items)+1:02}"
                items.append(dict(id=ident, merchant=r["merchant"], question=r["question"], page=r[kind],
                                  knowledge=r["knowledge"], kind="contact", industry="餐饮"))
                key[ident] = dict(case=case, condition=kind)
    for field in ("merchant", "question"):
        prior = {c[field] for c in used}
        current = {c[field] for c in items}
        require(len(current) == 8 and not prior & current, "repeated material")
    return used, cases, items, key


def observe(previous, dest):
    from scripts.linked_observe import collect
    used, _, items, _ = inputs()
    collect(previous, dest, used, items)
