"""Post-hoc citation-to-sentence review of the two locked, public development runs."""
from collections import Counter
import re

from . import case_questions as qa

VERSION = "open-case-links-dev-1"
LABELS = ("full", "partial", "contradicts", "other", "absent", "unclear")
STOPS = re.compile(r"[。！？!?；;]")
GAP = " \t\r\n"


def adjacent(answer, marker):
    """Use a single adjacent sentence, including a sentence-final citation cluster.

    Offsets index the original answer in Python code points. Replacing only
    the strict markers by equal-length spaces keeps the offsets unambiguous.
    """
    blank = qa.MARKER.sub(lambda m: " " * len(m[0]), answer)
    left = blank.rfind("\n", 0, marker.start()) + 1
    right = blank.find("\n", marker.end())
    if right < 0:
        right = len(blank)
    before = blank[left:marker.start()].rstrip(GAP)
    center = left + len(before)
    if before and STOPS.fullmatch(before[-1]):
        # "[S1] [S2]" after a sentence belongs to that sentence, not the next.
        center -= 1
    separators = list(STOPS.finditer(blank, left, center))
    start = separators[-1].end() if separators else left
    following = STOPS.search(blank, center, right)
    end = following.end() if following else right
    while start < end and blank[start] in GAP:
        start += 1
    while end > start and blank[end - 1] in GAP:
        end -= 1
    return start, end, qa.MARKER.sub("", answer[start:end]).strip()


def occurrences(cell):
    if cell["status"] != "succeeded":
        return []
    src = {s["citation_id"]: s for s in cell["sources"]}
    qa.require(len(src) == len(cell["sources"]), "duplicate source identifier")
    out = []
    for m in qa.MARKER.finditer(cell["answer"]):
        qa.require(m[1] in src, "unmapped citation")
        s = src[m[1]]
        start, end, sentence = adjacent(cell["answer"], m)
        task = {"question": cell["question"], "sentence": sentence, "evidence": s["text"]}
        key = qa.digest([VERSION, task])[:12]
        out.append(dict(id=key, citation=m[1], start=m.start(), end=m.end(),
                        span=[start, end], source=s["id"], target=s["id"] == cell["case_id"], task=task))
    return out


def prepare(bundle):
    unique, events = {}, []
    for cell in bundle["cells"]:
        links = occurrences(cell)
        if cell["status"] == "succeeded":
            qa.require(cell["target_marker"] is any(link["target"] for link in links), "target mapping drift")
        for link in links:
            task = link.pop("task")
            qa.require(unique.setdefault(link["id"], task) == task, "task id collision")
        events.append(links)
    return dict(sorted(unique.items())), events
