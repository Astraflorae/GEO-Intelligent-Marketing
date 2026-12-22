"""Post-hoc wording probes for the fixed call transfer observations."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.call_transfer import inputs, ROOT, KINDS, SOURCES, digest, require, read_json, save

# Author-supplied readings transcribed after seeing the original failures.
# The clock on the conflicting page is separately transcribed, never corrected.
CLOCKS = {
    "a01": ("每天", "09:30-20:30", "10:00-21:00"),
    "a02": ("每天", "07:00-19:00", "07:00-18:00"),
    "a03": ("每天", "10:15-21:45", "10:45-21:45"),
    "a04": ("每天", "11:30-22:00", "11:30-22:30"),
    "b01": ("周六", "09:30-20:00", "10:00-20:00"),
    "b02": ("工作日", "10:00-19:30", "10:00-18:30"),
    "b03": ("每天", "09:00-11:30、14:00-17:30", "09:00-11:30、14:30-17:30"),
    "b04": ("每天", "10:15-12:00、16:00-20:30", "10:15-12:00、16:00-21:00"),
}
MODES = ("raw", "Q", "K", "P", "QK", "QP", "KP", "QKP")


def plan():
    import re
    _, cases, items, key = inputs()
    trials, index = [], {}
    for item in items:
        row = key[item["id"]]
        name, kind = row["case"], row["condition"]
        day, knowledge, conflict = CLOCKS[name]
        phones = set(re.findall(r"0000-\d{7}", cases[name]["knowledge"]))
        require(len(phones) == 1 and next(iter(phones)) in item["page"], "phone mismatch")
        line = "堂食订座专线 " + next(iter(phones))
        question = day + ("订座电话有哪两个时段有人接听？" if "、" in knowledge else "几点到几点接订座电话？")

        def sentence(times):
            return line + "，" + day + " " + times.replace("-", " 至 ") + " 有人接听。"

        for mode in MODES:
            if kind == "ambiguous" and "P" in mode:
                continue  # No assigned schedule to transcribe.
            qid = f"w{1+len(trials):03}"
            page = item["page"]
            if "P" in mode:
                page = line + "。" if kind == "gap" else sentence(knowledge if kind == "covered" else conflict)
            index[qid] = dict(base=item["id"], mode=mode, **row)
            trials.append(dict(id=qid, merchant=item["merchant"], page=page,
                               knowledge=sentence(knowledge) if "K" in mode else item["knowledge"],
                               question=question if "Q" in mode else item["question"]))
    return trials, index


def measure(dest):
    from scripts.preview_transfer import measure as manual
    obs, views = manual(plan()[0], True)
    save(dest, dict(obs=obs, views=views))
